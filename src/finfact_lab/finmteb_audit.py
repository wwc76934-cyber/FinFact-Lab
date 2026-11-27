"""Validate three pinned FinMTEB retrieval exports without running remote code."""
import csv
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .benchmark import OUT, sha
from .sources import PILOT, documents, saved_rows, write_json

REVISIONS = {
    "FinTruthQA": "73d569f6d438e430261a924f418ea99981196209",
    "FinEvaRetrieval": "ddd402799f8c6d8c8c7ec662a18641e276cfad31",
    "AlphaFin": "f901493ea0dcb2faaad9624f586ece8238b06a52",
}


def normalized(text):
    return re.sub(r"\s+|<br\s*/?>|&nbsp;", "", text.lower())


def grams(text):
    return {text[i:i+7] for i in range(len(text)-6)}


def reference_index():
    rows = saved_rows()
    texts = {r[k] for r in rows for k in ("anchor_text", "query_text")}
    docs = {s["source_doc_id"] for r in rows for s in r["sources"]}
    texts.update(s["evidence_text"] for r in rows for s in r["sources"])
    texts.update(d["content"] for member, line, d in documents() if f"DocFEE/{member}/{line}" in docs)
    for line in PILOT.with_name("natural_control.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        texts.update(row[k] for k in ("query", "positive", "other_period"))
    same_year = PILOT.with_name("phase1_same_year_exploratory.jsonl")
    for line in same_year.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        texts.update(row[k] for k in ("anchor", "positive", "synthetic_negative"))
        texts.update(f[k] for f in row["upstream_rows"] for k in ("question", "answer"))
    exact = {normalized(t) for t in texts}
    postings, lengths = defaultdict(list), []
    for idx, text in enumerate(sorted(exact)):
        tokens = grams(text)
        lengths.append(len(tokens))
        for token in tokens:
            postings[token].append(idx)
    return exact, postings, lengths


def get(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".download")
    subprocess.run(["curl.exe", "-fsSL", "--retry", "1", "--connect-timeout", "10", "--max-time", "100",
                    url, "-o", str(temporary)], check=True)
    temporary.replace(path)


def audit(name, revision, refs):
    exact, postings, lengths = refs
    cache = Path(".cache/external") / name
    meta = Path(f".cache/ext-{name}.json")
    if not meta.exists():
        get(f"https://huggingface.co/api/datasets/FinanceMTEB/{name}/revision/{revision}?blobs=true", meta)
    metadata = json.loads(meta.read_bytes())
    if metadata["sha"] != revision:
        raise ValueError(f"Unexpected revision {name}")
    files = {f["rfilename"]: f for f in metadata["siblings"]}
    tables, hashes = {}, {}
    for cfg in ("corpus", "queries", "data"):
        filename = f"{cfg}/train-00000-of-00001.parquet"
        path = cache / (cfg + ".parquet")
        expected = files[filename]["lfs"]["sha256"]
        if not path.exists() or sha(path) != expected:
            get(f"https://huggingface.co/datasets/FinanceMTEB/{name}/resolve/{revision}/{filename}", path)
        hashes[cfg] = sha(path)
        if hashes[cfg] != expected:
            raise ValueError(f"Unexpected bytes: {path}")
        rel = duckdb.read_parquet(str(path))
        tables[cfg] = [dict(zip(rel.columns, row)) for row in rel.fetchall()]
    result = dict(revision=revision, sha256=hashes, card_license=(metadata.get("cardData") or {}).get("license"))
    for cfg in ("queries", "corpus"):
        data = tables[cfg]
        strings = [normalized((r.get("title") or "") + (r.get("text") or "")) for r in data]
        overlaps = Counter()
        for t in set(strings):
            if t in exact:
                overlaps["exact"] += 1
                continue
            shingles = grams(t)
            if not shingles:
                continue
            shared = Counter(i for s in shingles for i in postings.get(s, ()))
            if any(n >= .75 * (len(shingles) + lengths[i] - n) for i, n in shared.items()):
                overlaps["near_only"] += 1
        result[cfg] = dict(rows=len(data), duplicate_ids=len(data)-len({r["_id"] for r in data}),
                           duplicate_texts=len(strings)-len(set(strings)), empty_texts=strings.count(""),
                           overlap_exact=overlaps["exact"], overlap_7gram_jaccard75_only=overlaps["near_only"])
    qids, cids = ({r["_id"] for r in tables[cfg]} for cfg in ("queries", "corpus"))
    rels = tables["data"]
    result["qrels"] = dict(rows=len(rels), missing_query=sum(r["query-id"] not in qids for r in rels),
                           missing_corpus=sum(r["corpus-id"] not in cids for r in rels),
                           duplicate_edges=len(rels)-len({(r["query-id"], r["corpus-id"]) for r in rels}),
                           unjudged_queries=len(qids - {r["query-id"] for r in rels if r["score"] > 0}),
                           score_counts=dict(Counter(str(r["score"]) for r in rels)))
    if name == "FinTruthQA":
        origin = Path(".cache/FinTruthQA-upstream.csv")
        url = ("https://raw.githubusercontent.com/bethxx99/FinTruthQA/"
               "4fc4d7a5a6a355ba89a82cbe24c6e95f41bead4b/dataset/FinTruthQA.csv")
        if not origin.exists():
            get(url, origin)
        if sha(origin) != "ebde860c012483780897ef0ab2cb2c9437e90a72d774207e460d183a59fef62f":
            raise ValueError("FinTruthQA original CSV differs from pinned source")
        original = defaultdict(set)
        with origin.open(encoding="utf-8-sig", newline="") as stream:
            for r in csv.DictReader(stream):
                original[normalized(r["QUES"]), normalized(r["ANS"])].add(r["ANS_RELEVANCE"])
        questions, passages = ({r["_id"]: normalized(r["text"]) for r in tables[k]} for k in ("queries", "corpus"))
        grades = Counter()
        for rel in rels:
            key = questions[rel["query-id"]], passages[rel["corpus-id"]]
            grades[",".join(sorted(original.get(key, set()))) or "unmatched"] += 1
        result["upstream_answer_relevance"] = dict(counts=grades, source=url, source_sha256=sha(origin))
    return result


def main():
    refs = reference_index()
    out = dict(task_repo_revision="ca57d38af7e49c261a13e053f7f6afc105674b51",
               source_sha256=sha(__file__), reference_texts=len(refs[0]), datasets={})
    for name, revision in REVISIONS.items():
        out["datasets"][name] = audit(name, revision, refs)
        write_json(OUT / "external_audit.json", out)
        print(name, out["datasets"][name], flush=True)


if __name__ == "__main__":
    main()
