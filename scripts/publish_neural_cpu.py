"""Verify frozen CPU scores, rebuild the architecture table, and publish measured costs."""
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from fetch_bge import CHUNK, FOLDER, REV, SHA256, TOTAL, checksum
from finfact_lab.benchmark import OUT, pairs, save_csv, score_row, sha, summarize
from finfact_lab.sources import PILOT, saved_rows, write_json


def read(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def verified_scores(path, models, groups, common):
    scores = []
    seen = set()
    for row in table(path):
        key = (row["model"], row["group_id"])
        if key in seen or key[0] not in models or key[1] not in groups:
            raise ValueError(f"Unexpected or duplicate pair {key}")
        seen.add(key)
        pos, neg = (float(row[k]) for k in ("pos_score", "neg_score"))
        if not all(map(math.isfinite, (pos, neg))):
            raise ValueError(f"Nonfinite score {key}")
        result = score_row(key[0], groups[key[1]], pos, neg)
        if row != {k:str(v) for k,v in result.items()}:
            raise ValueError(f"Score or group metadata mismatch {key}")
        scores.append(result)
    if len(seen) != len(models)*len(groups):
        raise ValueError(f"Incomplete {path}")
    return summarize(scores, common)


def main():
    now = datetime.now(timezone.utc).isoformat()
    pilot = saved_rows()
    groups = {p["group_id"]:p for s in ("dev", "test") for p,_ in pairs(pilot,s)}
    baseline_run = read(OUT/"baseline_run.json")
    assert sha(PILOT) == baseline_run["sha256"][r"data\benchmarks\pilot.jsonl"]
    common = set(baseline_run["common_ids"])
    baseline = table(OUT/"baseline_results.csv")
    ref = {(r["model"],r["split"],r["category"]):float(r["strict_win"]) for r in baseline}
    bge = read(OUT/"bge_run_all.json")
    replay = read(OUT/"bge_run_all_replay.json")
    weight = FOLDER/"pytorch_model.bin"
    observed_sha = checksum(weight)
    assert bge["pilot_sha256"] == sha(PILOT) and bge["config"]["revision"] == REV
    assert weight.stat().st_size == TOTAL and observed_sha == SHA256 and set(bge["common_ids"]) == common
    valid_parts = [s for s in range(0,TOTAL,CHUNK)
                   if (FOLDER/"ranges"/str(s)).stat().st_size == min(CHUNK,TOTAL-s)]
    assert len(valid_parts) == 271
    assert replay["forward_count"] == 0 and replay["cache_hits"] == bge["groups"]*3
    artifacts = {}
    for stem in ("pairs", "results"):
        raw = OUT/f"bge_{stem}_all.csv"
        digest = sha(raw)
        assert digest == sha(OUT/f"bge_{stem}_all_replay.csv")
        artifacts[raw.name] = digest
    assert bge["pair_scores_sha256"] == artifacts["bge_pairs_all.csv"] == replay["pair_scores_sha256"]
    assert bge["groups"] == len(groups) and bge["tokens_seen"] == read(OUT/"handoff_verification.json")["cpu_token_preflight"]["BGE_tokens"]
    assert bge["config"]["implementation_sha256"] == sha("src/finfact_lab/bge_benchmark.py")
    measured = verified_scores(OUT/"bge_pairs_all.csv", {"B05","B06"}, groups, common)
    published = table(OUT/"bge_results_all.csv")
    assert published == [{k:"" if v is None else str(v) for k,v in row.items()} for row in measured]
    qwen = {}
    for method in ("B04","B07"):
        folder = OUT/("cpu_"+method.lower())
        if not (folder/"completion.json").exists():
            continue
        config, done = read(folder/"config.json"), read(folder/"completion.json")
        assert config["device"] == "cpu" and config["scope"] == "all" and config["methods"] == [method]
        assert done["status"] == "complete" and done["groups"] == len(groups) and done["methods"] == [method]
        assert all(sha(folder/file) == h for file,h in done["files"].items())
        revision = config["revisions"][method][1]
        receipt = read(Path(".cache/qwen-cpu")/revision/"verified.json")
        assert receipt["revision"] == revision
        measured.extend(verified_scores(folder/"pair_scores.csv", {method}, groups, common))
        group_wall = sum(read(file)["group_scoring_s"] for file in (folder/"groups"/method).glob("*.json"))
        qwen[method] = dict(files=done["files"], checkpoint=receipt, costs=read(folder/"costs.json"),
                            group_loop_s=group_wall, pairs=2*len(groups), end_to_end_pairs_per_s=2*len(groups)/group_wall,
                            sessions=[read(f) for f in sorted((folder/"sessions").glob("*.json"))])
    rows = [dict(status="measured",input_mode="gold_analysis_only" if r["model"]=="Oracle" else "text",
                 reason="",**r) for r in baseline]
    rows.extend(dict(status="measured",input_mode="text",reason="",**r) for r in measured)
    missing = [k for k in ("B04","B07") if k not in qwen]
    for model in missing:
        for split in ("dev","test","test_common15"):
            rows.append(dict(status="not_run",input_mode="text",reason="可下载；本段限时内未完成该模型的评测",
                             **(dict.fromkeys(baseline[0]) | dict(model=model,split=split,category="ALL"))))
    for row in rows:
        row["strict_delta_pp_vs_B03"] = (100*(float(row["strict_win"])-ref["B03",row["split"],row["category"]])
                                         if row["status"] == "measured" else None)
    save_csv("architecture_results.csv", rows)
    by_method = {}
    for r in measured:
        if r["category"]=="ALL":
            deltas = {k:100*(r["strict_win"]-ref[k,r["split"],"ALL"]) for k in ("B00","B01","B02","B03","B08")}
            by_method.setdefault(r["model"],{})[r["split"]] = dict(**r, strict_deltas_pp=deltas)
    readiness = read(OUT/"neural_readiness.json")
    readiness.update(observed_utc=now, complete_range_bytes=TOTAL, complete_ranges=len(valid_parts),
                     complete_backbone=True, observed_backbone_sha256=observed_sha, stop_reason=None,
                     tokenized_texts=bge["groups"]*3, visible_tokens=bge["tokens_seen"], max_tokens=bge["max_input_tokens"],
                     truncated_inputs=bge["truncated"], backbone_forwards=bge["forward_count"],
                     neural_scores=by_method, runner_sha256=bge["config"]["implementation_sha256"],
                     neural_inference_latency_ms=bge["dual_head_wall_median_pair_ms"],
                     neural_throughput=bge["dual_head_wall_pairs_per_s"], timing_scope="BGE shared two-head loop, all candidate pairs",
                     bge_run=bge, bge_cache_replay=replay, qwen_runs=qwen, models_without_results=missing)
    write_json(OUT/"neural_readiness.json",readiness)
    verification = read(OUT/"verification.json")
    verification.update(result_table_rows=len(rows),models_with_null_scores=missing,
                        neural_cpu=dict(observed_utc=now,pilot_sha256=sha(PILOT),backbone_sha256=observed_sha,
                                        valid_ranges=len(valid_parts),groups=len(groups),common_ids=sorted(common),
                                        raw_and_summary_replay_byte_equal=artifacts,backbone_forwards=bge["forward_count"],
                                        initial_cache_hits=bge["cache_hits"],replay_forwards=0,replay_hits=replay["cache_hits"],
                                        initial_loop_s=bge["scoring_loop_s"], replay_loop_s=replay["scoring_loop_s"],
                                        readiness_sha256=sha(OUT/"neural_readiness.json"),
                                        architecture_results_sha256=sha(OUT/"architecture_results.csv"),
                                        qwen_verified=list(qwen)))
    write_json(OUT/"verification.json",verification)
    print("Verified CPU scores for", sorted(by_method), "across", len(groups), "groups")


if __name__ == "__main__":
    main()
