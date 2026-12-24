"""Show documents with exact references and propose a first reading.

Every proposed entry has already passed the engine's own evidence checks. It is a
draft all the same: whoever uses it compares it with the documents.
"""

from __future__ import annotations

import re
from decimal import Decimal

from .bands import bands_beside
from .errors import TradeError
from .money import currencies_in, find_numbers, find_percents, find_rates, narrow
from .percent import basis_problem, is_conditional, named_bases
from .places import EU, REGION, find_places, place_spans
from .rates import _EXTRA, Comparison, _goods_word, _holders, _plain, stated_scope
from .sheets import address
from .supply import TOTAL, lots_in, scope_in
from .tables import propose_tables, weight_title
from .words import (ACCEPT, BATTERY, BRAND, DAYS, DDP, DUTY_SERVICE, EXCLUDE, FIXED_BASE, INCLUDE, GENERAL_CARGO, LIMIT, MIN_WEIGHT, MINIMUM, NOT_TRANSIT, PACKAGING, PIECE_PRICE, REFUSE, REVISION, ROUND_UP, SUPPLY_ITEMS, TERM, TOPIC_NAMES, TOPICS, TRANSIT, VALUE, VOLUME, WEIGHT_LIMIT, brand_stance, day_type, refuses_only_loose_batteries, start_of)

LINE_LIMIT, TEXT_LIMIT = 500, 60_000
_WEIGHT = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(kgs?(?![a-z])|公斤|千克|g(?![a-z])|grams?\b|克)")
_PIECES = r"(?:pcs|pieces?|units?|sets?|个|件|台|套|只)"
_TIER = re.compile(r"(?i)(?P<low>\d[\d,]*)\s*(?:-|–|~|～|至|到|to)\s*(?P<high>\d[\d,]*)\s*" + _PIECES + r"|(?P<from>\d[\d,]*)\s*\+?\s*" + _PIECES)
_ONCE = re.compile(r"(?i)\bone[- ]?(?:off|time)\b|\bNRE\b|\btooling\b|\bmou?ld|\bsetup\b|\bcertif\w+ (?:fee|cost)|模具费|开模费|一次性|工程费|打样费|认证费|\bsample (?:fee|cost)")
_USUAL_PARTS = {"electronics", "enclosure", "battery", "firmware", "assembly", "testing", "packaging", "certification", "tooling"}
_NOT_FREIGHT = re.compile(r"(?i)赔偿|赔付|声明价值|\bcompensat\w+|\bliabilit\w+|\brefund|\bdeposit\b|\bup to\b|\bvalue\b|货值|申报")
_DATE = re.compile(r"(20\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})")


def propose(data, base, today):
    """Return (data with proposals, Comparison that checked them)."""
    check = Comparison(dict(data), base, today)
    check.run_sources()
    draft = dict(data, tables=[], regions=[], lanes=[], rules=[], fees=[], statements=[], revisions=[], supplier_quotes=[], ignore=[])
    handlers = {"regions": check._region, "lanes": check._lane, "rules": check._rule, "fees": check._fee, "statements": check._statement, "revisions": check._revision, "ignore": check._ignore}

    def keep(name, entry):
        """Add an entry only if the engine accepts it as evidence."""
        problems, cards = len(check.problems), len(check.cards)
        try:
            handlers[name](entry, "%s[%d]" % (name, len(draft[name])))
        except TradeError:
            del check.problems[problems:], check.cards[cards:]
            return False
        if len(check.problems) > problems:
            del check.problems[problems:], check.cards[cards:]
            return False
        draft[name].append(entry)
        return True

    order = [s for s in check.sources.values() if not s.repeats]
    for source in order:
        for reference in source.statements():
            for match in re.finditer(r"(?P<name>[^:：,，;；|]{1,30})[:：]\s*(?P<list>.+)", reference["text"]):
                codes = find_places(match.group("list"))
                if len(codes) > 1 and REGION.search(narrow(match.group("name"))) and not find_places(match.group("name")):
                    keep("regions", {"source": source.id, "name": match.group("name").strip(), "destinations": codes, "evidence": evidence(source, reference)})
        for table in propose_tables(source, check.options):
            draft["tables"].append(table)
            check.attempt("tables[%d]" % (len(draft["tables"]) - 1), lambda: check._table(table, "tables[%d]" % (len(draft["tables"]) - 1)), source=source.id)
        _sentences(check, source, keep, draft)
    for index, newer in enumerate(order):
        older = [s.id for s in order[:index] if s.provider == newer.provider]
        for reference in sorted(newer.statements(), key=newer.is_mail_header) if older else ():  # The body before the subject line.
            if REVISION.search(narrow(reference["text"])):
                keep("revisions", {"newer": newer.id, "older": older, "evidence": evidence(newer, reference)})
                break
    return {k: v for k, v in draft.items() if v not in ([], None)}, check


def evidence(source, reference):
    """The shortest exact way to point at a reference."""
    if source.is_sheet:
        return reference["where"]
    first, last = source.line_at(reference["start"]), source.line_at(max(reference["start"], reference["end"] - 1))
    if source.text[reference["start"]:reference["end"]].strip() == "\n".join(source.lines[first - 1:last]).strip():
        return "L%d" % first if first == last else "L%d-%d" % (first, last)
    return {"text": reference["text"], "line": first} if source.text.count(reference["text"]) > 1 else reference["text"]


def _sentences(check, source, keep, draft):
    place, heading = None, None
    previous = None
    repeated = set() if source.is_sheet else {line for grid in source.grids for found in grid.repeats.values() for _, line in found}  # Rows that stand twice in an export.
    supply = {"source": source.id, "prices": [], "one_off": [], "lots": [], "scope": []}
    for reference in _all(source):
        in_table = reference["cell"][:2] in source.table_rows if source.is_sheet else source.line_at(reference["start"]) in repeated.union(source.table_lines)
        if source.is_mail_header(reference):
            continue
        if reference["question"] or reference["author"] != "vendor":
            previous = reference if reference["question"] else None
            continue
        if in_table:
            previous = None
            continue
        text, quote = narrow(reference["text"]), evidence(source, reference)
        asked, previous = previous, None
        codes = [c for c in find_places(text) if c != "CN"]
        rates = [r for r in find_rates(text) if r["currencies"] and r["values"]]  # A garbled number stays unread and is reported.
        if len(codes) == 1 and not rates and len(text) < 60:
            place, heading = codes[0], quote
        taken = _lanes(check, source, reference, text, quote, rates, codes, place, heading, keep)
        _fees(source, text, quote, codes, [r for r in rates if r not in taken], keep, check.battery.get("present"))
        _rules(source, text, quote, codes, keep, bool(taken))
        told = _statements(source, text, quote, codes, keep, check.destinations)
        if asked and not source.is_sheet and len(text) < 160 and source.line_at(reference["start"]) - source.line_at(asked["start"]) <= 3:
            _answer(source, asked, reference, keep, told)
        _supply(supply, source, text, quote, [r for r in rates if r not in taken], codes)
    shipping = any(e["source"] == source.id for name in ("lanes", "tables") for e in draft[name])
    if shipping and not supply["lots"] and not any(p.get("min_quantity") for p in supply["prices"]):
        supply["prices"] = []  # "3元/件" beside shipping rates is a fee per parcel.
    if supply["prices"] or supply["lots"] or (supply["one_off"] and not any(e["source"] == source.id for name in ("lanes", "tables") for e in draft[name])):
        draft["supplier_quotes"].append({k: v for k, v in supply.items() if v})
        needs = draft.setdefault("supplier_needs", {"items": [i for i in SUPPLY_ITEMS if i in _USUAL_PARTS], "quantities": []})
        needs["quantities"] = sorted({*needs["quantities"], *(int(Decimal(p["min_quantity"])) for p in supply["prices"] if p.get("min_quantity"))})
        if not any(e["source"] == source.id for name in ("lanes", "tables") for e in draft[name]):  # A product quote has no shipping terms.
            for name in ("statements", "fees", "rules"):
                draft[name] = [e for e in draft[name] if e["source"] != source.id]


def _all(source):
    """Vendor statements and all questions, in document order."""
    if source.is_sheet:
        for sheet in source.sheets:
            for row, column in sorted(sheet.cells):
                yield source.cell(sheet, row, column)
    else:
        for start, end in source.spans:
            yield source.span(start, end)


def _answer(source, asked, reference, keep, told):
    """A short yes or no after a question: quote both, so the question supplies the topic."""
    first, last = source.line_at(asked["start"]), source.line_at(max(reference["start"], reference["end"] - 1))
    both = "L%d" % first if first == last else "L%d-%d" % (first, last)
    question = narrow(asked["text"])
    if BRAND.search(question) and "brand" not in told:
        for status in ("refused",) if REFUSE.search(narrow(reference["text"])) else ("accepted", "conditional"):
            if keep("statements", {"source": source.id, "topic": "brand", "status": status, "evidence": both}):
                break
    for topic, state in stated_scope(source.span(asked["start"], reference["end"])["text"]).items():
        if state != "conflict" and topic not in told:
            keep("statements", {"source": source.id, "topic": topic, "status": state, "evidence": both})
    if BATTERY.search(question) and "battery" not in told:
        for status in ("accepted", "refused") if not REFUSE.search(narrow(reference["text"])) else ("refused",):
            if keep("statements", {"source": source.id, "topic": "battery", "status": status, "evidence": both}):
                break


def _one_currency(source, currencies):
    """'$' alone could be several dollars. The rest of the document may name exactly one of them."""
    if len(currencies) == 1:
        return next(iter(currencies))
    named = {next(iter(m)) for m in currencies_in(source.text) if len(m) == 1} & set(currencies)
    return named.pop() if len(named) == 1 else None


def _lanes(check, source, reference, text, quote, rates, codes, place, heading, keep):
    """Prices in running text: 'UK 38/kg + 15 per parcel', or '300g 35' under a country heading."""
    if VALUE.search(text) and LIMIT.search(text):
        return []  # "Declared value under USD 150 per parcel" is a limit.
    usable = [r for r in rates if not _NOT_FREIGHT.search(text[max(0, r["start"] - 14):r["end"]]) and (r["per"] in ("kg", "parcel", "ticket", "shipment", "unit") or _weight_before(text, r))]
    if not codes and not any(r["per"] == "kg" or _weight_before(text, r) for r in usable) and len(text) > 40:
        return []  # A longer sentence below a country heading is about all countries.
    if not usable or not (codes or place) or source.is_sheet and not codes:
        return []
    ordered = sorted(rates, key=lambda r: r["start"])
    steps = dict(zip([r["start"] for r in ordered], bands_beside(text, [(r["start"], r["end"]) for r in ordered])))
    spots = [(c, a, b) for c, a, b in place_spans(text) if c != "CN"]
    groups = []
    for rate in sorted(usable, key=lambda r: r["start"]):
        latest = [s for s in spots if s[1] < rate["start"]]
        if latest:
            last_rate = max((o["end"] for o in usable if o["end"] <= latest[-1][1]), default=-1)
            near = [c for c, a, _ in latest if a >= last_rate]
        elif not spots:
            near = [place]
        else:
            near = [c for c, _, _ in spots]
        step = steps[rate["start"]]  # "0-0.5kg 85/kg, 0.5-1kg 78/kg" holds two prices for one country.
        if groups and groups[-1][0] == near and not (step and groups[-1][1]):
            groups[-1][1].append(rate)
        else:
            groups.append((near, [rate]))
    for index in range(len(groups) - 1, 0, -1):  # A fixed fee at the end of the line belongs to every step that has none of its own.
        (near, members), (before, earlier) = groups[index], groups[index - 1]
        if near == before and all(r["per"] == "kg" for r in earlier):
            groups[index - 1] = (before, earlier + [r for r in members if r["per"] in ("parcel", "ticket", "unit")])
    taken = []
    for near, members in groups:
        for code in dict.fromkeys(near):
            entry = {"source": source.id, "destination": code, "charges": []}
            before = text[max([r["end"] for r in usable if r["end"] <= members[0]["start"]], default=0):members[0]["start"]]
            step = next((steps[r["start"]] for r in members if steps[r["start"]]), None)
            for name, word in (("service", _service_name(before) if not spots else None), ("goods", _goods_word(before)), ("band", step)):
                if word:
                    entry[name] = word
            days = list(DAYS.finditer(text)) if TRANSIT.search(text) and not NOT_TRANSIT.search(text) else []
            if len(days) == 1:  # "Express 300g 58元, 5-7天" states the time for this service only.
                entry["transit"] = {k: v for k, v in (("min", days[0].group(1)), ("max", days[0].group(2)), ("evidence", quote)) if v}
            if not spots:
                entry["destination_evidence"] = heading
            for rate in members:
                per = {"kg": "kg", "shipment": "shipment"}.get(rate["per"], "parcel")
                topic = next((t for t in ("fuel", "remote", "duties", "customs", "export", "insurance", "pickup") if TOPICS[t].search(re.split(r"[,，;；+]", text[:rate["start"]])[-1])), None)
                if topic:
                    continue
                named = FIXED_BASE.search(re.split(r"[,，;；+]", text[:rate["start"]])[-1]) if per != "kg" else None
                charge = {"label": "Freight" if per == "kg" else named.group(0).strip().capitalize() if named else "Price per parcel" if len(members) == 1 and per == "parcel" else "Fee per %s" % per, "per": per, "amount": _plain(min(rate["values"])), "evidence": quote}
                weight = _weight_before(text, rate) if per != "kg" and not step else None
                if weight is not None:
                    option = next((o for o in check.options if o["weight"] == weight), None)
                    if option is None:
                        entry = dict(entry, band=_plain(weight) + "kg")
                    else:
                        charge.update({"for": option["id"], "label": "Freight for %s" % option["id"]})
                if _one_currency(source, rate["currencies"]):
                    charge["currency"] = _one_currency(source, rate["currencies"])
                entry["charges"].append(charge)
            if entry["charges"] and keep("lanes", entry):
                taken += [m for m in members if m not in taken]
    return taken


def _service_name(before):
    """'经济线 300g 28元' below a country heading: the words in front of the first figure name the service."""
    name = re.split(r"\d", re.sub(r"^\W*(?:\d{1,2}[.)、）]\s*)?", "", before))[0].strip(" -–—:：,，;；|(（")
    words = re.search(r"(?i)[^\W\d_]{2,}", name)
    return name if words and len(name) <= 40 and not re.search(r"(?i)运费|价格|报价|单价|重量|\b(?:prices?|rates?|freight|weights?|parcels?|up to|from|for|we|our|is|are|and|plus)\b", name) and not TOPICS["pickup"].search(name) else None


def _weight_before(text, rate):
    """The weight a flat price belongs to: '300g 35元' or '35元/300g'."""
    match = None
    for match in _WEIGHT.finditer(text[max(0, rate["start"] - 24):rate["start"]]):
        pass
    if match and re.search(r"(?i)(?:/|\bper|每)\s*$", text[max(0, rate["start"] - 24):rate["start"]][:match.start()]):
        return None  # "1.90 per 100 g + 5 per parcel"
    if match is None or re.search(r"\d.*[,，;；]", text[max(0, rate["start"] - 24) + match.end():rate["start"]]):
        return None
    return Decimal(match.group(1)) / (1000 if match.group(2).lower()[0] in "g克" else 1)


def _label(text, start, topic=None):
    if topic in ("duties", "customs"):
        return "Import clearance" if topic == "customs" else "Import duty" if re.search(r"(?i)关税|\bdut(?:y|ies)\b|\btariff", text) else "Import tax"
    if topic:
        return TOPIC_NAMES[topic]
    words = ([w.strip(" -–—(（") for w in re.split(r"[,，;；。.:：+|]", text[:start]) if w.strip(" -–—(（")] or [""])[-1]
    label = " ".join(re.sub(r"(?i)\b(?:is|are|of|at|the|a|an)\b", "", words).split())[-60:].strip() or text.strip()[:60]
    return label[0].upper() + label[1:]


def _fees(source, text, quote, codes, rates, keep, battery=None):
    limits = {"destinations": codes} if codes else {}
    for percent in [p for p in find_percents(text) if p["values"]]:
        clause = re.split(r"[,，;；。]", text[:percent["start"]])[-1]
        tail = text[percent["start"] - len(clause):].strip()  # Without what the line says before this percentage.
        topic = next((t for part in (clause, text) for t in ("fuel", "remote", "insurance", "duties", "customs") if TOPICS[t].search(part)), None)
        if DUTY_SERVICE.search(clause) and topic in ("duties", "customs"):
            topic = None
        label = _label(text, percent["start"], topic)
        basis, wording = sorted(named_bases(text, label)), text
        if named_bases(tail, label) != set(basis) and narrow(source.text).count(tail) == 1 and basis_problem(tail, sorted(named_bases(tail, label)), label) is None:
            basis, wording = sorted(named_bases(tail, label)), tail
        entry = dict({"source": source.id, "label": label, "percent": _plain(min(percent["values"])), "evidence": quote if wording is text else tail}, **limits)
        if basis_problem(wording, basis, label) is None:
            entry["basis"] = basis
        if re.search(r"(?i)可选|自愿|如需|\boption\w*|\bavailable\b|\bon request\b", text):
            entry["applies"] = "optional"
        elif is_conditional(text):
            entry["applies"] = "conditional"
        if topic in ("duties", "customs"):
            entry["covers"] = [topic]
        keep("fees", entry)
    for rate in rates:
        if _NOT_FREIGHT.search(text) or rate["per"] not in ("kg", "parcel", "ticket", "shipment"):
            continue
        sentence = re.split(r"[。；;\n]|\.\s", text[:rate["start"]])[-1] + re.split(r"[。；;\n]|\.\s", text[rate["start"]:])[0]
        topic = next((t for t in ("fuel", "remote", "insurance", "export", "customs", "pickup", "duties", "delivery") if TOPICS[t].search(sentence)), None)
        extra = BATTERY.search(narrow(sentence)) and re.search(r"(?i)加收?|另|附加|surcharge|extra|additional|\+", narrow(sentence))
        if topic is None and codes or (topic and _holders(text, [r["start"] for r in rates], [rate["start"]])):
            continue
        entry = dict({"source": source.id, "label": _label(text, rate["start"], topic), "per": {"kg": "kg", "shipment": "shipment"}.get(rate["per"], "parcel"), "amount": _plain(min(rate["values"])), "evidence": quote}, **limits)
        if len(rate["currencies"]) == 1:
            entry["currency"] = next(iter(rate["currencies"]))
        if topic is None and extra:
            entry["label"] = "Battery surcharge"
            if battery is False:
                keep("ignore", {"source": source.id, "evidence": quote, "reason": "Battery surcharge. The parcels have no battery."})
                continue
            if battery is None:
                entry["applies"] = "conditional"
        if topic in ("customs", "pickup", "duties", "delivery"):
            entry["covers"] = [topic]
        keep("fees", entry)


def _rules(source, text, quote, codes, keep, priced=False):
    limits = {"destinations": codes} if codes else {}
    rule = dict({"source": source.id}, **limits)
    parts = [p for p in re.split(r"[,，;；](?!\d)", text) if _WEIGHT.search(p)]
    for part in parts if len(parts) > 1 and ROUND_UP.search(text) and any(MIN_WEIGHT.search(p) and not ROUND_UP.search(p) for p in parts) else [text]:
        weights = [Decimal(m.group(1)) / (1000 if m.group(2).lower()[0] in "g克" else 1) for m in _WEIGHT.finditer(part)]
        if weights and ROUND_UP.search(part):
            keep("rules", dict(rule, round_up={"kg": _plain(weights[-1]), "evidence": quote}))
        elif weights and MIN_WEIGHT.search(part) and not LIMIT.search(part) and len(set(weights)) == 1:
            keep("rules", dict(rule, minimum_weight={"kg": _plain(weights[0]), "evidence": quote}))
    divisor = re.search(r"\b([5-8]000)\b", text)
    if divisor and VOLUME.search(text):
        keep("rules", dict(rule, volume_divisor={"divisor": divisor.group(1), "evidence": quote}))
    if priced and len(list(DAYS.finditer(text))) == 1:
        return  # The time stands with the price and was read there.
    spans = list(DAYS.finditer(text)) if TRANSIT.search(text) and not NOT_TRANSIT.search(text) else []
    for days in spans:
        holders = _holders(text, [m.start() for m in spans], [days.start()])
        if len(spans) > 1 and not holders:
            break  # Several times, and the wording does not show which belongs to what. It stays on the list of things to read.
        keep("rules", dict(rule, transit={k: v for k, v in (("min", days.group(1)), ("max", days.group(2)), ("evidence", quote)) if v}, **({"destinations": sorted(holders)} if holders else {})))
    if spans:
        return
    if TRANSIT.search(text) and (start_of(text) != "not_stated" or day_type(text) != "not_stated"):
        keep("rules", dict(rule, transit_basis=dict({"evidence": quote}, **{k: v for k, v in (("from", start_of(text)), ("days", day_type(text))) if v != "not_stated"})))


def _statements(source, text, quote, codes, keep, wanted=()):
    """Propose what a sentence states. Returns the topics it settled."""
    told, add = set(), keep

    def keep(name, item):
        if add(name, item):
            told.add(item["topic"])

    entry = dict({"source": source.id, "evidence": quote}, **({"destinations": codes} if codes else {}))
    for topic, state in stated_scope(text).items():
        if state != "conflict":
            keep("statements", dict(entry, topic=topic, status=state))
    for code in dict.fromkeys([m.upper() for m in TERM.findall(text)] + (["DDP"] if DDP.search(text) else [])):
        if code in ("DDP", "DAP", "DDU"):
            keep("statements", dict(entry, topic="term", status=code))
    if BATTERY.search(text):
        for status in ("refused",) if REFUSE.search(text) and not (refuses_only_loose_batteries(text) and ACCEPT.search(text)) else ("accepted",) if ACCEPT.search(text) or _EXTRA.search(text) else ():
            keep("statements", dict(entry, topic="battery", status=status))
    elif GENERAL_CARGO.search(text):
        keep("statements", dict(entry, topic="battery", status="unconfirmed"))
    if BRAND.search(text):
        keep("statements", dict(entry, topic="brand", status={"counterfeit": "conditional"}.get(brand_stance(text), brand_stance(text))))
    if VALUE.search(text) and LIMIT.search(text):
        amounts = [r for r in find_rates(text) if r["values"] and len(r["currencies"] or ()) == 1]
        for part in re.split(r"[,，;；]", text) if len(amounts) > 1 else ():  # "≤ GBP 135 for UK, ≤ EUR 150 for EU"
            own = [r for r in find_rates(part) if r["values"] and len(r["currencies"] or ()) == 1]
            places = [c for c in find_places(part) if c != "CN"] + (sorted(EU & set(wanted)) if re.search(r"(?i)\bEU\b|\bIOSS\b|欧盟", part) else [])
            if len(own) == 1 and places:
                keep("statements", dict(entry, topic="value_limit", destinations=places, max=_plain(min(own[0]["values"])), currency=next(iter(own[0]["currencies"]))))
        if len(amounts) == 1:
            keep("statements", dict(entry, topic="value_limit", max=_plain(min(amounts[0]["values"])), currency=next(iter(amounts[0]["currencies"]))))
    weights = _WEIGHT.findall(text)
    if WEIGHT_LIMIT.search(text) and len(weights) == 1 and not weight_title(text):  # "Up to 0.5kg" above a column of prices is a step, not a limit.
        keep("statements", dict(entry, topic="weight_limit", max=_plain(Decimal(weights[0][0]) / (1000 if weights[0][1].lower()[0] in "g克" else 1))))
    pieces = re.search(r"(?i)(\d[\d,]*)\s*" + _PIECES, text)
    if pieces and MINIMUM.search(text):
        for topic in ("packaging_minimum",) if PACKAGING.search(text) else ("minimum_order",):
            keep("statements", dict(entry, topic=topic, quantity=pieces.group(1).replace(",", ""), unit="pieces"))
    date = _DATE.search(text)
    if date and re.search(r"(?i)\bvalid|有效|截止", text):
        keep("statements", dict(entry, topic="validity", date="%s-%02d-%02d" % (date.group(1), int(date.group(2)), int(date.group(3)))))
    return told


def _supply(supply, source, text, quote, rates, codes):
    """Prices per piece without a destination belong to the product, not to shipping."""
    used = set()
    for index, rate in enumerate(rates):
        if index in used or codes:
            continue
        pair = next((n for n in range(index + 1, len(rates)) if re.fullmatch(r"\s*(?:-|–|—|~|～|至|到|to)\s*", text[rate["end"]:rates[n]["start"]])), None)
        low, high = min(rate["values"]), min(rates[pair]["values"]) if pair is not None else min(rate["values"])
        used.update({index, pair})
        money = {"low": _plain(low), "high": _plain(high)} if high != low else {"amount": _plain(low)}
        if len(rate["currencies"]) == 1:
            money["currency"] = next(iter(rate["currencies"]))
        lots = lots_in(text)
        if rate["per"] is None and TOTAL.search(text) and len(lots) == 1:
            before = re.sub(r"(?i)\s*(?:(?:of|for)\s+)?\d[\d,]*\s*" + _PIECES + r"\s*", "", text[:rate["start"]].partition(":")[0]).strip(" -–—•*") if ":" in text[:rate["start"]] else ""
            label = before[-60:] or next((m.group(0) for m in re.finditer(r"(?i)\b(?:[a-z]+ )?(?:assembly|testing|packaging|labou?r|production|sample|firmware|printing)\b(?: (?:cost|fee|charge)s?)?|组装费?|测试费?|包装费?|打样费?|人工费?", text)), "Lot price")
            supply["lots"].append(dict(money, label=label[0].upper() + label[1:], quantity=_plain(lots.pop()), evidence=quote, covers=[i for i in ("assembly", "testing", "packaging", "samples", "firmware", "branding") if SUPPLY_ITEMS[i].search(text)]))
        elif _ONCE.search(text) and rate["per"] is None:
            covers = [i for i in ("tooling", "certification", "samples", "design") if SUPPLY_ITEMS[i].search(text)]
            supply["one_off"].append(dict(money, label=_label(text, rate["start"]), evidence=quote, **({"covers": covers} if covers else {})))
        elif rate["per"] == "unit" or (rate["per"] == "parcel" and re.search(r"[件套]", rate["text"])) or (pair is not None and rates[pair]["per"] == "unit") or (rate["per"] is None and rate["currencies"] and PIECE_PRICE.search(text[:rate["start"]])):
            tiers = [m for m in _TIER.finditer(text) if m.end() <= rate["start"] or m.start() >= rate["end"]]
            end = rates[pair]["end"] if pair is not None else rate["end"]
            before, after = [m for m in tiers if m.end() <= rate["start"]], [m for m in tiers if m.start() >= end]
            leads = tiers and tiers[0].start() < rates[0]["start"]  # "500 pcs: USD 9, 2000 pcs: USD 8" against "USD 9 for 500 pcs and USD 8 for 2000 pcs".
            tier = (before[-1] if before else after[0] if after else None) if leads else (after[0] if after else before[-1] if before else None)
            if tier:
                named = {"min_quantity": tier.group("low") or tier.group("from"), "max_quantity": tier.group("high")}
                money.update({k: v.replace(",", "") for k, v in named.items() if v})
            supply["prices"].append(dict(money, evidence=quote))
    for item in SUPPLY_ITEMS:
        state = scope_in(text, item)
        if state == "included" and INCLUDE.search(text) or state == "excluded" and EXCLUDE.search(text):
            supply["scope"].append({"item": item, "status": state, "evidence": quote})
    boxes = re.search(r"(?i)(\d[\d,]*)\s*(?:(?:gift |colou?r )?box(?:es)?\b|cartons?\b|bags?\b|盒|箱)", text)
    if boxes and MINIMUM.search(text) and PACKAGING.search(text):
        supply.setdefault("packaging_minimum", {"quantity": boxes.group(1).replace(",", ""), "unit": "boxes", "evidence": quote})
    pieces = re.search(r"(?i)(\d[\d,]*)\s*" + _PIECES, text) or re.search(r"(?i)\bMOQ\b\D{0,12}(\d[\d,]*)", text)
    if pieces and MINIMUM.search(text):
        supply.setdefault("packaging_minimum" if PACKAGING.search(text) else "minimum_order", {"quantity": pieces.group(1).replace(",", ""), "unit": "units", "evidence": quote})
    term = next((m.upper() for m in TERM.findall(text)), None)
    if term:
        supply.setdefault("term", {"code": term, "evidence": quote})
    days = re.search(r"(\d+)\s*(?:(?:-|–|—|~|～|至|到|to)\s*(\d+))?\s*(?:个)?\s*(?:工作日|自然日|天|(?:(?:working|business|calendar)\s+)?days?\b)", text, re.I)
    if days and re.search(r"(?i)\bproduction\b|\blead time\b|生产|交期|货期", text):
        supply.setdefault("lead_time", {k: v for k, v in (("min", days.group(1)), ("max", days.group(2)), ("evidence", quote)) if v})


# --- What the reader sees ---------------------------------------------------

def show_sources(sources, destinations, sheet=None, rows=None, whole=False):
    """Numbered lines and cell rows. Long rate sheets show headings, notes and the wanted countries."""
    out, used = [], 0
    for source in sources:
        head = "%s: %s, from %s" % (source.id, source.file_name, source.provider)
        out += ["", "=== %s ===" % head + (" same text as %s" % source.repeats if source.repeats else "")]
        out += ["! %s" % w["message"] + (" (%s)" % w["line"] if w.get("line") else "") for w in source.warnings]
        if source.repeats:
            continue
        body = _sheet_lines(source, destinations, sheet, rows, whole) if source.is_sheet else _text_lines(source, rows)
        for line in body:
            used += len(line)
            if used > TEXT_LIMIT:
                out.append("... Output stopped here. Use read with one --file and --rows FIRST-LAST to see the rest.")
                return "\n".join(out).strip()
            out.append(line)
    return "\n".join(out).strip()


def _cut(text):
    return text if len(text) <= LINE_LIMIT else text[:LINE_LIMIT] + " ..."


def _span(rows):
    match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", rows or "")
    if rows and not match:
        raise TradeError("bad_field", "--rows must look like 4-40.")
    return (int(match.group(1)), int(match.group(2) or match.group(1))) if match else None


def _text_lines(source, rows):
    wanted = _span(rows)
    for number, line in enumerate(source.lines, 1):
        if line.strip() and (not wanted or wanted[0] <= number <= wanted[1]):
            author = source.authors[number - 1]
            yield _cut("L%d%s %s" % (number, "" if author == "vendor" else " [%s]" % ("buyer" if author == "buyer" else "unclear who wrote this"), line.strip()))


def _sheet_lines(source, destinations, name, rows, whole):
    wanted = _span(rows)
    for sheet in source.sheets:
        if not sheet.cells or (name and sheet.name.casefold() != name.casefold()):
            continue
        yield "--- Sheet %s, %d rows%s ---" % (sheet.name, sheet.last_row, ", hidden" if sheet.hidden else "")
        skipped, named, last_place = 0, 0, None
        for row in range(1, sheet.last_row + 1):
            cells = sheet.row(row)
            if not cells or (wanted and not wanted[0] <= row <= wanted[1]):
                continue
            text = " ".join(t for _, t in cells)
            places = find_places(cells[0][1], cell=True) or find_places(text)
            last_place = places or (last_place if len(find_numbers(text)) else None)
            if not whole and not wanted and row > 25 and destinations and last_place and not set(last_place) & set(destinations):
                skipped += 1
                continue
            yield _cut(" | ".join("%s %s" % (address(row, c), " ".join(t.split())) for c, t in cells))
        if skipped:
            yield "(%d rows for other countries are not shown. They were read.)" % skipped
