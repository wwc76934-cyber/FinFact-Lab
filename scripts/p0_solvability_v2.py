"""Rebuild and check the P0 solvability sample using complete source pages."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
import zipfile

import fitz
import opencc

from p0_solvability import BASE, OUT as OLD, QUOTAS, ROOT, SEED, pack, read_registry, rows, select, sha

V2 = BASE / "solvability_v2"
FORM = V2 / "solvability_form_v2.csv"
PDF = V2 / "solvability_evidence_v2.pdf"
GUIDE = V2 / "solvability_guide_v2.md"
README = V2 / "README_for_owner.md"
KEY = V2 / "custodian_only/solvability_KEY_v2.md"
ZIP = V2 / "solvability_pack_v2.zip"
FIELDS = ("sample_uid", "evidence_page", "问题", "你的判断", "confidence", "note")
QUESTION = "仅凭这页证据，你能否判断哪一组绑定是原披露？"
FREE = ("你的判断", "confidence", "note")
EXCERPTS = ("原文摘录", "原文摘錄")
DISTRIBUTION = (FORM, PDF, GUIDE, README)
OPENCC = opencc.OpenCC("t2s.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def compact(text):
    return re.sub(r"\s+", "", OPENCC.convert(unicodedata.normalize("NFKC", text)))


def sample_rows():
    registry = read_registry()
    blind_form = BASE / "annotation_form.csv"
    original_key = BASE / "custodian_only/answer_key.json"
    require(sha(blind_form) == registry["seal_files_sha256"][blind_form.name], "Frozen blind form hash differs")
    require(sha(original_key) == registry["seal_files_sha256"]["custodian_only/answer_key.json"], "Original key hash differs")
    key = json.loads(original_key.read_bytes())["samples"]
    selected = select(registry, rows(blind_form))
    prior = rows(OLD / "solvability_form.csv")
    require([r["sample_uid"] for r in selected] == [r["sample_uid"] for r in prior], "V1 sample or order differs")
    inputs = {}
    for path in sorted((ROOT / "data/manifests/phase1_p0_shards").glob("m2_batch*.jsonl")):
        expected = registry["frozen_input_text_canonical_lf_sha256"][path.relative_to(ROOT).as_posix()]
        require(sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected, "Frozen source shard differs")
        with path.open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                inputs[r["group_id"]] = r
    metadata = []
    for row in prior:
        uid = row["sample_uid"]
        value = key[uid]
        record = inputs[value["group_id"]]
        require(all(value[field] == record[field] for field in ("page_no", "doc_sha256", "issuer_key")),
                "Source page or issuer does not match")
        metadata.append((uid, record, value["original_document_side"]))
    require(Counter(r["cell_id"] for _,r,_ in metadata) == QUOTAS, "V1 stratum quotas differ")
    return prior, metadata


def audit_legacy(prior, metadata):
    require(list(prior[0]) == ["sample_uid","evidence_page","候选A","候选B",*FREE], "V1 CSV fields differ")
    require(all(r["候选A"] and r["候选B"] for r in prior), "V1 candidate contents missing")
    with zipfile.ZipFile(OLD / "solvability_pack.zip") as archive:
        require(set(archive.namelist()) == {"solvability_form.csv","solvability_evidence.pdf","solvability_guide.md"},
                "Unexpected legacy ZIP members")
        require(all(archive.read(n) == (OLD/n).read_bytes() for n in archive.namelist()), "Legacy ZIP bytes differ")
    matches = 0
    with fitz.open(OLD / "solvability_evidence.pdf") as pdf:
        require(len(pdf) == len(prior), "Legacy PDF page count differs")
        for page, row, (_, _, side) in zip(pdf, prior, metadata):
            text = page.get_text()
            require("原文摘录" in text, "Legacy page lacks the expected excerpt header")
            tail = text.split("原文摘录", 1)[1].split("证据对应的全年截止日", 1)[0]
            matches += compact(row["候选"+side]) in compact(tail)
    return matches


def one_line(text):
    return " ".join(text.split())


def hints(metadata):
    output = []
    for i, (_, record, _) in enumerate(metadata, 1):
        labels = sorted({one_line(slot["label_ref"]["text"]) for slot in record["evidence_span"]})
        require(not any(re.search(r"[0-9０-９]", s) for s in labels), "Numeric content in a neutral location hint")
        if record["capability"] == "period_binding":
            hint = f"查「{labels[0]}」行，沿表头核对两个报告期间。"
        else:
            where = "正文" if record.get("evidence_presentation") == "narrative" else "财务数据区"
            hint = f"在{where}查「{labels[0]}」与「{labels[1]}」。"
        output.append(f"| {i} | {hint} |")
    return output


def write_guide(metadata):
    prose = [
        "# 可解性抽检 v2",
        "",
        "**只答 15 组「能／不能／不确定」，约 30–40 分钟。** v2 为消除 P0 版的摘录直泄重建。CSV 的问题已固定，PDF 为对应的完整原公告页。",
        "",
        "按 CSV 的 `evidence_page` 跳到 PDF 阅读器中的对应页。原公告自带的页码可以不同。只凭当前页，判断你能否用指标、期间、单位与表头，把两处待查金额还原到正确的行或列。可用下表定位。无需抄写金额或判断 A/B。",
        "",
        "- **能**表示仅凭这页可以确定两处对应关系。",
        "- **不能**表示这一页缺少必要证据或不能确定绑定。",
        "- **不确定**表示证据有歧义、表头不清或你无法确认。",
        "",
        "只填「你的判断」。可选填 `confidence`（1–3）或简记歧义。只看 v2 分发包，不查外部公告、旧抽检包或真值。提交填好的 CSV 后再查看真值。",
        "",
        "## 只用于定位的提示",
        "",
        "| PDF 阅读器页码 | 去哪里找 |",
        "|---:|---|",
        *hints(metadata),
        "",
        "## 抽样",
        "",
        "沿用 v1 的 15 个随机 ID、配额和顺序。巨潮数值 4、巨潮期间 4、港交所数值 4、港交所期间 3。",
        f"固定种子为 `{SEED}`。每格按 UTF-8 的 `SHA-256(种子 + '|sample|' + cell_id + '|' + sample_uid)` 升序选取，按 `SHA-256(种子 + '|display|' + sample_uid)` 升序确定展示，哈希相同按 ID 升序。保管人用冻结清单复核，分发包只含抽检页和随机 ID。",
        "",
    ]
    GUIDE.write_text("\n".join(prose), encoding="utf-8", newline="\n")


def write_key(metadata):
    text = ["# 可解性抽检 v2 真值", "", "**保管方单独留存。提交后再看。**", "",
            "| 抽检页 | sample_uid | 原披露绑定一 | 原披露绑定二 |", "|---:|---|---|---|"]
    for page, (uid, record, _) in enumerate(metadata, 1):
        truth = []
        for slot in record["evidence_span"]:
            label = one_line(slot["label_ref"]["text"])
            year = slot["effective_period"]["end"][:4]
            truth.append(f'{year} 年 · {label} · {slot["raw_value"]}（{record["source_unit"]}）')
        text.append(f"| {page} | `{uid}` | {' | '.join(truth)} |")
    KEY.parent.mkdir(parents=True, exist_ok=True)
    KEY.write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")


def source_page(record):
    source = ROOT / record["doc_local_cache"]
    require(sha(source) == record["doc_sha256"], "Full source PDF hash does not match M2")
    return source, record["page_no"] - 1


def preserve_transparency_group(source, origin, destination, copied):
    # insert_pdf omits page-level transparency blending. Copy a self-contained
    # group so the original CMYK/RGB blend and page rendering stay identical.
    kind, group = source.xref_get_key(origin.xref, "Group")
    if kind == "null":
        return
    if kind == "xref":
        group = source.xref_object(int(group.split()[0]), compressed=True)
    require(group.startswith("<<") and not re.search(r"\b\d+\s+\d+\s+R\b", group),
            "Source transparency group has external object references")
    destination.xref_set_key(copied.xref, "Group", group)


def build(metadata):
    with FORM.open("w", encoding="utf-8-sig", newline="") as stream:
        output = csv.writer(stream, lineterminator="\r\n")
        output.writerow(FIELDS)
        for index, (uid, _, _) in enumerate(metadata, 1):
            output.writerow((uid, index, QUESTION, "", "", ""))
    with fitz.open() as output:
        for _, record, _ in metadata:
            source, index = source_page(record)
            with fitz.open(source) as doc:
                output.insert_pdf(doc, from_page=index, to_page=index, links=False, annots=False, widgets=False)
                preserve_transparency_group(doc, doc[index], output, output[-1])
        output.set_metadata({"title": "Solvability v2 - original pages"})
        output.save(PDF, garbage=4, deflate=True, no_new_id=True)
    write_guide(metadata)
    write_key(metadata)
    pack(ZIP, DISTRIBUTION)


def verify(prior, metadata):
    actual = rows(FORM)
    expected = [uid for uid, _, _ in metadata]
    private = KEY.read_text(encoding="utf-8")
    require(re.findall(r"`(M-[0-9A-F]{16})`", private) == expected, "KEY IDs or order differ")
    require("提交后再看" in private, "KEY lacks a release warning")
    require([r["sample_uid"] for r in actual] == expected, "V2 IDs or order differ")
    for index, r in enumerate(actual,1):
        require(tuple(r) == FIELDS and r["evidence_page"] == str(index) and r["问题"] == QUESTION
                and all(r[k] == "" for k in FREE), "Form contains unexpected fields or values")
    candidate_text = {compact(r[key]) for r in prior for key in ("候选A","候选B")}
    with zipfile.ZipFile(ZIP) as z:
        require(z.testzip() is None and set(z.namelist()) == {f.name for f in DISTRIBUTION}, "Wrong ZIP members")
        for f in DISTRIBUTION:
            content = z.read(f.name)
            require(content == f.read_bytes(), "ZIP differs from the verified materials")
            if f != PDF:
                text = compact(content.decode("utf-8-sig"))
                require(not any(value in text for value in candidate_text), "Candidate text leaked into distribution")
    with fitz.open(PDF) as v2:
        require(len(v2) == len(expected) and not v2.embfile_count(), "Wrong page count or unexpected attachment")
        for item, (_, record, _) in zip(v2, metadata):
            text = item.get_text(sort=False)
            require(not any(excerpt in text for excerpt in EXCERPTS), "Answer excerpt marker in PDF")
            require(not any(value in compact(text) for value in candidate_text), "Detached legacy candidate text in PDF")
            require(not item.get_links() and not item.first_annot and not item.first_widget, "Unexpected PDF link or annotation")
            path, index = source_page(record)
            with fitz.open(path) as original:
                page = original[index]
                require(sha256(text.encode()).hexdigest() == record["page_text_sha256"],
                        "Page text differs from the frozen full original")
                require(item.rect == page.rect and item.get_pixmap(annots=False).samples ==
                        page.get_pixmap(annots=False).samples, "Visible page differs from the original")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify artifacts without rebuilding")
    args = parser.parse_args()
    prior, meta = sample_rows()
    old_matches = audit_legacy(prior, meta)
    if not args.check:
        build(meta)
    verify(prior, meta)
    print(f"V1 truth excerpt exact-match pages: {old_matches}/15")
    print("V2 verified: 15/15 IDs replayed and key-aligned; 15/15 full source pages; no answer excerpt appendix.")
    print("V2 strata:", dict(Counter(r["cell_id"] for _, r,_ in meta)))
    print("ZIP SHA-256", sha(ZIP))


if __name__ == "__main__":
    main()
