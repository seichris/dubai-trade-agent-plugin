"""Price tables in spreadsheets and in pasted text: one mapping reads every row."""

from __future__ import annotations

import re
from decimal import Decimal

from .bands import parse_band
from .errors import TradeError
from .money import check_currency, currencies_in, dec, find_money, find_numbers, find_units, narrow
from .places import NAMES, REGION, country, excepts, find_places
from .rates import _EMPTY, _card, _fields, _label, _names_weight, _plain, _role, make_transit, stated_scope
from .sheets import column_letters, column_number
from .words import ACCEPT, BATTERY, FIXED_BASE, GENERAL_CARGO, MIN_WEIGHT, REFUSE, TRANSIT, squash

_DATE_NAME = re.compile(r"(?i)(?:20\d\d|\d{1,2}(?=[月日])|Q[1-4]\b|[一二三四五六七八九十]+(?=月)|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|[年月日\s._/-])+")
_PLAIN_NAME = re.compile(r"(?i)^(?:(?:cells|text|sheet|table|tab|工作表|表)\s*\(?\d*\)?|.*(?:rate card|price list|\brates\b|\bprices\b|quotation|报价|价格表|运费表).*)$")
_WEIGHT_TITLE = re.compile(r"(?i)^[\s(（]{0,2}(?:(?:parcel |package )?weight:?\s*|重量\s*)?((?:(?:up to|under|below)\s*|[≤<]=?\s*|不超过\s*)?(?:\d+(?:\.\d+)?\s*(?:kgs?|g|公斤|千克|克)?\s*(?:-|–|~|～|至|到|to)\s*)?\d+(?:\.\d+)?\s*(?:kgs?|g|公斤|千克|克)(?:\s*(?:以内|及以下))?)\s*(?:内)?\s*(?:[(（/]?\s*[^\d]{1,12}[)）]?)?$")
_MAXIMUM = re.compile(r"(?i)最大|最高|上限|止重|封顶|\bmax(?:imum)?\b")
COLUMNS = {"destination", "band", "band_from", "band_to", "minimum_weight", "transit", "note"}
_DESTINATION = re.compile(r"(?i)国家|目的[地国港]|国别|\bcountry\b|\bcountries\b|\bdestination\b|^\W*(?:地区|区域|region|to)\W*$")
_SERVICE = re.compile(r"(?i)渠道|线路|产品名|服务|运输方式|\bservice\b|\bchannel\b|\bline\b|\bproduct\b|\bmode\b")
_GOODS = re.compile(r"(?i)货物|品类|货型|货品|属性|\bcargo\b|\bgoods\b|\bcommodity\b")
_BAND = re.compile(r"(?i)重量|计费段|公斤段|\bweight\b|\bkg range\b|\bbracket\b")
_NOTE = re.compile(r"(?i)备注|说明|限制|要求|\bnotes?\b|\bremarks?\b|\brestrictions?\b")
_PRICE = re.compile(r"(?i)单价|价格|运费|报价|资费|挂号|操作费|处理费|\brate\b|\bprice\b|\bfreight\b|\bfee\b|\bcharge\b|\bcost\b|\bhandling\b|\bregistration\b")


def grid(source, name=None):
    if source.is_sheet:
        return source.sheet(name)
    if not source.grids:
        raise TradeError("no_table", "%s has no lines with separated columns. Enter its prices under lanes." % source.id)
    if name:
        match = next((g for g in source.grids if g.name.casefold() == str(name).casefold()), None)
        if match is None:
            raise TradeError("unknown_sheet", "%s has no table called %s." % (source.id, name), sheets=[g.name for g in source.grids])
        return match
    if len(source.grids) > 1:
        raise TradeError("choose_sheet", "%s has several tables. Set sheet to one of them." % source.id, sheets=[g.name for g in source.grids])
    return source.grids[0]


def reference(source, sheet, row, column):
    if source.is_sheet:
        return source.cell(sheet, row, column)
    return source.grid_cell(sheet, row, column)


def _column(value, what):
    text = str(value or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}|\d{1,3}", text):
        raise TradeError("bad_field", "%s must be a column such as C." % what)
    return int(text) if text.isdigit() else column_number(text)


def _rows(value, first, last):
    if not value:
        return first, last
    match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(value))
    if not match:
        raise TradeError("bad_field", "rows must look like 4-40.")
    return int(match.group(1)), int(match.group(2) or match.group(1))


def heading(source, sheet, rows, column):
    """The heading text of a column, following merged headings above it."""
    parts = []
    for row in rows:
        text = sheet.get(row, column)[0]
        if text and text not in parts:
            parts.append(text)
    return " ".join(parts)


def read_table(comparison, item, path):
    _fields(item, {"source", "sheet", "header", "rows", "service", "goods", "destination", "destination_evidence", "columns", "band_unit", "prices", "unit_evidence", "skip_columns"}, path)
    source = comparison.source(item)
    if source.repeats:
        return
    sheet = grid(source, item.get("sheet"))
    header = item.get("header")
    header = [int(h) for h in (header if isinstance(header, list) else [header])] if header not in (None, "") else []
    columns = {name: _column(c, "columns." + name) for name, c in _fields(item.get("columns") or {}, COLUMNS, path + ".columns").items()}
    if not item.get("prices"):
        raise TradeError("missing_field", "%s needs prices." % path)
    if not header:
        raise TradeError("missing_field", "%s needs header, the row number of the headings." % path)
    unit = source.find(item["unit_evidence"], "Unit of the table") if item.get("unit_evidence") else None
    prices = [p for p in (comparison.attempt("%s.prices[%d]" % (path, n), lambda: _price(comparison, source, sheet, header, unit, entry), source=source.id) for n, entry in enumerate(item["prices"])) if p]
    broken = [] if len(prices) == len(item["prices"]) else ["A price column of its table could not be read."]
    fixed = None
    if item.get("destination"):
        fixed = country(item["destination"])
        proof = source.find(item["destination_evidence"], "Destination")["text"] if item.get("destination_evidence") else sheet.name
        if fixed is None or fixed not in find_places(proof, cell=True):
            raise TradeError("evidence_mismatch", "%s: neither the sheet name nor destination_evidence names %s." % (path, item["destination"]))
    elif "destination" not in columns and not all(p["destination"] for p in prices):
        raise TradeError("missing_field", "%s needs a destination column, or one destination." % path)
    _unmapped_prices(comparison, source, sheet, header, columns, prices, item)
    if not source.is_sheet:
        source.header_lines |= {sheet.line_of[h] for h in header if h in sheet.line_of}

    first, last = _rows(item.get("rows"), max(header) + 1, sheet.last_row)
    carried, found = {}, 0
    capped = [p for p in prices if p["band"] and p["band"]["low"] == 0 and p["band"]["high"]]
    for row in range(first, last + 1):
        cells = sheet.row(row)
        if not cells and not any((row, c) in sheet.merged for c in range(1, sheet.last_column + 1)):
            carried = {}
            continue
        if not item.get("rows") and row > first and header_kinds(sheet, row).get("price") and header_kinds(sheet, row).get("destination"):
            break  # The next table starts here.
        values = [sheet.get(row, p["column"])[0] for p in prices]
        if all(not find_numbers(v) for v in values):
            if "destination" in columns and find_places(sheet.get(row, columns["destination"])[0], cell=True) and any(values):
                comparison.unmatched_rows.append({"source": source.id, "where": reference(source, sheet, row, columns["destination"])["where"], "text": " | ".join(t for _, t in cells)[:200], "why": "no price in this row"})
            if any(_label_of(sheet, row, columns, item)):
                carried = _carry(source, sheet, row, columns, item, carried)
            continue
        carried = _carry(source, sheet, row, columns, item, carried)
        place = carried.get("destination")
        codes = [fixed] if fixed else _codes(comparison, source, place, sheet, row) if place else []
        source.table_rows.add((sheet.name, row))
        if not source.is_sheet:
            source.table_lines[sheet.line_of[row]] = (sheet.name, row)
        whole = _rises([(p["band"]["high"], sheet.get(row, p["column"])[0]) for p in capped])
        shared = [p for p in prices if not p["destination"] and not p["band"]]
        groups = {}
        for price in prices:
            if price["destination"] or price["band"]:
                groups.setdefault((price["destination"], price["band"]["text"] if price["band"] else None), []).append(price)
        for (own, _), members in (groups or {(None, None): []}).items():
            for code in [own] if own else codes:
                if code not in comparison.destinations:
                    continue
                found += 1
                card = comparison.attempt("%s row %d" % (path, row), lambda: _row_card(comparison, source, sheet, header, item, columns, unit, row, code, shared + members, carried, "%s row %d" % (path, row), whole), source=source.id)
                if card:
                    card["broken"] += broken
                    comparison.cards.append(card)
    if not found:
        comparison.notes.append("No row of %s%s names one of your destinations." % (source.id, ", sheet %s," % sheet.name if source.is_sheet else ""))


def _label_of(sheet, row, columns, item):
    chosen = [columns.get("destination")] + [_column(item[k]["column"], k) for k in ("service", "goods") if isinstance(item.get(k), dict)]
    return [sheet.get(row, c)[0] for c in chosen if c]


def _carry(source, sheet, row, columns, item, carried):
    """Blank country, service and goods cells take the value above, as in a table with merged cells."""
    result = dict(carried)
    for name, column in [("destination", columns.get("destination"))] + [(k, _column(item[k]["column"], k)) for k in ("service", "goods") if isinstance(item.get(k), dict)]:
        if column and sheet.get(row, column)[0]:
            result[name] = reference(source, sheet, row, column)
            if name == "destination" and "destination" in carried and result[name]["where"] != carried["destination"]["where"]:
                for other in ("goods",):
                    if other in result and result[other]["where"] == carried.get(other, {}).get("where") and not sheet.get(row, _column(item[other]["column"], other))[0]:
                        result.pop(other)  # A new country starts its own block.
    return result


def _codes(comparison, source, place, sheet, row):
    text = place["text"]
    listed = comparison.regions.get(source.provider, {}).get(squash(text))
    if listed:
        return sorted(listed)
    codes = find_places(text, cell=True)
    if excepts(text) or not codes:
        if (excepts(text) or REGION.search(narrow(text))) and not any(u["text"] == text[:200] and u["source"] == source.id for u in comparison.unmatched_rows):
            comparison.unmatched_rows.append({"source": source.id, "where": place["where"], "text": text[:200], "why": "a region or exception. Say which of your countries it covers with regions"})
        return []
    return codes


def _price(comparison, source, sheet, header, unit, entry):
    _fields(entry, {"column", "label", "per", "currency", "for", "destination", "band", "role", "minimum"}, "A price column")
    column, per = _column(entry.get("column"), "price column"), entry.get("per")
    text = heading(source, sheet, header, column)
    what = "Column %s" % column_letters(column)
    if per not in ("kg", "parcel", "shipment"):
        raise TradeError("bad_field", "%s: per must be kg, parcel or shipment." % what)
    option = next((o for o in comparison.options if o["id"].casefold() == str(entry.get("for")).casefold()), None) if entry.get("for") else None
    if entry.get("for") and (option is None or not _names_weight(text, option["weight"])):
        raise TradeError("evidence_mismatch", "%s: its heading “%s” does not name %s." % (what, text, entry["for"]))
    code = country(entry["destination"]) if entry.get("destination") else None
    if entry.get("destination") and code not in find_places(text, cell=True):
        raise TradeError("evidence_mismatch", "%s: its heading “%s” does not name %s." % (what, text, entry["destination"]))
    band = parse_band(entry["band"]) if entry.get("band") else None
    if entry.get("band") and (band is None or not all(n["values"] & {v for m in find_numbers(text) for v in m["values"]} for n in find_numbers(entry["band"]))):
        raise TradeError("evidence_mismatch", "%s: its heading “%s” does not show the weight band %s." % (what, text, entry["band"]))
    label = _label(entry.get("label") or text or what, "price label")
    return {"column": column, "label": label, "per": per, "currency": check_currency(entry["currency"]) if entry.get("currency") else None, "for": option, "destination": code, "band": band,
            "heading": text, "role": _role(entry.get("role"), per, label + " " + text, text, bool(option or band))}


def _unmapped_prices(comparison, source, sheet, header, columns, prices, item):
    skipped = {}
    for entry in item.get("skip_columns") or []:
        _fields(entry, {"column", "reason"}, "skip_columns")
        skipped[_column(entry.get("column"), "skip_columns")] = _label(entry.get("reason"), "reason", 200)
    for column, reason in skipped.items():
        comparison.notes.append("Column %s of %s was left out: %s" % (column_letters(column), source.id, reason))
    used = set(columns.values()) | {p["column"] for p in prices} | set(skipped)
    for column in range(1, sheet.last_column + 1):
        text = heading(source, sheet, header, column)
        if column not in used and text and (find_units(text) or currencies_in(text) or _PRICE.search(narrow(text))) and not _BAND.search(narrow(text)):
            comparison.unread.append({"source": source.id, "provider": source.provider, "where": "column %s" % column_letters(column), "text": text, "sheet": sheet.name})


def _row_card(comparison, source, sheet, header, item, columns, unit, row, code, prices, carried, path, whole=False):
    def named(name):
        value = item.get(name)
        if isinstance(value, dict):
            return carried[name]["text"] if name in carried else ""
        return value or ""

    title = "" if _PLAIN_NAME.match(sheet.name) or _DATE_NAME.fullmatch(sheet.name) else sheet.name  # "2027 Q1" is a date, not a service.
    card = _card(source, named("service") or title, named("goods"), code, path)
    card["assumed_service"] = bool(title and not named("service"))
    if card["assumed_service"] and sheet.get(1, 1)[0] == title and row > 1:
        card["references"].append(reference(source, sheet, 1, 1))  # The service name stands in A1.
    card["row"] = (sheet.name, row)
    for (r, c), found in getattr(sheet, "repeats", {}).items():
        if r == row:
            card["repeated"].append(("Cell %s%d stands more than once in this export: %s." % (column_letters(c), r, " and ".join("“%s” on line %d" % f for f in found)),
                                     "Your price list%s shows two values for %s: %s. Which one is right?" % (" “%s”" % title if title else "", NAMES[code], " and ".join("“%s”" % f[0] for f in found)), reference(source, sheet, r, c)))
    card["table"] = True
    for name in ("destination", "service", "goods"):
        if name in carried:
            card["references"].append(carried[name])
            source.cite(carried[name])
    band_unit = item.get("band_unit")
    if "band" in columns:
        cell = reference(source, sheet, row, columns["band"])
        title = heading(source, sheet, header, columns["band"])
        card["band"] = parse_band(cell["text"], band_unit or _weight_unit(title))
        card["references"].append(cell)
        source.cite(cell, all_figures=True)
        if card["band"] is None:
            card["broken"].append("Its weight band “%s” at %s could not be read." % (cell["text"], cell["where"]))
    elif "band_from" in columns or "band_to" in columns:
        ends = {}
        for name in ("band_from", "band_to"):
            if name in columns:
                cell = reference(source, sheet, row, columns[name])
                source.cite(cell, all_figures=True)
                numbers = find_numbers(cell["text"])
                kind = _weight_unit(cell["text"]) or band_unit or _weight_unit(heading(source, sheet, header, columns[name]))
                if len(numbers) != 1 or not numbers[0]["values"] or kind is None:
                    card["broken"].append("Its weight band at %s could not be read." % cell["where"])
                else:
                    ends[name] = min(numbers[0]["values"]) / (1000 if kind == "g" else 1)
                    card["references"].append(cell)
        low, high = ends.get("band_from", Decimal(0)), ends.get("band_to")
        card["band"] = {"text": "%s to %s kg" % (_plain(low), _plain(high) if high is not None else "any"), "low": low, "high": high, "low_in": True if low == 0 else None, "high_in": None}
    for price in prices:
        if price["band"]:
            card["band"] = price["band"]
        cell = reference(source, sheet, row, price["column"])
        numbers = find_numbers(cell["text"])
        if len(numbers) != 1 or not numbers[0]["values"] or _EMPTY.match(cell["text"].strip()):
            card["charges"].append({"label": price["label"], "per": price["per"], "amount": None, "currency": price["currency"], "for": price["for"]["id"] if price["for"] else None, "reference": cell, "role": price["role"], "covers": [],
                                    "why": "is blank at %s%d" % (column_letters(price["column"]), row) if not cell["text"] else "reads “%s” at %s" % (cell["text"], cell["where"])})
            continue
        amount = min(numbers[0]["values"])
        source.cite(cell, all_figures=True)
        flat = card["band"]["low"] if card["band"] and card["band"].get("step") else card["band"]["high"] if whole and price["band"] else None
        currency, step, notes = comparison.figure(cell, amount, price["per"], price["currency"], "Column %s" % column_letters(price["column"]), unit, header=price["heading"], option=price["for"], flat=flat)
        card["charges"].append({"label": price["label"], "per": price["per"], "amount": amount, "currency": currency, "step": step, "after": None, "for": price["for"]["id"] if price["for"] else None, "minimum": None,
                                "reference": cell, "unit_reference": unit, "heading": price["heading"], "notes": notes, "covers": [], "role": price["role"]})
    if "minimum_weight" in columns:
        cell = reference(source, sheet, row, columns["minimum_weight"])
        numbers, title = find_numbers(cell["text"]), heading(source, sheet, header, columns["minimum_weight"])
        kind = _weight_unit(cell["text"]) or _weight_unit(title)
        source.cite(cell, all_figures=True)
        if len(numbers) == 1 and numbers[0]["values"] and kind and MIN_WEIGHT.search(narrow(title)):
            card["rules"]["minimum_weight"] = {"value": min(numbers[0]["values"]) / (1000 if kind == "g" else 1), "reference": cell, "billed_per": "parcel"}
        elif cell["text"] and not _EMPTY.match(cell["text"]):
            card["broken"].append("Its minimum weight “%s” at %s could not be read." % (cell["text"], cell["where"]))
    if "transit" in columns:
        cell = reference(source, sheet, row, columns["transit"])
        numbers = [min(n["values"]) for n in find_numbers(cell["text"]) if n["values"]]
        if 1 <= len(numbers) <= 2:
            source.cite(cell, all_figures=True)
            card["rules"]["transit"] = make_transit(numbers[0], numbers[-1], None, None, dict(cell, sentence=cell["text"] + " " + heading(source, sheet, header, columns["transit"])))
    # Service, goods and note cells of this row can state scope and battery terms for this row only.
    priced = {p["column"] for p in prices} | {columns[c] for c in ("destination", "band", "band_from", "band_to", "transit", "minimum_weight") if c in columns}
    texts = [carried[n] for n in ("service", "goods") if n in carried] + [reference(source, sheet, row, c) for c in range(1, sheet.last_column + 1) if c not in priced and sheet.get(row, c)[0]]
    for cell in texts:
        if cell["question"]:
            continue
        for topic, state in stated_scope(cell["text"]).items():
            card["scope"].setdefault(topic, []).append((state, cell))
        text = narrow(cell["text"])
        if BATTERY.search(text) or GENERAL_CARGO.search(text):
            state = "refused" if REFUSE.search(text) else "accepted" if BATTERY.search(text) and not (GENERAL_CARGO.search(text) and not ACCEPT.search(text)) else "general"
            if card["battery"] is None or state == "refused":
                card["battery"] = (state, cell)
    return card


def _rises(steps):
    """True when prices for 'up to 0.3 kg | up to 0.5 kg | up to 1 kg' go up with the weight. Then each is the price of a whole parcel, not a rate per kg."""
    values = [(high, find_numbers(text)) for high, text in sorted(steps, key=lambda s: s[0])]
    amounts = [min(n[0]["values"]) for _, n in values if len(n) == 1 and n[0]["values"]]
    return len(amounts) >= 2 and all(a < b for a, b in zip(amounts, amounts[1:]))


def _weight_unit(text):
    text = narrow(str(text or ""))
    if re.search(r"(?i)kg|公斤|千克", text):
        return "kg"
    return "g" if re.search(r"(?i)(?<![a-z])g(?:rams?)?(?![a-z])|克", text) else None


# --- Finding tables ---------------------------------------------------------

def header_kinds(sheet, row):
    """Which columns of a row look like headings: {'destination': [1], 'price': [3, 4]}."""
    kinds = {}
    for column, text in sheet.row(row):
        plain = narrow(text)
        if len(plain) > 60:
            continue
        priced = (find_units(plain) and currencies_in(plain)) or (_PRICE.search(plain) and not find_money(plain))
        kind = ("price" if priced and not _DESTINATION.search(plain) else "destination" if _DESTINATION.search(plain) else "minimum_weight" if MIN_WEIGHT.search(plain) and (_weight_unit(plain) or _BAND.search(plain) or re.search(r"起重|首重|最低计费", plain)) else "maximum_weight" if _MAXIMUM.search(plain) and _BAND.search(plain) else "band" if _BAND.search(plain)
                else "transit" if TRANSIT.search(plain) else "goods" if _GOODS.search(plain) else "service" if _SERVICE.search(plain) else "note" if _NOTE.search(plain) else None)
        if kind and not (kind not in ("price", "note") and re.fullmatch(r"[\d.,\s-]+", plain)):
            kinds.setdefault(kind, []).append(column)
    if kinds.get("destination"):  # A column headed by a weight, such as 500g, holds the prices for that weight.
        weights = [column for column, text in sheet.row(row) if weight_title(text)]
        if weights:
            kinds["price"] = sorted(set(kinds.get("price", [])) | set(weights))
            for name in ("band", "minimum_weight"):
                if name in kinds:
                    kinds[name] = [column for column in kinds[name] if column not in weights]
    return kinds


def weight_title(text):
    """The weight or weight range that a heading consists of: '500g', '0-0.5kg', '1kg (RMB)'."""
    match = _WEIGHT_TITLE.match(narrow(text).strip())
    return match.group(1) if match and parse_band(match.group(1)) else None


def propose_tables(source, options=()):
    """Mappings for every table that can be recognised. A person or Claude checks them before use."""
    proposals = []
    if source.is_sheet:
        sheets = [s for s in source.sheets if s.cells]
    else:
        sheets = source.grids
    for sheet in sheets:
        for row in range(1, sheet.last_row + 1):
            kinds = header_kinds(sheet, row)
            if not kinds.get("price") or not (kinds.get("destination") or find_places(sheet.name, cell=True)):
                continue
            rows = [row]
            entry = {"source": source.id, "header": row, "columns": {}, "prices": []}
            if source.is_sheet or len(sheets) > 1:
                entry["sheet"] = sheet.name
            above = {c: find_places(sheet.get(row - 1, c)[0], cell=True) for c in kinds["price"]} if row > 1 else {}
            if any(len(p) == 1 for p in above.values()):
                rows = [row - 1, row]
                entry["header"] = rows
            if kinds.get("destination"):
                entry["columns"]["destination"] = column_letters(kinds["destination"][0])
            else:
                entry["destination"] = find_places(sheet.name, cell=True)[0]
            pair = {"minimum_weight": "band_from", "maximum_weight": "band_to"} if kinds.get("maximum_weight") else {}
            for name in ("band", "transit", "minimum_weight", "maximum_weight", "note"):
                if kinds.get(name) and not (name == "band" and pair):
                    entry["columns"][pair.get(name, name)] = column_letters(kinds[name][0])
            for name in ("service", "goods"):
                if kinds.get(name):
                    entry[name] = {"column": column_letters(kinds[name][0])}
            unit = None
            ladder = [(parse_band(weight_title(t))["high"], c) for c, t in ((c, sheet.get(row, c)[0]) for c in kinds["price"]) if weight_title(t) and parse_band(weight_title(t))["low"] == 0]
            whole = any(_rises([(high, sheet.get(r, c)[0]) for high, c in ladder]) for r in range(row + 1, min(sheet.last_row, row + 4) + 1))
            for column in kinds["price"]:
                text = heading(source, sheet, rows, column)
                units, marks = find_units(text), currencies_in(text)
                if not units or not marks:
                    unit = unit or _unit_note(source, sheet, row)
                    units = units or (find_units(unit[1]) if unit else [])
                    marks = marks or (currencies_in(unit[1]) if unit else [])
                price = {"column": column_letters(column), "label": text[:80], "per": {"kg": "kg", "shipment": "shipment"}.get(units[0][0], "parcel") if units else "parcel" if _single_weights(sheet, row, kinds) or FIXED_BASE.search(narrow(text)) else "kg"}
                if marks and len(set.intersection(*marks)) == 1:
                    price["currency"] = next(iter(set.intersection(*marks)))
                option, own = next((o for o in options if _names_weight(text, o["weight"])), None), weight_title(text)
                if own:
                    price["band"] = own
                    price["per"] = {"kg": "kg", "shipment": "shipment"}.get(units[0][0], "parcel") if units else "parcel" if parse_band(own).get("step") or (whole and parse_band(own)["low"] == 0) else "kg"
                elif option:
                    price.update({"for": option["id"], "per": "parcel" if not units or units[0][0] != "kg" else "kg"})
                if len(above.get(column, [])) == 1:
                    price["destination"] = above[column][0]
                entry["prices"].append(price)
            if unit:
                entry["unit_evidence"] = unit[0]
            proposals.append(entry)
    return proposals


def unmapped(source, entry):
    """Headings of a proposed table that no column of it uses: [('F', 'Terms')]."""
    sheet = grid(source, entry.get("sheet"))
    rows = entry["header"] if isinstance(entry["header"], list) else [entry["header"]]
    used = set(entry["columns"].values()) | {p["column"] for p in entry["prices"]} | {entry[k]["column"] for k in ("service", "goods") if isinstance(entry.get(k), dict)}
    return [(column_letters(c), heading(source, sheet, rows, c)) for c in range(1, sheet.last_column + 1) if column_letters(c) not in used and heading(source, sheet, rows, c)]


def _single_weights(sheet, row, kinds):
    """True when the weight column lists one weight per row, so a price without a unit is the price of that weight."""
    if not kinds.get("band"):
        return False
    unit = _weight_unit(sheet.get(row, kinds["band"][0])[0])
    bands = [parse_band(text, unit) for text in (sheet.get(r, kinds["band"][0])[0] for r in range(row + 1, min(sheet.last_row, row + 60) + 1)) if text]
    return bool(bands) and all(b and b.get("step") for b in bands[:3])


_NOTE_START = re.compile(r"(?i)\W*(?:单位|币种|货币|currency|unit)")
_NOTE_ANYWHERE = re.compile(r"(?i)\b(?:prices|rates|amounts|figures) (?:are )?(?:quoted )?in\b|单位\s*[:：]|币种\s*[:：]")


def _unit_note(source, sheet, row):
    """A line above or below the table such as '单位：元/KG' or 'Currency: RMB'."""
    def fits(text, near):
        return currencies_in(text) and ((near and find_units(text)) or _NOTE_START.match(narrow(text)) or _NOTE_ANYWHERE.search(narrow(text)))

    for above in range(row - 1, max(0, row - 8), -1):
        for column, text in sheet.row(above):
            if fits(text, True):
                return ("%s!%s%d" % (sheet.name, column_letters(column), above) if source.is_sheet or sheet.labelled else "L%d" % above), text
    if source.is_sheet or sheet.labelled:
        for below in range(sheet.last_row, row, -1):
            for column, text in sheet.row(below):
                if fits(text, False):
                    return "%s!%s%d" % (sheet.name, column_letters(column), below), text
    else:
        for number, text in enumerate(source.lines, 1):
            if number > row and fits(text, False) and source.authors[number - 1] == "vendor":
                return "L%d" % number, text
    return None
