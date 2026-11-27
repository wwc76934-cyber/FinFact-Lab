"""Original QA and value-swap diagnostics with the year, issuer, and unit fixed."""
import itertools
import json
import re
from collections import Counter, defaultdict

from .baselines import YEAR, Lexical, extract, feature_score, structure_score
from .benchmark import OUT, metrics, save_csv, score_row, sha
from .checks import grams, jaccard
from .schema import QUANTITY, quantity
from .sources import CFTEST, PILOT, load, saved_rows, write, write_json


def read_fact(row):
    question, answer = row["问题"], row["答案"]
    years = YEAR.findall(question)
    if not isinstance(answer, str) or len(years) != 1 or YEAR.findall(answer) != years or not row["答案出自"]:
        return None
    year = years[0]
    company = re.escape(row["公司"]) + "(?:公司)?"
    period = year + "年(?:度)?"
    match = re.fullmatch(rf"(?:{company}{period}|{period}{company})(?:的)?"
                         rf"(?P<metric>[\u4e00-\u9fffA-Za-z（）()、]{{2,36}}?)"
                         rf"(?:为|是|达|达到|有)(?:人民币)?\s*(?P<raw>{QUANTITY.pattern})[。.]?\s*", answer)
    if not match or match["metric"] not in question or len(list(QUANTITY.finditer(answer))) != 1:
        return None
    metric, raw = match.group("metric", "raw")
    if any(t in metric for t in ("大约", "预计", "约", "超过", "是否", "拟", "不低于", "分别")):
        return None
    return dict(id=row["id"], company=row["公司"], code=row["股票代码"], year=year, metric=metric,
                question=question, answer=answer, raw=raw, unit=QUANTITY.fullmatch(raw)[2],
                span=match.span("raw"), pages=row["答案出自"])


def swap_value(fact, raw):
    start, end = fact["span"]
    assert fact["answer"][start:end] == fact["raw"]
    return fact["answer"][:start] + raw + fact["answer"][end:]


def build(rows):
    existing = PILOT.with_name("natural_control.jsonl")
    excluded_ids = {i for line in existing.read_text(encoding="utf-8").splitlines()
                    for i in json.loads(line)["row_ids"]}
    excluded_companies = {c for r in rows for c in r["company_ids"]}
    buckets = defaultdict(list)
    counts = Counter()
    for row in load(CFTEST):
        counts["upstream_rows"] += 1
        if row["id"] in excluded_ids or row["股票代码"] in excluded_companies:
            continue
        counts["after_exclusions"] += 1
        if fact := read_fact(row):
            counts["eligible_single_quantity"] += 1
            buckets[fact["code"], fact["year"], fact["unit"]].append(fact)
    options = defaultdict(list)
    for (code, _, _), facts in buckets.items():
        for a, b in itertools.combinations(sorted(facts, key=lambda f: f["id"]), 2):
            if (a["company"] != b["company"] or a["metric"] in b["question"] or b["metric"] in a["question"]
                    or a["metric"] in b["answer"] or b["metric"] in a["answer"]
                    or quantity(a["raw"]) == quantity(b["raw"])):
                continue
            similarity = jaccard(grams(a["metric"], 2), grams(b["metric"], 2))
            options[code].append((-similarity, a["id"], b["id"], a, b))
    counts["eligible_companies"] = len(options)
    result = []
    for code in sorted(options)[:30]:
        _, _, _, a, b = min(options[code], key=lambda v: v[:3])
        result.append((a, b))
    return result, counts


def main():
    rows = saved_rows()
    sample, counts = build(rows)
    if not sample:
        raise ValueError("No eligible same-year evidence")
    lex = Lexical([r["query_text"] for r in rows if r["split"] == "train"])
    plain = {"B00": lex.cosine, "B01": lex.bm25, "B02": feature_score, "B08": lex.hybrid,
             "year_only": lambda x, y: jaccard(set(YEAR.findall(x)), set(YEAR.findall(y)))}
    records, metadata, local = [], [], []
    for a, b in sample:
        gid = f'{a["code"]}/{a["id"]}/{b["id"]}'
        base = dict(split="same_year", component_id=a["code"], group_id=gid)
        metadata.append(dict(group_id=gid, year=a["year"], unit=a["unit"], pages=[a["pages"], b["pages"]],
                             value_offsets=[a["span"], b["span"]]))
        anchor = "；".join(f'{f["company"]}（{f["year"]}年），{f["metric"]}：{f["raw"]}' for f in (b, a)) + "。"
        positive = "；".join((a["answer"], b["answer"]))
        negative = "；".join((swap_value(a, b["raw"]), swap_value(b, a["raw"])))
        assert Counter(positive) == Counter(negative) and positive != negative
        local.append(dict(group_id=gid, anchor=anchor, positive=positive, synthetic_negative=negative,
                          upstream_rows=[a, b]))
        for name, score in {**plain, "B03": structure_score}.items():
            records.append(score_row(name, dict(base, category="binding"), score(anchor, positive),
                                     score(anchor, negative)))
        for target, distractor in ((a, b), (b, a)):
            for name, score in plain.items():
                records.append(score_row(name, dict(base, category="two_candidate_QA", group_id=gid+f'/{target["id"]}'),
                                         score(target["question"], target["answer"]),
                                         score(target["question"], distractor["answer"])))
    data = PILOT.with_name("phase1_same_year_exploratory.jsonl")
    write(data, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in local))
    save_csv("same_year_pairs.csv", records)
    table = [dict(task=task, model=name, **metrics([r for r in records if (r["category"], r["model"]) == (task, name)]))
             for task, name in sorted({(r["category"], r["model"]) for r in records})]
    # Distinguish successful parsing from a score triggered by a partial span.
    write_json(OUT / "same_year_run.json", dict(counts=dict(counts), companies=len(sample),
               source_sha256=sha(CFTEST), dataset_sha256=sha(data), implementation_sha256=sha(__file__),
               scoring_sha256=sha(OUT / "same_year_pairs.csv"), sources=metadata,
               b03_two_extracted_clauses=sum(extract(r["positive"]).total() == 2 for r in local),
               b03_exact_bindings=sum(extract(r["positive"]) == extract(r["anchor"]) for r in local),
               results=table))
    print(json.dumps(dict(counts=counts, results=table)))


if __name__ == "__main__":
    main()
