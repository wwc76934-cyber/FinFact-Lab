from collections import Counter
import json
from pathlib import Path

import pytest

from finfact_lab.baselines import Lexical, extract, feature_score, structure_score
from finfact_lab.benchmark import EPS, common_pairs, metrics, pairs, score_row
from finfact_lab.same_year import build, swap_value
from finfact_lab.sources import saved_rows


def test_text_rules_preserve_period_and_ignore_order():
    anchor = "2021年甲公司的营业收入为1亿元；2022年甲公司的营业收入为2亿元。"
    pos = "甲公司（2022年），营业收入：20000万元；甲公司（2021年），营业收入：10000万元。"
    neg = "甲公司（2022年），营业收入：10000万元；甲公司（2021年），营业收入：20000万元。"
    assert structure_score(anchor, pos) == 1
    assert structure_score(anchor, neg) == 0
    assert feature_score(anchor, pos) == feature_score(anchor, neg)
    assert not extract("截至年末，详见第三页。")
    assert structure_score("", "") == 0


def test_bm25_uses_frozen_corpus_and_hybrid_stays_bounded():
    model = Lexical(["营收增长", "营业收入"])
    assert model.cosine("XYZ", "XYZ") == 0
    assert model.bm25("XYZ", "XYZ") == 0
    assert 0 < model.hybrid("营业收入", "营业收入") <= 1


def test_tie_boundary_and_common_sample():
    selection = common_pairs(pairs(saved_rows(), "test"))
    assert sorted(Counter(p["category"] for p, _ in selection).values()) == [3]*5
    p = selection[0][0]
    results = [score_row("test", p, s, 0.) for s in (EPS/2, EPS, -EPS)]
    assert metrics(results)["accuracy_half_tie"] == .5
    assert metrics(results)["strict_win"] == pytest.approx(1/3)


def test_same_year_swap_preserves_every_character_and_origin():
    groups, _ = build(saved_rows())
    assert groups
    assert len(groups) == len({a["code"] for a, _ in groups})
    for a, b in groups:
        assert (a["year"], a["code"], a["unit"]) == (b["year"], b["code"], b["unit"])
        assert a["metric"] != b["metric"]
        original = a["answer"] + b["answer"]
        changed = swap_value(a, b["raw"]) + swap_value(b, a["raw"])
        assert original != changed and Counter(original) == Counter(changed)


def test_nearly_identical_source_answers_merge_before_render(monkeypatch):
    from finfact_lab import build as builder

    monkeypatch.setattr(builder, "documents", lambda: ())
    seeds = []
    original = "甲公司的年度收入以人民币元计量，其中投资活动的现金流入总额按合并报表统一披露"
    for issuer, suffix in (("甲", "。"), ("乙", "！"), ("丙", "独立")):
        text = original + suffix if issuer != "丙" else "本期计划发行债券及到期期限的说明"
        ref = dict(field="答案", source_doc_id=issuer, text_sha256=issuer, evidence_text=text)
        seeds.append(builder.Seed("attribute", issuer, [ref], [], []))
    groups = builder.split_components(seeds)
    assert groups["甲"] == groups["乙"] != groups["丙"]


def test_audit_quantiles_follow_discrete_order_statistics():
    audit = pytest.importorskip("finfact_lab.audit")
    assert audit.distribution([8, 0, 6, 2, 4]) == {"0": 0, "0.25": 2, "0.5": 4, "0.75": 6, "0.95": 8, "1": 8}


def test_archived_checks_match_current_code_without_rewriting_snapshot(monkeypatch):
    from finfact_lab import checks

    result = {}
    monkeypatch.setattr(checks, "write", lambda path, text: None)
    monkeypatch.setattr(checks, "write_json", lambda path, data: result.update(data))
    checks.checks()
    assert result == json.loads(Path("reports/phase0/pilot_audit.json").read_bytes())
