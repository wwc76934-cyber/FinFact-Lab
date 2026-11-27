"""Build the frozen FY2025 CNINFO original-text binding benchmark.

Requires PyMuPDF 1.26.7. Run from the repository root. The `select` command
uses locally indexed CNINFO records, while `build` needs only the pinned
source manifest. No model scores or parser outputs enter source selection.
"""

import argparse
import itertools
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen

import fitz

from finfact_lab.baselines import financial_features, tokens
from finfact_lab.benchmark import sha
from finfact_lab.schema import NUMBER, Fact, quantity
from finfact_lab.sources import PILOT, digest, write, write_json

DATA = Path("data/benchmarks/hard_set_v1.jsonl")
MANIFEST = Path("data/manifests/hard_set_v1.json")
CACHE = Path(".cache/hard-set-v1")
STATIC = "https://static.cninfo.com.cn/"
INDEX = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
YEAR = "2025"
SEED = "finfact-hard-v1-20261127"
CHINA = timezone(timedelta(hours=8))
METRICS = {
    "营业总收入": "营业总收入",
    "营业收入": "营业收入",
    "营业成本": "营业成本",
    "营业利润": "营业利润",
    "利润总额": "利润总额",
    "净利润": "净利润",
    "经营活动产生的现金流量净额": "经营活动现金流量净额",
    "经营活动现金净流量": "经营活动现金流量净额",
    "经营性现金流量净额": "经营活动现金流量净额",
}
for subject in ("上市公司股东", "母公司股东", "母公司所有者", "母公司", "公司股东"):
    for belong in ("归属于", "归属"):
        for de in ("的", ""):
            prefix = belong + subject + de
            METRICS[prefix + "净利润"] = "归母净利润"
            METRICS[prefix + "扣除非经常性损益的净利润"] = "扣非归母净利润"
            for lead in ("扣除非经常性损益后的", "扣除非经常性损益后"):
                METRICS[lead + prefix + "净利润"] = "扣非归母净利润"
METRICS["归母净利润"] = "归母净利润"
METRICS["扣非归母净利润"] = "扣非归母净利润"

TERMS = "|".join(sorted(METRICS, key=lambda term: (-len(term), term)))
LEAD = r"(?:公司(?:共计|全年)?(?:实现)?|(?:共计|全年)?实现|其中[，,]?)?"
MEASURE = re.compile(
    rf"(?:^|(?<=[。；;，,：:]))(?P<span>{LEAD}(?P<metric>{TERMS})"
    rf"(?:达到|实现|为|达|是|[：:])?(?P<number>{NUMBER})(?P<unit>[万亿]?元))"
    r"(?=$|[。；;，,：:）)])"
)
PERIOD = re.compile(r"2025(?:年(?:度)?|全年)|报告期内|本报告期")
WRONG_CONTEXT = re.compile(
    r"子公司|分公司|单体|业务板块|业务实现|分部|本部|该公司|旗下|主营业务收入|母公司口径|"
    r"(?:20(?:2[0-46-9]|[013-9]\d))年(?:度)?|上年度|末期|预计|预期|预测|预算|目标"
)
ISSUER = re.compile(r"(?:00|30|60|68)\d{4}$")
RECORD_URL = re.compile(r"finalpage/(\d{4}-\d{2}-\d{2})/(\d+)\.PDF", re.IGNORECASE)
WORD = re.compile(rf"{NUMBER}|[\u3400-\u9fff]+|[^\s]", re.UNICODE)
ENTITY_SUBHEADING = re.compile(r"[\u3400-\u9fff]{2,24}(?:公司|集团|板块|事业部|业务)[：:]")
SUBSIDIARY_NAME = re.compile(r"(?:子公司|分公司)[\u3400-\u9fff]{2,30}(?:公司|分部)")


def compact(text):
    return re.sub(r"\s+", "", text)


def family(title):
    if title.endswith("财务决算报告"):
        return "财务决算报告"
    if title.endswith("董事会工作报告"):
        return "董事会工作报告"
    if re.search(r"业绩快报(?:公告)?$", title):
        return "业绩快报"
    if re.search(r"年度报告(?:摘要)?$", title):
        return "年度报告"
    raise ValueError(f"Unsupported disclosure type: {title}")


def source_info(row):
    path = row["adjunctUrl"]
    match = RECORD_URL.fullmatch(path)
    timestamp = row["announcementTime"]
    date = datetime.fromtimestamp(timestamp / 1000, CHINA).date().isoformat()
    source_id = row["announcementId"]
    if not (match and date == match[1] and source_id == match[2]):
        raise ValueError(f"Publication date or ID disagrees with the PDF path: {source_id}")
    title = row["announcementTitle"]
    return dict(source_doc_id="cninfo/" + source_id, source_url=STATIC + path,
                issuer_code=row["secCode"], issuer_name=compact(row["secName"]), title=title,
                publisher_org_id=row["orgId"], document_type=family(title),
                publish_time=date, announcement_time_index_ms=timestamp)


def pdf_path(info, cache):
    return cache / (info["source_doc_id"].split("/")[-1] + ".PDF")


def load_pdf(info, cache):
    path = pdf_path(info, cache)
    if not path.exists():
        request = Request(info["source_url"], headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=30) as response:
            content = response.read()
        if not content.startswith(b"%PDF-"):
            raise ValueError(f"Expected a PDF: {info['source_url']}")
        path.write_bytes(content)
    actual = sha(path)
    if info.get("pdf_sha256", actual) != actual:
        raise ValueError(f"PDF changed: {info['source_doc_id']}")
    return path, actual


def anchor(info, t1, t2):
    head = f"{info['issuer_name']}（{YEAR}年），"
    return "；".join(f"{head}{term}：{amount}" for term, amount in (t2, t1)) + "。"


def normalized_pages(path, limit):
    with fitz.open(path) as doc:
        for index in range(min(limit, len(doc))):
            yield index + 1, compact(doc[index].get_text(sort=False))


def build_pair(info, pageno, page, a, b):
    head = f"{info['issuer_name']}（{YEAR}年度）\n"
    original = [m["span"] for m in (a, b)]
    numbers = [m["number"] for m in (a, b)]
    unit = a["unit"]
    terms = [METRICS[m["metric"]] for m in (a, b)]
    ranges = [(m.start("number") - m.start("span"), m.end("number") - m.start("span"))
              for m in (a, b)]
    swapped = [t[:lo] + numbers[1-i] + t[hi:] for i, (t, (lo, hi)) in enumerate(zip(original, ranges))]
    pos, neg = (head + "；".join(sequence) + "。" for sequence in (original, swapped))
    if (pos == neg or Counter(pos) != Counter(neg) or Counter(WORD.findall(pos)) != Counter(WORD.findall(neg))
            or financial_features(pos) != financial_features(neg)):
        return None
    amounts = [n + unit for n in numbers]
    normalized = [quantity(s)[0] for s in amounts]
    if normalized[0] == normalized[1] or terms[0] == terms[1]:
        return None
    forms = [(term, amount) for term, amount in zip(terms, amounts)]
    query = anchor(info, *forms)
    mirrored = anchor(info, (terms[0], amounts[1]), (terms[1], amounts[0]))
    # A second query requires the ranking to flip, controlling candidate-only priors.
    gid = digest(f"{info['source_doc_id']}|{pageno}|{a.start()}|{b.start()}")[:20]
    scope = "发行人该年度披露口径"
    effective_time = [f"{YEAR}-01-01", f"{YEAR}-12-31"]
    evidence = [dict(pdf_page=pageno, start=m.start("span"), end=m.end("span"), text=m["span"],
                     value_start=m.start("number"), value_end=m.end("number"),
                     metric_raw=m["metric"], unit_raw=m["unit"], page_text_sha256=digest(page))
                for m in (a, b)]
    component = info["issuer_code"]
    base = dict(group_id=gid, component_id=component, company_id=component, company_ids=[component],
                source_doc_id=info["source_doc_id"], source_url=info["source_url"],
                evidence_span=evidence, publish_time=info["publish_time"],
                publish_time_precision="date_Asia/Shanghai", effective_time=effective_time,
                anchor_text=query, counterfactual_anchor_text=mirrored,
                category=info["document_type"], task_type="scoped_equivalence",
                perturbation_type="same_unit_attribute_value_swap", version_relation=None,
                annotation_status="source_checked_pending_independent_review",
                char_unigram_and_bigram_invariant=tokens(pos) == tokens(neg))
    facts = [[Fact.measured(info["issuer_name"], YEAR, term, amounts[(i + shift) % 2], scope).as_dict()
              for i, term in enumerate(terms)] for shift in (0, 1)]
    rows = [dict(base, sample_id=gid + "/" + suffix, relation_label=label, origin_type=origin,
                 query_text=text, fact_schema=slots, anchor_facts=facts[0])
            for suffix, label, origin, text, slots in (
                ("p", "equivalent", "original_pdf_spans", pos, facts[0]),
                ("n", "non_equivalent", "synthetic_counterfactual", neg, facts[1]))]
    ratio = ((max(abs(v) for v in normalized) + 1) / (min(abs(v) for v in normalized) + 1))
    rank = (not base["char_unigram_and_bigram_invariant"], normalized[0]*normalized[1] <= 0,
            ratio > Decimal(10), ratio, pageno, a.start(), b.start())
    return rank, rows


def extract_pairs(info, pages):
    for pageno, page in pages:
        matches = list(MEASURE.finditer(page))
        for a, b in itertools.combinations(matches, 2):
            if b.start() - a.end() > 120 or a["unit"] != b["unit"]:
                continue
            lookback = page[max(0, a.start() - 130):a.start()]
            periods = list(PERIOD.finditer(lookback))
            if not periods:
                continue
            start = max(0, a.start() - 130) + periods[-1].start()
            context = page[start:b.end()]
            entity_context = page[max(0, start - 120):b.end()]
            if (WRONG_CONTEXT.search(context) or ENTITY_SUBHEADING.search(entity_context[-(len(context)+26):])
                    or SUBSIDIARY_NAME.search(entity_context) or len(context) > 245):
                continue
            if found := build_pair(info, pageno, page, a, b):
                yield found


def split_components(selected):
    by_type = defaultdict(list)
    for _, rows in selected:
        by_type[rows[0]["category"]].append(rows[0]["component_id"])
    allocation = {}
    for components in by_type.values():
        ids = sorted(components, key=lambda code: digest(SEED + "|" + code))
        n_dev = max(1, round(len(ids) * .2)) if len(ids) > 1 else 0
        allocation.update((code, "dev" if i < n_dev else "test") for i, code in enumerate(ids))
    return allocation


def balance_orders(selected, allocation):
    strata = defaultdict(list)
    for info, _ in selected:
        issuer = info["issuer_code"]
        strata[allocation[issuer], info["document_type"]].append(issuer)
    counts = Counter()
    orders = {}
    for (split, _), issuers in sorted(strata.items()):
        for issuer in sorted(issuers, key=lambda code: digest(SEED + "|order|" + code)):
            orders[issuer] = "source" if counts[split] % 2 == 0 else "reversed"
            counts[split] += 1
    return orders


def reorder(text):
    first, second = text.removesuffix("。").split("；")
    return f"{second}；{first}。"


def emit(selected, allocation, dataset, expected_hash=None):
    rows = [dict(row, split=allocation[row["component_id"]]) for _, pair in selected for row in pair]
    if len({r["component_id"] for r in rows}) * 2 != len(rows):
        raise ValueError("More than one group per independent issuer")
    orders = {info["issuer_code"]: info["anchor_order"] for info, _ in selected if "anchor_order" in info}
    for row in rows:
        if order := orders.get(row["component_id"]):
            row["anchor_order"] = order
            if order == "source":
                for key in ("anchor_text", "counterfactual_anchor_text"):
                    row[key] = reorder(row[key])
    grouped = sorted(rows, key=lambda r: (r["split"], r["group_id"], r["sample_id"]))
    serialized = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in grouped)
    if expected_hash is not None and digest(serialized) != expected_hash:
        raise ValueError("Rebuilt data differs from frozen data")
    write(dataset, serialized)
    return Counter((r["split"], r["category"]) for r in grouped if r["relation_label"] == "equivalent")


def select(args):
    index_rows = json.loads(args.index.read_bytes())
    exclusions = {}
    issuer_exclusions = set()
    for path in (PILOT, PILOT.with_name("natural_control.jsonl")):
        exclusions[path.as_posix()] = sha(path)
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            issuer_exclusions.update(row.get("company_ids", [row["company_id"]]))
    if args.exclude_manifest:
        previous = json.loads(args.exclude_manifest.read_bytes())
        issuer_exclusions.update(info["issuer_code"] for info in previous["sources"])
        exclusions[args.exclude_manifest.as_posix()] = sha(args.exclude_manifest)
    options = defaultdict(list)
    for record in index_rows:
        if not ISSUER.fullmatch(record["secCode"]) or record["secCode"] in issuer_exclusions:
            continue
        info = source_info(record)
        path = pdf_path(info, args.cache)
        if not path.exists():
            continue
        cached = path.with_suffix(".json")
        if cached.exists():
            pages = enumerate(map(compact, json.loads(cached.read_bytes())[:25]), 1)
        else:
            pages = normalized_pages(path, 25)
        best = min(extract_pairs(info, pages), key=lambda x: x[0], default=None)
        if best is not None:
            rank, rows = best
            options[info["issuer_code"]].append((rank, info, rows))
    picks = []
    for code, matches in options.items():
        rank, info, rows = min(matches, key=lambda x: (x[0], x[1]["source_doc_id"]))
        picks.append((code, rank, info, rows))
    print("Eligible company groups:", len(picks), "equal char bigrams:", sum(not x[1][0] for x in picks))
    # Prefer exact unigram/bigram equality, then diversify the official document types.
    candidates = defaultdict(list)
    for code, rank, info, rows in picks:
        if not rank[0]:
            candidates[info["document_type"]].append((code, rank, info, rows))
    for group in candidates.values():
        group.sort(key=lambda x: digest(SEED + "|select|" + x[0]))
    print("Eligible group types:", {k: len(v) for k, v in sorted(candidates.items())})
    round_robin = [entry for cycle in itertools.zip_longest(*(candidates[k] for k in sorted(candidates)))
                   for entry in cycle if entry is not None]
    selected = [(dict(info, pdf_sha256=sha(pdf_path(info, args.cache)),
                      group_id=rows[0]["group_id"], pdf_page=rows[0]["evidence_span"][0]["pdf_page"]), rows)
                for _, _, info, rows in round_robin[:args.limit]]
    if not selected:
        raise ValueError("No eligible reports found")
    if len({info["issuer_name"] for info, _ in selected}) != len(selected):
        raise ValueError("Issuer names overlap across codes")
    allocation = split_components(selected)
    if args.order_control:
        orders = balance_orders(selected, allocation)
        for info, _ in selected:
            info["anchor_order"] = orders[info["issuer_code"]]
    counts = emit(selected, allocation, args.data)
    downloaded = sum(pdf_path(source_info(r), args.cache).is_file() for r in index_rows)
    version = "hard-set-v1-order-control" if args.order_control else "hard-set-v1"
    manifest = dict(version=version, index_source=INDEX, publisher="CNINFO", year=YEAR,
                    selection_seed=SEED, pymupdf_version=fitz.VersionBind, maximum_groups=args.limit,
                    index_snapshot_sha256=sha(args.index), exclusion_data_sha256=exclusions,
                    selection_input_documents=len(index_rows), downloaded_documents_at_selection=downloaded,
                    candidate_issuer_groups=len(picks),
                    eligible_equal_bigram_by_document_type={k: len(v) for k, v in sorted(candidates.items())},
                    data_sha256=sha(args.data), build_script_sha256=sha(__file__), groups=len(selected),
                    partition_counts={f"{s}/{c}": n for (s, c), n in sorted(counts.items())},
                    sources=[dict(info, split=allocation[info["issuer_code"]])
                             for info, _ in sorted(selected, key=lambda x: x[0]["source_doc_id"])])
    write_json(args.manifest, manifest)
    print(dict(counts))


def rebuild(args):
    manifest = json.loads(args.manifest.read_bytes())
    infos = manifest["sources"]
    with ThreadPoolExecutor(max_workers=6) as jobs:
        paths = list(jobs.map(lambda info: load_pdf(info, args.cache)[0], infos))
    selected = []
    allocation = {}
    for info, path in zip(infos, paths):
        target = info["pdf_page"]
        pages = [p for p in normalized_pages(path, target) if p[0] == target]
        group = [rows for _, rows in extract_pairs(info, pages) if rows[0]["group_id"] == info["group_id"]]
        if len(group) != 1 or not group[0][0]["char_unigram_and_bigram_invariant"]:
            raise ValueError(f"Frozen evidence group unavailable: {info['source_doc_id']}")
        selected.append((info, group[0]))
        allocation[info["issuer_code"]] = info["split"]
    if allocation != split_components(selected):
        raise ValueError("Frozen component split differs from seeded allocation")
    if any("anchor_order" in info for info, _ in selected):
        if balance_orders(selected, allocation) != {i["issuer_code"]: i["anchor_order"] for i, _ in selected}:
            raise ValueError("Frozen anchor orders differ from balanced allocation")
    counts = emit(selected, allocation, args.data, manifest["data_sha256"])
    print(dict(counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("select", "build"))
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--index", type=Path, default=CACHE / "discovered.json")
    parser.add_argument("--limit", type=int, default=120)
    parser.add_argument("--exclude-manifest", type=Path)
    parser.add_argument("--order-control", action="store_true")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    if args.command == "select":
        select(args)
    else:
        rebuild(args)


if __name__ == "__main__":
    main()
