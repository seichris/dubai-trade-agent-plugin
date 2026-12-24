"""Exact money arithmetic, and reading amounts out of supplier text."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .errors import TradeError

CENT = Decimal("0.01")

# What a currency mark in a document may mean. A bare "$" is ambiguous on purpose.
CURRENCY_MARKS = {
    "US$": {"USD"}, "HK$": {"HKD"}, "S$": {"SGD"}, "SG$": {"SGD"}, "A$": {"AUD"}, "AU$": {"AUD"}, "C$": {"CAD"}, "CA$": {"CAD"}, "NZ$": {"NZD"}, "NT$": {"TWD"},
    "$": {"USD", "HKD", "SGD", "AUD", "CAD"},
    "€": {"EUR"}, "£": {"GBP"}, "¥": {"CNY", "JPY"}, "￥": {"CNY", "JPY"},
    "RMB": {"CNY"}, "CNH": {"CNY"}, "DHS": {"AED"}, "DH": {"AED"}, "EURO": {"EUR"}, "EUROS": {"EUR"},
}
CODES = (
    "USD EUR GBP AED CNY HKD SGD JPY AUD CAD CHF INR SAR QAR KWD BHD OMR TRY KRW TWD "
    "THB VND MYR IDR PHP PKR BDT LKR ZAR EGP SEK NOK DKK PLN CZK HUF RON BRL MXN NZD RUB"
).split()
for _code in CODES:
    CURRENCY_MARKS[_code] = {_code}

# Names written out. Chinese names come first, English names after the bar.
_NAMES = {
    "CNY": "人民币 人民幣 块钱 塊錢|yuan;renminbi;chinese yuan",
    "USD": "美元 美金 美刀 美圆|us dollar;us dollars;u.s. dollar;u.s. dollars;american dollars",
    "EUR": "欧元 歐元", "GBP": "英镑 英鎊|pound sterling;pounds sterling;british pound;british pounds;sterling",
    "AUD": "澳元 澳币 澳幣 澳刀 澳大利亚元|australian dollar;australian dollars", "CAD": "加元 加币 加幣 加拿大元 加刀|canadian dollar;canadian dollars",
    "NZD": "纽元 纽币 新西兰元|new zealand dollar;new zealand dollars", "HKD": "港元 港币 港幣 港纸|hong kong dollar;hong kong dollars",
    "SGD": "新加坡元 新加坡币 坡币 新元|singapore dollar;singapore dollars", "TWD": "台币 臺幣 新台币 新臺幣", "JPY": "日元 日币 日圆 日圓|japanese yen;yen",
    "KRW": "韩元 韩币 韓元|korean won", "THB": "泰铢 泰銖|thai baht;baht", "VND": "越南盾", "MYR": "马币 令吉 林吉特|ringgit", "PHP": "菲律宾比索",
    "IDR": "印尼盾", "INR": "印度卢比|indian rupee;indian rupees", "AED": "迪拉姆|dirham;dirhams;uae dirham;uae dirhams", "SAR": "沙特里亚尔|saudi riyal;saudi riyals",
    "CHF": "瑞士法郎 瑞郎|swiss franc;swiss francs", "SEK": "瑞典克朗", "NOK": "挪威克朗", "DKK": "丹麦克朗", "PLN": "兹罗提|zloty", "RUB": "卢布|rouble;roubles",
    "TRY": "土耳其里拉", "ZAR": "南非兰特", "MXN": "墨西哥比索|mexican peso;mexican pesos", "BRL": "巴西雷亚尔",
}
for _code, _names in _NAMES.items():
    _chinese, _, _english = _names.partition("|")
    for _name in _chinese.split() + [n for n in _english.split(";") if n]:
        CURRENCY_MARKS[_name.upper()] = {_code}
# Short Chinese marks that need care: 元 is also in 单元 (unit) and 元器件 (components).
_SHORT = {"元": (r"(?<![单單多公纪紀状狀])元(?![器件素旦宵])", {"CNY"}), "欧": (r"(?<=\d)欧(?![洲盟美])", {"EUR"}), "镑": (r"(?<=\d)镑", {"GBP"})}
for _name, (_, _codes) in _SHORT.items():
    CURRENCY_MARKS[_name] = _codes
_AFTER_ONLY = {"元", "欧", "镑", "块钱", "塊錢"}  # Written after the number: 38元, never 元38.


def _is_word(mark):
    return mark[-1].isalpha() and mark not in _SHORT


_WORDS = sorted((m for m in CURRENCY_MARKS if _is_word(m)), key=len, reverse=True)
_SYMBOLS = sorted((m for m in CURRENCY_MARKS if not m[-1].isalpha()), key=len, reverse=True)
_MARK = r"(?:(?<![A-Za-z])(?:%s)(?![A-Za-z器])|%s|%s)" % (
    "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in _WORDS), "|".join(re.escape(s) for s in _SYMBOLS), "|".join(p for p, _ in _SHORT.values()))
_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d(?:[\d.,'’]*\d)?"
_THOUSANDS = r"(?:[kK](?![A-Za-z])|万|萬|千(?!克))"
_ANY_NUMBER = re.compile(r"(?P<num>%s)(?P<k>%s)?" % (_NUMBER, _THOUSANDS))
_ANY_MARK = re.compile(_MARK, re.I)

# What a rate is charged on. A leading number is a step, as in "per 500g".
_UNIT = (r"(?P<kg>kgs?(?![a-z])|kilo(?:gram)?s?\b|公斤|千克)|(?P<g>g(?![a-z])|grams?\b|克)|(?P<cbm>cbm\b|m3\b|m³|立方米?|方(?!式|案|向|便))"
         r"|(?P<shipment>shipments?\b|consignments?\b|b/?l\b|awb\b|pick-?ups?\b|collections?\b|times?\b|批|次|趟)|(?P<ticket>票|单(?!价|独|元))"
         r"|(?P<parcel>parcels?\b|packages?\b|orders?\b|包裹|包(?!装|税|含|括)|件)|(?P<unit>units?\b|pieces?\b|pcs?\b|sets?\b|ea(?:ch)?\b|个|個|只|台|套|片|支)")
_PER_AFTER = re.compile(r"\s*(?:/|per\s+|(?<=\s)an?\s+|每|一)\s*(?P<step>\d+(?:\.\d+)?)?\s*(?:%s)" % _UNIT, re.I)
_EACH_AFTER = re.compile(r"\s*(?P<unit>each|apiece)\b", re.I)
_PER_BEFORE = re.compile(r"(?:/|per\s+|每)\s*(?P<step>\d+(?:\.\d+)?)?\s*(?:%s)\s*[)）]?\s*[:：=]?\s*$" % _UNIT, re.I)
_NOT_MONEY_AFTER = re.compile(r"\s*(?:个|個)?\s*(?:%|％|kgs?(?![a-z])|g(?![a-z])|公斤|千克|克|(?:working|business|calendar)?\s*(?:days?|weeks?|months?|hours?)\b|工作日|自然日|天|日|周|月|小时|pcs?\b|units?\b|cm\b|mm\b|v\b|wh\b|mah\b)", re.I)
_RANGE = re.compile(r"\s*(?:-|–|—|~|～|至|到|to)\s*", re.I)
_PERCENT = re.compile(r"(?P<num>\d+(?:[.,]\d+)?)\s*(?:%|％|per\s?cent\b|percent\b|个点)|百分之(?P<cn>\d+(?:\.\d+)?)", re.I)


def narrow(text):
    """Full-width digits, letters and signs as ordinary ones. Positions do not move."""
    return "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in text)


_ABBREVIATION = re.compile(r"\b((?i:approx|excl|incl|min|max|est|ca))\.(?=\s+(?:\d|[$€£¥]|[A-Z]{3}\b|[a-z]))")


def join_abbreviations(text):
    """'approx. USD 400' and 'excl. VAT' stay one sentence. Positions do not move."""
    return _ABBREVIATION.sub(lambda m: m.group(1) + " ", text)


def marks_of(text):
    return CURRENCY_MARKS[" ".join(text.upper().split())]


def dec(value, field="amount"):
    """Read an exact, non-negative number. Refuses floats and separators."""
    if isinstance(value, bool) or isinstance(value, float) or value is None:
        raise TradeError("bad_number", "%s must be a plain number written as text, such as \"1110\" or \"4.20\"." % field)
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        raise TradeError("bad_number", "%s is not a plain number: %r. Use digits and a decimal point only." % (field, value))
    if not number.is_finite() or number < 0:
        raise TradeError("bad_number", "%s must be zero or more. Record credits and discounts as an open question instead." % field)
    return number


def cents(number):
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def show(number, currency=None):
    """Format for people: 2420 -> 'USD 2,420', 882.5 -> 'USD 882.50'."""
    number = cents(Decimal(number))
    text = "{:,.2f}".format(number)
    if text.endswith(".00"):
        text = text[:-3]
    return "%s %s" % (currency, text) if currency else text


def check_currency(code):
    code = str(code or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise TradeError("bad_currency", "Use a three-letter currency code such as USD, EUR or AED.")
    return code


_GROUPED = r"\d{1,3}(?:%s\d{3})+|\d{1,2}(?:%s\d{2})+%s\d{3}"  # 1,234,567 or 12,34,567.


def readings(token):
    """Every value a written number could mean, e.g. '1.110' -> {1110, 1.110}. A garbled number such as 1.2.3 means nothing."""
    text = re.sub(r"[ \u00a0\u202f'’]", "", token)
    options = set()
    if "," in text and "." in text:
        decimal_mark = "," if text.rfind(",") > text.rfind(".") else "."
        other = "." if decimal_mark == "," else ","
        whole, _, rest = text.rpartition(decimal_mark)
        if rest.isdigit() and re.fullmatch(_GROUPED.replace("%s", re.escape(other)), whole):
            options.add(whole.replace(other, "") + "." + rest)
    elif "," in text:
        if re.fullmatch(r"\d{1,3}(,\d{3})+", text):
            options.add(text.replace(",", ""))
        elif text.count(",") == 1:
            options.add(text.replace(",", "."))
        elif re.fullmatch(_GROUPED.replace("%s", ","), text):
            options.add(text.replace(",", ""))
    elif "." in text:
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
            options.add(text.replace(".", ""))
        if text.count(".") == 1:
            options.add(text)
    else:
        options.add(text)
    values = set()
    for option in options:
        try:
            values.add(Decimal(option))
        except InvalidOperation:
            pass
    return values


def _scale(token):
    return {"万": 10000, "萬": 10000, "千": 1000, "k": 1000}.get((token or "").lower(), 1)


def _pieces(text):
    """Numbers and currency marks in reading order."""
    marks = [{"kind": "mark", "start": m.start(), "end": m.end(), "text": m.group(0), "currencies": marks_of(m.group(0))} for m in _ANY_MARK.finditer(text)]
    numbers = [{"kind": "number", "start": m.start(), "end": m.end(), "text": m.group(0), "values": {v * _scale(m.group("k")) for v in readings(m.group("num"))}, "marks": []}
               for m in _ANY_NUMBER.finditer(text)]
    return sorted(marks + numbers, key=lambda p: p["start"])


def _runs(text, pieces):
    """Groups of numbers and marks with nothing but spaces between them."""
    run = []
    for piece in pieces:
        if run:
            gap, last = text[run[-1]["end"]:piece["start"]], run[-1]
            joined = not gap.strip(" \u00a0\t") or (last["kind"] == "mark" and not gap.strip(" \u00a0\t:："))
            if not joined and last["kind"] == "mark" and piece["kind"] == "number" and not (len(run) > 1 and run[-2]["kind"] == "number"):
                # A unit may stand between the two: "RMB/KG 38", "USD per kg: 4.20".
                unit = _PER_AFTER.match(gap)
                joined = bool(unit) and not gap[unit.end():].strip(" \u00a0\t:：=)）")
            if not joined or (last["kind"] == piece["kind"] == "number"):
                yield run
                run = []
        run.append(piece)
    if run:
        yield run


def find_money(text):
    """Amounts written next to a currency mark, in reading order."""
    text = narrow(text)
    pieces = _pieces(text)
    for run in _runs(text, pieces):
        # Two marks side by side describe one amount: "USD $20", "RMB ¥38".
        merged = []
        for piece in run:
            if merged and piece["kind"] == merged[-1]["kind"] == "mark" and piece["currencies"] & merged[-1]["currencies"]:
                merged[-1] = dict(merged[-1], end=piece["end"], text=text[merged[-1]["start"]:piece["end"]], currencies=piece["currencies"] & merged[-1]["currencies"])
            else:
                merged.append(piece)
        first, last = merged[0]["kind"], merged[-1]["kind"]
        after = first == "number" and (last == "mark" or any(p["kind"] == "mark" and p["text"] in _AFTER_ONLY for p in merged))
        for index, piece in enumerate(merged):
            if piece["kind"] != "mark":
                continue
            left = merged[index - 1] if index and merged[index - 1]["kind"] == "number" else None
            right = merged[index + 1] if index + 1 < len(merged) and merged[index + 1]["kind"] == "number" else None
            only_after = piece["text"] in _AFTER_ONLY
            target = left if left and (after or only_after or not right) else None if only_after else right
            if target is not None:
                target["marks"].append(piece)
    numbers = [p for p in pieces if p["kind"] == "number"]
    found = {}
    for index, number in enumerate(numbers):
        if not number["marks"]:
            continue
        currencies = set.intersection(*[m["currencies"] for m in number["marks"]]) or number["marks"][0]["currencies"]
        start, end = min([number["start"]] + [m["start"] for m in number["marks"]]), max([number["end"]] + [m["end"] for m in number["marks"]])
        found[index] = {"start": start, "end": end, "text": text[start:end].strip(), "values": number["values"], "currencies": currencies}
    # The other end of a range has the same currency: "USD 11.20-12.80", "11.2至12.8美元".
    for index in list(found):
        for other in (index - 1, index + 1):
            if 0 <= other < len(numbers) and other not in found:
                low, high = sorted((index, other))
                if _RANGE.fullmatch(text[numbers[low]["end"]:numbers[high]["start"]]) and not _NOT_MONEY_AFTER.match(text, numbers[high]["end"]):
                    side = "end" if other < index else "start"
                    if any(m["start"] >= numbers[index]["end"] for m in numbers[index]["marks"]) == (side == "end"):
                        n = numbers[other]
                        found[other] = {"start": n["start"], "end": n["end"], "text": n["text"], "values": n["values"], "currencies": found[index]["currencies"], "range_with": index}
    return sorted(found.values(), key=lambda item: item["start"])


def unit_in(match):
    """Turn a unit match into ('kg', step in kg) or ('parcel', None)."""
    step = Decimal(match.group("step")) if match.groupdict().get("step") else None
    for name in ("kg", "g", "cbm", "shipment", "ticket", "parcel", "unit"):
        if match.groupdict().get(name):
            if name == "g":
                return "kg", (step or Decimal(1)) / 1000
            return name, step or Decimal(1)
    return None, None


def find_units(text):
    """Units a header or sentence prices by: '运费(元/KG)' -> [('kg', 1)]."""
    text = narrow(text)
    return [unit_in(m) for m in _PER_AFTER.finditer(text)]


def find_rates(text):
    """Figures with the unit they are charged on, and a currency when one is written."""
    text = narrow(text)
    money = find_money(text)
    found = []
    for number in find_numbers(text):
        own = next((m for m in money if m["start"] <= number["start"] and number["end"] <= m["end"]), None)
        start, end = (own["start"], own["end"]) if own else (number["start"], number["end"])
        after = _PER_AFTER.match(text, end) or _EACH_AFTER.match(text, end)
        if own and not after:  # The mark can come after the unit: "38/KG RMB".
            after = _PER_AFTER.match(text, number["end"])
        before = None if after else _PER_BEFORE.search(text[:number["start"]]) or _PER_BEFORE.search(text[:start])
        if before and any(m["end"] == before.start() for m in money):
            before = None  # That unit belongs to the amount in front of it.
        unit = after or before
        if not unit:
            if own:
                found.append(dict(own, number=number["text"], per=None, step=None))
            continue
        per, step = unit_in(unit)
        found.append({"start": min(start, before.start() if before else start), "end": max(end, after.end() if after else end), "text": text[min(start, before.start() if before else start):max(end, after.end() if after else end)].strip(),
                      "number": number["text"], "values": number["values"], "currencies": own["currencies"] if own else _trailing_mark(text, after), "per": per, "step": step})
    for item in found:  # "11.2-12.8美元/个": both ends are per piece.
        if item["per"] is None:
            other = next((o for o in found if o["per"] and o["start"] > item["end"] and _RANGE.fullmatch(text[item["end"]:o["start"]])), None)
            if other:
                item["per"], item["step"] = other["per"], other["step"]
    return found


def _trailing_mark(text, after):
    mark = after and re.compile(r"\s*(%s)" % _MARK, re.I).match(text, after.end())
    return marks_of(mark.group(1)) if mark and not re.match(r"\s*\d", text[mark.end():]) else None


def find_percents(text):
    text = narrow(text)
    return [{"start": m.start(), "end": m.end(), "text": m.group(0), "values": {Decimal((m.group("num") or m.group("cn")).replace(",", "."))}} for m in _PERCENT.finditer(text)]


def find_numbers(text):
    return [{"start": m.start(), "end": m.end(), "text": m.group(0), "values": {v * _scale(m.group("k")) for v in readings(m.group("num"))}}
            for m in _ANY_NUMBER.finditer(narrow(text))]


def currencies_in(text):
    """The meaning of every currency mark in a text."""
    return [marks_of(m.group(0)) for m in _ANY_MARK.finditer(narrow(text))]


def mentions_currency(text, code):
    return any(code in options for options in currencies_in(text))
