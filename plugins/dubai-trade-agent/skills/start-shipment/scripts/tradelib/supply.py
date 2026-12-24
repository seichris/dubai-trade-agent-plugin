"""Supplier quotes for the product itself: price ranges, one-off costs and what is really in scope.

These figures stay apart from shipping. A supplier's 'turnkey' is only repeated
when every part the owner asked for is named as included.
"""

from __future__ import annotations

import re
from decimal import Decimal

from .compare import join
from .errors import TradeError
from .money import cents, check_currency, dec, find_rates, narrow, show
from .words import EXCLUDE, MINIMUM, PACKAGING, SUPPLY_ITEMS, TERM

ITEM_NAMES = {"electronics": "Electronics", "enclosure": "Enclosure", "battery": "Battery", "firmware": "Firmware", "assembly": "Assembly", "testing": "Testing", "packaging": "Packaging", "branding": "Branding",
              "certification": "Certification", "tooling": "Tooling", "mounts": "Mounts and accessories", "design": "Design", "samples": "Samples"}
TURNKEY = re.compile(r"(?i)\bturn[- ]?key\b|\bfull(?:y)? (?:package|assembled product)\b|\bcomplete (?:product|solution)\b|\bone[- ]stop\b|包工包料|整机|一站式|全包")
TOTAL = re.compile(r"(?i)\bin total\b|\btotal(?:s|ling|ing)?\b|\ball[- ]in\b|\blump sum\b|\bfor the (?:whole |entire )?(?:lot|batch|order|run)\b|\b(?:whole|entire) (?:lot|batch|order|run)\b|合计|总计|总共|总价|总费用|共(?=\s*[\d约])|整批|一共")
PRELIMINARY = re.compile(r"(?i)\bpreliminary\b|\bprovisional\b|\bapprox\w*|\babout\b|\bestimat\w*|\bindicative\b|\brough\w*|初步|预估|大约|约(?=\s*\d)|左右|暂定")
PIECES = r"(?:pcs|pieces?|units?|sets?|lamps?|个|件|台|套|只)"
_SPLIT = re.compile(r"[，,;；。!！?？\n]|\.(?=\s|$)|\bbut\b|但是?|\bhowever\b", re.I)


def read_supplier_quotes(c):
    needs = c.data.get("supplier_needs") or {}
    from .rates import _fields
    _fields(needs, {"items", "quantities"}, "supplier_needs")
    items = list(needs.get("items") or [])
    if set(items) - set(SUPPLY_ITEMS):
        raise TradeError("bad_field", "supplier_needs.items may contain %s." % ", ".join(SUPPLY_ITEMS))
    quantities = [dec(q, "quantity") for q in needs.get("quantities") or []]
    c.each("supplier_quotes", lambda item, path: c.supplier.append(_quote(c, item, path, items, quantities)))


def scope_in(text, item):
    """Is this part of the product named as included, excluded or both?"""
    states, carried = set(), None
    plain = narrow(text)
    for clause in _SPLIT.split(plain):
        excluded = EXCLUDE.search(clause)
        if SUPPLY_ITEMS[item].search(clause):
            spot = SUPPLY_ITEMS[item].search(clause)
            states.add("excluded" if excluded and (excluded.start() < spot.start() or not re.search(r"(?i)\binclud|包含|包括|(?<!不)含", clause[:spot.start()])) else carried if carried and not re.search(r"(?i)\binclud|(?<!不)(?:包含|包括|含)", clause) else "included")
        carried = "excluded" if excluded and not re.search(r"(?i)\bnot included\b|另计|另付|另收", clause) else carried if clause.strip() and len(clause.strip()) < 30 and not re.search(r"(?i)\binclud|包含|包括|(?<!不)含", clause) else None
    return "conflict" if len(states) > 1 else states.pop() if states else None


def _figures(c, source, item, what, per="parcel"):
    """A price or a price range with its evidence."""
    low = dec(item.get("low", item.get("amount")), what)
    high = dec(item.get("high", item.get("amount", low)), what)
    if high < low:
        raise TradeError("bad_number", "%s: high is below low." % what)
    reference = source.claim(item.get("evidence"), what)
    unit = source.find(item["unit_evidence"], what + " unit") if item.get("unit_evidence") else None
    currency = check_currency(item["currency"]) if item.get("currency") else None
    if per is None:  # A one-off cost has no unit.
        for amount in {low, high}:
            currency = _once(c, reference, amount, currency, what, unit)
        notes = []
    else:
        currency, _, notes = c.figure(reference, low, per, currency, what, unit, product=True)
        c.figure(reference, high, per, currency, what, unit, product=True)
    source.cite(reference, {low, high})
    if unit:
        source.cite(unit)
    return {"low": low, "high": high, "currency": currency, "reference": reference, "notes": notes}


def lots_in(text):
    """Quantities a text names as pieces: 'for 200 units' -> {200}."""
    return {Decimal(n.replace(",", "")) for n in re.findall(r"(?i)(\d[\d,]*)\s*" + PIECES, narrow(text))}


def _thing(label):
    return re.sub(r"(?i)\s+(?:costs?|fees?|charges?|price)$", "", label[0].lower() + label[1:] if label[1:2].islower() else label)


def _refuse_lot(reference, what):
    if TOTAL.search(narrow(reference["text"])) and lots_in(reference["text"]):
        raise TradeError("lot_total", "%s: this wording gives a total for a whole lot. Enter it under lots, with its quantity." % what, excerpt=reference["text"][:200])


def _once(c, reference, amount, currency, what, unit):
    from .money import currencies_in, find_money
    from .rates import numbers_in
    text = reference["text"]
    if amount not in numbers_in(text):
        raise TradeError("evidence_mismatch", "%s: %s is not in the quoted wording." % (what, amount), excerpt=text[:200])
    options = next((m["currencies"] for m in find_money(text) if amount in m["values"]), None)
    if options is None:
        marks = currencies_in(unit["text"] if unit else text)
        options = set.union(*marks) if marks else None
    if not options:
        raise TradeError("currency_missing", "%s: no currency is written beside %s." % (what, amount), excerpt=text[:200])
    if currency is None and len(options) == 1:
        return next(iter(options))
    if currency not in options:
        raise TradeError("currency_unclear" if currency is None else "currency_mismatch", "%s: the document says %s." % (what, " or ".join(sorted(options))), excerpt=text[:200])
    return currency


def _range(low, high, currency):
    return show(low, currency) if low == high else "%s to %s" % (show(low, currency), show(high))


def _quote(c, item, path, needed, quantities):
    from .rates import _fields, _label, _plain, make_transit, numbers_in
    _fields(item, {"source", "product", "prices", "one_off", "lots", "scope", "minimum_order", "packaging_minimum", "term", "lead_time", "ignore_turnkey"}, path)
    source = c.source(item)
    quote = {"id": path, "provider": source.provider, "source": source.id, "product": _label(item.get("product") or "Product", "product"), "prices": [], "one_off": [], "lots": [], "scope": [], "estimates": [], "limits": [], "flags": [], "questions": [],
             "term": None, "lead_time": None, "broken": False}

    def ask(flag, question=None, reference=None):
        quote["flags"].append({"text": flag, "reference": reference})
        if question and question not in quote["questions"]:
            quote["questions"].append(question)

    def step(where, action):
        done = c.attempt("%s.%s" % (path, where), action, source=source.id)
        quote["broken"] = quote["broken"] or done is None
        return done

    def price(entry):
        _fields(entry, {"min_quantity", "max_quantity", "low", "high", "amount", "currency", "evidence", "unit_evidence", "quantity_evidence"}, "A price")
        _refuse_lot(source.find(entry.get("evidence"), "Unit price"), "Unit price")
        result = _figures(c, source, entry, "Unit price")
        spot = source.claim(entry["quantity_evidence"], "Quantity") if entry.get("quantity_evidence") else result["reference"]
        for name in ("min_quantity", "max_quantity"):
            result[name] = dec(entry[name], name) if entry.get(name) is not None else None
            if result[name] is not None and result[name] not in numbers_in(spot["text"]):
                raise TradeError("evidence_mismatch", "Unit price: the quoted wording does not name the quantity %s." % _plain(result[name]), excerpt=spot["text"][:200])
        result["text"] = "%s per unit" % _range(result["low"], result["high"], result["currency"])
        result["quantity"] = ("%s to %s units" % (_plain(result["min_quantity"]), _plain(result["max_quantity"])) if result["max_quantity"] is not None and result["min_quantity"] is not None else "from %s units" % _plain(result["min_quantity"]) if result["min_quantity"] is not None
                              else "up to %s units" % _plain(result["max_quantity"]) if result["max_quantity"] is not None else "quantity not stated")
        return result

    for index, entry in enumerate(item.get("prices") or []):
        found = step("prices[%d]" % index, lambda: price(entry))
        if found:
            quote["prices"].append(found)

    def once(entry):
        _fields(entry, {"label", "amount", "low", "high", "currency", "evidence", "covers"}, "A one-off cost")
        _refuse_lot(source.find(entry.get("evidence"), "One-off cost"), "One-off cost")
        result = _figures(c, source, entry, "One-off cost", None)
        result.update(label=_label(entry.get("label"), "One-off label"), text=_range(result["low"], result["high"], result["currency"]), covers=[i for i in entry.get("covers") or [] if i in SUPPLY_ITEMS])
        return result

    for index, entry in enumerate(item.get("one_off") or []):
        found = step("one_off[%d]" % index, lambda: once(entry))
        if found:
            quote["one_off"].append(found)

    def lot(entry):
        """One amount for a whole lot. The price per unit is only a way to read it, and only for that quantity."""
        _fields(entry, {"label", "quantity", "amount", "low", "high", "currency", "evidence", "covers"}, "A lot")
        quantity = dec(entry.get("quantity"), "Lot quantity")
        reference = source.claim(entry.get("evidence"), "Lot price")
        text = reference["text"]
        if quantity == 0 or quantity not in lots_in(text):
            raise TradeError("evidence_mismatch", "Lot price: the quoted wording does not name %s units." % _plain(quantity), excerpt=text[:200])
        low, high = dec(entry.get("low", entry.get("amount")), "lot price"), dec(entry.get("high", entry.get("amount", entry.get("low"))), "lot price")
        if any(r["per"] == "unit" and {low, high} & r["values"] for r in find_rates(text)):
            raise TradeError("unit_mismatch", "Lot price: the document gives this amount per unit, not for the whole lot.", excerpt=text[:200])
        if not TOTAL.search(narrow(text)):
            raise TradeError("evidence_too_weak", "Lot price: the wording does not say that this amount is the total for the lot. It could be per unit. Ask.", excerpt=text[:200])
        result = _figures(c, source, {k: v for k, v in entry.items() if k in ("amount", "low", "high", "currency", "evidence")}, "Lot price", None)
        each = [cents(result[k] / quantity) for k in ("low", "high")]
        exact = all((result[k] / quantity) == e for k, e in zip(("low", "high"), each))
        covers = list(entry.get("covers") or [])
        wrong = [i for i in covers if i not in SUPPLY_ITEMS or not SUPPLY_ITEMS[i].search(narrow(text))]
        if wrong:
            raise TradeError("evidence_mismatch", "Lot price: the wording does not mention %s." % join([ITEM_NAMES.get(i, i).lower() for i in wrong]), excerpt=text[:200])
        source.cite(reference, all_figures=True)
        result.update(label=_label(entry.get("label"), "Lot label"), quantity=quantity, covers=covers, text="%s in total for %s units" % (_range(result["low"], result["high"], result["currency"]), _plain(quantity)),
                      each="%s%s per unit, for this lot of %s only" % ("" if exact else "about ", _range(each[0], each[1], result["currency"]), _plain(quantity)), preliminary=bool(PRELIMINARY.search(narrow(reference["sentence"]))))
        return result

    for index, entry in enumerate(item.get("lots") or []):
        found = step("lots[%d]" % index, lambda: lot(entry))
        if found:
            quote["lots"].append(found)
            if found["preliminary"]:
                ask("%s is a preliminary or approximate amount, not a fixed price." % found["label"], "What is your final price for %s for %s units?" % (_thing(found["label"]), _plain(found["quantity"])), found["reference"])
            others = [q for q in quantities if q != found["quantity"]]
            if others:
                ask("%s is priced for %s units only. It was not carried over to %s units." % (found["label"], _plain(found["quantity"]), join([_plain(q) for q in others])),
                    "You quoted %s for %s units. What does it cost for %s units?" % (_thing(found["label"]), _plain(found["quantity"]), join([_plain(q) for q in others])), found["reference"])

    seen = {}
    for price in quote["prices"]:
        rival = seen.setdefault(price["quantity"], price)
        if rival is not price and rival["text"] != price["text"]:
            ask("Two different unit prices are entered for %s: %s and %s. Check which quantity each belongs to." % (price["quantity"], rival["text"], price["text"]), None, price["reference"])
            quote["broken"] = True
    stated = {}

    def scope(entry):
        _fields(entry, {"item", "status", "evidence"}, "A scope entry")
        name, status = entry.get("item"), entry.get("status")
        if name not in SUPPLY_ITEMS or status not in ("included", "excluded", "not_relevant"):
            raise TradeError("bad_field", "A scope entry needs item (%s) and status included, excluded or not_relevant." % ", ".join(SUPPLY_ITEMS))
        reference = source.claim(entry.get("evidence"), "Scope")
        said = scope_in(reference["text"], name)
        if status != "not_relevant" and said != status:
            raise TradeError("evidence_mismatch", "%s: this wording %s." % (ITEM_NAMES[name], "does not mention it" if said is None else "says it is both included and excluded" if said == "conflict" else "says it is %s" % said), excerpt=reference["text"][:200])
        source.cite(reference)
        return name, status, reference

    for index, entry in enumerate(item.get("scope") or []):
        found = step("scope[%d]" % index, lambda: scope(entry))
        if found and found[1] != "not_relevant":
            stated.setdefault(found[0], []).append(found[1:])
        elif found:
            stated.setdefault(found[0], [])
    turnkey = None
    for reference in source.statements():
        text = narrow(reference["text"])
        turnkey = turnkey or (reference if TURNKEY.search(text) and not EXCLUDE.search(text) else None)
        for name in SUPPLY_ITEMS:  # Exclusions count even when the reading missed them.
            if scope_in(text, name) == "excluded" and EXCLUDE.search(text) and not any(s == "excluded" for s, _ in stated.get(name, [])) and not (name in stated and not stated[name]):
                stated.setdefault(name, []).append(("excluded", reference))
    priced = {i for o in quote["one_off"] for i in o["covers"]}
    for name in sorted(set(needed) | set(stated), key=list(SUPPLY_ITEMS).index):
        kinds = {s for s, _ in stated.get(name, [])}
        lots = [l for l in quote["lots"] if name in l["covers"]]
        state = "conflict" if len(kinds) > 1 else "lot_only" if lots and not kinds else "priced" if name in priced and kinds != {"included"} else kinds.pop() if kinds else "not_stated"
        reference = next((r for _, r in stated.get(name, [])), None) or next((o["reference"] for o in quote["one_off"] + quote["lots"] if name in o["covers"]), None)
        quote["scope"].append({"item": name, "name": ITEM_NAMES[name], "needed": name in needed, "state": state, "text": {"included": "Included", "excluded": "Not included", "priced": "Priced separately", "conflict": "Contradictory", "not_stated": "Not stated", "lot_only": "Priced for %s units only" % join([_plain(l["quantity"]) for l in lots])}[state], "reference": reference})
    missing = [s for s in quote["scope"] if s["needed"] and s["state"] in ("excluded", "not_stated", "conflict", "lot_only")]
    for entry in missing:
        name = entry["name"].lower()
        if entry["state"] == "lot_only" and not quote["prices"]:
            continue  # The lot itself already carries that question.
        ask("%s: %s." % (entry["name"], entry["text"].lower()), {"excluded": "What would you charge to include %s?", "not_stated": "Does your unit price include %s?", "conflict": "Your quote says both that %s is included and that it is not. Which is right?", "lot_only": "Is %s part of your unit price, or always charged on top?"}[entry["state"]] % name, entry["reference"])
    quote["complete_scope"] = bool(needed) and not missing
    if turnkey and missing:
        ask("The supplier calls this turnkey or complete, but %s %s not covered or not confirmed." % (join([m["name"].lower() for m in missing]), "is" if len(missing) == 1 else "are"), None, turnkey)

    for field, name in (("minimum_order", "Minimum order"), ("packaging_minimum", "Packaging minimum")):
        if item.get(field):
            def minimum(entry=item[field], name=name, field=field):
                _fields(entry, {"quantity", "unit", "evidence"}, field)
                quantity, reference = dec(entry.get("quantity"), name), source.claim(entry.get("evidence"), name)
                if quantity not in numbers_in(reference["text"]) or not MINIMUM.search(narrow(reference["sentence"])) or (field == "packaging_minimum" and not PACKAGING.search(narrow(reference["sentence"]))):
                    raise TradeError("evidence_mismatch", "%s: the wording does not state %s." % (name, _plain(quantity)), excerpt=reference["text"][:200])
                source.cite(reference, all_figures=True)
                return {"name": name, "quantity": quantity, "unit": str(entry.get("unit") or "pieces"), "text": "%s %s %s" % (name, _plain(quantity), entry.get("unit") or "pieces"), "reference": reference}
            found = step(field, minimum)
            if found:
                quote["limits"].append(found)
                low = [q for q in quantities if q < found["quantity"]]
                if low:
                    ask("%s applies. You asked about %s." % (found["text"], join([_plain(q) for q in low])), "Your %s is %s %s. What would it cost for %s?" % (name.lower(), _plain(found["quantity"]), found["unit"], join([_plain(q) for q in low])), found["reference"])
    if item.get("term"):
        def term():
            _fields(item["term"], {"code", "evidence"}, "term")
            reference, code = source.claim(item["term"].get("evidence"), "Delivery term"), str(item["term"].get("code") or "").upper()
            if code not in {m.upper() for m in TERM.findall(narrow(reference["text"]))}:
                raise TradeError("evidence_mismatch", "The wording does not state %s." % code, excerpt=reference["text"][:200])
            return {"code": code, "reference": reference}
        quote["term"] = step("term", term)
    if quote["term"] is None:
        ask("No delivery term such as EXW or FOB is stated.", "Is your price EXW, FCA or FOB, and at which place?")
    if item.get("lead_time"):
        def lead():
            entry = _fields(item["lead_time"], {"min", "max", "days", "from", "evidence"}, "lead_time")
            reference, low = source.claim(entry.get("evidence"), "Lead time"), dec(entry.get("min"), "lead time")
            return make_transit(low, dec(entry["max"], "lead time") if entry.get("max") is not None else low, entry.get("days"), entry.get("from"), reference, "Lead time")
        quote["lead_time"] = step("lead_time", lead)
    if quote["lead_time"] is None:
        ask("No production time is stated.", "What is your production time, in working or calendar days, and when does it start?")
    elif "not_stated" in (quote["lead_time"]["days"], quote["lead_time"]["from"]):
        ask("The production time leaves its start or the kind of days open.", "Is your production time in working or calendar days, and from which moment does it count?", quote["lead_time"]["reference"])

    for quantity in quantities if quote["prices"] or not quote["lots"] else ():
        fitting = [p for p in quote["prices"] if (p["min_quantity"] is None or quantity >= p["min_quantity"]) and (p["max_quantity"] is None or quantity <= p["max_quantity"])]
        best = max((p["min_quantity"] or 0 for p in fitting), default=None)
        fitting = [p for p in fitting if (p["min_quantity"] or 0) == best]
        if len(fitting) != 1:
            quote["estimates"].append({"quantity": quantity, "text": "No single price for %s units" % _plain(quantity), "calculation": None})
            ask("%s units: %s." % (_plain(quantity), "no price covers this quantity" if not fitting else "several prices apply"), "What is your unit price for %s units?" % _plain(quantity))
            continue
        p = fitting[0]
        low, high = cents(p["low"] * quantity), cents(p["high"] * quantity)
        once_only = [o for o in quote["one_off"] if o["currency"] == p["currency"]]
        extra_low, extra_high = sum((o["low"] for o in once_only), Decimal(0)), sum((o["high"] for o in once_only), Decimal(0))
        text = "%s for %s units" % (_range(low, high, p["currency"]), _plain(quantity))
        calculation = "%s × %s" % (_plain(quantity), _range(p["low"], p["high"], p["currency"]))
        if once_only:
            text = "%s, with one-off costs" % (_range(low + extra_low, high + extra_high, p["currency"]))
            calculation += " + one-off %s" % _range(extra_low, extra_high, p["currency"])
        others = [o for o in quote["one_off"] if o["currency"] != p["currency"]]
        if others:
            text += ", plus %s" % join(["%s %s" % (o["label"], o["text"]) for o in others])
        same_lot = [l for l in quote["lots"] if l["quantity"] == quantity]
        if same_lot:
            text += ". Quoted separately for this lot: %s" % join(["%s %s" % (l["label"], _range(l["low"], l["high"], l["currency"])) for l in same_lot])
        quote["estimates"].append({"quantity": quantity, "low": low + extra_low, "high": high + extra_high, "currency": p["currency"], "text": text, "calculation": calculation, "reference": p["reference"],
                                   "covers": "Every part you asked for" if quote["complete_scope"] else "Only the listed scope" + (". Missing: %s" % join([m["name"].lower() for m in missing]) if missing else "")})
    if any(p["low"] != p["high"] for p in quote["prices"]):
        ask("The unit price is a range, not a fixed price.", "What decides where in your price range our order falls?", next(p["reference"] for p in quote["prices"] if p["low"] != p["high"]))
    return quote
