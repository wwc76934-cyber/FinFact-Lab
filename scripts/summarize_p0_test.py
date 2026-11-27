"""Join the opened construction key to the already locked P0 candidate scores."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
from itertools import combinations
import json
import math
from pathlib import Path
import random
from statistics import mean

from finfact_lab.sources import write, write_json
from p0_annotation_merge import read_form, read_model
from p0_dev_inputs import QUADRANTS, REPORT, ROOT, SHARDS, make_inputs
from p0_solvability import read_registry
from run_p0_rules import EPS, sha
from run_p0_test import AGREEMENT, LOCK, ORDERS, RAW, SYSTEMS

ANNOTATION = AGREEMENT.parent
TRUTH = ANNOTATION / "custodian_only/answer_key.json"
BOOT_SEED = 20261127
REPS = 10000
OUTCOMES = ("win", "tie", "loss", "abstain")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    buf = io.StringIO(newline="")
    csvout = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    csvout.writeheader()
    csvout.writerows(rows)
    write(path, buf.getvalue())


def wilson(wins, n):
    z = 1.959963984540054
    p = wins/n
    den = 1+z*z/n
    center = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0.0, center-half), min(1.0, center+half)]


def truth_join(registry, raw):
    key_bytes = TRUTH.read_bytes()
    key_hash = sha256(key_bytes).hexdigest()
    if key_hash != registry["seal_files_sha256"]["custodian_only/answer_key.json"]:
        raise ValueError("Construction key hash mismatch")
    by_uid = json.loads(key_bytes)["samples"]
    test = {gid: a for gid,a in registry["assignments"].items() if a["split"] == "test"}
    if len(by_uid) != 40 or {v["group_id"] for v in by_uid.values()} != set(test):
        raise ValueError("Construction key does not cover the locked test set")
    key = {}
    for uid, entry in by_uid.items():
        gid = entry["group_id"]
        a = test[gid]
        if any(entry[k] != a[k] for k in ("issuer_key", "doc_sha256", "page_no")):
            raise ValueError("Construction key conflicts with the original evidence envelope")
        if entry["original_document_side"] not in ("A", "B") or entry["original_document_side"] == entry["swapped_side"]:
            raise ValueError("Invalid truth orientation")
        key[gid] = {**entry, "sample_uid": uid, "cell_id": a["cell_id"]}
    # Recheck the C+ order using exactly the M4 renderer rather than relying on
    # the annotation presentation order. Check it also matches the custodian mapping.
    display = {}
    for p in sorted(SHARDS.glob("m2_batch*.jsonl")):
        for r in read_jsonl(p):
            if r["group_id"] in key:
                display[r["group_id"]] = make_inputs(r)["display"]
    for gid, entry in key.items():
        if tuple(display[gid]) != tuple(entry["model_candidate_display_order"]["C+"]):
            raise ValueError("C+ differs between frozen test renderer and the custodian key")
    joined = {}
    for r in raw:
        gid, quad, order, system = (r[k] for k in ("group_id", "quadrant", "candidate_order", "system"))
        index = gid, quad, order, system
        if (index in joined or r["split"] != "test" or quad not in QUADRANTS or order not in ORDERS or
                system not in SYSTEMS or r["cell_id"] != key[gid]["cell_id"]):
            raise ValueError("Malformed or duplicated test score row")
        target = "original" if quad.endswith("P") else "swapped"
        sides = display[gid] if order == "C+" else display[gid][::-1]
        expected = "a" if sides[0] == target else "b"
        other = "b" if expected == "a" else "a"
        val = [float(r[f"score_{side}"]) if r[f"score_{side}"] else None for side in (expected, other)]
        margin = None if None in val else val[0]-val[1]
        outcome = ("abstain" if margin is None else "win" if margin >= EPS else
                   "loss" if margin <= -EPS else "tie")
        joined[index] = {
            "split": "test", "group_id": gid, "cell_id": r["cell_id"], "source": r["source"], "system": system,
            "quadrant": quad, "candidate_order": order, "expected_side": expected.upper(),
            "expected_score": val[0], "other_score": val[1], "margin": margin, "result": outcome,
            "reason_expected": r[f"reason_{expected}"], "reason_other": r[f"reason_{other}"],
        }
    if len(joined) != len(key)*len(QUADRANTS)*len(ORDERS)*len(SYSTEMS):
        raise ValueError("Incomplete test pairing")
    return key, joined, key_hash


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def test_summary(key, joined):
    groups = {gid: {name: all(joined[gid,q,o,name]["result"] == "win" for q in QUADRANTS for o in ORDERS)
                    for name in SYSTEMS} for gid in key}
    scopes = {"all": set(key)}
    for scope in ("CNINFO", "HKEX", "NUMERIC", "PERIOD", *sorted({r["cell_id"] for r in key.values()})):
        scopes[scope] = {g for g, r in key.items() if scope in r["cell_id"].split("_") or r["cell_id"] == scope}
    output = []
    for name in SYSTEMS:
        for scope, ids in scopes.items():
            counts = {}
            factors = []
            for q in QUADRANTS:
                c, margins = Counter(), []
                for gid in ids:
                    plus, minus = (joined[gid,q,o,name] for o in ORDERS)
                    if (plus["margin"],plus["result"]) != (minus["margin"],minus["result"]):
                        raise ValueError("Independent C+/C− scores diverged")
                    c[plus["result"]] += 1
                    if plus["margin"] is not None:
                        margins.append(plus["margin"])
                counts[q] = {**{k:c[k] for k in OUTCOMES}, "mean_margin":mean(margins) if margins else None}
            for gid in ids:
                x,y,z,w = (joined[gid,q,"C+",name]["margin"] for q in QUADRANTS)
                if None not in (x,y,z,w):
                    factors.append(((x+y+z+w)/4, (x+y-z-w)/4, (x-y+z-w)/4, (x-y-z+w)/4))
            winning = sum(groups[gid][name] for gid in ids)
            output.append({
                "system":name, "scope":scope, "n":len(ids), "four_stable":winning,
                "rate":winning/len(ids), "wilson_95":wilson(winning,len(ids)), "quadrants":counts,
                "four_factor_count":len(factors), "factor_means":{k:mean(f[i] for f in factors)
                    for i,k in enumerate(("beta_B","beta_VO","beta_0","beta_MO"))} |
                    {"mean_abs_beta_0":mean(abs(f[2]) for f in factors)} if factors else {},
            })
    return output, groups


def paired_intervals(key, groups):
    strata = defaultdict(list)
    for gid, entry in sorted(key.items()):
        strata[entry["cell_id"]].append(gid)
    comparisons = list(combinations(SYSTEMS, 2))
    intervals = []
    for scope in ("all", "CNINFO", "HKEX"):
        selected = [ids for k,ids in sorted(strata.items()) if scope == "all" or k.startswith(scope+"_")]
        observed = [g for cell in selected for g in cell]
        n = len(observed)
        rng = random.Random(BOOT_SEED)
        draws = [[pick for ids in selected for pick in rng.choices(ids, k=len(ids))] for _ in range(REPS)]
        for a,b in comparisons:
            delta = {g:int(groups[g][a])-int(groups[g][b]) for g in observed}
            dist = sorted(sum(delta[g] for g in draw)/n for draw in draws)
            low, high = dist[math.floor(.025*(REPS-1))],dist[math.ceil(.975*(REPS-1))]
            intervals.append({"scope":scope,"left":a,"right":b,"n_issuer_components":n,
                              "delta":sum(delta.values())/n,"interval_95":[low,high]})
    return intervals


def annotation_accuracy(key, joined):
    agreement = json.loads(AGREEMENT.read_bytes())
    blind, blind_hash = read_form(ANNOTATION/"annotation_form.csv", "form")
    if blind_hash != agreement["input_sha256"]["form"]:
        raise ValueError("Blind form drift after agreement lock")
    records = {}
    for name in ("gpt","gemini"):
        records[name], value = read_model(ANNOTATION/"returns"/agreement["input_names"][name], blind, name)
        if value != agreement["input_sha256"][name]:
            raise ValueError("Rater return drift after agreement lock")
    if {v["sample_uid"] for v in key.values()} != set(blind):
        raise ValueError("Blind form does not match key roster")
    comparison = []
    for gid, entry in key.items():
        uid = entry["sample_uid"]
        truth = entry["original_document_side"]
        baseline = joined[gid,"SP","C+","zero_query_accounting_prior"]["result"]
        alt = entry["swapped_side"]
        comparison.append({"sample_uid":uid,"group_id":gid,"cell_id":entry["cell_id"],"construction_truth":truth,
                           **{f"{k}_label":v[uid]["label"] for k,v in records.items()},
                           "accounting_prior_label":truth if baseline == "win" else alt if baseline == "loss" else "",
                           "accounting_prior_outcome":baseline})
    n = len(comparison)
    counts = Counter(r["accounting_prior_outcome"] for r in comparison)
    support = counts["win"]+counts["loss"]
    accuracies = {}
    for name in records:
        column = f"{name}_label"
        wins = sum(r[column] == r["construction_truth"] for r in comparison)
        accuracies[name] = {
            "correct":wins, "n":n, "accuracy":wins/n, "wilson_95":wilson(wins,n),
            "matches_prior_when_decidable":sum(r[column] == r["accounting_prior_label"] for r in comparison
                                               if r["accounting_prior_label"]),
            "correct_on_prior_ties":sum(r[column] == r["construction_truth"] for r in comparison
                                        if r["accounting_prior_outcome"] == "tie"),
            "correct_on_prior_losses":sum(r[column] == r["construction_truth"] for r in comparison
                                          if r["accounting_prior_outcome"] == "loss"),
        }
    return comparison, accuracies, {
        "n":n, "win":counts["win"],"loss":counts["loss"],"tie":counts["tie"],"abstain":counts["abstain"],
        "decidable":support, "strict_correct_rate":counts["win"]/n,
        "conditional_accuracy":counts["win"]/support if support else None,
        "half_credit_accuracy":(counts["win"]+.5*counts["tie"])/n,
    }


def main():
    seal = json.loads(LOCK.read_bytes())
    if (seal["status"] != "candidate_scores_locked_before_truth_join" or
            sha(RAW) != seal["raw_scores_sha256_lf"] or sha(AGREEMENT) != seal["annotation_report_sha256_lf"]):
        raise ValueError("Scoring must be complete and hash-locked before opening the key")
    if (REPORT/"test_scoring_run.json").exists():
        raise SystemExit("Existing result receipt detected. Keep the one-time opening immutable.")
    key, joined, key_hash = truth_join(read_registry(), read_csv(RAW))
    summary, groups = test_summary(key, joined)
    annotate, accuracy, prior = annotation_accuracy(key, joined)
    boot = paired_intervals(key, groups)
    output_pairs = REPORT/"test_pairs.csv"
    output_annotate = ROOT/".cache/p0-test-custodian/test_annotation_comparison.csv"
    write_csv(output_pairs, list(joined.values()))
    write_csv(output_annotate, annotate)
    write_json(REPORT/"test_scoring_run.json", {
        "scope":"P0 diagnostic test, 40 independent issuer components; 10 per cell",
        "truth_join_utc":datetime.now(timezone.utc).isoformat(),
        "score_seal_sha256_lf":sha(LOCK), "key_sha256":key_hash, "annotation_agreement_sha256_lf":sha(AGREEMENT),
        "annotator_accuracy":accuracy, "accounting_prior_original_binding":prior,
        "pair_metrics":summary, "paired_four_stable_intervals":boot,
        "bootstrap":{"seed":BOOT_SEED,"resamples":REPS,"unit":"issuer component",
                     "stratified_by":"source x capability","quantiles":"95 percent outward order statistics"},
        "latency":seal["runtime"], "inputs_and_outputs_sha256_lf":{
            p.name:sha(p) for p in (RAW,output_pairs,output_annotate)},
        "per_sample_annotation_artifact":output_annotate.relative_to(ROOT).as_posix(),
        "summarizer_sha256_lf":sha(Path(__file__)),
    })
    print(json.dumps({"annotator_accuracy":accuracy,"prior":prior,
                      "scores":{r["system"]:r["four_stable"] for r in summary if r["scope"]=="all"}},ensure_ascii=False))


if __name__ == "__main__":
    main()
