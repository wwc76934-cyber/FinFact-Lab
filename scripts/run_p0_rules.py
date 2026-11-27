"""Freeze the text-only P0 rules and run the sealed dev split exclusively."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
from importlib.metadata import version
import json
import math
import platform
from statistics import mean, median
from time import perf_counter_ns

from finfact_lab import baselines, p0_rules
from finfact_lab.sources import write, write_json
from p0_dev_inputs import QUADRANTS, REPORT, ROOT, SEAL, dev_records, make_inputs

LOCK = ROOT / ".cache/phase1-p0-m4/rule_freeze.json"
PILOT = ROOT / "data/benchmarks/pilot.jsonl"
SYSTEMS = ("B00", "B01", "B02", "B03", "B03-raw", "zero_query_accounting_prior", "year_only", "position_only")
EPS = 1e-10


def sha(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def file_hashes():
    paths = [REPORT / "rules_spec.md", ROOT / "scripts/run_p0_rules.py", ROOT / "scripts/p0_dev_inputs.py"]
    paths.extend(ROOT / "src/finfact_lab" / p for p in ("p0_rules.py", "baselines.py", "schema.py"))
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}


def freeze():
    lock = {"version": p0_rules.VERSION, "source_sha256_lf": file_hashes(),
            "frozen_utc": datetime.now(timezone.utc).isoformat(),
            "allowed_pre_freeze": "CNINFO dev and historical Pilot train only",
            "opencc": version("OpenCC")}
    if lock["opencc"] != "1.1.9":
        raise ValueError("Expected the frozen OpenCC 1.1.9")
    previous_path = REPORT / "rules_run.json"
    previous = json.loads(LOCK.read_bytes()) if LOCK.exists() else (
        json.loads(previous_path.read_bytes())["freeze"] if previous_path.exists() else None)
    if previous:
        if any(previous[k] != lock[k] for k in ("version", "source_sha256_lf", "opencc")):
            raise ValueError("A different M4 version is already locked")
        lock = previous
    write_json(LOCK, lock)
    return lock


def pilot_train():
    # Match the historical fitted corpus without deserializing any Pilot test.
    import re
    marker = re.compile(rb'"split"\s*:\s*"train"')
    with PILOT.open("rb") as stream:
        return [json.loads(line)["query_text"] for line in stream if marker.search(line)]


def position_score(query, document):
    return float(sum(a == b for a, b in zip(p0_rules.number_sequence(query), p0_rules.number_sequence(document))))


def year_score(query, document):
    a, b = p0_rules.year_set(query), p0_rules.year_set(document)
    return len(a & b) / len(a | b) if a or b else 0.0


def score_comparison(record, system, quadrant, order, score, rows, timings):
    q, candidates = record["queries"][quadrant], record["candidates"]
    sides = record["display"] if order == "C+" else record["display"][::-1]
    target = "original" if quadrant[1] == "P" else "swapped"
    start = perf_counter_ns()
    evaluations = {}
    for side in sides:
        single = perf_counter_ns()
        evaluations[side] = score(q, candidates[side])
        timings[system, "single"].append((perf_counter_ns() - single) / 1e6)
    winner = evaluations[target]
    loser = evaluations["swapped" if target == "original" else "original"]
    if winner.value is None or loser.value is None:
        margin, result = None, "abstain"
    else:
        margin = winner.value - loser.value
        result = "win" if margin >= EPS else ("loss" if margin <= -EPS else "tie")
    pair_ms = (perf_counter_ns() - start) / 1e6
    timings[system, "comparison"].append(pair_ms)
    rows.append({"split": "dev", "group_id": record["group_id"], "source": record["source"],
                 "cell_id": record["cell_id"], "system": system, "quadrant": quadrant,
                 "candidate_order": order, "candidate_a_side": sides[0], "candidate_b_side": sides[1],
                 "gold_side": target, "expected_score": winner.value, "other_score": loser.value,
                 "margin": margin, "result": result, "expected_reason": winner.reason, "other_reason": loser.reason,
                 "expected_query_facts": winner.reference_facts, "expected_candidate_facts": winner.statement_facts,
                 "other_query_facts": loser.reference_facts, "other_candidate_facts": loser.statement_facts,
                 "expected_rankable": winner.value is not None, "other_rankable": loser.value is not None,
                 "comparison_ms": round(pair_ms, 6)})


def adapted(fn, count=None):
    def score(query, candidate):
        coverage = (None, None) if count is None else (count(query), count(candidate))
        return p0_rules.Decision(fn(query, candidate), "", *coverage)
    return score


def summarize(grouped_rows):
    per_group = []
    summary = []
    for entries in grouped_rows.values():
        entry = entries[0]
        q = {key: {r["candidate_order"]: {"margin": r["margin"], "result": r["result"],
                                         "expected_score": r["expected_score"], "other_score": r["other_score"],
                                         "expected_reason": r["expected_reason"], "other_reason": r["other_reason"]}
                   for r in entries if r["quadrant"] == key} for key in QUADRANTS}
        factors = {}
        for order in ("C+", "C-"):
            x, y, z, w = (q[key][order]["margin"] for key in QUADRANTS)
            factors[order] = None if None in (x, y, z, w) else {
                "beta_B": (x+y+z+w)/4, "beta_VO": (x+y-z-w)/4,
                "beta_0": (x-y+z-w)/4, "beta_MO": (x-y-z+w)/4}
        per_group.append({"group_id": entry["group_id"], "cell_id": entry["cell_id"], "source": entry["source"],
                          "system": entry["system"], "four_stable": all(r["result"] == "win" for r in entries),
                          "elapsed_ms": round(sum(r["comparison_ms"] for r in entries), 6),
                          "scores": q, "factors": factors})
    for method in SYSTEMS:
        method_rows = [g for g in per_group if g["system"] == method]
        cells = sorted({g["cell_id"] for g in method_rows})
        scopes = {"all": method_rows}
        scopes.update({c: [g for g in method_rows if g["cell_id"] == c] for c in cells})
        for source in ("CNINFO", "HKEX"):
            scopes[source] = [g for g in method_rows if g["cell_id"].startswith(source)]
        for capability in ("NUMERIC", "PERIOD"):
            scopes[capability] = [g for g in method_rows if g["cell_id"].endswith(capability)]
        for scope, group_rows in scopes.items():
            quadrant = {key: Counter(
                "win" if all(x["result"] == "win" for x in g["scores"][key].values()) else
                "abstain" if any(x["result"] == "abstain" for x in g["scores"][key].values()) else
                "loss" if any(x["result"] == "loss" for x in g["scores"][key].values()) else "tie"
                for g in group_rows) for key in QUADRANTS}
            decomposition = {}
            for order in ("C+", "C-"):
                f = [g["factors"][order] for g in group_rows if g["factors"][order] is not None]
                decomposition[order] = {"n": len(f)}
                if f:
                    decomposition[order].update({k: mean(row[k] for row in f) for k in f[0]})
                    decomposition[order]["mean_abs_beta_0"] = mean(abs(row["beta_0"]) for row in f)
            summary.append({"system": method, "scope": scope, "groups": len(group_rows),
                            "four_stable": sum(g["four_stable"] for g in group_rows),
                            "quadrants": {q: {k: counter[k] for k in ("win","tie","loss","abstain")}
                                          for q, counter in quadrant.items()}, "factor_means": decomposition})
    return summary, per_group


def percentiles(values):
    return {"n": len(values), "p50_ms": round(median(values), 6),
            "p95_ms": round(sorted(values)[math.ceil(.95 * len(values)) - 1], 6)}


def run():
    lock = json.loads(LOCK.read_bytes())
    if lock["source_sha256_lf"] != file_hashes() or lock["version"] != p0_rules.VERSION or lock["opencc"] != version("OpenCC"):
        raise ValueError("The code, spec or environment changed after the first lock")
    inputs = [make_inputs(r) for r in dev_records("all")]
    train = pilot_train()
    if not train:
        raise ValueError("Historical lexical training corpus is empty")
    lexical = baselines.Lexical(train)
    scorers = {
        "B00": adapted(lexical.cosine), "B01": adapted(lexical.bm25), "B02": adapted(baselines.feature_score),
        "B03": adapted(baselines.structure_score, lambda s: baselines.extract(s).total()),
        "B03-raw": p0_rules.score, "year_only": adapted(year_score), "position_only": adapted(position_score),
        "zero_query_accounting_prior": adapted(lambda _query, doc: p0_rules.accounting_prior(doc)),
    }
    warm = next(x for x in inputs if x["cell_id"].startswith("CNINFO_"))
    for scorer in scorers.values():
        scorer(warm["queries"]["SP"], warm["candidates"]["original"])
    rows, timing = [], defaultdict(list)
    for name in SYSTEMS:
        for item in inputs:
            for quadrant in QUADRANTS:
                for order in ("C+", "C-"):
                    score_comparison(item, name, quadrant, order, scorers[name], rows, timing)
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["system"], r["group_id"]].append(r)
    summary, detail = summarize(grouped)
    prior = Counter(r["result"] for r in rows if (r["system"], r["quadrant"], r["candidate_order"]) ==
                    ("zero_query_accounting_prior", "SP", "C+"))
    n = prior["win"] + prior["loss"]
    csv_path = REPORT / "rules_pairs.csv"
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write(csv_path, buf.getvalue())
    write_json(REPORT / "rules_run.json", {
        "scope": "dev_only", "small_sample_warning": "16 组开发小样（各格 4 组）不足以做统计推断、预测 test 或复判门禁。",
        "rules_version": p0_rules.VERSION, "rule_code_sha256": lock["source_sha256_lf"]["src/finfact_lab/p0_rules.py"],
        "freeze": lock, "dev_split_seal_sha256": SEAL.read_text(encoding="ascii").split()[0],
        "dev_cells": Counter(x["cell_id"] for x in inputs),
        "dev_inputs_sha256": sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "historical_pilot_train_rows": len(train),
        "historical_accounting_prior_reference": {"neon_hard_set_reported": "64/73 (87.67%)",
                                                 "neon_order_control_reported": "54/65 (83.08%)",
                                                 "note": "Published historical figures, not recomputed."},
        "accounting_prior_original_binding_dev": {"win": prior["win"], "tie": prior["tie"], "loss": prior["loss"],
                                                 "decidable": n, "groups": len(inputs),
                                                 "conditional_accuracy": prior["win"] / n if n else None,
                                                 "all_groups_half_credit_rate": (prior["win"] + prior["tie"]/2) / len(inputs)},
        "latency_scope": "Windows CPU perf_counter_ns, warm single call incl. normalization, extraction and score; "
                         "comparison includes both sides and margin. Nearest-rank p95. Excludes loading input/fit/writes.",
        "runtime": {"python": platform.python_version(), "platform": platform.platform(), "cpu": platform.processor()},
        "latencies": {k: {kind: percentiles(timing[k, kind]) for kind in ("single", "comparison")} for k in SYSTEMS},
        "comparison_table": summary, "dev_groups": detail, "rules_pairs_sha256": sha(csv_path),
        "normalization_file_format": "Code and CSV SHA-256 use canonical LF.",
    })
    for row in summary:
        if row["scope"] == "all":
            print(f'{row["system"]}: {row["four_stable"]}/{row["groups"]}')
    print("Accounting prior original-binding dev", dict(prior))
    print("B03-raw dev latency", {k: percentiles(timing["B03-raw", k]) for k in ("single", "comparison")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--freeze", action="store_true")
    modes.add_argument("--run-dev", action="store_true")
    if parser.parse_args().freeze:
        locked = freeze()
        print(locked["version"], locked["source_sha256_lf"]["src/finfact_lab/p0_rules.py"])
    else:
        run()


if __name__ == "__main__":
    main()
