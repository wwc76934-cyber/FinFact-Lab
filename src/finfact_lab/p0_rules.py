"""Text-only annual financial fact matching for P0."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from functools import lru_cache
import re
import unicodedata

import opencc

VERSION = "B03-raw/1.0.1-diagnostic"
WIDTH = str.maketrans("０１２３４５６７８９，．－＋−（）", "0123456789,.-+-()")
CN_DIGITS = str.maketrans("〇零一二三四五六七八九", "00123456789")
UNITS = {"元": 1, "千元": 1_000, "仟元": 1_000, "万元": 10_000,
         "百万元": 1_000_000, "亿元": 100_000_000}
UNIT = r"(?:百万元|亿元|万元|千元|仟元|元)"
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
AMT = rf"(?:[+-]?{NUM}|\({NUM}\))"
AMOUNT = re.compile(rf"(?<![\d.,+\-(])(?P<num>{AMT})(?:人民币|CNY|RMB)?(?P<unit>{UNIT})?(?![\d.,%％)])", re.I)
MONEY_CELL = re.compile(rf"(?:人民币|CNY|RMB)?(?P<num>{AMT})(?:人民币|CNY|RMB)?(?P<unit>{UNIT})?", re.I)
RAW_YEAR = r"(?:19\d{2}|20\d{2}|[一二][〇零一二三四五六七八九]{3})"
YEAR = re.compile(rf"(?<![\d.])(?:FY(?P<fy>{RAW_YEAR})|(?P<year>{RAW_YEAR})年(?:度)?)(?!\d)", re.I)
HEADING_YEAR = re.compile(rf"(?:FY)?(?P<year>{RAW_YEAR})(?:年(?:度)?)?(?:\((?:经审计|未经审计)\))?", re.I)
CURRENT = {"本报告期", "报告期", "本期", "本年", "本年度"}
PREVIOUS = {"上年同期", "上年", "上期", "上年度"}
DISALLOWED = re.compile(r"季度|半年度|半年报|经重列|重述后|调整后|预计|预测|母公司(?:单体|利润表|财务报表|报表|口径)|单体报表|个别报表")
FOREIGN = re.compile(r"港[币元]|美元|欧元|日元|英镑|\b(?:HKD|USD|EUR|JPY|GBP)\b", re.I)
NON_CASH = re.compile(r"[%％]|(?:万|亿)?股$|(?:万元|亿元)/(?:股|人)")
RMB = re.compile(r"人民币|CNY|RMB", re.I)
SCOPE = re.compile(r"(?:主体|发行人|公司)[：:]([^；;\n\t]+)")
UNIT_HINT = re.compile(rf"(?:金额单位为?|单位|金额|币种)[：:=]*(?:CNY|RMB|人民币)?({UNIT})", re.I)
TABLE_UNIT = re.compile(rf"(?:人民币|CNY|RMB)?({UNIT})(?:人民币|CNY|RMB)?", re.I)

ALIASES = {
    "营收": ("营业收入", "营业总收入", "营业额", "营收", "收入", "收益", "合并营业收入", "合并营业总收入"),
    "销售成本": ("销售成本", "营业成本", "销售开支"),
    "毛利": ("毛利", "毛利润"),
    "营业利润": ("营业利润", "经营利润", "经营溢利"),
    "税前利润": ("利润总额", "除税前溢利", "税前利润", "除税前利润", "除所得税前溢利", "除所得税前利润"),
    "净利润": ("净利润", "年度溢利", "年内溢利", "本年溢利", "本年度溢利", "年度利润", "期内溢利"),
    "归母净利润": ("归母净利润", "归母利润", "归属于母公司股东的净利润", "归属于母公司所有者的净利润",
                  "归属于上市公司股东的净利润", "归属于本公司拥有人之溢利", "本公司拥有人应占溢利"),
    "扣非归母净利润": ("扣非归母净利润", "归属于上市公司股东的扣除非经常性损益的净利润",
                       "归属于母公司所有者的扣除非经常性损益的净利润"),
    "经营现金流量净额": ("经营活动产生的现金流量净额", "经营活动现金流量净额"),
}
METRIC_NAMES = {s: canonical for canonical, names in ALIASES.items() for s in names}
METRIC = re.compile("|".join(sorted(METRIC_NAMES, key=len, reverse=True)))
TIERS = {"营收": 5, "销售成本": 4, "营业利润": 3, "税前利润": 3, "净利润": 2, "归母净利润": 2,
         "经营现金流量净额": 2, "扣非归母净利润": 1}


@lru_cache(maxsize=1)
def converter():
    return opencc.OpenCC("t2s.json")


def normalize(text):
    return converter().convert(unicodedata.normalize("NFC", text).translate(WIDTH))


def year_int(text):
    return int(text.translate(CN_DIGITS))


def explicit_years(text):
    return {year_int(m["fy"] or m["year"]) for m in YEAR.finditer(text)}


@dataclass
class Extraction:
    facts: dict
    reason: str = ""
    subject: str | None = None


@dataclass
class Decision:
    value: float | None
    reason: str
    reference_facts: int
    statement_facts: int


def heading(cell, base):
    if cell in CURRENT | PREVIOUS:
        if base is None:
            raise ValueError("relative_period_without_annual_context")
        return base - (cell in PREVIOUS)
    match = HEADING_YEAR.fullmatch(cell)
    return year_int(match["year"]) if match else None


def yuan(match, common, local=None):
    declared = {UNITS[x] for x in (match["unit"], common, local) if x}
    if len(declared) != 1:
        raise ValueError("unresolved_or_conflicting_unit")
    raw = match["num"].replace(",", "")
    value = Decimal("-" + raw[1:-1] if raw.startswith("(") else raw)
    with localcontext() as ctx:
        ctx.prec = len(value.as_tuple().digits) + 9
        return value * declared.pop()


def metric_cell(cell):
    match = re.fullmatch(rf"(?P<metric>.+?)(?:\((?P<unit>{UNIT})\))?", cell)
    return (METRIC_NAMES.get(match["metric"]), match["unit"]) if match else (None, None)


def add_fact(facts, metric, year, money):
    key = (metric, year)
    if key in facts and facts[key] != money:
        raise ValueError("conflicting_values")
    facts[key] = money


def extract(text):
    facts = {}
    subject = None
    try:
        text = normalize(text)
        lines = [tuple(re.sub(r"\s+", "", cell) for cell in line.strip().split("\t"))
                 for line in text.splitlines() if line.strip()]
        subject_names = {m.group(1).strip() for m in SCOPE.finditer(text)}
        if len(subject_names) > 1:
            raise ValueError("ambiguous_subject")
        subject = next(iter(subject_names), None)
        if not RMB.search(text) or FOREIGN.search(text):
            raise ValueError("unverified_or_mixed_currency")
        if DISALLOWED.search(text):
            raise ValueError("unsupported_period_or_scope")
        units = set()
        context_years = set()
        for cells in lines:
            if len(cells) != 1:
                continue
            line = cells[0]
            units.update(UNIT_HINT.findall(line))
            if match := TABLE_UNIT.fullmatch(line):
                units.add(match[1])
            if not METRIC.search(line) and line not in CURRENT | PREVIOUS:
                context_years.update(explicit_years(line))
        # 同义单位（千/仟）可以同时出现。
        if len({UNITS[u] for u in units}) > 1:
            raise ValueError("conflicting_shared_units")
        common = min(units) if units else None
        base = next(iter(context_years)) if len(context_years) == 1 else None
        periods = ()
        for cells in lines:
            cols = cells[1:] if cells[0] in {"项目", "指标"} else cells
            if cols and all(c in CURRENT | PREVIOUS or HEADING_YEAR.fullmatch(c) for c in cols):
                keys = tuple(heading(c, base) for c in cols)
                if (periods and periods != keys) or len(keys) != len(set(keys)):
                    raise ValueError("competing_or_repeated_period_headers")
                periods = keys
                continue
            if len(cells) > 1:
                metric, local = metric_cell(cells[0])
                if not metric:
                    if any(MONEY_CELL.fullmatch(c) for c in cells[1:]):
                        raise ValueError("unknown_table_metric")
                    continue
                values = [MONEY_CELL.fullmatch(c) for c in cells[1:]]
                years = periods or ((base,) if base else ())
                if len(values) != len(years) or not all(values):
                    raise ValueError("table_value_and_header_mismatch")
                for year, match in zip(years, values):
                    add_fact(facts, metric, year, yuan(match, common, local))
                continue
            for clause in re.split(r"[；;。]", cells[0]):
                metrics = list(METRIC.finditer(clause))
                if not metrics:
                    continue
                years = explicit_years(clause)
                without_period = YEAR.sub(lambda match: " " * len(match[0]), clause)
                if NON_CASH.search(without_period):
                    raise ValueError("non_monetary_value")
                amounts = list(AMOUNT.finditer(without_period))
                if not amounts:
                    continue
                if len(metrics) != 1 or len(amounts) != 1 or len(years) > 1:
                    raise ValueError("ambiguous_prose_binding")
                if metrics[0][0] == "收益" and without_period[:metrics[0].start()].strip():
                    raise ValueError("qualified_revenue_alias")
                gap = without_period[metrics[0].end():amounts[0].start()].strip()
                gap = re.sub(rf"\({UNIT}\)|(?:人民币|CNY|RMB)", "", gap, flags=re.I)
                if (amounts[0].start() < metrics[0].end() or
                        re.sub(r"\s+", "", gap) not in {"", "为", "达", "达到", "计", "：", ":", "为：", "为:"} or
                        re.search(r"约为|约达|至少|超过|低于|不含", clause)):
                    raise ValueError("unsupported_prose_connector")
                year = next(iter(years), None)
                if year is None:
                    year = periods[0] if len(periods) == 1 else base
                    if year is None:
                        raise ValueError("missing_prose_period")
                    if re.search(r"上年同期|上期|上年度", clause):
                        year -= 1
                local_match = re.search(rf"\(({UNIT})\)", clause)
                add_fact(facts, METRIC_NAMES[metrics[0][0]], year,
                         yuan(amounts[0], common, local_match[1] if local_match else None))
        if len(facts) != 2:
            raise ValueError("expected_two_distinct_metric_period_keys")
    except ValueError as exc:
        return Extraction(facts, str(exc), subject)
    return Extraction(facts, subject=subject)


def score(reference_text, short_statement):
    reference, statement = extract(reference_text), extract(short_statement)
    reasons = [f"{side}:{x.reason}" for side, x in (("reference", reference), ("statement", statement)) if x.reason]
    if not reasons and reference.subject != statement.subject:
        reasons.append("subject_mismatch_or_unilateral_subject")
    return Decision(None if reasons else float(reference.facts == statement.facts),
                    "|".join(reasons), len(reference.facts), len(statement.facts))


def rank(reference_text, candidate_a, candidate_b):
    a = score(reference_text, candidate_a)
    b = score(reference_text, candidate_b)
    if a.value is None or b.value is None:
        return "abstain", a, b
    result = "tie" if a.value == b.value else ("A" if a.value > b.value else "B")
    return result, a, b


def accounting_prior(candidate):
    """Neon's candidate-only signed-amount hierarchy; unranked metrics tie."""
    state = extract(candidate)
    items = list(state.facts.items())
    if state.reason or len(items) != 2:
        return 0.0
    ((m1, _), v1), ((m2, _), v2) = items
    if m1 not in TIERS or m2 not in TIERS or TIERS[m1] == TIERS[m2] or v1 == v2:
        return 0.0
    return 1.0 if (v1 > v2) == (TIERS[m1] > TIERS[m2]) else -1.0


def year_set(text):
    text = normalize(text)
    years = set()
    for line in text.splitlines():
        compact = re.sub(" +", "", line)
        years.update(explicit_years(compact))
        cells = compact.split("\t")
        if all(c in CURRENT | PREVIOUS or HEADING_YEAR.fullmatch(c) for c in cells):
            for cell in cells:
                match = HEADING_YEAR.fullmatch(cell)
                if match:
                    years.add(year_int(match["year"]))
    return years


def number_sequence(text):
    result = []
    for line in normalize(text).splitlines():
        cells = [c.replace(" ", "") for c in line.split("\t")]
        if all(c in CURRENT | PREVIOUS or HEADING_YEAR.fullmatch(c) for c in cells):
            continue
        for cell in cells:
            result.extend(m["num"] for m in AMOUNT.finditer(YEAR.sub(" ", cell)))
    return result
