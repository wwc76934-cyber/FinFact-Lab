"""Build the sealed P0 annotation distribution and the 15-page solvability sample."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "reports/phase1/p0/m3_annotation"
OUT = BASE / "solvability"
PRIVATE = OUT / "custodian_only"
REGISTRY = BASE / "custodian_only/dev_test_manifest.json"
SEED = "finfact-p0-m3-solvability-20261127-v1"
QUOTAS = {"CNINFO_NUMERIC": 4, "CNINFO_PERIOD": 4, "HKEX_NUMERIC": 4, "HKEX_PERIOD": 3}
FORM_FIELDS = ("sample_uid", "evidence_page", "候选A", "候选B", "你的判断", "confidence", "note")


def digest(data):
    return sha256(data).hexdigest()


def sha(path):
    return digest(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, strict=True))


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).replace("−", "-"))


def amount_pattern(text):
    return re.compile(r"(?<![0-9.,+\-(])" + re.escape(compact(text)) + r"(?![0-9.,)])")


def ranked(text):
    return digest(f"{SEED}|{text}".encode())


def select(registry, blind):
    cells = {gid: item["cell_id"] for gid, item in registry["assignments"].items() if item["split"] == "test"}
    if Counter(cells.values()) != dict.fromkeys(QUOTAS, 10):
        raise ValueError("Existing test quotas are not the frozen 10 per cell")
    patterns = {}
    shards = ROOT / "data/manifests/phase1_p0_shards"
    for path in sorted(shards.glob("m2_batch*.jsonl")):
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                group = record["group_id"]
                if group not in cells:
                    continue
                values = sorted(slot["raw_value"] for slot in record["evidence_span"])
                if group in patterns or len(values) != 2 or values[0] == values[1]:
                    raise ValueError("An amount signature is duplicate or malformed")
                patterns[group] = tuple(amount_pattern(value) for value in values)
    if set(patterns) != set(cells):
        raise ValueError("Missing a sealed source envelope")
    by_cell = {cell: [] for cell in QUOTAS}
    used = set()
    for row in blind:
        excerpt = compact(row["doc_excerpt"])
        match = [key for key, pair in patterns.items() if all(p.search(excerpt) for p in pair)]
        if len(match) != 1 or match[0] in used:
            raise ValueError(f"Amount multiset does not link uniquely for {row['sample_uid']}")
        used.add(match[0])
        by_cell[cells[match[0]]].append(row)
    if used != set(cells):
        raise ValueError("The blind grid did not link bijectively")
    selected = []
    for cell, quota in QUOTAS.items():
        by_cell[cell].sort(key=lambda row: (ranked("sample|" + cell + "|" + row["sample_uid"]), row["sample_uid"]))
        selected.extend(by_cell[cell][:quota])
    return sorted(selected, key=lambda row: (ranked("display|" + row["sample_uid"]), row["sample_uid"]))


def pack(path, parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as output:
        for part in parts:
            entry = zipfile.ZipInfo(part.name, date_time=(2026, 11, 27, 0, 0, 0))
            output.writestr(entry, part.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def key_index(selected, registry, form):
    source_sha = registry["seal_files_sha256"]["custodian_only/answer_key.json"]
    lines = [
        "# 可解性抽检封存键索引",
        "",
        "**仅供保管人。发起者提交判断后再看。** 发起者回传前，真值保留在既有封存键，本文件只固定抽检范围和取值位置。",
        "",
        f"- 抽检空白表 SHA-256 为 `{sha(form)}`。",
        f"- 既有封存键 SHA-256 为 `{source_sha}`。",
        "- 原披露真值的 JSON 指针为 `/samples/<sample_uid>/original_document_side`。",
        "",
        "| 抽检页 | sample_uid |",
        "|---:|---|",
    ]
    lines.extend(f"| {i} | `{row['sample_uid']}` |" for i, row in enumerate(selected, 1))
    lines.extend([
        "",
        "收齐并锁定发起者的 15 行回传后，保管人可在仓库根目录用以下命令将上述真值导出到私有路径。输出文件不要放回分发包。",
        "",
        "```text",
        'python scripts/p0_solvability.py release-key --submission "回传.csv" --submission-sha256 <回传文件SHA256> --sealed-key "封存键.json" --output "D:/私有目录/solvability_KEY.md"',
        "```",
        "",
    ])
    (PRIVATE / "solvability_KEY.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def read_registry():
    data = REGISTRY.read_bytes()
    if digest(data) != REGISTRY.with_suffix(".sha256").read_text(encoding="ascii").split()[0]:
        raise ValueError("The dev/test registry seal is invalid")
    return json.loads(data)


def build():
    import fitz

    registry = read_registry()
    form, evidence = BASE / "annotation_form.csv", BASE / "annotation_evidence.pdf"
    for part in (form, evidence):
        if sha(part) != registry["seal_files_sha256"][part.name]:
            raise ValueError(f"Frozen blind artifact has changed: {part.name}")
    blind = rows(form)
    if len(blind) != 40 or len({r["sample_uid"] for r in blind}) != 40 or any(r["label"] for r in blind):
        raise ValueError("Expected the 40 unchanged blind rows")
    selected = select(registry, blind)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    owner_form, owner_pdf = OUT / "solvability_form.csv", OUT / "solvability_evidence.pdf"
    with owner_form.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\r\n")
        writer.writerow(FORM_FIELDS)
        for i, row in enumerate(selected, 1):
            writer.writerow((row["sample_uid"], i, row["candidate_a"], row["candidate_b"], "", "", ""))
    with fitz.open(evidence) as source, fitz.open() as destination:
        for row in selected:
            page = int(row["evidence_page"]) - 1
            if row["sample_uid"] not in source[page].get_text():
                raise ValueError("PDF UID and blind CSV do not align")
            destination.insert_pdf(source, from_page=page, to_page=page, links=False, annots=False)
        destination.set_metadata({"title": "M3 solvability evidence", "subject": "Researcher evidence only"})
        destination.save(owner_pdf, garbage=4, deflate=True)
    key_index(selected, registry, owner_form)
    pack(BASE / "ai_annotator_pack.zip", (BASE / "ai_annotator_brief.md", evidence, form))
    pack(OUT / "solvability_pack.zip", (OUT / "solvability_guide.md", owner_form, owner_pdf))
    print("Prepared 40-row AI pack and 15-page solvability pack; cell quotas:", QUOTAS)


def release_key(args):
    # Run only by the data custodian after the researcher returns the entire form.
    if sha(args.submission) != args.submission_sha256.lower():
        raise ValueError("Submitted bytes do not match the custodian's locked SHA-256")
    template = rows(OUT / "solvability_form.csv")
    returned = rows(args.submission)
    expected = {r["sample_uid"]: r for r in template}
    actual = {r["sample_uid"]: r for r in returned}
    if len(expected) != 15 or len(returned) != 15 or set(actual) != set(expected):
        raise ValueError("The locked return must contain all 15 unique samples")
    for uid, row in actual.items():
        if row["你的判断"].strip() not in {"能", "不能", "不确定"}:
            raise ValueError("The locked return has an unanswered or invalid judgment")
        if any(row[k] != expected[uid][k] for k in FORM_FIELDS[:4]):
            raise ValueError("The locked return changed a prompt or page location")
    target = args.output.resolve()
    if target.is_relative_to(ROOT) or target.exists():
        raise ValueError("Use a new file in the custodian's private storage outside this repository")
    data = args.sealed_key.read_bytes()
    frozen = read_registry()["seal_files_sha256"]["custodian_only/answer_key.json"]
    if digest(data) != frozen:
        raise ValueError("The supplied sealed key differs from its original SHA-256")
    key = json.loads(data)["samples"]
    lines = ["# 可解性抽检真值", "", "**发起者提交判断后再看。仅供保管人。**", "",
             f"已锁回传文件 SHA-256 为 `{args.submission_sha256.lower()}`。", "",
             "| sample_uid | 原披露侧 |", "|---|---|"]
    for uid in expected:
        side = key[uid]["original_document_side"]
        if side not in ("A", "B"):
            raise ValueError("Unexpected sealed answer value")
        lines.append(f"| `{uid}` | {side} |")
    with target.open("x", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    release = commands.add_parser("release-key")
    release.add_argument("--submission", type=Path, required=True)
    release.add_argument("--submission-sha256", required=True)
    release.add_argument("--sealed-key", type=Path, required=True)
    release.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "build":
        build()
    else:
        release_key(args)


if __name__ == "__main__":
    main()
