"""Unit tests for B03-PIT (src/finfact_lab/p1_rules.py)."""
from finfact_lab.p1_rules import DocItem, Query, check_visibility, classify_relation, extract_fact, resolve_pit


SAMPLE_D1_KB = DocItem(
    doc_id="d1_kb",
    doc_title="2025年年度业绩快报公告",
    publish_time="2026-02-27T00:00:00+08:00",
    publish_time_precision="date_Asia/Shanghai",
    text=(
        "证券代码：920263 证券简称：中航泰达\n"
        "2025年年度业绩快报公告\n"
        "一、主要财务数据和指标\n"
        "单位：元\n"
        "项目\n本报告期\n上年同期\n变动比例%\n"
        "营业收入\n317,701,315.48\n336,382,045.20\n-5.55%\n"
        "归属于上市公司股东的净利润\n19,064,098.63\n53,807,508.85\n-64.57%\n"
    ),
)

SAMPLE_D2_KB_REV = DocItem(
    doc_id="d2_kb_rev",
    doc_title="2025年年度业绩快报修正公告",
    publish_time="2026-04-29T00:00:00+08:00",
    publish_time_precision="date_Asia/Shanghai",
    text=(
        "证券代码：920263 证券简称：中航泰达\n"
        "2025年年度业绩快报修正公告\n"
        "一、修正前后的主要财务数据和指标\n"
        "单位：元\n"
        "项目\n本报告期\n上年同期\n"
        "修正前\n修正后\n修正比例%\n"
        "营业收入\n317,701,315.48\n314,562,346.76\n-0.99%\n336,382,045.20\n-6.49%\n"
        "归属于上市公司股东的净利润\n19,064,098.63\n-4,064,000.75\n-121.32%\n53,807,508.85\n-107.55%\n"
    ),
)

SAMPLE_D1_AR24 = DocItem(
    doc_id="d1_ar24",
    doc_title="2024年年度报告",
    publish_time="2025-04-25T00:00:00+08:00",
    publish_time_precision="date_Asia/Shanghai",
    text=(
        "第二节 公司简介和主要财务指标\n单位：元 币种：人民币\n"
        "主要会计数据\n2024年\n2023年\n本年比上年增减(%)\n2022年\n"
        "营业收入\n100,000,000.00\n90,000,000.00\n11.11%\n80,000,000.00\n"
        "归属于上市公司股东的净利润\n12,000,000.00\n10,000,000.00\n20.00%\n9,000,000.00\n"
    ),
)

SAMPLE_D2_AR25_RESTATED = DocItem(
    doc_id="d2_ar25",
    doc_title="2025年年度报告",
    publish_time="2026-04-30T00:00:00+08:00",
    publish_time_precision="date_Asia/Shanghai",
    text=(
        "第二节 公司简介和主要财务指标\n单位：元 币种：人民币\n"
        "主要会计数据\n2025年\n2024年\n本年比上年增减(%)\n2023年\n"
        "调整前\n调整后\n调整后\n"
        "营业收入\n110,000,000.00\n100,000,000.00\n100,000,000.00\n10.00%\n90,000,000.00\n"
        "归属于上市公司股东的净利润\n15,000,000.00\n12,000,000.00\n9,500,000.00\n57.89%\n10,000,000.00\n"
    ),
)


def test_time_ambiguity_mandatory_abstain():
    assert check_visibility(SAMPLE_D1_KB, "2026-02-27T15:00:00+08:00") == "time_ambiguity"
    q_same_day = Query("中航泰达", "归母净利润", "2025", "consolidated", "2026-04-29T12:00:00+08:00")
    dec = resolve_pit(q_same_day, [SAMPLE_D1_KB, SAMPLE_D2_KB_REV], mode="strict")
    assert dec.status == "abstain"
    assert dec.reason == "time_ambiguity"


def test_pit_pre_and_post_order_invariant_explicit():
    q_pre = Query("中航泰达", "归母净利润", "2025", "consolidated", "2026-03-15T12:00:00+08:00")
    q_post = Query("中航泰达", "归母净利润", "2025", "consolidated", "2026-05-10T12:00:00+08:00")

    for order in ([SAMPLE_D1_KB, SAMPLE_D2_KB_REV], [SAMPLE_D2_KB_REV, SAMPLE_D1_KB]):
        d_pre = resolve_pit(q_pre, order, mode="strict")
        assert d_pre.status == "selected"
        assert d_pre.selected_doc_id == "d1_kb"
        assert d_pre.value == "CNY 19064098.63"

        d_post = resolve_pit(q_post, order, mode="strict")
        assert d_post.status == "selected"
        assert d_post.selected_doc_id == "d2_kb_rev"
        assert d_post.value == "CNY -4064000.75"


def test_implicit_restatement_strict_abstains_and_restated_mode_resolves():
    q_post = Query("测试公司", "归母净利润", "2024", "consolidated", "2026-05-15T12:00:00+08:00")
    # Strict mode must abstain because 2025年年度报告 has no explicit correction title/body cue
    dec_strict = resolve_pit(q_post, [SAMPLE_D1_AR24, SAMPLE_D2_AR25_RESTATED], mode="strict")
    assert dec_strict.status == "abstain"
    assert dec_strict.reason == "implicit_conflict_without_supersedes_cue"

    # Restated ablation mode recognizes explicit 调整前/调整后 header
    dec_restated = resolve_pit(q_post, [SAMPLE_D1_AR24, SAMPLE_D2_AR25_RESTATED], mode="restated")
    assert dec_restated.status == "selected"
    assert dec_restated.selected_doc_id == "d2_ar25"
    assert dec_restated.value == "CNY 9500000.00"


def test_equivalent_and_distinct_relations():
    # Unchanged metric (营业收入 100M == 100M) -> Equivalent
    q_eq = Query("测试公司", "营收", "2024", "consolidated")
    rel_eq = classify_relation(q_eq, SAMPLE_D1_AR24, SAMPLE_D2_AR25_RESTATED, mode="strict")
    assert rel_eq.label == "Equivalent"

    # FY2025 exists only in AR25, not in AR24 -> Distinct
    q_dist = Query("测试公司", "营收", "2025", "consolidated")
    rel_dist = classify_relation(q_dist, SAMPLE_D1_AR24, SAMPLE_D2_AR25_RESTATED, mode="strict")
    assert rel_dist.label == "Distinct"


def test_text_corruption_and_currency_abstain():
    bad_doc = DocItem("bad", "2025年业绩", "2026-03-30T18:00:00+08:00", "minute_Asia/Hong_Kong", "ܩ˜છٰ Ϟࠢ ʮ̡ €׵කਟ໊ ࢥൗ̅ ϓͭٙ Ϟࠢ ʮ̡ €ٰ ΅˾໮j1723 收益 100")
    f, err = extract_fact(bad_doc, "营收", 2025)
    assert f is None and err == "text_corruption_detected"
