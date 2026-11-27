import ast
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from finfact_lab.checks import canonical, paired, verify
from finfact_lab.schema import Fact, available_at, quantity
from finfact_lab.sources import PILOT, saved_rows

@pytest.mark.parametrize(("source","expected","unit"),[
    ("-1.025万元","-10250","元"),("0.00000001亿元","1","元"),("10％","0.1","比例"),
    ("0.00001万股","0.1","股"),("1,234元/股","1234","元/股"),("0000股","0","股"),
    ("123456789012345678901234567890.12345万元","1234567890123456789012345678901234.5","元")])
def test_exact_quantity(source,expected,unit):
    assert quantity(source)==(Decimal(expected),unit)

@pytest.mark.parametrize("source",["约2万元","1.2至1.3亿元","1,23股","N/A","NaN元","1美元","1万","30个百分点"])
def test_reject_ambiguous(source):
    with pytest.raises(ValueError):
        quantity(source)

def test_point_in_time():
    now=datetime(2020,1,1,tzinfo=UTC)
    assert available_at(now,now)
    assert not available_at(now+timedelta(seconds=1),now)
    assert not available_at(None,now)
    with pytest.raises(ValueError):
        available_at(now,now.replace(tzinfo=None))

def test_pair_scoring():
    assert paired([3,-1,0,0])==dict(win=1,loss=1,tie=2,n=4,accuracy_half_tie=.5)

def test_equivalence_respects_scope_and_units():
    a=Fact.measured("甲","2019","营收","1亿元","合并")
    b=Fact.measured("甲","2019","营收","10000万元","合并")
    assert canonical([a.as_dict()])==canonical([b.as_dict()])
    assert canonical([a.as_dict()])!=canonical([dict(b.as_dict(),C="母公司")])

def test_pilot_semantics_and_family_integrity():
    rows=saved_rows()
    assert len({r["sample_id"] for r in rows})==len(rows)
    groups=defaultdict(list)
    for r in rows:
        groups[r["group_id"]].append(r)
    assert 200<=len(groups)<=400
    assert {p[0]["category"] for p in groups.values()}=={"numerical","entity","attribute","temporal","compositional"}
    for pair in groups.values():
        p,n=sorted(pair,key=lambda r:r["relation_label"])
        assert p["relation_label"]=="equivalent" and n["relation_label"]=="non_equivalent"
        assert (p["origin_type"],n["origin_type"])==("source_rewrite","synthetic_counterfactual")
        assert p["split"]==n["split"] and p["anchor_text"]==n["anchor_text"]
        assert p["query_text"]!=n["query_text"]
        assert canonical(p["fact_schema"])==canonical(p["anchor_facts"])
        assert canonical(n["fact_schema"])!=canonical(n["anchor_facts"])
        if p["category"]!="numerical":
            assert Counter(f["raw"] for f in p["fact_schema"])==Counter(f["raw"] for f in n["fact_schema"])
        if p["category"]=="entity":
            assert [f["E"] for f in p["fact_schema"]]==[f["E"] for f in n["fact_schema"]]
            assert len(p["sources"])==2
        if p["category"]=="temporal":
            assert len({f["T"] for f in p["fact_schema"]})==2

def test_evidence_roundtrip_and_leakage():
    result=verify(saved_rows())
    assert result["unique_source_spans"]>200
    assert not result["cross_split_keys"] and not result["cross_split_near_docfee"]

def test_detector_rejects_cross_split_variants():
    row=saved_rows()[0]
    with pytest.raises(ValueError):
        verify([row,dict(row,split="other")])

def test_detector_rejects_broken_offset():
    row=saved_rows()[0]
    bad=dict(row,sources=[dict(row["sources"][0],evidence_span=[0,1])])
    with pytest.raises(ValueError,match="Invalid evidence"):
        verify([bad])

def test_natural_controls_have_unseen_companies_and_different_periods():
    issuers={c for r in saved_rows() for c in r["company_ids"]}
    data=PILOT.with_name("natural_control.jsonl").read_text(encoding="utf-8").splitlines()
    assert data
    for line in data:
        r=json.loads(line)
        assert r["company_id"] not in issuers and r["query_year"]!=r["other_year"]
        assert len(set(r["row_ids"]))==2 and all(r["pages"])

def test_notebook_static_only():
    nb=json.loads(Path("notebooks/gpu_smoke_test.ipynb").read_bytes())
    assert nb["nbformat"]==4 and "需授权后运行" in "".join(nb["cells"][0]["source"])
    for cell in nb["cells"]:
        if cell["cell_type"]=="code":
            assert cell["execution_count"] is None and cell["outputs"]==[]
            ast.parse("".join(cell["source"]))
