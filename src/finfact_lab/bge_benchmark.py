"""Shared-forward BGE-M3 dense and late-interaction benchmark on frozen Pilot groups."""
import argparse
import hashlib
import json
import os
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
import transformers
from transformers import AutoModel, AutoTokenizer

from .benchmark import OUT, common_pairs, pairs, save_csv, score_row, sha, summarize
from .sources import PILOT, digest, saved_rows, write_json

REV = "5617a9f61b028005a4858fdac845db406aefb181"
ROOT = Path(".cache/bge-m3") / REV
# Upstream LFS SHA-256 or Git blob identifiers, from the fixed HF tree.
FILES = {
    "pytorch_model.bin": "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38",
    "colbert_linear.pt": "19bfbae397c2b7524158c919d0e9b19393c5639d098f0a66932c91ed8f5f9abb",
    "tokenizer.json": "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "config.json": "e6eda1c72da8f9dc30fdd9b69c73d35af3b7a7ad",
    "special_tokens_map.json": "b1879d702821e753ffe4245048eee415d54a9385",
    "tokenizer_config.json": "dc69ac559dcba2694012009aaa108c614541789a",
}


def verify_checkpoint():
    for name, expected in FILES.items():
        path = ROOT / name
        with path.open("rb") as stream:
            if len(expected) == 64:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            else:
                actual = hashlib.sha1(f"blob {path.stat().st_size}\0".encode() + stream.read()).hexdigest()
        if actual != expected:
            raise ValueError(f"Wrong checkpoint file: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-only", action="store_true", help="replay scores without loading weights")
    parser.add_argument("--scope", choices=("common15", "all"), default="common15")
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    code_hash = sha(__file__)
    spec = dict(checkpoint="BAAI/bge-m3", revision=REV, instruction="", role_policy="symmetric",
                max_tokens=256, device="cpu", dtype="float32", batch=1, threads=4,
                torch=torch.__version__, transformers=transformers.__version__, numpy=np.__version__,
                implementation_sha256=code_hash)
    cache = Path(".cache/phase1-embeddings") / digest(json.dumps(spec, sort_keys=True))
    cache.mkdir(parents=True, exist_ok=True)
    tokenizer = model = projection = None
    load_s = 0.
    if not args.cache_only:
        verify_checkpoint()
        start = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(ROOT, local_files_only=True, use_fast=True)
        model, loading = AutoModel.from_pretrained(ROOT, local_files_only=True, add_pooling_layer=False,
                                                   torch_dtype=torch.float32, weights_only=True,
                                                   output_loading_info=True)
        if loading["missing_keys"] or loading["mismatched_keys"] or loading["error_msgs"]:
            raise ValueError(loading)
        model.eval()
        weights = torch.load(ROOT / "colbert_linear.pt", map_location="cpu", weights_only=True)
        projection = torch.nn.Linear(weights["weight"].shape[1], weights["weight"].shape[0])
        projection.load_state_dict(weights)
        projection.eval()
        load_s = time.perf_counter() - start

    lengths, times, records, score_times = [], [], [], {"B05": [], "B06": []}
    hits = 0
    index_bytes = {"B05": 0, "B06": 0}
    rows = saved_rows()
    test = pairs(rows, "test")
    common_subset = common_pairs(test)
    common = {p["group_id"] for p, _ in common_subset}
    if common != set(json.loads((OUT / "baseline_run.json").read_bytes())["common_ids"]):
        raise ValueError("Regenerate the baseline on the same common set first")
    evaluation = pairs(rows, "dev") + test if args.scope == "all" else common_subset
    pair_wall = []

    def encode(role, text):
        nonlocal hits
        path = cache / (digest(role + "\0" + text) + ".npz")
        if path.exists():
            with np.load(path, allow_pickle=False) as data:
                dense, multi = torch.from_numpy(data["dense"]), torch.from_numpy(data["multi"])
            hits += 1
        else:
            if args.cache_only:
                raise FileNotFoundError(path)
            start = time.perf_counter()
            inputs = tokenizer(text, truncation=False, return_tensors="pt")
            ids = inputs["input_ids"]
            if ids.shape[1] > spec["max_tokens"] or not inputs["attention_mask"].all():
                raise ValueError("Input outside frozen visible-text budget")
            if ids[0, 0] != tokenizer.cls_token_id or ids[0, -1] != tokenizer.eos_token_id:
                raise ValueError("Unexpected special-token framing")
            with torch.inference_mode():
                hidden = model(**inputs).last_hidden_state[0]
                dense = F.normalize(hidden[0], dim=-1)
                multi = F.normalize(projection(hidden[1:]), dim=-1)
            times.append(time.perf_counter() - start)
            with tempfile.NamedTemporaryFile(dir=cache, delete=False, suffix=".tmp") as stream:
                np.savez(stream, dense=dense.numpy(), multi=multi.numpy())
            os.replace(stream.name, path)
        lengths.append(len(multi) + 1)
        if role == "candidate":
            index_bytes["B05"] += dense.numel() * dense.element_size()
            index_bytes["B06"] += multi.numel() * multi.element_size()
        return dense, multi

    t0 = time.perf_counter()
    for p, n in evaluation:
        pair_start = time.perf_counter()
        qd, qm = encode("anchor", p["anchor_text"])
        scores = {"B05": [], "B06": []}
        for r in (p, n):
            dd, dm = encode("candidate", r["query_text"])
            start = time.perf_counter()
            scores["B05"].append(torch.dot(qd, dd).item())
            score_times["B05"].append(time.perf_counter() - start)
            start = time.perf_counter()
            scores["B06"].append((qm @ dm.T).amax(dim=1).mean().item())
            score_times["B06"].append(time.perf_counter() - start)
            # The first candidate pays for the anchor; the second reuses it.
            end = time.perf_counter()
            pair_wall.append(end - pair_start)
            pair_start = end
        for key in scores:
            source = p if args.scope == "all" else dict(p, split="test_common15")
            records.append(score_row(key, source, *scores[key]))
    runtime = time.perf_counter() - t0
    if not all(np.isfinite(r[k]) for r in records for k in ("pos_score", "neg_score")):
        raise ValueError("Nonfinite BGE scores")
    suffix = ("_all" if args.scope == "all" else "") + ("_replay" if args.cache_only else "")
    summary = summarize(records, common)
    save_csv("bge_pairs" + suffix + ".csv", records)
    save_csv("bge_results" + suffix + ".csv", summary)
    run = dict(start_utc=started, config=spec, checkpoint_files=FILES, pilot_sha256=sha(PILOT),
               common_ids=sorted(common), scope=args.scope, groups=len(evaluation), load_s=load_s,
               forward_count=len(times), cache_hits=hits, cache_path=cache.as_posix(),
               max_input_tokens=max(lengths), truncated=0, tokens_seen=sum(lengths),
               forward_s=sum(times), median_encode_ms=1000*statistics.median(times) if times else None,
               texts_per_s=len(times)/sum(times) if times else None, scoring_loop_s=runtime,
               candidate_pairs=len(pair_wall), dual_head_wall_median_pair_ms=1000*statistics.median(pair_wall),
               dual_head_wall_mean_pair_ms=1000*runtime/len(pair_wall),
               dual_head_wall_pairs_per_s=len(pair_wall)/runtime,
               candidate_vector_bytes=index_bytes,
               score_median_ms={k: 1000*statistics.median(t) for k, t in score_times.items()},
               score_pairs_per_s={k: len(t)/sum(t) for k, t in score_times.items()},
               pair_scores_sha256=sha(OUT / ("bge_pairs" + suffix + ".csv")))
    write_json(OUT / ("bge_run" + suffix + ".json"), run)
    print(json.dumps([r for r in summary if r["category"] == "ALL"]))


if __name__ == "__main__":
    main()
