"""Census of DocFEE and actual local external rows; no model inference."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from tokenizers import Tokenizer
import duckdb
from .sources import CFTRAIN, CFTEST, DOCZIP, OUT, RAW, digest, documents, issuer, load, write_json

def distribution(values):
    values = sorted(values)
    return {str(q): values[round((len(values)-1)*q)] for q in (0,.25,.5,.75,.95,1)}

def audit():
    tokenizer = Tokenizer.from_file(str(RAW/"qwen-tokenizer.json"))
    chars, tokens = [], []
    field_stats = defaultdict(Counter)
    types, members, keys, event_ids, doc_ids, quality = (Counter() for _ in range(6))
    exact = defaultdict(set)
    source_spots = defaultdict(list)
    for member, line, d in documents():
        content = d["content"]
        n = re.sub(r"\s+|<br\s*/?>|&nbsp;", "", content)
        normalized = digest(n)
        exact[normalized].add(member)
        members[member] += 1
        keys.update(d.keys())
        if d.get("doc_id"):
            doc_ids[d["doc_id"]] += 1
        chars.append(len(content))
        tokens.append(len(tokenizer.encode(content, add_special_tokens=False).ids))
        quality["with_stock_code"] += issuer(content) is not None
        quality["with_br"] += "<br>" in content
        for j,e in enumerate(d["events"]):
            et = e["event_type"]
            types[et] += 1
            if e.get("event_id"):
                event_ids[e["event_id"]] += 1
            for k,v in e.items():
                if k in ("event_type","event_id"):
                    continue
                counts = field_stats[et+"/"+k]
                counts["present"] += 1
                counts["nonempty"] += bool(v)
                counts["literal_in_content"] += bool(v and isinstance(v,str) and v in content)
            # Hash sampling of one event per source row, stratified by event type.
            if j == 0:
                primary = next((k for k in e if "金额" in k and e[k]), None)
                if primary is None:
                    primary = next((k for k in e if k not in ("event_type","event_id") and e[k]), None)
                val = str(e.get(primary,""))
                nv = re.sub(r"\s","",val)
                pos = n.find(nv) if nv else -1
                spot = dict(member=member,line=line,category=et,role=primary,value=val,
                            context=n[max(0,pos-32):pos+len(nv)+32] if pos>=0 else "",
                            found=pos>=0)
                source_spots[et].append((digest(f"{member}/{line}"),spot))
    spots=[spot for et in sorted(source_spots) for _,spot in sorted(source_spots[et])[:12]]
    write_json(OUT/"docfee_spotcheck.json",spots)
    disc = {}
    tables = {}
    truncated_cells = 0
    for cfg in ("corpus","queries","default"):
        data=[x for path in sorted((RAW/"finmteb-disc").glob(cfg+"-*.json")) for x in load(path)["rows"]]
        truncated_cells += sum(bool(x["truncated_cells"]) for x in data)
        tables[cfg]=[x["row"] for x in data]
        subdir="data" if cfg=="default" else cfg
        parquet=duckdb.read_parquet(str(RAW/"finmteb-disc"/(subdir+".parquet")))
        parity=tables[cfg]==[dict(zip(parquet.columns,row)) for row in parquet.fetchall()]
        if not parity:
            raise ValueError("Pinned Parquet differs from viewer export: "+cfg)
        disc[cfg]={"rows":len(data),"fields":list(data[0]["row"]), "parquet_matches_viewer":parity}
    q={x["_id"] for x in tables["queries"]}
    corpus={x["_id"] for x in tables["corpus"]}
    disc["bad_qrels"]=sum(x["query-id"] not in q or x["corpus-id"] not in corpus for x in tables["default"])
    disc["missing_query_rows"]=sum(x["query-id"] not in q for x in tables["default"])
    disc["missing_corpus_rows"]=sum(x["corpus-id"] not in corpus for x in tables["default"])
    disc["truncated_rows"]=truncated_cells
    disc["exact_docfee_matches"]=sum(digest(re.sub(r"\s+|<br\s*/?>|&nbsp;","",r["text"])) in exact for r in tables["corpus"])
    zhu = load(RAW/"cfqa-zhu-500.json")
    with ZipFile(DOCZIP) as z:
        member_md5={n:hashlib.md5(z.read(n)).hexdigest() for n in z.namelist()}
    report=dict(members=members,event_types=types,top_level_fields=keys,argument_rates=field_stats,
                quality=quality,chars=distribution(chars),qwen_tokens=distribution(tokens),
                over_512=sum(t>512 for t in tokens),missing_doc_id=len(chars)-sum(doc_ids.values()),
                duplicate_doc_ids=sum(v-1 for v in doc_ids.values()),duplicate_event_ids=sum(v-1 for v in event_ids.values()),
                duplicate_normalized_rows=len(chars)-len(exact),cross_upstream_exact=sum(len(v)>1 for v in exact.values()),
                member_md5=member_md5,finmteb=disc,
                cfqa_gan={p.name:len(load(p)) for p in (CFTRAIN,CFTEST)},
                cfqa_zhu=dict(rows=len(zhu),nonempty_answer=sum(bool(r["answer"].strip()) for r in zhu),
                              distinct_filename=len({r["filename"] for r in zhu})),
                sha256={str(p.relative_to(RAW)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(RAW.rglob("*")) if p.is_file()})
    write_json(OUT/"source_audit.json",report)
    print(f"{len(chars)} rows, {sum(types.values())} events, {len(spots)} review locators; FinMTEB {len(q)} queries / {len(corpus)} passages; bad qrels={disc['bad_qrels']}")

if __name__ == "__main__":
    audit()
