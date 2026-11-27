"""Independent source/label/leakage checks and five CPU shortcut controls."""
import itertools
import json
import math
import re
from collections import Counter, defaultdict

from .build import render, shingles
from .schema import Fact, QUANTITY, quantity
from .sources import CFTEST, CFTRAIN, CFURL, OUT, PILOT, digest, documents, load, saved_rows, write, write_json

def canonical(facts):
    return Counter(tuple(f[k] for k in ("E","T","A","V","U","C")) for f in facts)

def verify(rows):
    docs = {}
    ids = {r["source_doc_id"] for x in rows for r in x["sources"] if "member" in r}
    for member,line,d in documents():
        key = f"DocFEE/{member}/{line}"
        if key in ids:
            docs[key] = d["content"]
    annual = {r["id"]:r for r in load(CFTRAIN)}
    splits = defaultdict(set)
    doc_splits = {}
    locators = set()
    for x in rows:
        for code in x["company_ids"]:
            splits[("issuer",code)].add(x["split"])
        for key in ("group_id","component_id","company_id","query_text","anchor_text"):
            splits[(key,x[key])].add(x["split"])
        equivalent = x["relation_label"]=="equivalent"
        if equivalent != (canonical(x["anchor_facts"]) == canonical(x["fact_schema"])):
            raise ValueError("Fact label mismatch "+x["sample_id"])
        for f in x["fact_schema"]+x["anchor_facts"]:
            if f["U"]:
                from decimal import Decimal
                if quantity(f["raw"]) != (Decimal(f["V"]),f["U"]):
                    raise ValueError(f)
        for r in x["sources"]:
            key = r["source_doc_id"]
            if "member" in r:
                raw = docs[key]
                doc_splits[key]=x["split"]
            else:
                original=annual[r["row_id"]]
                raw=original["答案"]
                if r["pages"]!=original["答案出自"] or original["股票代码"]!=x["company_id"]:
                    raise ValueError(r)
            a,b=r["evidence_span"]
            if not 0<=a<b<=len(raw) or digest(raw)!=r["text_sha256"] or raw[a:b]!=r["evidence_text"]:
                raise ValueError("Invalid evidence "+key)
            locators.add((key,r.get("row_id"),a,b))
            for field in ("source_doc_id","text_sha256","event_id","upstream_id","row_id"):
                if r.get(field) is not None:
                    splits[(field,str(r[field]))].add(x["split"])
    leaks=Counter(k for (k,v),ss in splits.items() if len(ss)>1)
    sh={k:shingles(v) for k,v in docs.items()}
    near=0
    qa_shingles={}
    for x in rows:
        for r in x["sources"]:
            if "row_id" in r:
                qa_shingles[r["row_id"]]=(x["split"],shingles(r["evidence_text"]))
    qa_near=sum(a!=b and len(x&y)>=.75*len(x|y)
                for (a,x),(b,y) in itertools.combinations(qa_shingles.values(),2))
    for a,b in itertools.combinations(sh,2):
        if doc_splits[a]!=doc_splits[b] and len(sh[a]&sh[b])>=.75*len(sh[a]|sh[b]):
            near+=1
    if leaks or near or qa_near:
        raise ValueError((leaks,near,qa_near))
    return dict(unique_source_spans=len(locators),unique_source_docs=len({r["source_doc_id"] for x in rows for r in x["sources"]}),
                selected_docfee_docs=len(sh),selected_annual_answers=len(qa_shingles),cross_split_keys=dict(leaks),
                cross_split_near_docfee=near,cross_split_near_annual_answer=qa_near)

def grams(text,n):
    return {text[i:i+n] for i in range(len(text)-n+1)}

def jaccard(a,b):
    return len(a&b)/len(a|b) if a|b else 1.0

def features(text):
    tokens=["len="+str(len(text)//5),"digits="+str(len(re.findall(r"\d+",text))),
            "punct="+str(len(re.findall(r"[，；：。]",text)))]
    return Counter(tokens+list(text)+[text[i:i+2] for i in range(len(text)-1)])

class SurfaceModel:
    """Add-one multinomial naive Bayes log odds, with train-only vocabulary."""
    def __init__(self, train):
        counts=[Counter(),Counter()]
        for x in train:
            counts[int(x["relation_label"]=="equivalent")].update(features(x["query_text"]))
        vocab=set(counts[0])|set(counts[1])
        den=[sum(c.values())+len(vocab) for c in counts]
        self.weight={t:math.log((counts[1][t]+1)/den[1])-math.log((counts[0][t]+1)/den[0]) for t in vocab}

    def score(self,text):
        return sum(self.weight.get(t,0.0)*n for t,n in features(text).items())

def set_score(anchor,query,entities):
    def bag(text):
        nums=set(re.findall(r"[0-9]+(?:[.,][0-9]+)*",text))
        names={e for e in entities if e in text}
        return {("num",v) for v in nums}|{("entity",v) for v in names}
    return jaccard(bag(anchor),bag(query))

def quantity_set_score(anchor, query):
    def bag(text):
        return {quantity(m[0]) for m in QUANTITY.finditer(text)}
    return jaccard(bag(anchor),bag(query))

def paired(outcomes):
    counts=Counter("tie" if abs(x)<1e-10 else "win" if x>0 else "loss" for x in outcomes)
    n=len(outcomes)
    return {**dict(counts), "n":n, "accuracy_half_tie":(counts["win"]+.5*counts["tie"])/n if n else None}

def natural(excluded):
    candidates=defaultdict(list)
    for r in load(CFTEST):
        q,a=r["问题"],r["答案"]
        year=re.findall(r"20(?:19|2[012])",q)
        if (r["股票代码"] in excluded or len(year)!=1 or not r["答案出自"] or
            not isinstance(a,str) or len(a)>140 or year[0] not in a or r["公司"] not in a
            or not re.search(r"\d(?:\.\d+)?\s*(?:%|元|股|人)",a) or "未找到" in a):
            continue
        candidates[(r["股票代码"],q.replace(year[0],"{year}"))].append((year[0],r))
    result=[]
    for (code,_),group in sorted(candidates.items()):
        for (ya,a),(yb,b) in itertools.combinations(group,2):
            if ya==yb or yb in a["答案"] or ya in b["答案"]:
                continue
            if a["答案"].replace(ya,"")==b["答案"].replace(yb,""):
                continue
            result.append(dict(company_id=code,query=a["问题"],positive=a["答案"],other_period=b["答案"],
                               row_ids=[a["id"],b["id"]],pages=[a["答案出自"],b["答案出自"]],
                               source_url=CFURL+"split_by_company_test.json",origin_type="upstream_qa_pair",
                               query_year=ya,other_year=yb))
            break
    if not result:
        raise ValueError("Natural control is empty")
    write(PILOT.with_name("natural_control.jsonl"),"".join(json.dumps(r,ensure_ascii=False)+"\n" for r in result))
    deltas=[jaccard(grams(r["query"],2),grams(r["positive"],2))-jaccard(grams(r["query"],2),grams(r["other_period"],2)) for r in result]
    return dict(metric=paired(deltas),issuers=len({r["company_id"] for r in result}))

def checks():
    rows=saved_rows()
    summary=verify(rows)
    train=[r for r in rows if r["split"]=="train"]
    test=[r for r in rows if r["split"]=="test"]
    model=SurfaceModel(train)
    entities={f["E"] for r in rows for f in r["anchor_facts"]}
    entities.update(f["V"] for r in rows for f in r["anchor_facts"] if f["U"] is None)
    outcomes=defaultdict(list)
    types=defaultdict(list)
    for gid,group in itertools.groupby(sorted(test,key=lambda r:r["group_id"]),lambda r:r["group_id"]):
        pair={r["relation_label"]:r for r in group}
        p,n=pair["equivalent"],pair["non_equivalent"]
        anchor=p["anchor_text"]
        def style(row,template):
            return render([Fact(**f) for f in row["fact_schema"]],template,reverse=True)
        original=model.score(p["query_text"])-model.score(n["query_text"])
        types[p["category"]].append(original)
        outcomes["claim_only"].append(original)
        outcomes["entity_number_set"].append(set_score(anchor,p["query_text"],entities)-set_score(anchor,n["query_text"],entities))
        outcomes["normalized_quantity_set"].append(quantity_set_score(anchor,p["query_text"])-quantity_set_score(anchor,n["query_text"]))
        outcomes["unseen_template"].append(model.score(style(p,"holdout"))-model.score(style(n,"holdout")))
        for first,second in [("record","ledger"),("ledger","record"),("record","holdout"),("holdout","record")]:
            outcomes[first+"_vs_"+second].append(model.score(style(p,first))-model.score(style(n,second)))
    all_issuers={code for r in rows for code in r["company_ids"]}
    summary.update(rows=len(rows),groups=len(rows)//2,issuers=len(all_issuers),
                   group_splits=dict(Counter(r["split"] for r in rows if r["relation_label"]=="equivalent")),
                   categories=dict(Counter(r["category"] for r in rows if r["relation_label"]=="equivalent")),
                   controls={k:paired(v) for k,v in outcomes.items()},
                   claim_only_row_accuracy=sum((model.score(r["query_text"])>0)==(r["relation_label"]=="equivalent") for r in test)/len(test),
                   claim_only_by_category={k:paired(v) for k,v in types.items()},
                   natural=natural(all_issuers),
                   surface_by_label={l:dict(mean_chars=sum(map(len,t))/len(t),mean_numbers=sum(len(re.findall(r"\d+",v)) for v in t)/len(t),
                       mean_punctuation=sum(len(re.findall(r"[，；：。]",v)) for v in t)/len(t)) for l in ("equivalent","non_equivalent")
                       for t in [[r["query_text"] for r in rows if r["relation_label"]==l]]})
    write_json(OUT/"pilot_audit.json",summary)
    print(json.dumps(summary,ensure_ascii=False))

if __name__=="__main__":
    checks()
