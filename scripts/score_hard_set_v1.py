"""Score the frozen Hard Set locally. Run as python -m scripts.score_hard_set_v1."""

import argparse
import json
import math
import platform
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from finfact_lab.baselines import extract, overlap
from finfact_lab.benchmark import metrics, pairs, save_csv, score_row, sha, summarize
from finfact_lab.sources import digest, write_json

from .build_hard_set_v1 import DATA, MANIFEST, reorder

OUT = Path("reports/phase1")
CACHE = Path(".cache/hard-set-v1/scores")
STEMS = {"B03": ("B03",), "BGE": ("B05", "B06"), "B04": ("B04",)}


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_bytes())


def group_scores(p, n, encode, scorers):
    details = dict(pair_wall_s=[], score_s=defaultdict(list), input_tokens=[], parsed=[])
    scores = defaultdict(dict)
    refs = (p["anchor_text"], p["counterfactual_anchor_text"])
    candidates = (p["query_text"], n["query_text"])
    # A stable label-independent execution order balances possible warmup effects.
    order = sorted(range(2), key=lambda i: digest(p["group_id"] + candidates[i]))
    pair_start = time.perf_counter()
    query, width = encode("anchor", refs[0])
    details["input_tokens"].append(width)
    vector = {}
    for i in order:
        vector[i], width = encode("candidate", candidates[i])
        details["input_tokens"].append(width)
        for key, score in scorers.items():
            start = time.perf_counter()
            scores[key][i] = score(query, vector[i])
            details["score_s"][key].append(time.perf_counter() - start)
        end = time.perf_counter()
        details["pair_wall_s"].append(end - pair_start)
        pair_start = end
    if "B03" in scorers:
        details["parsed"] = [query.total(), vector[0].total(), vector[1].total()]
    alternate, width = encode("anchor", refs[1])
    details["input_tokens"].append(width)
    order = p.get("anchor_order")
    if order:
        opposite, width = encode("anchor", reorder(refs[0]))
        details["input_tokens"].append(width)
        opposite_alternate, width = encode("anchor", reorder(refs[1]))
        details["input_tokens"].append(width)
    result = []
    for key, score in scorers.items():
        original = score_row(key, p, scores[key][0], scores[key][1])
        mirrored = score_row(key, p, score(alternate, vector[1]), score(alternate, vector[0]))
        scored = [original, mirrored]
        record = dict(original, counterfactual_pos=mirrored["pos_score"],
                      counterfactual_neg=mirrored["neg_score"], counterfactual_margin=mirrored["margin"],
                      counterfactual_outcome=mirrored["outcome"],
                      both_win=original["outcome"] == mirrored["outcome"] == "win")
        if order:
            changed = score_row(key, p, score(opposite, vector[0]), score(opposite, vector[1]))
            changed_mirror = score_row(key, p, score(opposite_alternate, vector[1]), score(opposite_alternate, vector[0]))
            scored.extend((changed, changed_mirror))
            record.update(anchor_order=order, other_order_pos=changed["pos_score"],
                          other_order_neg=changed["neg_score"], other_order_outcome=changed["outcome"],
                          other_order_counterfactual_pos=changed_mirror["pos_score"],
                          other_order_counterfactual_neg=changed_mirror["neg_score"],
                          other_order_counterfactual_outcome=changed_mirror["outcome"],
                          both_orders_win=original["outcome"] == changed["outcome"] == "win",
                          all_four_win=all(row["outcome"] == "win" for row in scored))
        if not all(math.isfinite(row[col]) for row in scored for col in ("pos_score", "neg_score")):
            raise ValueError(f"Nonfinite scores for {key}/{p['group_id']}")
        result.append(record)
    return dict(scores=result, timing=details)


def load_encoder(method):
    import torch
    import torch.nn.functional as F
    import transformers
    from handoffs.phase1.runner import MODELS, TASK, token_input
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    repo, rev = MODELS[method]
    if method == "BGE":
        from finfact_lab.bge_benchmark import FILES, ROOT
        path = ROOT
        weight_id = FILES["pytorch_model.bin"]
    else:
        verification = Path(".cache/qwen-cpu") / rev / "verified.json"
        receipt = read(verification)
        if receipt["revision"] != rev or receipt["repo"] != repo:
            raise ValueError("Unexpected Qwen checkpoint verification receipt")
        path = Path(receipt["snapshot"])
        weight_id = receipt["files"]["model.safetensors"]["observed_id"]
    start = time.perf_counter()
    tk = AutoTokenizer.from_pretrained(path, local_files_only=True, padding_side="left")
    options = {"add_pooling_layer": False} if method == "BGE" else {}
    model, info = AutoModel.from_pretrained(path, local_files_only=True, torch_dtype=torch.float32,
                                            weights_only=True, output_loading_info=True, **options)
    if info["missing_keys"] or info["mismatched_keys"] or info["error_msgs"]:
        raise ValueError(info)
    model.eval()
    projection = None
    if method == "BGE":
        weights = torch.load(path / "colbert_linear.pt", map_location="cpu", weights_only=True)
        projection = torch.nn.Linear(weights["weight"].shape[1], weights["weight"].shape[0])
        projection.load_state_dict(weights)
        projection.eval()
    metadata = dict(repo=repo, revision=rev, checkpoint_sha256=weight_id, dtype="float32", batch=1,
                    threads=4, torch=str(torch.__version__), transformers=transformers.__version__,
                    load_s=time.perf_counter()-start, max_tokens_no_truncation=256,
                    task=TASK if method == "B04" else None)

    @torch.inference_mode()
    def encode(role, text):
        prompt = f"Instruct: {TASK}\nQuery: {text}" if method == "B04" and role == "anchor" else text
        ids = tk.encode(prompt)
        hidden = model(**token_input(ids, 256, "cpu")).last_hidden_state[0]
        if method == "BGE":
            if (ids[0], ids[-1]) != (tk.cls_token_id, tk.eos_token_id):
                raise ValueError("Unexpected BGE framing")
            result = (F.normalize(hidden[0], dim=-1), F.normalize(projection(hidden[1:]), dim=-1))
        else:
            if ids[-1] != tk.convert_tokens_to_ids("<|endoftext|>"):
                raise ValueError("Unexpected Qwen pooling position")
            result = (F.normalize(hidden[-1], dim=-1),)
        return result, len(ids)

    def dense(q, d):
        return torch.dot(q[0], d[0]).item()

    def maxsim(q, d):
        return (q[1] @ d[1].T).amax(dim=1).mean().item()

    scorers = {"B05": dense, "B06": maxsim} if method == "BGE" else {"B04": dense}
    return encode, scorers, metadata


def report(groups_by_method, evaluation, spec, stem):
    raw = []
    timing = {}
    for method, location in groups_by_method.items():
        expected = {p["group_id"] for p, _ in evaluation}
        progress = {path.stem: read(path) for path in location.glob("*.json") if path.stem in expected}
        if set(progress) != expected:
            continue
        raw.extend(score for gid in sorted(progress) for score in progress[gid]["scores"])
        logs = [entry["timing"] for entry in progress.values()]
        source_meta = read(location / "metadata.json")
        for split in ("dev", "test", "all"):
            subset = [log for log, row in zip(logs, progress.values())
                      if split == "all" or row["scores"][0]["split"] == split]
            wall = [v for log in subset for v in log["pair_wall_s"]]
            tokens = [v for log in subset for v in log["input_tokens"] if v is not None]
            parsed = [log["parsed"] for log in subset if log["parsed"]]
            timing[method, split] = dict(
                candidate_pairs=len(wall), median_end_to_end_ms=statistics.median(wall)*1000,
                total_end_to_end_s=sum(wall), max_tokens=max(tokens, default=None),
                input_encodings=len(tokens),
                median_scoring_ms={key: statistics.median(v for log in subset for v in log["score_s"][key])*1000
                                   for key in STEMS[method]},
                b03_full_parse_counts=[sum(row[i] == 2 for row in parsed) for i in range(3)] if parsed else None,
                **source_meta)
    if not raw:
        raise ValueError("No completed models to publish")
    raw.sort(key=lambda r: (r["split"], r["group_id"], r["model"]))
    table = summarize(raw, set())
    for row in table:
        subset = [r for r in raw if r["split"] == row["split"] and r["model"] == row["model"]
                  and (row["category"] == "ALL" or r["category"] == row["category"])]
        reverse = metrics([dict(r, outcome=r["counterfactual_outcome"], margin=r["counterfactual_margin"])
                           for r in subset])
        method = next(key for key, models in STEMS.items() if row["model"] in models)
        costs = timing[method, row["split"]]
        row.update(counterfactual_strict_win=reverse["strict_win"], both_win=sum(r["both_win"] for r in subset),
                   strict_macro=statistics.mean(metrics([r for r in subset if r["category"] == category])["strict_win"]
                                                for category in sorted({r["category"] for r in subset})),
                   median_end_to_end_ms=costs["median_end_to_end_ms"] if row["category"] == "ALL" else None,
                   median_scoring_ms=costs["median_scoring_ms"][row["model"]] if row["category"] == "ALL" else None)
        if "anchor_order" in subset[0]:
            wins = Counter(r["anchor_order"] for r in subset if r["outcome"] == "win")
            wins.update("reversed" if r["anchor_order"] == "source" else "source" for r in subset
                        if r["other_order_outcome"] == "win")
            row.update(source_order_win=wins["source"], reversed_order_win=wins["reversed"],
                       both_orders_win=sum(r["both_orders_win"] for r in subset),
                       all_four_win=sum(r["all_four_win"] for r in subset))
    result_files = (f"{stem}_pairs.csv", f"{stem}_results.csv")
    save_csv(result_files[0], raw)
    save_csv(result_files[1], table)
    write_json(OUT / f"{stem}_run.json", dict(spec, published_utc=now(),
               costs={f"{key}/{split}": data for (key, split), data in timing.items()},
               output_sha256={name: sha(OUT / name) for name in result_files}))
    print(json.dumps([r for r in table if r["split"] == "test" and r["category"] == "ALL"]), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=STEMS, required=True)
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--stem", choices=("hard_set_v1", "hard_set_v1_order_control"), default="hard_set_v1")
    args = parser.parse_args()
    manifest = read(args.manifest)
    if manifest["version"].replace("-", "_") != args.stem:
        raise ValueError("Output stem and dataset version disagree")
    if sha(args.dataset) != manifest["data_sha256"]:
        raise ValueError("Hard Set differs from the frozen manifest")
    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines()]
    evaluation = pairs(rows, "dev") + pairs(rows, "test")
    if len(evaluation) != manifest["groups"] or len({p["component_id"] for p, _ in evaluation}) != len(evaluation):
        raise ValueError("Hard Set component count differs from the manifest")
    spec = dict(manifest_sha256=sha(args.manifest), dataset_sha256=sha(args.dataset), scoring_script_sha256=sha(__file__),
                rules_sha256=sha(Path("src/finfact_lab/baselines.py")), device="cpu", processor=platform.processor(),
                python=platform.python_version(), total_groups=len(evaluation),
                partition_sizes=dict(Counter(p["split"] for p, _ in evaluation)),
                ordering="candidate text hash, query reused for second candidate, no disk I/O in timed loop",
                test_counterfactual="synthetic swapped query, candidate ordering required to flip")
    root = CACHE / digest(json.dumps(spec, sort_keys=True))
    location = root / args.model
    missing = [(p, n) for p, n in evaluation if not (location / (p["group_id"] + ".json")).exists()]
    if missing:
        print(f"{now()} Loading {args.model}; {len(missing)}/{len(evaluation)} groups to score", flush=True)
        if args.model == "B03":
            def encode(_role, text):
                return extract(text), None
            scorers, model_info = {"B03": overlap}, dict(repo=None)
        else:
            encode, scorers, model_info = load_encoder(args.model)
        if not (location / "metadata.json").exists():
            write_json(location / "metadata.json", dict(model_info, started_utc=now()))
        for i, (p, n) in enumerate(missing, 1):
            result = group_scores(p, n, encode, scorers)
            write_json(location / (p["group_id"] + ".json"), result)
            if i == 1 or i % 10 == 0:
                print(f"{now()} {args.model}: {i}/{len(missing)} scored", flush=True)
    report({key: root / key for key in STEMS}, evaluation, spec, args.stem)


if __name__ == "__main__":
    main()
