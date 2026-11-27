"""Version checks, source locators and atomic UTF-8 JSON output."""
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

RAW = Path("data/raw")
OUT = Path("reports/phase0")
PILOT = Path("data/benchmarks/pilot.jsonl")
DOCZIP = RAW / "DocFEE-ea50c0f.zip"
DOCREV = "ea50c0fb3aa07b1995b9c0b99c41b41c9401219d"
DOCURL = f"https://github.com/tongzhou21/DocFEE/blob/{DOCREV}/data/DFREE_dataset.zip"
CFREV = "61c9ec3c4335d0411a1735cd228af8b3ead114fc"
CFURL = f"https://github.com/ygan/CFQA/blob/{CFREV}/dataset/split_by_company/"
CFTRAIN = RAW / "cfqa-company-train.json"
CFTEST = RAW / "cfqa-company-test.json"

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def documents():
    blob = DOCZIP.read_bytes()
    git_hash = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
    if git_hash != "e0befa3d5b5d80dc54241cc59ea59a9e0aa21f0b":
        raise ValueError("DocFEE archive differs from pinned Git blob")
    with ZipFile(DOCZIP) as archive:
        for member in ("train.jsonl", "test.jsonl"):
            with archive.open(member) as stream:
                for line, raw in enumerate(stream, 1):
                    yield member, line, json.loads(raw)

def issuer(text):
    m = re.search(r"(?:证券|股票|證券|股票)代[码碼]\s*[:：]?\s*([0368][0-9]{5})(?![0-9])", text[:500])
    return m[1] if m else None

def load(path):
    return json.loads(path.read_bytes())

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent,
                                     delete=False, suffix=".tmp") as stream:
        stream.write(text)
    Path(stream.name).replace(path)

def write_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")

def saved_rows():
    return [json.loads(line) for line in PILOT.read_text(encoding="utf-8").splitlines()]
