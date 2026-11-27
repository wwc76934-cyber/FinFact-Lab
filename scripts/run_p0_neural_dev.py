"""Score the M4-aligned P0 dev set with one local BGE-M3 CPU encoder."""
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import platform
from statistics import mean
from time import perf_counter

from finfact_lab.sources import write, write_json
from p0_bge_dev_timing import GIB, distribution, encode_bge, load_bge, memory
from p0_dev_inputs import QUADRANTS, REPORT, ROOT, SEAL, dev_records, make_inputs

HEADS = ("B05", "B06")
ORDERS = ("C+", "C-")
OUTCOMES = ("win", "tie", "loss", "abstain")
EPS = 1e-10


def sha(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_m4(groups):
    path = REPORT / "rules_run.json"
    m4 = json.loads(path.read_bytes())
    pairs_path = REPORT / "rules_pairs.csv"
    inputs_sha = sha256(json.dumps(groups, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    split_sha = SEAL.read_text(encoding="ascii").split()[0]
    if (m4["scope"] != "dev_only" or inputs_sha != m4["dev_inputs_sha256"] or
            split_sha != m4["dev_split_seal_sha256"] or sha(pairs_path) != m4["rules_pairs_sha256"]):
        raise ValueError("Dev inputs or M4 result files differ from the frozen M4 run")
    expected = {}
    for group in groups:
        for quad in QUADRANTS:
            gold = "original" if quad[1] == "P" else "swapped"
            for order in ORDERS:
                a, b = group["display"] if order == "C+" else group["display"][::-1]
                expected[group["group_id"], quad, order] = (group["cell_id"], group["source"], a, b, gold)
    actual = {}
    with pairs_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["split"] != "dev":
                raise ValueError("M4 pairs contain rows outside the approved dev split")
            if row["system"] != "B03-raw":
                continue
            key = row["group_id"], row["quadrant"], row["candidate_order"]
            if key in actual:
                raise ValueError("Duplicate M4 join key")
            actual[key] = tuple(row[f] for f in ("cell_id", "source", "candidate_a_side", "candidate_b_side", "gold_side"))
    if len(expected) != 128 or actual != expected:
        raise ValueError("M4/dev comparison keys, candidate orders or gold direction disagree")
    return {"rules_run_sha256_lf": sha(path), "rules_pairs_sha256_lf": m4["rules_pairs_sha256"],
            "dev_inputs_sha256": inputs_sha, "sealed_split_sha256": split_sha, "matched_keys_per_head": len(expected)}


def comparison_row(group, quadrant, order, head, pair_scores, shared_compare, rank_s):
    a, b = group["display"] if order == "C+" else group["display"][::-1]
    gold = "original" if quadrant[1] == "P" else "swapped"
    a_score, a_reason = pair_scores[a][head]
    b_score, b_reason = pair_scores[b][head]
    if a == gold:
        expected, other, why_expected, why_other = a_score, b_score, a_reason, b_reason
    else:
        expected, other, why_expected, why_other = b_score, a_score, b_reason, a_reason
    margin = None if expected is None or other is None else expected - other
    result = ("abstain" if margin is None else "win" if margin >= EPS else
              "loss" if margin <= -EPS else "tie")
    return {
        "split": "dev", "group_id": group["group_id"], "source": group["source"], "cell_id": group["cell_id"],
        "system": head, "quadrant": quadrant, "candidate_order": order, "candidate_a_side": a,
        "candidate_b_side": b, "gold_side": gold, "expected_score": expected, "other_score": other,
        "margin": margin, "result": result, "expected_reason": why_expected, "other_reason": why_other,
        "expected_rankable": expected is not None, "other_rankable": other is not None,
        "shared_pair_work_ms": 1e3 * shared_compare if order == "C+" else 0.0,
        "ranking_overhead_ms": 1e3 * (perf_counter() - rank_s), "score_reused_from_c_plus": order == "C-",
    }


def score_groups(groups, encoder, torch):
    rows, group_times, forwards, sizes = [], [], [], []
    hits, misses = Counter(), Counter()
    paired_wall = {n: [] for n in (0, 1, 2)}
    head_compute = {head: [] for head in HEADS}
    def encoded(cache, role, text):
        key = role, text
        if key in cache:
            hits[role] += 1
            return cache[key], 0
        misses[role] += 1
        start = perf_counter()
        try:
            d, m, n = encode_bge(*encoder, text)
        except ValueError as exc:
            cache[key] = (None, str(exc))
        else:
            forwards.append(perf_counter() - start)
            sizes.append(n)
            cache[key] = ((d, m), "")
        return cache[key], 1

    with torch.inference_mode():
        for group in groups:
            group_start = perf_counter()
            cache = {}
            for quad in QUADRANTS:
                scores = {}
                shared_compare = 0.0
                for side in group["display"]:
                    pair_start = perf_counter()
                    (q, q_error), q_miss = encoded(cache, "query", group["queries"][quad])
                    (d, d_error), d_miss = encoded(cache, "candidate", group["candidates"][side])
                    if q_error or d_error:
                        why = " | ".join(x for x in (q_error, d_error) if x)
                        scores[side] = dict.fromkeys(HEADS, (None, why))
                    else:
                        compute_start = perf_counter()
                        dense = torch.dot(q[0], d[0]).item()
                        head_compute["B05"].append(perf_counter() - compute_start)
                        compute_start = perf_counter()
                        maxsim = (q[1] @ d[1].T).amax(dim=1).mean().item()
                        head_compute["B06"].append(perf_counter() - compute_start)
                        scores[side] = {h: (v, "") if math.isfinite(v) else (None, "nonfinite_score")
                                        for h, v in zip(HEADS, (dense, maxsim))}
                    elapsed = perf_counter() - pair_start
                    paired_wall[q_miss+d_miss].append(elapsed)
                    shared_compare += elapsed
                # Independent candidate scores are reused with exactly reversed positions for C−.
                for head in HEADS:
                    for order in ORDERS:
                        rows.append(comparison_row(group, quad, order, head, scores, shared_compare, perf_counter()))
            group_times.append(perf_counter() - group_start)
    return rows, group_times, forwards, sizes, hits, misses, paired_wall, head_compute


def average(data):
    return mean(data) if data else None


def summary(rows, group_keys):
    result = []
    for head in HEADS:
        source_rows = [r for r in rows if r["system"] == head]
        for scope in ("all", "CNINFO", "HKEX", *sorted(set(group_keys.values()))):
            gids = [gid for gid, cell in group_keys.items() if scope == "all" or scope == cell or cell.startswith(scope + "_")]
            source = [r for r in source_rows if r["group_id"] in gids]
            if len(source) != 8 * len(gids):
                raise ValueError("Incomplete comparison grid")
            by_group = {}
            for gid in gids:
                by_group[gid] = {(r["quadrant"], r["candidate_order"]): r for r in source if r["group_id"] == gid}
            stable = sum(all(r["result"] == "win" for r in g.values()) for g in by_group.values())
            quadrants = {}
            for quad in QUADRANTS:
                c = Counter()
                m = []
                for g in by_group.values():
                    plus, minus = (g[quad, order] for order in ORDERS)
                    if any(plus[k] != minus[k] for k in ("margin", "result", "expected_score", "other_score")):
                        raise ValueError("A reused candidate score changed when reversed")
                    c[plus["result"]] += 1
                    if plus["margin"] is not None:
                        m.append(plus["margin"])
                quadrants[quad] = {**{k: c[k] for k in OUTCOMES}, "mean_margin": average(m)}
            factors = []
            for g in by_group.values():
                x, y, z, w = (g[quad, "C+"]["margin"] for quad in QUADRANTS)
                if None not in (x,y,z,w):
                    factors.append({"beta_B": (x+y+z+w)/4, "beta_VO": (x+y-z-w)/4,
                                    "beta_0": (x-y+z-w)/4, "beta_MO": (x-y-z+w)/4})
            factor_means = {key: mean(f[key] for f in factors) for key in factors[0]} if factors else {}
            if factors:
                factor_means["mean_abs_beta_0"] = mean(abs(f["beta_0"]) for f in factors)
            result.append({
                "system": head, "scope": scope, "groups": len(gids), "four_stable": stable, "quadrants": quadrants,
                "mean_margin": average([r["margin"] for r in source if r["candidate_order"] == "C+" and
                                        r["margin"] is not None]), "factor_count": len(factors), "factor_means": factor_means,
            })
    return result


def main():
    process_start = perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    groups = [make_inputs(r) for r in dev_records()]
    aligned = verify_m4(groups)
    start = perf_counter()
    import torch
    import transformers
    from finfact_lab.bge_benchmark import FILES, REV, ROOT as CHECKPOINT, verify_checkpoint
    import_s = perf_counter() - start
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    start = perf_counter()
    verify_checkpoint()
    verify_s = perf_counter() - start
    before_load = memory()
    start = perf_counter()
    encoder = load_bge(CHECKPOINT)
    load_s = perf_counter() - start
    after_load = memory()
    start = perf_counter()
    rows, group_times, forwards, sizes, hits, misses, pair_wall, compute = score_groups(groups, encoder, torch)
    elapsed = perf_counter() - start
    peak = memory()
    group_keys = {g["group_id"]: g["cell_id"] for g in groups}
    metrics = summary(rows, group_keys)
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    csv_path = REPORT / "neural_dev_results.csv"
    write(csv_path, buf.getvalue())
    files = (Path(__file__).resolve(), ROOT / "scripts/p0_bge_dev_timing.py", ROOT / "scripts/p0_dev_inputs.py",
             REPORT / "protocol.md")
    write_json(REPORT / "neural_dev_run.json", {
        "scope": "dev_only", "started_utc": started_utc, "small_sample_warning": "dev 仅 16 组（每格 4），不足以做推断。",
        "alignment_with_m4": aligned, "code_and_protocol_sha256_lf": {p.relative_to(ROOT).as_posix():sha(p) for p in files},
        "results_csv_sha256_lf": sha(csv_path), "output_rows": len(rows), "dev_cells": Counter(group_keys.values()),
        "configuration": {"model": "BAAI/bge-m3", "revision": REV, "checkpoint_files": FILES, "device": "CPU",
                          "dtype": "float32", "threads": 4, "interop_threads": 1, "batch_size": 1,
                          "limit_tokens_per_side": 256, "truncation": False, "torch": str(torch.__version__),
                          "transformers": transformers.__version__, "python": platform.python_version(),
                          "cpu": platform.processor(), "eps": EPS},
        "factor_method": "M1 four contrasts from signed margins; C+ and C- are identical for independent scores.",
        "scores": metrics,
        "resource_metrics": {
            "cold_model_load_s": load_s, "import_s": import_s, "checkpoint_verify_s": verify_s,
            "workload_s": elapsed, "process_elapsed_s_before_json": perf_counter()-process_start,
            "group_seconds": group_times, "group_end_to_end": distribution(group_times),
            "fresh_operand_pair_end_to_end": distribution(pair_wall[2]),
            "pair_end_to_end_all": distribution([t for samples in pair_wall.values() for t in samples]),
            "pair_end_to_end_by_embedding_cache_misses": {str(n): distribution(v) for n,v in pair_wall.items() if v},
            "pair_timing_scope": "One query and one candidate. Includes cache lookups, any tokenization/forward, "
                                 "both shared score heads. Fresh means both operands encoded in this pair; no disk cache.",
            "encoding": distribution(forwards), "head_only": {k:distribution(v) for k,v in compute.items() if v},
            "shared_forward_count": len(forwards), "max_input_tokens": max(sizes, default=0),
            "cache_hits": dict(hits), "cache_misses": dict(misses),
            "in_memory_embedding_hit_fraction": sum(hits.values()) / (sum(hits.values()) + sum(misses.values())),
            "precomputed_embedding_hits": 0, "c_minus_pair_score_reuses_per_head": len(rows)//4*2,
            "memory_before_load": before_load, "memory_after_load": after_load, "final_memory": peak,
            "peak_resident_gib": peak["peak_working_set_bytes"]/GIB, "peak_commit_gib": peak["peak_commit_bytes"]/GIB,
            "memory_scope": "Windows process peak working set and peak commit, shared by B05/B06.",
            "projected_40_encoder_workload_s_at_equal_token_mix": elapsed*40/len(groups),
            "projected_40_process_s_including_import_checkpoint_check_and_load": perf_counter()-process_start + elapsed*(40/len(groups)-1),
        },
    })
    print(json.dumps([x for x in metrics if x["scope"] == "all"], ensure_ascii=False))
    print(f"CPU cold load {load_s:.3f}s, dev {elapsed:.3f}s, peak resident {peak['peak_working_set_bytes']/GIB:.3f} GiB")


if __name__ == "__main__":
    main()
