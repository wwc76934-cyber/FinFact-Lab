"""Expose only approved M3 dev records to the P0 scoring commands."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import unicodedata

import opencc

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/phase1/p0"
SPLIT = REPORT / "m3_annotation/custodian_only/dev_test_manifest.json"
SEAL = SPLIT.with_suffix(".sha256")
SHARDS = ROOT / "data/manifests/phase1_p0_shards"
QUADRANTS = ("SP", "SN", "RP", "RN")
GROUP_FIELD = re.compile(rb'"group_id"\s*:\s*"([^"]+)"')
ASSIGNMENT = re.compile(rb'^ {4}"([^"]+)": \{\r?\n(.*?)^ {4}\}', re.M | re.S)
CONVERT = opencc.OpenCC("t2s.json")
WIDTH = str.maketrans("０１２３４５６７８９，．－＋−（）", "0123456789,.-+-()")
RMB_MARKER = re.compile(r"人民币|CNY|RMB", re.I)


def normalize(text):
    text = CONVERT.convert(unicodedata.normalize("NFC", text).translate(WIDTH))
    return "\n".join("\t".join(" ".join(cell.split()) for cell in part.split("\t"))
                     for part in text.splitlines())


def query_unit(text):
    """Render the verified CNY unit with a single leading currency marker."""
    return "人民币" + RMB_MARKER.sub("", normalize(text)).strip()


def dev_records(scope="all"):
    if scope not in ("cninfo", "all"):
        raise ValueError("Only the sealed dev scopes are supported")
    data = SPLIT.read_bytes()
    if sha256(data).hexdigest() != SEAL.read_text(encoding="ascii").split()[0]:
        raise ValueError("Split registry SHA-256 mismatch")
    # Only decode assignment blocks explicitly marked dev. The scoring code
    # never opens the answer key or deserializes a test record from the shards.
    allowed = {}
    for gid, block in ASSIGNMENT.findall(data):
        if not re.search(rb'^ {6}"split": "dev",?\r?$', block, flags=re.M):
            continue
        a = json.loads(b"{" + block + b"}")
        if scope == "all" or a["cell_id"].startswith("CNINFO_"):
            allowed[gid] = a
    expected = ({"CNINFO_NUMERIC": 4, "CNINFO_PERIOD": 4} if scope == "cninfo"
                else {"CNINFO_NUMERIC": 4, "CNINFO_PERIOD": 4, "HKEX_NUMERIC": 4, "HKEX_PERIOD": 4})
    if Counter(a["cell_id"] for a in allowed.values()) != expected:
        raise ValueError("Dev registry quota mismatch")
    loaded = {}
    for path in sorted(SHARDS.glob("m2_batch*.jsonl")):
        with path.open("rb") as f:
            for line in f:
                m = GROUP_FIELD.search(line)
                if m is None or m[1] not in allowed:
                    continue
                row = json.loads(line)
                a = allowed[m[1]]
                if m[1] in loaded or any(row[k] != a[k] for k in ("issuer_key", "doc_sha256", "page_no", "cell_id")):
                    raise ValueError("Dev issuer/source envelope mismatch")
                loaded[m[1]] = row
    if set(loaded) != set(allowed) or len({r["issuer_key"] for r in loaded.values()}) != len(allowed):
        raise ValueError("Missing or repeated dev issuers")
    return [loaded[g] for g in sorted(loaded)]


def make_inputs(record):
    preview = record["construction_preview"]
    # The title and currency excerpt are common visible reference text. In
    # particular, "本报告期" requires a document year rather than a default.
    context = record["doc_title"] + "\n" + record["currency_evidence"]["text"] + "\n"
    candidates = {side: normalize(context + preview[side + "_preview"]) for side in ("original", "swapped")}
    docs = sorted(candidates, key=lambda side: candidates[side].encode("utf-8"))
    key = ("finfact-p0-m1-20261127/display|" + record["group_id"]).encode()
    if sha256(key).digest()[-1] % 2:
        docs.reverse()
    slots = record["evidence_span"]
    unit = query_unit(record["source_unit"])
    queries = {}
    for quad in QUADRANTS:
        values = [s["raw_value"] for s in slots]
        if quad[1] == "N":
            values.reverse()
        original = [f'{s["effective_period"]["end"][:4]}年 {s["label_ref"]["text"]} {v}'
                    for s, v in zip(slots, values)]
        if quad[0] == "R":
            original.reverse()
        queries[quad] = normalize("合并口径，单位：" + unit + "\n" +
                                  "；".join(" ".join(clause.split()) for clause in original))
    return {"group_id": record["group_id"], "cell_id": record["cell_id"], "source": record["source"],
            "queries": queries, "candidates": candidates, "display": docs}
