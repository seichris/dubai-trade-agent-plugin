"""Weight brackets such as '0.5<W≤1', '0-500g' or '21KG以上'."""

from __future__ import annotations

import re
from decimal import Decimal

from .money import narrow

_N = r"(\d+(?:\.\d+)?)\s*(kgs?|公斤|千克|g|克)?"
_LESS = r"(<=|≤|<|＜)"


def _kg(number, unit, fallback):
    unit = (unit or fallback or "").lower()
    if not unit:
        return None
    return Decimal(number) / (1000 if unit in ("g", "克") else 1)


def _band(text, low, high, low_in, high_in):
    return {"text": text, "low": low, "high": high, "low_in": low_in, "high_in": high_in}


def parse_band(text, unit=None):
    """Return the bracket in kg, or None. An edge written as a dash belongs to neither side for certain."""
    raw = str(text or "").strip()
    value = re.sub(r"\s+", " ", narrow(raw)).replace("＜", "<").replace("⩽", "≤").replace("<=", "≤").replace(">=", "≥").replace(",", "")
    value = re.sub(r"(?i)\b(?:weight|kgs? range)\b|重量", "W", value)
    units = [u for _, u in re.findall(_N, value, re.I) if u]
    default = units[-1] if units else unit
    both = re.fullmatch(r"(?i)\W*" + _N + r"\s*" + _LESS + r"\s*[A-Za-z重]*\s*" + _LESS + r"\s*" + _N + r"\W*", value)
    if both:
        low, high = _kg(both.group(1), both.group(2), default), _kg(both.group(5), both.group(6), default)
        return None if low is None or high is None else _band(raw, low, high, both.group(3) == "≤", both.group(4) == "≤")
    dash = re.fullmatch(r"(?i)\D*?" + _N + r"\s*(?:-|–|—|~|～|至|到|to)\s*" + _N + r"\D*", value)
    if dash:
        low, high = _kg(dash.group(1), dash.group(2), default), _kg(dash.group(3), dash.group(4), default)
        return None if low is None or high is None or high < low else _band(raw, low, high, True if low == 0 else None, None)
    single = re.fullmatch(r"(?i)(.*?)" + _N + r"(.*)", value)
    if not single or re.search(r"\d", single.group(4)):
        return None
    before, after, weight = single.group(1), single.group(4), _kg(single.group(2), single.group(3), default)
    if weight is None:
        return None
    if re.search(r"≤|不超过|(?i:up to|max)", before) or re.search(r"以内|及以下", after):
        return _band(raw, Decimal(0), weight, True, True)
    if re.search(r"<|(?i:under|below|less than)", before) or re.search(r"以下", after):
        return _band(raw, Decimal(0), weight, True, None if "以下" in after else False)
    if re.search(r"≥|(?i:from|at least|min)", before) or re.search(r"\+|及以上|起|(?i:and (?:over|above|up))", after):
        return _band(raw, weight, None, True, None)
    if re.search(r">|(?i:over|above|more than)", before) or re.search(r"以上", after):
        return _band(raw, weight, None, None if "以上" in after else False, None)
    if re.sub(r"[\sWw:：()/]", "", before + after):
        return None
    return dict(_band(raw, weight, weight, True, True), step=True)


_W = r"\d+(?:\.\d+)?\s*(?:kgs?(?![a-z])|g(?![a-z])|公斤|千克|克)"
_LIMITED = re.compile(r"(?i)(?:\bfrom\s+|\bbetween\s+)?\d+(?:\.\d+)?\s*(?:kgs?|g|公斤|千克|克)?\s*(?:-|–|—|~|～|至|到|to|<\s*w\s*[≤<])\s*" + _W +
                      r"|(?:\b(?:weight )?(?:up to|under|below|over|above|from)\s*|<=|>=|[≤≥<>]|不超过|超过)\s*" + _W + r"|" + _W + r"\s*(?:以内|及以下|以下|及以上|以上|\+|and (?:over|above|up)\b)")
_NOT_A_BAND = re.compile(r"(?i)\bmin(?:imum)?\b|\bmax(?:imum)?\b|起重|最低|首重|限重|计费重|\bchargeable\b|\bbillable\b|体积|\bvolum")


def band_before(segment):
    """The weight range that wording in front of a price limits it to: '0.4公斤以内 61元' -> '0.4公斤以内'."""
    segment = narrow(segment)
    found = [m.group(0).strip() for m in _LIMITED.finditer(segment)]
    if not found or _NOT_A_BAND.search(segment):
        return None
    band = parse_band(found[-1])
    return found[-1] if band and not band.get("step") else None


_BREAK = re.compile(r"(?i)[,，;；。、]|\band\b|\bthen\b|\.(?=\s|$)")


def bands_beside(text, spans):
    """The weight range of every price in a line, whether it stands in front ('0-0.5kg 85元') or behind ('EUR 5.95 up to 500 g')."""
    text, before, after = narrow(text), [], []
    for index, (start, end) in enumerate(spans):
        front = text[spans[index - 1][1] if index else 0:start]
        back = text[end:spans[index + 1][0] if index + 1 < len(spans) else len(text)]
        before.append(band_before(_BREAK.split(front)[-1]))
        after.append(band_before(_BREAK.split(back)[0][:40]))
    behind = next((not b for b, a in zip(before, after) if b or a), False)  # The first price that has a range shows the layout.
    return after if behind else before


def fits(band, weight):
    """'yes', 'no', or 'edge' when the weight sits on a boundary the document leaves open."""
    if band["low"] is not None and weight < band["low"] or band["high"] is not None and weight > band["high"]:
        return "no"
    for side in ("low", "high"):
        if band[side] is not None and weight == band[side]:
            if band[side + "_in"] is False:
                return "no"
            if band[side + "_in"] is None:
                return "edge"
    return "yes"
