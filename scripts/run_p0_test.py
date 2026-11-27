"""Lock one P0 test scoring pass. The answer key is not an input to this command."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import platform
from time import perf_counter

from finfact_lab import p0_rules
from finfact_lab.sources import write, write_json
from p0_bge_dev_timing import GIB, distribution, encode_bge, load_bge, memory
from p0_dev_inputs import QUADRANTS, REPORT, ROOT, SHARDS, make_inputs
from p0_solvability import read_registry
from run_p0_rules import file_hashes, position_score, sha, year_score

RAW = REPORT / "test_scores_locked.csv"
LOCK = REPORT / "test_score_seal.json"
AGREEMENT = REPORT / "m3_annotation/agreement_report.json"
ORDERS = ("C+", "C-")
HEADS = ("B05", "B06")
SYSTEMS = ("B03-raw", *HEADS, "zero_query_accounting_prior", "year_only", "position_only")


def read_scoring_inputs():
    registry = read_registry()
    m4 = json.loads((REPORT / "rules_run.json").read_bytes())
    m5 = json.loads((REPORT / "neural_dev_run.json").read_bytes())
    if file_hashes() != m4["freeze"]["source_sha256_lf"] or p0_rules.VERSION != m4["rules_version"]:
        raise ValueError("M4 scoring code or specification changed")
    for name, expected in m5["code_and_protocol_sha256_lf"].items():
        if name != "reports/phase1/p0/protocol.md" and sha(ROOT / name) != expected:
            raise ValueError(f"M5 scoring input or encoder changed: {name}")
    agreement = json.loads(AGREEMENT.read_bytes())
    for tag in ("gpt", "gemini"):
        path = AGREEMENT.parent / "returns" / agreement["input_names"][tag]
        if sha256(path.read_bytes()).hexdigest() != agreement["input_sha256"][tag]:
            raise ValueError(f"{tag} return changed after its lock")
    assignment = {g: r for g, r in registry["assignments"].items() if r["split"] == "test"}
    if len(assignment) != 40 or len({a["issuer_key"] for a in assignment.values()}) != 40:
        raise ValueError("Expected 40 distinct test issuer components")
    rows = {}
    for path in sorted(SHARDS.glob("m2_batch*.jsonl")):
        name = path.relative_to(ROOT).as_posix()
        if sha(path) != registry["frozen_input_text_canonical_lf_sha256"][name]:
            raise ValueError(f"M2 shard hash mismatch: {name}")
        with path.open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                gid = r["group_id"]
                if gid not in assignment:
                    continue
                a = assignment[gid]
                if gid in rows or any(r[k] != a[k] for k in ("issuer_key", "doc_sha256", "page_no", "cell_id")):
                    raise ValueError("Wrong issuer or source envelope on test")
                rows[gid] = r
    if set(rows) != set(assignment) or Counter(r["cell_id"] for r in rows.values()) != {
        "CNINFO_NUMERIC": 10, "CNINFO_PERIOD": 10, "HKEX_NUMERIC": 10, "HKEX_PERIOD": 10,
    }:
        raise ValueError("The test comparison grid must cover the four cells")
    groups = []
    for gid in sorted(rows):
        r = make_inputs(rows[gid])
        # Only rank visible text, with A/B based on the label-independent C+ ordering.
        first, second = r.pop("display")
        texts = r.pop("candidates")
        r["candidates"] = (texts[first], texts[second])
        groups.append(r)
    return groups, m4, m5


def cost(values):
    return distribution(values) if values else None


def cpu_score(groups, encoder, torch):
    rows = []
    times = defaultdict(list)
    fresh_times = defaultdict(list)
    hits, misses = Counter(), Counter()
    group_seconds, tokens = [], []
    rules = {
        "B03-raw": lambda q, d: p0_rules.score(q, d),
        "zero_query_accounting_prior": lambda _q, d: p0_rules.accounting_prior(d),
        "year_only": year_score,
        "position_only": position_score,
    }
    with torch.inference_mode():
        for group in groups:
            group_start = perf_counter()
            cache = {}

            def encoded(role, text):
                key = role, text
                if key in cache:
                    hits[role] += 1
                    return cache[key], True
                misses[role] += 1
                try:
                    dense, projected, size = encode_bge(*encoder, text)
                    tokens.append(size)
                    cache[key] = ((dense, projected), "")
                except ValueError as exc:
                    cache[key] = (None, str(exc))
                return cache[key], False

            for quad in QUADRANTS:
                q = group["queries"][quad]
                results = defaultdict(list)
                for d in group["candidates"]:
                    for name, scorer in rules.items():
                        t = perf_counter()
                        value = scorer(q, d)
                        elapsed = perf_counter() - t
                        times[name].append(elapsed)
                        decision = (value.value, value.reason) if name == "B03-raw" else (value, "")
                        results[name].append((*decision, elapsed))
                    t = perf_counter()
                    (qv, qr), q_hit = encoded("query", q)
                    (dv, dr), d_hit = encoded("candidate", d)
                    shared = perf_counter() - t
                    for head in HEADS:
                        t = perf_counter()
                        if qr or dr:
                            value, reason = None, " | ".join(x for x in (qr, dr) if x)
                        else:
                            value = (torch.dot(qv[0], dv[0]).item() if head == "B05" else
                                     (qv[1] @ dv[1].T).amax(dim=1).mean().item())
                            value, reason = (value, "") if math.isfinite(value) else (None, "nonfinite")
                        elapsed = shared + perf_counter() - t
                        times[head].append(elapsed)
                        if not q_hit and not d_hit:
                            fresh_times[head].append(elapsed)
                        results[head].append((value, reason, elapsed))
                for name in SYSTEMS:
                    for order in ORDERS:
                        (a, ra, ta), (b, rb, tb) = results[name] if order == "C+" else results[name][::-1]
                        rows.append({
                            "split": "test", "group_id": group["group_id"], "source": group["source"],
                            "cell_id": group["cell_id"], "system": name, "quadrant": quad,
                            "candidate_order": order, "score_a": a, "score_b": b, "reason_a": ra, "reason_b": rb,
                            "pair_a_ms": ta*1e3 if order == "C+" else None,
                            "pair_b_ms": tb*1e3 if order == "C+" else None,
                        })
            group_seconds.append(perf_counter() - group_start)
    return rows, {
        "single_pair_end_to_end": {name: cost(times[name]) for name in SYSTEMS},
        "neural_fresh_query_and_candidate_pair": {name: cost(fresh_times[name]) for name in HEADS},
        "group_seconds": group_seconds, "group_end_to_end": cost(group_seconds),
        "embedding_cache_hits": dict(hits), "embedding_cache_misses": dict(misses),
        "shared_forward_count": len(tokens), "max_successful_input_tokens": max(tokens, default=0),
        "c_minus_policy": "Reversed presentation reuses independent candidate scores.",
        "pair_scope": "Rules operate directly on visible text. Each neural head includes shared cache lookup and any "
                      "encoder forward, plus only its own score calculation. Shared latency overlaps across heads.",
    }


def main():
    if RAW.exists() or LOCK.exists():
        raise SystemExit("Existing test scoring pass detected; use its sealed output.")
    started = datetime.now(timezone.utc).isoformat()
    groups, m4, m5 = read_scoring_inputs()
    import torch
    import transformers
    from finfact_lab.bge_benchmark import FILES, REV, ROOT as CHECKPOINT, verify_checkpoint
    if (m5["configuration"]["checkpoint_files"] != FILES or m5["configuration"]["revision"] != REV or
            m5["configuration"]["torch"] != str(torch.__version__) or
            m5["configuration"]["transformers"] != transformers.__version__):
        raise ValueError("BGE checkpoint or runtime differs from the M5 dev lock")
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    start = perf_counter()
    verify_checkpoint()
    verify_s = perf_counter()-start
    start = perf_counter()
    encoder = load_bge(CHECKPOINT)
    cold = perf_counter()-start
    start = perf_counter()
    rows, costs = cpu_score(groups, encoder, torch)
    wall = perf_counter()-start
    peak = memory()
    if len(rows) != len(groups)*len(SYSTEMS)*len(QUADRANTS)*len(ORDERS):
        raise ValueError("Incomplete raw test score grid")
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write(RAW, buf.getvalue())
    roster = tuple(ROOT / p for p in ("scripts/p0_bge_dev_timing.py", "scripts/p0_dev_inputs.py",
                                      "scripts/run_p0_neural_dev.py", "reports/phase1/p0/protocol.md"))
    write_json(LOCK, {
        "started_utc": started, "scores_locked_utc": datetime.now(timezone.utc).isoformat(),
        "status": "candidate_scores_locked_before_truth_join", "groups": len(groups), "rows": len(rows),
        "raw_scores_sha256_lf": sha(RAW), "annotation_report_sha256_lf": sha(AGREEMENT),
        "inputs_sha256": sha256(json.dumps(groups, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "runner_sha256_lf": sha(Path(__file__)), "source_sha256_lf": {p.relative_to(ROOT).as_posix(): sha(p) for p in roster},
        "m4_rule_sha256_lf": m4["rule_code_sha256"], "m5_config": m5["configuration"],
        "runtime": {"platform": platform.platform(), "python": platform.python_version(),
                    "checkpoint_verify_s": verify_s, "cold_load_s": cold, "workload_s": wall,
                    "peak_resident_gib": peak["peak_working_set_bytes"]/GIB, "peak_commit_gib": peak["peak_commit_bytes"]/GIB,
                    **costs},
    })
    print(f"Locked {len(rows)} unlabeled score rows; cold load {cold:.2f}s, workload {wall:.2f}s")


if __name__ == "__main__":
    main()
