"""Frozen text-only scorers for short Chinese financial statements."""
import math
import re
from collections import Counter

from .schema import QUANTITY, quantity


def tokens(text):
    text = re.sub(r"\s+", "", text.lower())
    return Counter([*text, *(text[i:i + 2] for i in range(len(text) - 1))])


class Lexical:
    """Fit document frequencies and length scale on training candidate texts."""

    def __init__(self, corpus):
        df = Counter()
        lengths = []
        for text in corpus:
            terms = tokens(text)
            df.update(terms.keys())
            lengths.append(terms.total())
        n = len(lengths)
        self.avgdl = sum(lengths) / n
        self.idf = {t: 1 + math.log((1 + n) / (1 + f)) for t, f in df.items()}
        self.bm_idf = {t: math.log1p((n - f + .5) / (f + .5)) for t, f in df.items()}

    def vector(self, text):
        return {t: count * self.idf[t] for t, count in tokens(text).items() if t in self.idf}

    def cosine(self, anchor, candidate):
        a, b = self.vector(anchor), self.vector(candidate)
        norm = math.sqrt(sum(v*v for v in a.values()) * sum(v*v for v in b.values()))
        return sum(v*b.get(t, 0) for t, v in a.items()) / norm if norm else 0.

    def bm25(self, anchor, candidate):
        query, doc = tokens(anchor), tokens(candidate)
        k1, b = 1.2, .75
        scale = k1 * (1 - b + b * doc.total() / self.avgdl)
        return sum(self.bm_idf.get(t, 0) * count * doc[t] * (k1 + 1) / (doc[t] + scale)
                   for t, count in query.items() if t in doc)

    def hybrid(self, anchor, candidate):
        bound = 2.2 * sum(self.bm_idf.get(t, 0) * count for t, count in tokens(anchor).items())
        normalized = self.bm25(anchor, candidate) / bound if bound else 0.
        return .5 * (normalized + feature_score(anchor, candidate))


YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?![\d.])")
KEYWORDS = ("质押", "接收方", "持有", "股份", "收入", "利润", "现金", "支出", "资产", "负债",
            "合并", "母公司", "同比", "增长", "减少", "投资", "费用", "人数", "股东", "比例")


def overlap(a, b):
    total = (a | b).total()
    return (a & b).total() / total if total else 0.


def financial_features(text):
    features = Counter()
    for match in QUANTITY.finditer(text):
        value, unit = quantity(match[0])
        features["value", value, unit] += 1
        features["unit", unit] += 1
    features.update(("year", y) for y in YEAR.findall(text))
    for keyword in KEYWORDS:
        if keyword in text:
            features["term", keyword] = text.count(keyword)
    return features


def feature_score(anchor, candidate):
    return overlap(financial_features(anchor), financial_features(candidate))


# Whitelisted input grammars. Never import the renderer or use schema/labels to
# pick a grammar. Unrecognized clauses result in abstention on that text.
SENTENCE = re.compile(r"(?:(?P<year>\d{4})年)?(?P<entity>.+?)的(?P<attribute>.+?)为(?P<value>.+)")
RECORD = re.compile(r"(?P<entity>.+?)（(?:(?P<year>\d{4})年|该事项)），(?P<attribute>.+?)：(?P<value>.+)")
LEDGER = re.compile(r"就(?:(?P<year>\d{4})年|该事项)的(?P<entity>.+?)而言，(?P<attribute>.+?)记为(?P<value>.+)")


def extract(text):
    facts = Counter()
    for clause in text.strip().removesuffix("。").split("；"):
        match = next((m for grammar in (RECORD, LEDGER, SENTENCE)
                      if (m := grammar.fullmatch(clause))), None)
        if not match:
            return Counter()
        entity, period, attribute, raw = match.group("entity", "year", "attribute", "value")
        value = quantity(raw) if QUANTITY.fullmatch(raw) else (raw, None)
        facts[entity, period, attribute, value] += 1
    return facts


def structure_score(anchor, candidate):
    return overlap(extract(anchor), extract(candidate))
