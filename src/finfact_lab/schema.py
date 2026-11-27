"""Exact quantities and serializable, evidence-scoped facts."""
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, localcontext

UNITS = {
    "元": ("元", 0), "万元": ("元", 4), "亿元": ("元", 8),
    "股": ("股", 0), "万股": ("股", 4), "亿股": ("股", 8),
    "%": ("比例", -2), "％": ("比例", -2), "元/股": ("元/股", 0),
    "人": ("人", 0), "家": ("家", 0), "项": ("项", 0),
}
NUMBER = r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
QUANTITY = re.compile(rf"({NUMBER})\s*({'|'.join(sorted(UNITS, key=len, reverse=True))})")

def quantity(raw):
    m = QUANTITY.fullmatch(raw.strip())
    if not m:
        raise ValueError(f"Unsupported or ambiguous quantity: {raw!r}")
    number, unit = m.groups()
    base, exponent = UNITS[unit]
    with localcontext() as context:
        context.prec = max(28, len(number) + 10)
        return Decimal(number.replace(",", "")).scaleb(exponent), base

def decimal_text(value):
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text

@dataclass(frozen=True)
class Fact:
    E: str
    T: str | None
    A: str
    V: str
    U: str | None
    C: str
    raw: str

    @classmethod
    def measured(cls, entity, time, attribute, raw, context):
        value, unit = quantity(raw)
        return cls(entity, time, attribute, decimal_text(value), unit, context, raw)

    def as_dict(self):
        return asdict(self)

def available_at(published: datetime | None, as_of: datetime) -> bool:
    if as_of.utcoffset() is None or (published and published.utcoffset() is None):
        raise ValueError("PIT comparisons require timezone-aware timestamps")
    return published is not None and published <= as_of
