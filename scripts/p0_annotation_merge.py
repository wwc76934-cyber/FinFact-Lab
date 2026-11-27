"""Validate paired human M3 submissions and prepare custodian-only agreement outputs."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "reports/phase1/p0/m3_annotation"
FIELDNAMES = (
    "batch_no", "sample_uid", "evidence_page", "doc_excerpt", "candidate_a", "candidate_b",
    "label", "confidence", "swap_check", "evidence_facts", "scope_check", "note", "annotator",
    "query_1", "q1_choice", "query_2", "q2_choice", "query_3", "q3_choice", "query_4", "q4_choice",
)
CHOICES = tuple(f"q{i}_choice" for i in range(1, 5))
JUDGMENTS = ("label", "swap_check", *CHOICES)
EDITABLE = {*JUDGMENTS, "confidence", "evidence_facts", "scope_check", "note", "annotator"}
LOCKED = tuple(k for k in FIELDNAMES if k not in EDITABLE)
LABELS = ("A", "B", "AMBIGUOUS", "INVALID")
OPTIONS = {"label": LABELS, "swap_check": ("SWAP", "NOT_SWAP", "UNCLEAR"),
           **{name: ("A", "B", "U") for name in CHOICES}, "confidence": ("1", "2", "3")}
SIZE = 40
FLAG = "独立性未获充分验证（疑似直接采纳草稿）"


def read_form(path, role):
    data = path.read_bytes()
    stream = io.StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.DictReader(stream, strict=True)
    if (reader.fieldnames is None or len(reader.fieldnames) != len(FIELDNAMES) or
            set(reader.fieldnames) != set(FIELDNAMES)):
        raise ValueError(f"{role} schema does not match the M3 form")
    indexed = {}
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"{role} has inconsistent field count on line {reader.line_num}")
        uid = row["sample_uid"]
        if not re.fullmatch(r"M-[0-9A-F]{16}", uid) or uid in indexed:
            raise ValueError(f"{role} has a malformed or repeated sample_uid on line {reader.line_num}")
        indexed[uid] = row
    if len(indexed) != SIZE:
        raise ValueError(f"{role} has {len(indexed)} unique rows, expected {SIZE}")
    return indexed, sha256(data).hexdigest()


def checked_judgments(indexed, blind, role):
    if set(indexed) != set(blind):
        raise ValueError(f"{role} has missing or unexpected sample_uid values")
    annotators = set()
    for uid, row in indexed.items():
        if any(row[k] != blind[uid][k] for k in LOCKED):
            raise ValueError(f"{role} changed a locked input field for {uid}")
        for key, choices in OPTIONS.items():
            value = row[key].strip()
            required = role != "draft" or key == "label"
            if (required or value) and value not in choices:
                raise ValueError(f"{role} has an invalid or missing {key} for {uid}")
            row[key] = value
        annotators.add(row["annotator"].strip())
    if "" in annotators or len(annotators) != 1:
        raise ValueError(f"{role} must have one nonempty annotator identifier for all rows")
    return annotators.pop()


def labels_between(first, second, categories=LABELS):
    matrix = Counter((first[uid]["label"], second[uid]["label"]) for uid in first)
    matching = sum(matrix[label, label] for label in categories)
    counts_a = Counter(row["label"] for row in first.values())
    counts_b = Counter(row["label"] for row in second.values())
    expected = Fraction(sum(counts_a[k] * counts_b[k] for k in categories), SIZE**2)
    observed = Fraction(matching, SIZE)
    kappa = None if expected == 1 else (observed - expected) / (1 - expected)
    summary = {"matching": matching, "denominator": SIZE, "observed_agreement": float(observed),
               "chance_agreement": float(expected), "cohens_kappa": None if kappa is None else float(kappa),
               "matrix_first_by_second": {a: {b: matrix[a, b] for b in categories} for a in categories}}
    return summary, observed, kappa


def draft_comparison(human, draft):
    summary, observed, _ = labels_between(human, draft)
    changes = []
    for uid, row in human.items():
        changes.append([key for key in JUDGMENTS if row[key] != draft[uid][key]])
    return {
        "matching": summary["matching"], "denominator": SIZE, "observed_agreement": float(observed),
        "label_modified_rows": SIZE - summary["matching"], "judgment_modified_rows": sum(map(bool, changes)),
        "judgment_modified_rows_excluding_newly_completed_cells": sum(
            any(draft[uid][key] for key in keys) for uid, keys in zip(human, changes)),
        "confidence_values": dict(sorted(Counter(row["confidence"] for row in human.values()).items())),
    }, observed


def safe_cell(value):
    # Keep free-text fields literal when the custodian opens this CSV in Excel.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def disagreements(blind, first, second):
    sides = ("annotator", *JUDGMENTS, "confidence", "evidence_facts", "scope_check", "note")
    columns = ["sample_uid", "batch_no", "evidence_page", "disagree_fields",
               *(f"{side}_{f}" for side in ("r1", "r2") for f in sides)]
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\r\n")
    writer.writeheader()
    count = 0
    for uid, prompt in blind.items():
        a, b = first[uid], second[uid]
        differences = [key for key in JUDGMENTS if a[key] != b[key]]
        if not differences:
            continue
        count += 1
        writer.writerow({"sample_uid": uid, "batch_no": prompt["batch_no"], "evidence_page": prompt["evidence_page"],
                         "disagree_fields": "|".join(differences),
                         **{f"{side}_{key}": safe_cell(row[key])
                            for side, row in (("r1", a), ("r2", b)) for key in sides}})
    return buf.getvalue().encode("utf-8-sig"), count


def merge(form_path, draft_path, first_path, second_path, output_dir):
    blind, blind_hash = read_form(form_path, "form")
    if any(any(row[key].strip() for key in EDITABLE) for row in blind.values()):
        raise ValueError("The form must be the original blank blind template")
    records, hashes, identities = {}, {"form": blind_hash}, {}
    for role, path in (("draft", draft_path), ("r1", first_path), ("r2", second_path)):
        records[role], hashes[role] = read_form(path, role)
        identities[role] = checked_judgments(records[role], blind, role)
    if len({name.casefold() for name in identities.values()}) != 3:
        raise ValueError("The two annotators must use distinct identifiers, different from the draft")

    first, second, draft = (records[k] for k in ("r1", "r2", "draft"))
    inherited = {row["confidence"] for row in draft.values()}
    for role, human in (("r1", first), ("r2", second)):
        if len(inherited) == 1 and inherited != {""} and {row["confidence"] for row in human.values()} == inherited:
            raise ValueError(f"{role} retained the draft's uniform confidence in all 40 rows")
    compared, _, kappa = labels_between(first, second)
    r1_draft, a = draft_comparison(first, draft)
    r2_draft, b = draft_comparison(second, draft)
    threshold = Fraction(95, 100)
    flagged = kappa is not None and min(a, b, kappa) > threshold
    csv_bytes, n = disagreements(blind, first, second)
    report = {
        "status": "before_adjudication", "group_count": SIZE, "annotators": identities,
        "input_sha256": hashes, "r1_vs_r2": compared, "r1_vs_draft": r1_draft, "r2_vs_draft": r2_draft,
        "independence_review": {
            "triggered": flagged, "strict_threshold": 0.95, "three_values_must_exceed_threshold": True,
            "status": FLAG if flagged else "κ 不可定义" if kappa is None else "阈值未触发",
            "independent_double_annotation_verified_by_tool": False,
            "note": "The reviewers shared a draft. This statistics check cannot demonstrate independence.",
        },
        "adjudication": {"rows": n, "judgment_fields": JUDGMENTS, "csv_sha256": sha256(csv_bytes).hexdigest()},
    }
    publish(output_dir, report, csv_bytes)
    return report


def publish(output_dir, report, csv_bytes):
    output_dir.mkdir(parents=True, exist_ok=True)
    # Stage both files before publication, and publish the report with the CSV digest last.
    with tempfile.TemporaryDirectory(dir=output_dir) as stage:
        stage = Path(stage)
        csv_path, json_path = stage / "adjudication_list.csv", stage / "agreement_report.json"
        csv_path.write_bytes(csv_bytes)
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        csv_path.replace(output_dir / csv_path.name)
        json_path.replace(output_dir / json_path.name)


MODEL_FIELDS = ("sample_uid", "label", "confidence", "evidence_citation", "note", "annotator_model")
MODEL_LABELS = ("A", "B", "uncertain")


def read_model(path, blind, role):
    data = path.read_bytes()
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != MODEL_FIELDS:
        raise ValueError(f"{role} must use the protocol §9 CSV schema")
    indexed = {}
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"{role} CSV format error on line {reader.line_num}")
        row = {k: value.strip() for k, value in row.items()}
        uid = row["sample_uid"]
        if uid not in blind or uid in indexed:
            raise ValueError(f"{role} contains an unknown or duplicate sample_uid")
        if (row["label"] not in MODEL_LABELS or row["confidence"] not in OPTIONS["confidence"] or
                not row["evidence_citation"] or not row["annotator_model"] or
                (row["label"] == "uncertain" and not row["note"])):
            raise ValueError(f"{role} incomplete judgment for {uid}")
        indexed[uid] = row
    if set(indexed) != set(blind) or len({r["annotator_model"] for r in indexed.values()}) != 1:
        raise ValueError(f"{role} must supply 40 groups and a single model version")
    if len({r["confidence"] for r in indexed.values()}) == 1:
        raise ValueError(f"{role} supplied uniform confidence")
    return indexed, sha256(data).hexdigest()


def merge_models(form_path, draft_path, first_path, second_path, output_dir):
    blind, blind_hash = read_form(form_path, "form")
    if any(any(r[k].strip() for k in EDITABLE) for r in blind.values()):
        raise ValueError("Expected the original blank form")
    draft, draft_hash = read_form(draft_path, "draft")
    draft_id = checked_judgments(draft, blind, "draft")
    if any(r["label"] not in MODEL_LABELS for r in draft.values()):
        raise ValueError("Legacy draft contains a label outside the §9 comparison categories")
    gpt, gpt_hash = read_model(first_path, blind, "GPT")
    gemini, gemini_hash = read_model(second_path, blind, "Gemini")
    identities = {k: next(iter(v.values()))["annotator_model"] for k, v in (("gpt", gpt), ("gemini", gemini))}
    if "gpt" not in identities["gpt"].casefold() or "gemini" not in identities["gemini"].casefold():
        raise ValueError("Expected a GPT return and a Gemini return, in that order")
    inter, _, kappa = labels_between(gpt, gemini, MODEL_LABELS)
    gpt_draft, a, _ = labels_between(gpt, draft, MODEL_LABELS)
    gemini_draft, b, _ = labels_between(gemini, draft, MODEL_LABELS)
    cutoff = Fraction(95, 100)
    triggered = kappa is not None and min(a, b, kappa) > cutoff
    fields = ("sample_uid", "evidence_page", "gpt_label", "gemini_label", "gpt_evidence", "gemini_evidence")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(fields)
    n = 0
    for uid, original in blind.items():
        x, y = gpt[uid], gemini[uid]
        if x["label"] != y["label"]:
            writer.writerow((uid, original["evidence_page"], x["label"], y["label"],
                             safe_cell(x["evidence_citation"]), safe_cell(y["evidence_citation"])))
            n += 1
    csv_bytes = stream.getvalue().encode("utf-8-sig")
    report = {
        "status": "locked_returns_before_truth_read", "protocol": "§9 双模型交叉标注 + 研究者可解性抽检",
        "group_count": SIZE, "annotators": {**identities, "legacy_draft": draft_id},
        "input_sha256": {"form": blind_hash, "gpt": gpt_hash, "gemini": gemini_hash, "legacy_draft": draft_hash},
        "input_names": {k: p.name for k, p in (("form", form_path), ("gpt", first_path), ("gemini", second_path),
                                              ("legacy_draft", draft_path))},
        "counts": {name: {"labels": dict(Counter(r["label"] for r in data.values())),
                          "confidence": dict(Counter(r["confidence"] for r in data.values())),
                          "uncertain": sum(r["label"] == "uncertain" for r in data.values()),
                          "label_changes_vs_legacy_draft": sum(r["label"] != draft[uid]["label"] for uid, r in data.items())}
                   for name, data in (("gpt", gpt), ("gemini", gemini))},
        "gpt_vs_gemini": inter, "gpt_vs_legacy_draft": gpt_draft, "gemini_vs_legacy_draft": gemini_draft,
        "owner_reported_provenance": "旧草稿由 GPT 家族生成。Gemini 未见草稿，发起者确认它对 40 页逐页渲染目视核验。",
        "independence_review": {
            "historical_section_8_numeric_trigger": triggered,
            "historical_status": FLAG if triggered else "阈值未触发或 κ 不可定义",
            "gpt_independent_evidence_beyond_legacy_draft": False,
            "interpretation": "GPT 与旧草稿的标签完全一致时，同家族重复削弱增量佐证。两模型隔离作答后收敛，"
                              "同时存在共同捷径的可能，需与真值及基线对照。历史阈值触发本身不能证明复制或草稿身份。",
        },
        "researcher_solvability": "本报告未收到或使用 15 组研究者回传。",
        "adjudication": {"rows": n, "judgment_fields": ["label"], "csv_sha256": sha256(csv_bytes).hexdigest()},
    }
    publish(output_dir, report, csv_bytes)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--form", type=Path, default=DEFAULT_DIR / "annotation_form.csv")
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--r1", type=Path, required=True)
    parser.add_argument("--r2", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--model-returns", action="store_true", help="Use the §9 GPT and Gemini return format")
    args = parser.parse_args()
    destinations = {(args.output_dir / name).resolve() for name in ("adjudication_list.csv", "agreement_report.json")}
    if destinations & {p.resolve() for p in (args.form, args.draft, args.r1, args.r2)}:
        parser.error("An output file would overwrite an input submission")
    try:
        run_merge = merge_models if args.model_returns else merge
        result = run_merge(args.form, args.draft, args.r1, args.r2, args.output_dir)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        parser.error(str(exc))
    print(f"Compared {SIZE} groups; {result['adjudication']['rows']} rows for adjudication.")


if __name__ == "__main__":
    main()
