"""B03-PIT: Deterministic Point-in-Time & Supersedes rule baseline for FinFact-Lab P1.

Strictly implements frozen protocol v1 (reports/phase1/p1/protocol.md §4):
- Uses ONLY standardized query + visible document metadata (title, publish_time,
  publish_time_precision) + full-page/long-section text.
- Zero access to truth labels, layer tags, version roles (v1/v2), or future filings.
- Enforces mandatory abstention on:
  1. time_ambiguity (date-only publish_time == as_of_time date, or same-day date-only tie)
  2. text_corruption_detected / no_target_fact_extracted / ambiguous_multi_value_in_page
  3. unverified_or_mixed_currency_unit / unresolved_interval_comparison
  4. implicit_conflict_without_supersedes_cue (in strict mode)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import re
import unicodedata

import opencc

VERSION = "B03-PIT/1.0.0"
CHINA_TZ = timezone(timedelta(hours=8))

WIDTH = str.maketrans("０１２３４５６７８９，．－＋−（）～╱", "0123456789,.-+-()~/")
CN_DIGITS = str.maketrans("〇零一二三四五六七八九", "00123456789")

UNITS = {
    "元": 1,
    "港元": 1,
    "美元": 1,
    "千元": 1_000,
    "仟元": 1_000,
    "千港元": 1_000,
    "千美元": 1_000,
    "万元": 10_000,
    "万港元": 10_000,
    "百万": 1_000_000,
    "百万元": 1_000_000,
    "百万港元": 1_000_000,
    "百万美元": 1_000_000,
    "亿元": 100_000_000,
    "亿港元": 100_000_000,
}

ALIASES = {
    "营收": (
        "合并营业总收入", "合并营业收入", "营业总收入", "营业收入", "营业额",
        "来自客户合约之收入", "来自客户合约的收入", "持续经营业务收益", "持续经营收益",
        "收入", "收益", "营收",
    ),
    "销售成本": ("销售及服务成本", "销售成本", "营业成本", "销售开支"),
    "毛利": ("毛利/(毛损)", "毛利/（毛损）", "毛利", "毛利润"),
    "营业利润": ("营业利润", "经营利润", "经营溢利", "经营亏损", "经营溢利/(亏损)", "经营(亏损)/溢利", "经营收入", "营运亏损", "营运(亏损)/溢利"),
    "税前利润": (
        "持续经营业务除所得税前亏损", "持续经营业务除所得税前溢利",
        "持续经营业务除税前溢利", "持续经营业务除税前亏损",
        "除所得税前溢利", "除所得税前亏损", "除所得税前溢利/(亏损)", "除所得税前(亏损)/溢利",
        "除税前溢利", "除税前亏损", "除税前溢利/(亏损)", "除税前(亏损)/溢利",
        "税前亏损", "税前溢利", "利润总额", "税前利润", "除税前利润",
    ),
    "所得税": ("所得税开支", "所得税(开支)/抵免", "所得税抵免/(开支)", "税项开支", "所得税费用"),
    "净利润": (
        "持续经营业务年内溢利", "持续经营业务年内亏损", "持续经营业务之除税后溢利",
        "年内溢利/(亏损)", "年内(亏损)/溢利", "年度溢利/(亏损)", "年度(亏损)/溢利",
        "期内溢利/(亏损)", "期内(亏损)/溢利", "净溢利", "净亏损", "亏损净额",
        "年内溢利", "年内亏损", "年度溢利", "年度亏损", "本年溢利", "本年度溢利",
        "年度利润", "期内溢利", "净利润",
    ),
    "归母净利润": (
        "归属于上市公司股东的净利润", "归属于母公司股东的净利润", "归属于母公司所有者的净利润",
        "本公司拥有人应占年内溢利/(亏损)", "本公司拥有人应占年内(亏损)/溢利",
        "本公司拥有人应占溢利/(亏损)", "本公司拥有人应占(亏损)/溢利",
        "本公司权益持有人应占溢利/(亏损)", "本公司权益持有人应占(亏损)/溢利",
        "本公司拥有人应占年内溢利", "本公司拥有人应占年内亏损",
        "本公司拥有人应占溢利", "本公司拥有人应占亏损", "本公司拥有人应占净亏损",
        "本公司权益持有人应占溢利", "本公司权益持有人应占亏损",
        "母公司拥有人应占亏损净额", "母公司拥有人应占纯利",
        "归属于本公司拥有人之溢利", "归属于本公司拥有人溢利",
        "归属于本公司股东的净利润", "归母净利润", "归母利润",
    ),
    "扣非归母净利润": (
        "归属于上市公司股东的扣除非经常性损益的净利润",
        "归属于母公司所有者的扣除非经常性损益的净利润",
        "归属于母公司股东的扣除非经常性损益的净利润",
        "扣非归母净利润",
    ),
    "经营现金流量净额": (
        "经营活动产生的现金流量净额", "经营活动现金流量净额", "经营活动现金净流量",
    ),
    "总资产": ("资产总计", "总资产", "资产总额"),
    "净资产": ("归属于上市公司股东的所有者权益", "归属于母公司所有者权益合计", "归属于上市公司股东的净资产", "净资产"),
}

EXPLICIT_TITLE_CUES = re.compile(
    r"更正|修正|修订|补充|更新|澄清|差错更正"
)
EXPLICIT_BODY_CUES = re.compile(
    r"(?:修正前.{0,40}修正后|更正前.{0,40}更正后|经修订预期|并非先前|较先前公告|现对.{0,20}作出更正)"
)
RESTATEMENT_CUES = re.compile(r"经重列|经重述|重列|重述后|调整后")

NUM_CORE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
AMT_TOKEN = re.compile(rf"^(?P<num>(?:[+-]?{NUM_CORE}|\({NUM_CORE}\)))$")
PCT_TOKEN = re.compile(r"^[+-]?\d+(?:\.\d+)?[%％]$|^-$|^—$|^–$|^不适用$")
RAW_YEAR = r"(?:20[12]\d|二[〇零][一二][〇零一二三四五六七八九])"
YEAR_PAT = re.compile(rf"(?<!\d)({RAW_YEAR})(?:年(?:度)?)?(?!\d)")


@lru_cache(maxsize=1)
def _converter() -> opencc.OpenCC:
    return opencc.OpenCC("t2s.json")


def normalize(text: str) -> str:
    return _converter().convert(unicodedata.normalize("NFC", text).translate(WIDTH))


def _year_to_int(s: str) -> int:
    return int(s.translate(CN_DIGITS))


def _parse_dt(iso_str: str) -> datetime:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CHINA_TZ)
    return dt


def _parse_target_year(period: str) -> int:
    m = re.search(r"(20\d{2})", period)
    if not m:
        raise ValueError(f"Cannot parse year from effective_period={period!r}")
    return int(m.group(1))


def detect_text_corruption(text: str) -> bool:
    """Detect garbled custom-font PDF extraction (e.g., private-use or anomalous CJK/Greek noise)."""
    if not text or len(text.strip()) < 30:
        return True
    non_ws = [ch for ch in text if not ch.isspace()]
    if not non_ws:
        return True
    bad = 0
    for ch in non_ws:
        cp = ord(ch)
        # Replacement char, Private Use Area, unusual Greek/Cyrillic/Coptic/Spacing modifiers in CN financial text
        if cp == 0xFFFD or (0xE000 <= cp <= 0xF8FF) or (0x0370 <= cp <= 0x052F) or (0x2E80 <= cp <= 0x2FDF):
            bad += 1
    return (bad / len(non_ws)) > 0.03


def detect_currency_and_unit(norm_text: str) -> tuple[str | None, int | None, str]:
    """Detect shared document currency and monetary unit multiplier on the primary statement page(s)."""
    # Split by [PAGE ...] markers; scan pages in order and stop at the first page carrying an explicit table unit
    pages = [p.strip() for p in re.split(r"\n?\[PAGE \d+/\d+\]\n?", norm_text) if p.strip()]
    if not pages:
        pages = [norm_text]

    primary = pages[0]
    unit_hits = []
    chosen_page = primary
    for pg in pages[:2]:
        head = pg[:2200]
        hits = []
        for m in re.finditer(
            r"(?:金额单位为?|单位|币种)[：:\s]*(?:人民币|CNY|RMB|港元|港币|HKD|美元|USD)?\s*"
            r"(百万元|亿元|万元|千元|仟元|千港元|百万港元|亿港元|万港元|千美元|百万美元|港元|美元|元)",
            head,
            re.I,
        ):
            hits.append(m.group(1))
        for line in head.splitlines():
            compact = re.sub(r"\s+", "", line)
            m = re.fullmatch(
                r"(?:人民币|CNY|RMB)?(百万元|亿元|万元|千元|仟元|千港元|百万港元|亿港元|千美元|百万美元)(?:人民币|CNY|RMB)?",
                compact,
                re.I,
            )
            if m:
                hits.append(m.group(1))
        if not hits:
            inline_u = re.findall(r"(?:营业收入|净利润|总资产)\s*\((元|万元|千元|亿元)\)", re.sub(r"\s+", "", pg))
            if inline_u:
                hits.extend(inline_u)
        if hits:
            unit_hits = hits
            chosen_page = pg
            break

    head = chosen_page[:2200]
    currencies = set()
    if re.search(r"人民币|CNY|RMB", head, re.I):
        currencies.add("CNY")
    if re.search(r"港元|港币|HKD|HK\$", head, re.I):
        currencies.add("HKD")
    if re.search(r"美元|USD|US\$", head, re.I):
        currencies.add("USD")

    if unit_hits:
        u = unit_hits[0]
        if "港元" in u:
            currency = "HKD"
        elif "美元" in u:
            currency = "USD"
        elif "CNY" in currencies and len(currencies) == 1:
            currency = "CNY"
        elif len(currencies) == 1:
            currency = next(iter(currencies))
        elif "人民币" in head[:1000] and ("港元" not in u and "美元" not in u):
            currency = "CNY"
        else:
            if not currencies and re.search(r"证券代码|公告编号|年度报告|业绩快报|营业收入", chosen_page[:1500]):
                currency = "CNY"
            else:
                return None, None, "unverified_or_mixed_currency_unit"
        mults = {UNITS[x] for x in unit_hits if x in UNITS}
        if len(mults) > 1:
            return None, None, "unverified_or_mixed_currency_unit"
        return currency, UNITS[u], ""

    # Prose-only fallback (e.g. HKEX profit warnings stating 约5.9百万港元 / 人民币10.9百万元)
    if len(currencies) == 1:
        return next(iter(currencies)), None, ""
    if not currencies and re.search(r"证券代码|公告编号", primary[:1500]):
        return "CNY", None, ""
    return None, None, "unverified_or_mixed_currency_unit"


@dataclass
class Query:
    issuer: str
    metric: str
    effective_period: str
    consolidation_scope: str = "consolidated"
    as_of_time: str = ""


@dataclass
class DocItem:
    doc_id: str
    doc_title: str
    publish_time: str
    publish_time_precision: str
    text: str


@dataclass
class FactExtract:
    value: Decimal | None = None
    interval: tuple[Decimal, Decimal] | None = None
    currency: str | None = None
    unit_mult: int | None = None
    role: str = "standard"  # standard | after_correction | restated | forecast_range | forecast_point
    span: str = ""
    restated_cue: bool = False
    explicit_supersedes_cue: bool = False


@dataclass
class PITDecision:
    selected_doc_id: str | None
    status: str  # selected | abstain
    reason: str
    mode: str
    visible_doc_ids: list[str] = field(default_factory=list)
    extracted: dict = field(default_factory=dict)
    value: str | None = None


@dataclass
class RelationDecision:
    label: str  # Supersedes | Equivalent | Distinct | Uncertain
    status: str  # decided | abstain
    reason: str
    mode: str
    doc_a_value: str | None = None
    doc_b_value: str | None = None


def check_visibility(doc: DocItem, as_of_time: str) -> str:
    """Return 'visible', 'future', or 'time_ambiguity'."""
    as_of_dt = _parse_dt(as_of_time).astimezone(CHINA_TZ)
    pub_dt = _parse_dt(doc.publish_time).astimezone(CHINA_TZ)
    if doc.publish_time_precision.startswith("date_"):
        if pub_dt.date() < as_of_dt.date():
            return "visible"
        if pub_dt.date() > as_of_dt.date():
            return "future"
        return "time_ambiguity"
    # minute / second precision
    return "visible" if pub_dt <= as_of_dt else "future"


def _parse_amount(tok: str, mult: int) -> Decimal:
    raw = tok.replace(",", "").strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = "-" + raw[1:-1]
    return Decimal(raw) * Decimal(mult)


def _metric_matches(label_compact: str, target_metric: str) -> bool:
    aliases = ALIASES.get(target_metric, (target_metric,))
    # Strip leading numbering or trailing note markers / units
    clean = re.sub(r"^[（(]?[一二三四五六七八九十\d]+[）).、]?", "", label_compact)
    clean = re.sub(r"[（(](?:元|千元|万元|百万元|亿元|千港元|百万港元|附注[\d\w]*|注[\d\w]*)[）)]$", "", clean)
    for a in sorted(aliases, key=len, reverse=True):
        if clean == a:
            return True
    return False


def _detect_doc_base_year(norm_title: str, norm_text: str) -> int | None:
    m = YEAR_PAT.search(norm_title)
    if m:
        return _year_to_int(m.group(1))
    m = re.search(r"截至\s*(" + RAW_YEAR + r")\s*年", norm_text[:1000])
    if m:
        return _year_to_int(m.group(1))
    m = re.search(r"(" + RAW_YEAR + r")\s*年(?:度)?(?:年度报告|业绩快报|业绩预告|财务报表)", norm_text[:1000])
    if m:
        return _year_to_int(m.group(1))
    return None


def _has_explicit_supersedes_cue(norm_title: str, norm_text: str) -> bool:
    if EXPLICIT_TITLE_CUES.search(norm_title):
        return True
    if EXPLICIT_BODY_CUES.search(norm_text[:2500]):
        return True
    return False


def _extract_from_prose(norm_text: str, target_metric: str, target_year: int, currency_hint: str | None) -> tuple[FactExtract | None, str]:
    """Extract forecast/update point or range from prose announcements (e.g., HKEX profit warning updates)."""
    # Verify target year appears in period context
    years_in_doc = {_year_to_int(m.group(1)) for m in YEAR_PAT.finditer(norm_text[:2000])}
    if target_year not in years_in_doc:
        return None, "no_target_fact_extracted"

    # Only applies to profit/loss metrics in prose profit warnings/updates
    if target_metric not in ("归母净利润", "净利润", "税前利润"):
        return None, "no_target_fact_extracted"

    # Join PDF line wraps inside prose so multi-line sentences stay intact, then split on Chinese period
    flat = re.sub(r"\s+", "", norm_text)
    clauses = flat.split("。")
    candidates = []
    for cl in clauses:
        if not re.search(r"预期|预计|录得|经修订", cl):
            continue
        # Remove prior-announcement / prior-year comparative tails so we extract the CURRENT asserted figure
        main_part = re.split(r"而并非先前|而非先前|取代先前|相较于上期间|与该公告所披露|较截至20|而截至20", cl)[0]
        if target_metric == "归母净利润" and not re.search(r"拥有人应占|股东应占|归属于|权益持有人", main_part):
            if not re.search(r"亏损净额|纯利|净亏损|净利润", main_part):
                continue
        # Check for range: 介乎约人民币10.9百万元至15.9百万元 / 约14.0百万港元至16.0百万港元 / 约人民币18.0百万元至人民币26.0百万元的净溢利
        m_rng = re.search(
            r"(亏损净额|净亏损|亏损|净溢利|溢利|盈利|净利润)[^。；，]{0,20}?(?:介乎|为|约|达)?"
            r"(?:约)?(?:人民币|港元|港币|美元)?([+-]?" + NUM_CORE + r")"
            r"(百万元|百万港元|亿元|万元|千元|百万美元|元|港元)?(?:至|~|到)"
            r"(?:约)?(?:人民币|港元|港币|美元)?([+-]?" + NUM_CORE + r")"
            r"(百万元|百万港元|亿元|万元|千元|百万美元|元|港元)?",
            main_part,
        )
        if not m_rng:
            # Also handle modifier-before-metric order: 录得约人民币18.0百万元至人民币26.0百万元的净溢利
            m_rng2 = re.search(
                r"(?:录得|为|介乎)(?:约)?(?:人民币|港元|港币|美元)?([+-]?" + NUM_CORE + r")"
                r"(百万元|百万港元|亿元|万元|千元|百万美元|元|港元)?(?:至|~|到)"
                r"(?:约)?(?:人民币|港元|港币|美元)?([+-]?" + NUM_CORE + r")"
                r"(百万元|百万港元|亿元|万元|千元|百万美元|元|港元)?的?(亏损净额|净亏损|亏损|净溢利|溢利|盈利|净利润)",
                main_part,
            )
            if m_rng2:
                n1, u1, n2, u2, sign_word = m_rng2.groups()
                m_rng_tuple = (sign_word, n1, u1, n2, u2, m_rng2.group(0))
            else:
                m_rng_tuple = None
        else:
            m_rng_tuple = (*m_rng.groups(), m_rng.group(0))

        if m_rng_tuple:
            sign_word, n1, u1, n2, u2, span_txt = m_rng_tuple
            u = u2 or u1
            if not u or u not in UNITS:
                continue
            cur = "HKD" if "港元" in u else ("USD" if "美元" in u else (currency_hint or "CNY"))
            v1 = Decimal(n1.replace(",", "")) * Decimal(UNITS[u])
            v2 = Decimal(n2.replace(",", "")) * Decimal(UNITS[u])
            if "亏损" in sign_word:
                v1, v2 = -abs(v1), -abs(v2)
            lo, hi = (v1, v2) if v1 <= v2 else (v2, v1)
            candidates.append(
                FactExtract(
                    interval=(lo, hi), currency=cur, unit_mult=UNITS[u],
                    role="forecast_range", span=span_txt,
                )
            )
            continue

        # Check for single point: 录得本公司拥有人应占亏损约5.9百万港元 / 溢利约1.8百万港元
        m_pt = re.search(
            r"(亏损净额|净亏损|亏损|净溢利|溢利|盈利|净利润)[^。；，]{0,12}?(?:约|为|达)?"
            r"(?:人民币|港元|港币|美元)?([+-]?" + NUM_CORE + r")"
            r"(百万元|百万港元|亿元|万元|千元|百万美元|元|港元)",
            main_part,
        )
        if m_pt:
            sign_word, n1, u1 = m_pt.groups()
            if u1 not in UNITS:
                continue
            cur = "HKD" if "港元" in u1 else ("USD" if "美元" in u1 else (currency_hint or "CNY"))
            v1 = Decimal(n1.replace(",", "")) * Decimal(UNITS[u1])
            if "亏损" in sign_word:
                v1 = -abs(v1)
            candidates.append(
                FactExtract(
                    value=v1, currency=cur, unit_mult=UNITS[u1],
                    role="forecast_point", span=m_pt.group(0),
                )
            )

    if len(candidates) == 1:
        return candidates[0], ""
    if len(candidates) > 1:
        # Prefer the clause explicitly containing "经修订" or "目前预期"
        revised = [c for c in candidates if re.search(r"经修订|目前", c.span)]
        if len(revised) == 1:
            return revised[0], ""
        # If all extracted values agree, return first
        vals = {(c.value, c.interval) for c in candidates}
        if len(vals) == 1:
            return candidates[0], ""
        return None, "ambiguous_multi_value_in_page"
    return None, "no_target_fact_extracted"


def _parse_table_columns(lines: list[str], base_year: int | None) -> list[dict]:
    """Detect column schema from table header lines in full-page PyMuPDF text.

    Returns a list of column descriptors: [{'year': int, 'role': str, 'restated': bool}, ...]
    """
    head_block = "\n".join(lines[:45])
    # Case 1: CNINFO 业绩快报修正 table (修正前 / 修正后 / 修正比例% / 上年同期)
    if "修正前" in head_block and "修正后" in head_block and base_year is not None:
        cols = [
            {"year": base_year, "role": "before_correction", "restated": False},
            {"year": base_year, "role": "after_correction", "restated": False},
        ]
        if "上年同期" in head_block:
            cols.append({"year": base_year - 1, "role": "standard", "restated": False})
        return cols

    # Case 2: CNINFO 前期会计差错更正 table (更正前 / 更正金额 or 调整金额 / 更正后)
    if "更正前" in head_block and "更正后" in head_block and base_year is not None:
        has_delta = bool(re.search(r"更正金额|调整金额|差异|变动金额", head_block))
        cols = [{"year": base_year, "role": "before_correction", "restated": False}]
        if has_delta:
            cols.append({"year": base_year, "role": "delta", "restated": False})
        cols.append({"year": base_year, "role": "after_correction", "restated": False})
        return cols

    # Case 3: CNINFO 业绩快报 original (本报告期 / 上年同期, without 修正前/修正后)
    if "本报告期" in head_block and "上年同期" in head_block and base_year is not None and "调整前" not in head_block:
        return [
            {"year": base_year, "role": "standard", "restated": False},
            {"year": base_year - 1, "role": "standard", "restated": False},
        ]

    # Case 4: CNINFO 年报 主要会计数据和财务指标 with 调整前 / 调整后
    # Scan header lines for explicit years like 2025年, 2024年, 2023年
    yr_seq = []
    for ln in lines[:40]:
        c = re.sub(r"\s+", "", ln)
        if any(bad in c for bad in ("注", "单位", "合并", "截至", "目录", "报告", "公司", "公告")):
            # Allow pure year lines or short header lines
            if len(c) > 18:
                continue
        for m in re.finditer(r"(20[12]\d|二[〇零][一二][〇零一二三四五六七八九])年?(?:\(经重列\)|\(重列\)|\(经重述\)|\(经审计\)|\(未经审计\))?", c):
            y = _year_to_int(m.group(1))
            if 2018 <= y <= 2027 and y not in [x["year"] for x in yr_seq]:
                is_res = bool(re.search(r"重列|重述", m.group(0)))
                yr_seq.append({"year": y, "role": "restated" if is_res else "standard", "restated": is_res})
        if len(yr_seq) >= 3:
            break

    # Check if 调整前 / 调整后 appears in header (CNINFO Annual Report restatement table)
    # Respect actual SSE (调整后 then 调整前) vs SZSE (调整前 then 调整后) column order!
    adj_tags = re.findall(r"调整前|调整后", head_block)
    if "调整前" in adj_tags and "调整后" in adj_tags and len(yr_seq) >= 2:
        # Pair the first two tags for yr[1]
        first_two = adj_tags[:2]
        cols = [{"year": yr_seq[0]["year"], "role": "standard", "restated": False}]
        for tag in first_two:
            is_after = (tag == "调整后")
            cols.append({
                "year": yr_seq[1]["year"],
                "role": "restated" if is_after else "before_restatement",
                "restated": is_after,
            })
        if len(yr_seq) >= 3:
            rest_tags = adj_tags[2:]
            if "调整前" in rest_tags and "调整后" in rest_tags:
                # Skip a middle standalone "调整后" label under "本年比上年增减" if 3 tags follow
                pair_tags = rest_tags[-2:]
                for tag in pair_tags:
                    is_after = (tag == "调整后")
                    cols.append({
                        "year": yr_seq[2]["year"],
                        "role": "restated" if is_after else "before_restatement",
                        "restated": is_after,
                    })
            else:
                cols.append({"year": yr_seq[2]["year"], "role": "standard", "restated": False})
        return cols

    # Case 5: HKEX / standard 2-year or 3-year income statement (check if a standalone "(经重列)" line follows yr[1])
    if len(yr_seq) >= 2:
        if re.search(r"\(?经重列\)?|\(?重列\)?|\(?经重述\)?", head_block):
            # In comparative statements, the comparative (older) year column is the restated one
            yr_seq[1]["restated"] = True
            yr_seq[1]["role"] = "restated"
        return yr_seq

    return []


def _heal_wrapped_lines(raw_lines: list[str]) -> list[str]:
    """Rejoin narrow-column PDF numeric wraps like '-' + '767,236,803.' + '73' and split stuck 2-decimal cells."""
    healed: list[str] = []
    i = 0
    while i < len(raw_lines):
        ln = raw_lines[i]
        # Join lone leading minus sign with next numeric line
        if ln == "-" and i + 1 < len(raw_lines) and re.match(r"^\d", raw_lines[i + 1]):
            ln = "-" + raw_lines[i + 1]
            i += 2
        else:
            i += 1
        # Join trailing decimal break like '223,266,627.' + '73' or '41,144,328.8' + '4'
        while i < len(raw_lines) and re.search(r"(?:\.\d?|\d,)$", ln) and re.fullmatch(r"\d{1,2}%?", raw_lines[i]):
            ln = ln + raw_lines[i]
            i += 1
        # Split stuck adjacent 2-decimal currency cells like '6,028,200,653.026,374,512,940.85'
        if ln.count(".") >= 2 and re.search(r"\.\d{2}[+-]?\d", ln):
            ln = re.sub(r"(\.\d{2})(?=[+-]?\d)", r"\1 ", ln)
        healed.append(ln)
    return healed


def _extract_row_amounts(tokens: list[str], has_note_col: bool, expected_cols: int) -> list[str]:
    """Extract numeric amount tokens for a table row, skipping percentages and note reference ints."""
    nums = []
    for tok in tokens:
        if PCT_TOKEN.fullmatch(tok):
            continue
        if AMT_TOKEN.fullmatch(tok):
            nums.append(tok)
    # If HKEX income statement has a 附注 column, the first token may be a bare note number (e.g. "5", "7", "10")
    if has_note_col and len(nums) == expected_cols + 1:
        first = nums[0]
        if re.fullmatch(r"\d{1,2}", first) and "," not in first and "." not in first:
            nums = nums[1:]
    return nums


def extract_fact(doc: DocItem, target_metric: str, target_year: int, target_scope: str = "consolidated") -> tuple[FactExtract | None, str]:
    """Extract target fact from a full-page or long-section document."""
    if detect_text_corruption(doc.text):
        return None, "text_corruption_detected"

    norm_title = normalize(doc.doc_title)
    norm_text = normalize(doc.text)
    explicit_cue = _has_explicit_supersedes_cue(norm_title, norm_text)

    # Scope check: reject exclusively parent-only tables when consolidated is requested
    if target_scope == "consolidated":
        if re.search(r"母公司利润表|母公司资产负债表|母公司财务报表", norm_text[:600]) and not re.search(
            r"合并利润表|合并资产负债表|合并财务报表|综合损益表|综合收益表|主要会计数据", norm_text[:600]
        ):
            return None, "scope_mismatch"

    currency, unit_mult, cur_err = detect_currency_and_unit(norm_text)
    if cur_err:
        return None, cur_err

    base_year = _detect_doc_base_year(norm_title, norm_text)
    lines = _heal_wrapped_lines([ln.strip() for ln in norm_text.splitlines() if ln.strip()])

    # Try structured full-page table parsing first if unit_mult is known
    if unit_mult is not None:
        cols = _parse_table_columns(lines, base_year)
        if cols:
            has_note_col = bool(re.search(r"(?:^|\s)附注(?:\s|$)", "\n".join(lines[:35])))
            # Group lines into logical rows: accumulate wrapped non-numeric label lines until numeric values appear
            row_hits = []
            i = 0
            n = len(lines)
            while i < n:
                # Split line into whitespace/tab tokens
                parts = re.split(r"[\t\s]+", lines[i])
                # Case A: label + values on the SAME line (space/tab separated)
                if len(parts) >= 2 and not AMT_TOKEN.fullmatch(parts[0]) and _metric_matches(parts[0], target_metric):
                    vals = _extract_row_amounts(parts[1:], has_note_col, len(cols))
                    if len(vals) >= len(cols):
                        row_hits.append((parts[0], vals[:len(cols)]))
                        i += 1
                        continue

                # Case B: multi-line PyMuPDF cells (label across 1..6 lines, followed by value lines)
                if not AMT_TOKEN.fullmatch(parts[0]) and not PCT_TOKEN.fullmatch(parts[0]):
                    matched_end = None
                    matched_label = ""
                    buf = ""
                    for span_len in range(1, 7):
                        if i + span_len > n:
                            break
                        nxt = lines[i + span_len - 1]
                        if AMT_TOKEN.fullmatch(nxt) or PCT_TOKEN.fullmatch(nxt):
                            break
                        buf += re.sub(r"\s+", "", nxt)
                        if _metric_matches(buf, target_metric):
                            matched_end = i + span_len
                            matched_label = buf
                            break
                    if matched_end is not None:
                        # Collect following numeric/percent/dash tokens until next Chinese label line
                        val_tokens = []
                        j = matched_end
                        while j < min(n, matched_end + 14):
                            toks = re.split(r"[\t\s]+", lines[j])
                            if all(AMT_TOKEN.fullmatch(t) or PCT_TOKEN.fullmatch(t) for t in toks):
                                val_tokens.extend(toks)
                                j += 1
                            else:
                                break
                        vals = _extract_row_amounts(val_tokens, has_note_col, len(cols))
                        if len(vals) >= len(cols):
                            row_hits.append((matched_label, vals[:len(cols)]))
                            i = j
                            continue
                i += 1

            # Pick the column matching target_year (preferring after_correction > restated > standard)
            matching_indices = [idx for idx, c in enumerate(cols) if c["year"] == target_year]
            if row_hits and matching_indices:
                # Choose priority column for this year
                priority = {"after_correction": 3, "restated": 2, "standard": 1, "before_correction": 0, "before_restatement": 0, "delta": -1}
                best_idx = max(matching_indices, key=lambda idx: priority.get(cols[idx]["role"], 0))
                col_meta = cols[best_idx]

                # Deduplicate identical extracted values across repeated headers/summaries
                extracted_vals = []
                for lbl, vals in row_hits:
                    try:
                        dec = _parse_amount(vals[best_idx], unit_mult)
                        extracted_vals.append((dec, f"{lbl} -> {vals[best_idx]}"))
                    except (InvalidOperation, IndexError):
                        continue
                uniq = {v for v, _ in extracted_vals}
                if len(uniq) == 1:
                    val, span = extracted_vals[0]
                    return (
                        FactExtract(
                            value=val,
                            currency=currency,
                            unit_mult=unit_mult,
                            role=col_meta["role"],
                            span=span,
                            restated_cue=col_meta["restated"],
                            explicit_supersedes_cue=explicit_cue,
                        ),
                        "",
                    )
                if len(uniq) > 1:
                    return None, "ambiguous_multi_value_in_page"

    # Fallback: prose extraction (profit warnings / updates / narrative corrections)
    prose_fact, prose_err = _extract_from_prose(norm_text, target_metric, target_year, currency)
    if prose_fact is not None:
        prose_fact.explicit_supersedes_cue = explicit_cue
        return prose_fact, ""
    return None, prose_err or "no_target_fact_extracted"


def _compare_facts(f1: FactExtract, f2: FactExtract) -> tuple[str, str]:
    """Compare two extracted facts for same (metric, period, scope).

    Returns (relation, reason): relation in {'equal', 'different', 'ambiguous'}.
    """
    if f1.currency and f2.currency and f1.currency != f2.currency:
        return "ambiguous", "unverified_or_mixed_currency_unit"
    # Point vs Point
    if f1.value is not None and f2.value is not None:
        return ("equal", "") if f1.value == f2.value else ("different", "")
    # Interval vs Interval
    if f1.interval is not None and f2.interval is not None:
        l1, u1 = f1.interval
        l2, u2 = f2.interval
        if (l1, u1) == (l2, u2):
            return "equal", ""
        # Strictly disjoint intervals -> clearly different
        if u1 < l2 or u2 < l1:
            return "different", ""
        return "ambiguous", "unresolved_interval_comparison"
    # Interval vs Point
    if f1.interval is not None and f2.value is not None:
        l1, u1 = f1.interval
        if f2.value < l1 or f2.value > u1:
            return "different", ""
        return "ambiguous", "unresolved_interval_comparison"
    if f2.interval is not None and f1.value is not None:
        l2, u2 = f2.interval
        if f1.value < l2 or f1.value > u2:
            return "different", ""
        return "ambiguous", "unresolved_interval_comparison"
    return "ambiguous", "no_target_fact_extracted"


def _fmt_fact(f: FactExtract | None) -> str | None:
    if f is None:
        return None
    if f.value is not None:
        return f"{f.currency or ''} {f.value}".strip()
    if f.interval is not None:
        return f"{f.currency or ''} [{f.interval[0]}, {f.interval[1]}]".strip()
    return None


def _compare_pub_order(d1: DocItem, d2: DocItem) -> str:
    """Return 'd1_earlier', 'd2_earlier', or 'time_ambiguity'."""
    t1 = _parse_dt(d1.publish_time).astimezone(CHINA_TZ)
    t2 = _parse_dt(d2.publish_time).astimezone(CHINA_TZ)
    if d1.publish_time_precision.startswith("date_") or d2.publish_time_precision.startswith("date_"):
        if t1.date() < t2.date():
            return "d1_earlier"
        if t2.date() < t1.date():
            return "d2_earlier"
        return "time_ambiguity"
    if t1 < t2:
        return "d1_earlier"
    if t2 < t1:
        return "d2_earlier"
    return "time_ambiguity"


def resolve_pit(query: Query, docs: list[DocItem], mode: str = "strict") -> PITDecision:
    """Resolve effective document at query.as_of_time among candidate documents.

    mode='strict': requires explicit supersedes cue on newer doc to resolve conflicting values.
    mode='restated': additionally accepts explicit comparative restatement headers (经重列/调整后).
    """
    if mode not in ("strict", "restated"):
        raise ValueError(f"Unsupported mode: {mode}")
    if not query.as_of_time:
        return PITDecision(None, "abstain", "missing_as_of_time", mode)

    visible: list[DocItem] = []
    for d in docs:
        vis = check_visibility(d, query.as_of_time)
        if vis == "time_ambiguity":
            return PITDecision(None, "abstain", "time_ambiguity", mode)
        if vis == "visible":
            visible.append(d)

    if not visible:
        return PITDecision(None, "abstain", "no_visible_evidence", mode)

    target_year = _parse_target_year(query.effective_period)
    extracted: dict[str, FactExtract] = {}
    errors: dict[str, str] = {}
    for d in visible:
        f, err = extract_fact(d, query.metric, target_year, query.consolidation_scope)
        if f is not None:
            extracted[d.doc_id] = f
        else:
            errors[d.doc_id] = err

    vis_ids = [d.doc_id for d in visible]
    ext_summary = {k: _fmt_fact(v) for k, v in extracted.items()}

    # If any visible doc failed due to text corruption or mixed currency, abstain conservatively
    for err in errors.values():
        if err in ("text_corruption_detected", "unverified_or_mixed_currency_unit", "ambiguous_multi_value_in_page"):
            return PITDecision(None, "abstain", err, mode, vis_ids, ext_summary)

    if not extracted:
        first_err = next(iter(errors.values()), "no_target_fact_extracted")
        return PITDecision(None, "abstain", first_err, mode, vis_ids, ext_summary)

    valid_docs = [d for d in visible if d.doc_id in extracted]
    if len(valid_docs) == 1:
        chosen = valid_docs[0]
        return PITDecision(chosen.doc_id, "selected", "single_visible_valid_doc", mode, vis_ids, ext_summary, _fmt_fact(extracted[chosen.doc_id]))

    # >= 2 visible documents with extracted target fact: determine strict chronological order
    # Sort pairwise (protocol handles 2-doc chains; generalize cleanly for 2+)
    ordered = list(valid_docs)
    for idx in range(len(ordered)):
        for jdx in range(idx + 1, len(ordered)):
            ord_res = _compare_pub_order(ordered[idx], ordered[jdx])
            if ord_res == "time_ambiguity":
                return PITDecision(None, "abstain", "time_ambiguity", mode, vis_ids, ext_summary)
            if ord_res == "d2_earlier":
                ordered[idx], ordered[jdx] = ordered[jdx], ordered[idx]

    oldest, newest = ordered[0], ordered[-1]
    f_old, f_new = extracted[oldest.doc_id], extracted[newest.doc_id]
    cmp_res, cmp_err = _compare_facts(f_old, f_new)
    if cmp_res == "ambiguous":
        return PITDecision(None, "abstain", cmp_err, mode, vis_ids, ext_summary)
    if cmp_res == "equal":
        return PITDecision(newest.doc_id, "selected", "equivalent_values_latest_visible", mode, vis_ids, ext_summary, _fmt_fact(f_new))

    # Values differ: check supersedes / restatement cues according to mode
    if f_new.explicit_supersedes_cue:
        return PITDecision(newest.doc_id, "selected", "explicit_supersedes_resolved", mode, vis_ids, ext_summary, _fmt_fact(f_new))
    if mode == "restated" and f_new.restated_cue:
        return PITDecision(newest.doc_id, "selected", "restatement_header_resolved", mode, vis_ids, ext_summary, _fmt_fact(f_new))
    return PITDecision(None, "abstain", "implicit_conflict_without_supersedes_cue", mode, vis_ids, ext_summary)


def classify_relation(query: Query, doc_a: DocItem, doc_b: DocItem, mode: str = "strict") -> RelationDecision:
    """Classify pairwise version relation in {Supersedes, Equivalent, Distinct, Uncertain}."""
    if mode not in ("strict", "restated"):
        raise ValueError(f"Unsupported mode: {mode}")

    target_year = _parse_target_year(query.effective_period)
    fa, erra = extract_fact(doc_a, query.metric, target_year, query.consolidation_scope)
    fb, errb = extract_fact(doc_b, query.metric, target_year, query.consolidation_scope)

    # Hard quality errors -> Uncertain (abstain)
    for err in (erra, errb):
        if err in ("text_corruption_detected", "unverified_or_mixed_currency_unit", "ambiguous_multi_value_in_page"):
            return RelationDecision("Uncertain", "abstain", err, mode, _fmt_fact(fa), _fmt_fact(fb))

    # One has target fact and the other does not (different period/metric/scope) -> Distinct
    if (fa is None) != (fb is None):
        return RelationDecision("Distinct", "decided", "target_fact_present_in_one_doc_only", mode, _fmt_fact(fa), _fmt_fact(fb))
    if fa is None and fb is None:
        return RelationDecision("Uncertain", "abstain", erra or errb or "no_target_fact_extracted", mode, None, None)

    ord_res = _compare_pub_order(doc_a, doc_b)
    if ord_res == "time_ambiguity":
        return RelationDecision("Uncertain", "abstain", "time_ambiguity", mode, _fmt_fact(fa), _fmt_fact(fb))

    f_old, f_new = (fa, fb) if ord_res == "d1_earlier" else (fb, fa)
    cmp_res, cmp_err = _compare_facts(f_old, f_new)
    if cmp_res == "ambiguous":
        return RelationDecision("Uncertain", "abstain", cmp_err, mode, _fmt_fact(fa), _fmt_fact(fb))
    if cmp_res == "equal":
        return RelationDecision("Equivalent", "decided", "identical_normalized_value", mode, _fmt_fact(fa), _fmt_fact(fb))

    if f_new.explicit_supersedes_cue:
        return RelationDecision("Supersedes", "decided", "explicit_supersedes_cue", mode, _fmt_fact(fa), _fmt_fact(fb))
    if mode == "restated" and f_new.restated_cue:
        return RelationDecision("Supersedes", "decided", "restatement_header_cue", mode, _fmt_fact(fa), _fmt_fact(fb))
    return RelationDecision("Uncertain", "abstain", "implicit_conflict_without_supersedes_cue", mode, _fmt_fact(fa), _fmt_fact(fb))
