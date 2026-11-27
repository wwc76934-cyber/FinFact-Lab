"""Report actual checkpoint coverage and publish only validated CPU observations."""
import csv
import json
from datetime import datetime, timezone

from fetch_bge import CHUNK, FOLDER, SHA256, TOTAL, checksum
from finfact_lab.benchmark import OUT, save_csv, sha
from finfact_lab.sources import write_json


def read_table(name):
    with (OUT/name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    prior = json.loads((OUT/"neural_readiness.json").read_bytes())
    starts = range(0,TOTAL,CHUNK)
    verified_lengths = []
    for start in starts:
        f = FOLDER/"ranges"/str(start)
        if f.exists() and f.stat().st_size == min(CHUNK,TOTAL-start):
            verified_lengths.append(f.stat().st_size)
    weight = FOLDER/"pytorch_model.bin"
    full_sha = checksum(weight) if weight.exists() else None
    valid = full_sha == SHA256
    total = sum(verified_lengths)
    state = dict(observed_utc=datetime.now(timezone.utc).isoformat(), first_segment_complete_bytes=prior["complete_range_bytes"],
                 complete_ranges=len(verified_lengths), total_ranges=len(starts), bytes_in_complete_ranges=total,
                 added_range_bytes=total-prior["complete_range_bytes"], expected_backbone_bytes=TOTAL,
                 bytes_still_needed=0 if valid else TOTAL-total, expected_sha256=SHA256,
                 full_file_bytes=weight.stat().st_size if weight.exists() else None,
                 observed_full_sha256=full_sha, full_sha256_verified=valid,
                 resume_command=r".\.venv\Scripts\python scripts/fetch_bge.py --seconds 900", models={})
    baseline = read_table("baseline_results.csv")
    table = [dict(status="measured",input_mode="gold_analysis_only" if r["model"]=="Oracle" else "text",
                  reason="",**r) for r in baseline]
    full = OUT/"bge_run.json"
    measured = []
    if full.exists():
        run = json.loads(full.read_bytes())
        assert valid and run["pair_scores_sha256"] == sha(OUT/"bge_pairs.csv")
        assert set(run["common_ids"]) == set(json.loads((OUT/"baseline_run.json").read_bytes())["common_ids"])
        measured = read_table("bge_results.csv")
        state["bge_runtime"] = run
    for method in ("B04","B07"):
        folder = OUT / ("cpu_"+method.lower())
        marker = folder/"completion.json"
        if marker.exists():
            done = json.loads(marker.read_bytes())
            config = json.loads((folder/"config.json").read_bytes())
            if (done["status"],done["groups"],done["methods"],config["device"],config["scope"]) != ("complete",15,[method],"cpu","common15"):
                raise ValueError(f"Unexpected {method} protocol")
            assert all(sha(folder/f) == h for f,h in done["files"].items())
            for r in read_table(folder.relative_to(OUT)/"results.csv"):
                measured.append({field:r[field] for field in baseline[0]})
            state[method+"_costs"] = json.loads((folder/"costs.json").read_bytes())
    table.extend(dict(status="measured",input_mode="text",reason="",**r) for r in measured)
    common = {r["model"]:r for r in baseline if r["category"]=="ALL" and r["split"]=="test_common15"}
    for model in ("B04","B05","B06","B07"):
        observed = next((r for r in measured if r["model"]==model and r["category"]=="ALL"
                         and r["split"]=="test_common15"),None)
        if observed:
            deltas = {b: 100*(float(observed["strict_win"])-float(common[b]["strict_win"]))
                      for b in ("B00","B01","B02","B03","B08")}
            state["models"][model] = dict(status="measured", result=observed, strict_deltas_pp=deltas)
        else:
            reason = ("可下载，本轮优先完成 BGE 同底座对照，未运行" if model in ("B04","B07") else
                      "全文件 SHA-256 尚未验证，未运行" if not valid else "完整权重已验证，本段尚无完整实测输出")
            blank = dict.fromkeys(baseline[0],None)
            table.append(dict(status="not_run",input_mode="text",reason=reason,
                              **(blank|dict(model=model,split="test_common15",category="ALL"))))
            state["models"][model] = dict(status="not_run",reason=reason,strict_win=None,strict_deltas_pp=None,
                                          median_inference_ms=None,throughput=None)
    save_csv("architecture_results.csv",table)
    write_json(OUT/"neural_segment2.json",state)
    print(total,len(verified_lengths),valid,{k:r["status"] for k,r in state["models"].items()})


if __name__ == "__main__":
    main()
