"""Build controlled equivalence triplets from evidence before deriving both labels."""
import itertools
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal

from .schema import Fact, QUANTITY, decimal_text, quantity
from .sources import (CFTRAIN, CFURL, DOCURL, PILOT, digest, documents, issuer, load, write)

TARGET = 44
CATEGORIES = ("entity", "numerical", "attribute", "temporal", "compositional")

@dataclass
class Seed:
    category: str
    company: str
    refs: list
    facts: list[Fact]
    changed: list[Fact]

    @property
    def key(self):
        return digest(str((self.category, self.company, self.facts)))

def source_ref(doc, url, field, text, start, end, **extra):
    return dict(source_doc_id=doc, source_url=url, field=field, evidence_span=[start, end],
                evidence_text=text[start:end], text_sha256=digest(text), **extra)

def doc_seeds():
    for member, line, doc in documents():
        if member != "train.jsonl":
            continue
        raw = doc["content"]
        code = issuer(raw)
        if not code:
            continue
        # Keep the original code-point offsets even across line breaks introduced by PDF conversion.
        chars = list(re.finditer(r"<br\s*/?>|&nbsp;|\s+|.", raw, re.I))
        keep = [m for m in chars if len(m[0]) == 1 and not m[0].isspace()]
        clean = "".join(m[0] for m in keep)
        doc_key = f"DocFEE/{member}/{line}"
        def ref(m, event):
            date = re.search(r"于(20[0-9]{2}年[0-9]{1,2}月[0-9]{1,2}日)将", m[0])
            return source_ref(doc_key, DOCURL, "content", raw, keep[m.start()].start(),
                              keep[m.end()-1].end(), member=member, line=line,
                              upstream_id=doc.get("doc_id"), event_id=event.get("event_id"), issuer=code,
                              source_event_date_raw=date[1] if date else None)
        for event in doc["events"]:
            holder = event.get("质押方", "")
            bank = event.get("接收方", "")
            if isinstance(holder, str) and isinstance(bank, str) and 2 <= len(holder) <= 45 and 2 <= len(bank) <= 45 and holder != bank:
                pattern = re.escape(holder) + r"(?:先生|女士)?(?:于[^。；，]{4,16}日)?将(?:其)?所?持[^。；将]{1,75}?质押给" + re.escape(bank)
                m = re.search(pattern, clean)
                if (m and bank not in {"公司","本公司"} and
                        not clean[m.end():].startswith(("股份有限公司","有限公司","分行","支行")) and
                        not any(k in m[0] for k in ["拟", "计划", "解除", "原质押"])):
                    f = Fact(holder, None, "股份质押的接收方", bank, None, "该段质押事项", bank)
                    yield Seed("entity", code, [ref(m, event)], [f],
                               [replace(f, E=bank, V=holder, raw=holder)])
            names = [event.get(k) for k in ("质押方", "被冻结股东", "减持的股东", "增持的股东")]
            for name in filter(lambda n: isinstance(n, str) and 2 <= len(n) <= 40, names):
                pattern = re.escape(name) + r"(?:先生|女士)?(?:直接)?持有(?:本|上市)?公司(?:股份|股票)?(?:共计|合计|数量为|数为|为)?" + r"(?P<v>[\d,]+(?:\.\d+)?(?:万股|股))(?!东)"
                m = re.search(pattern, clean)
                if not m:
                    continue
                try:
                    attribute = "直接持有公司股份" if "直接持有" in m[0] else "持有公司股份"
                    f = Fact.measured(name, None, attribute, m["v"], "该段持股口径")
                except ValueError:
                    continue
                value = Decimal(f.V)
                if value <= 0 or value != value.to_integral_value():
                    continue
                new_value = value / 10 if value % 10 == 0 and int(digest(doc_key)[0],16)%2 else value * 10
                def expressed(v):
                    return decimal_text(v / 10000) + "万股" if m["v"].endswith("股") and "万" not in m["v"] else decimal_text(v) + "股"
                negative = replace(f, V=decimal_text(new_value), raw=expressed(new_value))
                yield Seed("numerical", code, [ref(m, event)], [f], [negative])

def annual_facts():
    """Read only simple affirmative one-quantity reference answers; retain the author's metric wording."""
    for r in load(CFTRAIN):
        text, name = r["答案"], r["公司"]
        if not r["答案出自"] or not isinstance(text, str):
            continue
        years = re.findall(r"20(?:19|2[012])", r["问题"])
        if len(years) != 1 or len(re.findall(r"20(?:19|2[012])年", text)) != 1:
            continue
        y = years[0]
        company = re.escape(name) + r"(?:公司)?"
        prefix = rf"(?:{company}{y}年(?:度)?|{y}年(?:度)?{company})"
        match = re.fullmatch(prefix + r"(?:的)?(?P<a>[\u4e00-\u9fffA-Za-z（）()、]{2,36}?)(?:为|是|达到|有|达|为人民币)[：:]?\s*(?P<v>" + QUANTITY.pattern + r")[。；.]?\s*", text.strip())
        if not match:
            continue
        attr = match["a"]
        if any(word in attr for word in ("大约","约为","预计","拟","超过","不低于","分别","约","是否","主要是",
                                        "固资产长","营业总收入营业总收入","于上年度","发生额均")):
            continue
        code = r["股票代码"]
        if not re.fullmatch(r"[0-9]{6}", code):
            continue
        f = Fact.measured(name, y, attr, match["v"], "年报问答原答案口径")
        ref = source_ref(f"annual/{code}/{y}", CFURL+"split_by_company_train.json",
                         "答案", text, 0, len(text), row_id=r["id"], pages=r["答案出自"])
        yield code, f, ref

def annual_seeds():
    by_company = defaultdict(list)
    for code, fact, ref in annual_facts():
        by_company[code].append((fact, ref))
    for code, rows in by_company.items():
        for left, right in itertools.combinations(rows, 2):
            f, g = left[0], right[0]
            if f.U != g.U or Decimal(f.V) == Decimal(g.V):
                continue
            if f.T == g.T and f.A != g.A:
                category = "attribute"
            elif f.T != g.T and f.A == g.A:
                category = "temporal"
            else:
                continue
            # Cross the values; each cell retains its own entity, period and attribute.
            wrong = [replace(f, raw=g.raw, V=g.V), replace(g, raw=f.raw, V=f.V)]
            yield Seed(category, code, [left[1], right[1]], [f,g], wrong)
            if category == "attribute":
                # Preserve the other period of one metric as a true distractor.
                third = next(((h,s) for h,s in rows if h.T != f.T and h.A == f.A
                              and h.U == f.U and h.V not in (f.V,g.V)), None)
                if third:
                    yield Seed("compositional", code, [left[1], right[1], third[1]],
                               [f,g,third[0]], [*wrong,third[0]])

def choose():
    pools = defaultdict(dict)
    for seed in itertools.chain(doc_seeds(), annual_seeds()):
        pools[seed.category][seed.key] = seed
    # Preserve role types on both sides. Switching a person and a bank makes the
    # negative detectable from the candidate alone. Exchange two recipients instead.
    singles = sorted(pools["entity"].values(), key=lambda s:s.key)
    pools["entity"].clear()
    used_docs = set()
    used_issuers = Counter()
    while True:
        eligible = sorted((s for s in singles if s.refs[0]["source_doc_id"] not in used_docs),
                          key=lambda s:(used_issuers[s.company],s.key))
        if len(eligible)<2:
            break
        a=eligible[0]
        b=next((s for s in eligible if s.company!=a.company and s.facts[0].E!=a.facts[0].E
                and s.facts[0].V!=a.facts[0].V and s.refs[0]["source_doc_id"]!=a.refs[0]["source_doc_id"]),None)
        if b is None:
            break
        f,g=a.facts[0],b.facts[0]
        seed=Seed("entity",a.company,a.refs+b.refs,[f,g],
                  [replace(f,V=g.V,raw=g.raw),replace(g,V=f.V,raw=f.raw)])
        pools["entity"][seed.key]=seed
        used_docs.update(r["source_doc_id"] for r in seed.refs)
        used_issuers.update((a.company,b.company))
    chosen = []
    seen_sources = set()
    for category in CATEGORIES:
        candidates = sorted(pools[category].values(), key=lambda s: s.key)
        count = 0
        used_companies = defaultdict(int)
        for cap in (1,2,4,8):
            for seed in candidates:
                ids = {(r["source_doc_id"], r.get("row_id")) for r in seed.refs}
                if ids & seen_sources or used_companies[seed.company] >= cap:
                    continue
                chosen.append(seed)
                seen_sources.update(ids)
                used_companies[seed.company] += 1
                count += 1
                if count == TARGET:
                    break
            if count == TARGET:
                break
        print(f"{category}: selected {count} / {len(candidates)} candidates")
    if not 200 <= len(chosen) <= 400 or set(s.category for s in chosen) != set(CATEGORIES):
        raise ValueError("Pilot did not meet size/coverage requirements")
    return chosen

def shingles(text):
    text = re.sub(r"\s+|<br>|&nbsp;", "", text.lower())
    return {text[i:i+7] for i in range(len(text)-6)}

def split_components(seeds):
    # Components over the selected source universe, before rendering any derivatives.
    parent = {r.get("issuer",s.company):r.get("issuer",s.company) for s in seeds for r in s.refs}
    def root(code):
        while parent[code] != code:
            parent[code] = parent[parent[code]]
            code = parent[code]
        return code
    def connect(a,b):
        a,b = sorted([root(a), root(b)])
        parent[b] = a
    seen = {}
    doc_codes = {}
    texts = []
    for s in seeds:
        for r in s.refs:
            connect(s.company,r.get("issuer",s.company))
            for token in [r["source_doc_id"],r["text_sha256"],r.get("event_id"),r.get("upstream_id")]:
                if token:
                    key = (r["field"],str(token))
                    connect(s.company, seen.setdefault(key,s.company))
            if "member" in r:
                doc_codes[r["source_doc_id"]] = s.company
            else:
                texts.append((s.company,shingles(r["evidence_text"])))
    for member,line,d in documents():
        k = f"DocFEE/{member}/{line}"
        if k in doc_codes:
            texts.append((doc_codes[k], shingles(d["content"])))
    for (a,x),(b,y) in itertools.combinations(texts,2):
        if min(len(x),len(y)) < .75*max(len(x),len(y)):
            continue
        if len(x & y) >= 0.75 * len(x | y):
            connect(a,b)
    return {code:root(code) for code in parent}

def render(facts, style, reverse=False):
    parts = []
    for f in (list(reversed(facts)) if reverse else facts):
        prefix = f"{f.T}年" if f.T else ""
        if style == "sentence":
            parts.append(f"{prefix}{f.E}的{f.A}为{f.raw}")
        elif style == "record":
            parts.append(f"{f.E}（{prefix or '该事项'}），{f.A}：{f.raw}")
        elif style == "ledger":
            parts.append(f"就{prefix or '该事项'}的{f.E}而言，{f.A}记为{f.raw}")
        elif style == "holdout":
            parts.append(f"{f.raw}对应{prefix}{f.E}的{f.A}")
        else:
            raise ValueError(style)
    return "；".join(parts) + "。"

def build():
    seeds = choose()
    components = split_components(seeds)
    rows = []
    for s in seeds:
        gid = s.key[:20]
        component = components[s.company]
        bucket = int(digest("phase0-v1/"+component)[:8],16)%100
        split = "train" if bucket < 65 else "dev" if bucket < 80 else "test"
        ref = s.refs[0]
        template = ("record","ledger")[int(gid[:4],16)%2]
        base = dict(group_id=gid, component_id=component, company_id=s.company,
                    company_ids=sorted({r.get("issuer",s.company) for r in s.refs}),
                    source_doc_id=ref["source_doc_id"], source_url=ref["source_url"],
                    evidence_text=ref["evidence_text"], evidence_span=ref["evidence_span"],
                    sources=s.refs, publish_time=None, effective_time=sorted({f.T for f in s.facts if f.T}) or None,
                    anchor_text=render(s.facts,"sentence"), anchor_facts=[f.as_dict() for f in s.facts],
                    category=s.category, task_type="scoped_equivalence", version_relation=None,
                    annotation_status="rule_checked_pending_human", split=split)
        pos = s.facts[:]
        if s.category == "numerical":
            f = pos[0]
            v = Decimal(f.V)
            raw = decimal_text(v) + "股" if "万" in f.raw else decimal_text(v / 10000) + "万股"
            pos[0] = replace(f,raw=raw)
        for label, facts in [("equivalent", pos), ("non_equivalent", s.changed)]:
            yes = label == "equivalent"
            rows.append(dict(**base, sample_id=gid+("-p" if yes else "-n"), relation_label=label,
                             origin_type="source_rewrite" if yes else "synthetic_counterfactual",
                             perturbation_type=("equivalent_unit_or_reword" if yes else s.category),
                             template=template, query_text=render(facts,template,reverse=True),
                             fact_schema=[f.as_dict() for f in facts]))
    write(PILOT, "".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows))
    print(f"{len(seeds)} groups, {len(rows)} rows -> {PILOT}")

if __name__ == "__main__":
    build()
