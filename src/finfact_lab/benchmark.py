"""CPU benchmark entry point. Run from the repository root."""
import csv
import hashlib
import io
import json
import platform
import random
import statistics
import subprocess
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .baselines import YEAR, Lexical, extract, feature_score, overlap, structure_score
from .checks import canonical, grams, jaccard, verify
from .sources import PILOT, saved_rows, write, write_json

OUT = Path("reports/phase1")
EPS = 1e-10


def save_csv(name, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write(OUT / name, stream.getvalue())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pairs(rows, split):
    grouped = defaultdict(list)
    for row in rows:
        if row["split"] == split:
            grouped[row["group_id"]].append(row)
    result = []
    for gid, group in sorted(grouped.items()):
        p, n = sorted(group, key=lambda row: row["relation_label"])
        if ([p["relation_label"], n["relation_label"]] != ["equivalent", "non_equivalent"]
                or any(p[k] != n[k] for k in ("category", "component_id", "anchor_text"))):
            raise ValueError(f"Invalid comparison group {gid}")
        result.append((p, n))
    return result


def common_pairs(test):
    counts = Counter()
    result = []
    for p, n in test:
        if counts[p["category"]] < 3:
            result.append((p, n))
            counts[p["category"]] += 1
    return result


def score_row(model, p, pos, neg):
    margin = pos - neg
    outcome = "tie" if abs(margin) < EPS else "win" if margin > 0 else "loss"
    return dict(model=model, split=p["split"], category=p["category"], group_id=p["group_id"],
                component=p["component_id"], pos_score=pos, neg_score=neg, margin=margin, outcome=outcome)


def metrics(records):
    n = len(records)
    counts = Counter(row["outcome"] for row in records)
    win, tie, loss = (counts[k] for k in ("win", "tie", "loss"))
    return dict(n=n, win=win, tie=tie, loss=loss, accuracy_half_tie=(win + tie/2)/n,
                strict_win=win/n, hard_negative_beat_rate=win/n,
                mean_margin=statistics.mean(r["margin"] for r in records))


def interval(records):
    # Resample connected components, retaining every group in each draw.
    clusters = defaultdict(list)
    for row in records:
        clusters[row["component"]].append({"win": 1., "tie": .5, "loss": 0.}[row["outcome"]])
    units = [(sum(scores), len(scores)) for scores in clusters.values()]
    rand = random.Random(20261126)
    acc = []
    for _ in range(2000):
        draw = rand.choices(units, k=len(units))
        acc.append(sum(x for x, _ in draw) / sum(n for _, n in draw))
    acc.sort()
    return dict(components=len(units), half_tie_ci_low=acc[49], half_tie_ci_high=acc[1949])


def summarize(records, common):
    summary = []
    for model in sorted({r["model"] for r in records}):
        for split in ("dev", "test", "test_common15"):
            subset = [r for r in records if r["model"] == model and
                      (r["split"] == split or split == "test_common15" and r["group_id"] in common)]
            if not subset:
                continue
            cats = sorted({r["category"] for r in subset})
            macro = statistics.mean(metrics([r for r in subset if r["category"] == c])["accuracy_half_tie"]
                                    for c in cats)
            for cat in ["ALL", *cats]:
                group = subset if cat == "ALL" else [r for r in subset if r["category"] == cat]
                summary.append(dict(model=model, split=split, category=cat, **metrics(group),
                                    macro_accuracy=macro if cat == "ALL" else None, **interval(group)))
    return summary


def natural_ablation():
    path = PILOT.with_name("natural_control.jsonl")
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        texts = [row[k] for k in ("query", "positive", "other_period")]
        variants = {
            "original": [grams(t, 2) for t in texts],
            "masked": [grams(YEAR.sub("某年期", t), 2) for t in texts],
            "year_only": [set(YEAR.findall(t)) for t in texts],
        }
        for mode, (q, p, n) in variants.items():
            meta = dict(split="natural", category="natural", group_id="/".join(map(str, row["row_ids"])),
                        component_id=row["company_id"])
            records.append(score_row(mode, meta, jaccard(q, p), jaccard(q, n)))
    save_csv("year_ablation_pairs.csv", records)
    return {m: metrics([r for r in records if r["model"] == m]) for m in variants}


def main():
    started = datetime.now(timezone.utc).isoformat()
    rows = saved_rows()
    audit = verify(rows)
    train = [r["query_text"] for r in rows if r["split"] == "train"]
    t0 = time.perf_counter()
    lexical = Lexical(train)
    fit_s = time.perf_counter() - t0
    scorers = {"B00": lexical.cosine, "B01": lexical.bm25, "B02": feature_score,
               "B03": structure_score, "B08": lexical.hybrid}
    test = pairs(rows, "test")
    evaluation = pairs(rows, "dev") + test
    common = [p["group_id"] for p, _ in common_pairs(test)]
    records, costs = [], {}
    for model, score in scorers.items():
        times = []
        for p, n in evaluation:
            scores = []
            for candidate in (p, n):
                start = time.perf_counter_ns()
                scores.append(score(p["anchor_text"], candidate["query_text"]))
                times.append((time.perf_counter_ns() - start)/1e6)
            records.append(score_row(model, p, *scores))
        costs[model] = dict(comparisons=len(times), elapsed_scoring_s=sum(times)/1000,
                            median_ms=statistics.median(times), comparisons_s=len(times)*1000/sum(times))
    for p, n in evaluation:
        anchor = canonical(p["anchor_facts"])
        records.append(score_row("Oracle", p, *(overlap(anchor, canonical(r["fact_schema"])) for r in (p, n))))
    summary = summarize(records, set(common))
    save_csv("pair_scores.csv", records)
    save_csv("baseline_results.csv", summary)
    nat = natural_ablation()
    root = Path(__file__).parent
    inputs = [PILOT, PILOT.with_name("natural_control.jsonl"),
              *(root / f for f in ("baselines.py", "benchmark.py", "checks.py", "schema.py", "sources.py", "build.py"))]
    run = dict(start_utc=started, git_base=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
               sha256={str(p.resolve().relative_to(Path.cwd())): sha(p) for p in inputs},
               python=platform.python_version(), cpu=platform.processor(), device="cpu", batch=1,
               train_candidate_rows=len(train), shared_lexical_fit_s=fit_s, common_ids=common,
               test_max_chars=max(len(r[k]) for pair in test for r in pair for k in ("anchor_text", "query_text")),
               costs=costs, evidence_check=audit, natural=nat,
               rule_coverage={split: sum(bool(extract(r["query_text"])) for r in rows if r["split"] == split)
                              for split in ("dev", "test")},
               result_sha256={f: sha(OUT / f) for f in ("baseline_results.csv", "pair_scores.csv", "year_ablation_pairs.csv")})
    write_json(OUT / "baseline_run.json", run)
    print(json.dumps({"test": [r for r in summary if r["split"] == "test" and r["category"] == "ALL"],
                      "natural": nat, "costs": costs}, ensure_ascii=False))


if __name__ == "__main__":
    main()
