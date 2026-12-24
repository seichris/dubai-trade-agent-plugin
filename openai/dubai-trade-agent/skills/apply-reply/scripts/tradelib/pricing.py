"""Price every matched offer, explain what is open, and rank only complete ones."""

from __future__ import annotations

import re
from decimal import ROUND_CEILING, Decimal

from .bands import fits
from .compare import join
from .money import cents, dec, narrow, show
from .percent import BASES, freight_total_only
from .places import NAMES, find_places
from .rates import _names_weight, _plain, grams, numbers_in, stated_scope, transit_text
from .tables import weight_title
from .words import (BATTERY, BRAND, CONDITIONAL, DAP, DAYS, DDP, DOCUMENT, FIXED_BASE, FREIGHT_BASE, LIMIT, MIN_WEIGHT, MINIMUM, NOT_TRANSIT, PACKAGING, REPLACES, REVISION, ROUND_UP, SCOPE_TOPICS, TERM, TOPIC_NAMES, TOPICS, TRANSIT, VALUE, VOLUME, WEIGHT_LIMIT, floor_in, squash)

STATUS = {"complete": "Complete", "conditional": "Price complete, conditions open", "incomplete": "Not comparable yet", "refused": "Not available for this parcel", "superseded": "Replaced by a newer price"}
SCOPE_WORDS = {"included": "Included", "priced": "Priced", "excluded": "Not included", "conditional": "Depends", "conflict": "Contradictory", "unresolved": "Price open", "not_stated": "Not stated"}
ASK_SCOPE = {"pickup": "Does your price include pickup%s? If not, what do you charge?", "customs": "Does your price include import customs clearance? If not, what do you charge?",
             "duties": "Are import duties and taxes included in your price? If not, who pays them and on what value?", "delivery": "Does your price include delivery to the recipient's door?"}


def price_everything(c):
    if c.cards and not c.options:
        from .errors import TradeError
        raise TradeError("missing_field", "shipment.parcels needs at least one parcel weight, for example 0.3 kg.")
    gaps = []
    cards = [card for card in c.cards if not c.sources[card["source"]].repeats]
    for option in c.options:
        for group in _groups(cards):
            chosen = _pick(c, group, option)
            if not chosen and group[0]["destination"] in c.destinations:
                gaps.append({"provider": group[0]["provider"], "service": group[0]["service"], "goods": group[0]["goods"], "destination": group[0]["destination"], "parcel": option["id"], "source": group[0]["source"]})
            c.lanes += [_lane(c, card, option, billed, extra) for card, billed, extra in chosen]
    gaps = [g for g in gaps if not any((l["provider"], l["destination"], l["parcel"]) == (g["provider"], g["destination"], g["parcel"]) and all(not l[k] or not g[k] or squash(l[k]) == squash(g[k]) for k in ("service", "goods")) for l in c.lanes)]  # Another document has it.
    c.lanes.sort(key=lambda l: (c.destinations.index(l["destination"]) if l["destination"] in c.destinations else 99, [o["id"] for o in c.options].index(l["parcel"]), l["provider"].casefold(), l["service"], l["source"]))
    for number, lane in enumerate(c.lanes, 1):
        lane["id"] = "L%d" % number
    for lane in c.lanes:
        _share(c, lane)
    _unsettled_changes(c)
    unread = _unread(c)
    for lane in c.lanes:
        for item in unread:
            if item["provider"] == lane["provider"] and item.get("for", "lanes") == "lanes":
                lane["reasons"].append(_reason("reading", "%s, %s contains a figure that was not read: %s." % (item["source"], item["where"], item["text"]), None, None, "reader"))
    for lane in c.lanes:
        finish_totals(c, lane)
    discrepancies = _discrepancies(c)
    for lane in c.lanes:
        _settle(lane)
    no_price = [{"provider": p, "destination": d} for p in sorted({l["provider"] for l in cards}) for d in c.destinations if not any(x["provider"] == p and x["destination"] == d for x in cards)]
    services = {}
    for card in c.cards:
        if card["service"]:
            services.setdefault(card["provider"], {}).setdefault(card["service"], set()).add(card["destination"])
    for provider, named in sorted(services.items()):
        offered = set().union(*named.values())
        if 1 < len(named) <= 12:  # Longer rate cards would only fill the page.
            no_price += [{"provider": provider, "service": service, "destination": d} for service, places in named.items() for d in c.destinations if d in offered - places]
    conflicts = _battery_specs(c)
    supply = c.supplier
    return {"title": c.data.get("title") or "Rate comparison", "synthetic": bool(c.data.get("synthetic")), "checked": c.data.get("checked") is not False, "currency": c.currency, "product": c.product,
            "parcels": [{"id": o["id"], "weight": grams(o["weight"])} for o in c.options], "parcels_per_shipment": _plain(c.count) if c.count else None, "needs": c.needs, "destinations": c.destinations,
            "declared_value": show(c.value["amount"], c.value["currency"]) if c.value else None,
            "fx": ["1 %s = %s %s, %s, %s" % (k, _plain(v["rate"]), c.currency, v["as_of"], v["source"]) for k, v in sorted(c.fx.items())],
            "lanes": c.lanes, "ranking": [_rank(c, d, o["id"]) for d in c.destinations for o in c.options if any(l["destination"] == d and l["parcel"] == o["id"] for l in c.lanes)],
            "discrepancies": discrepancies, "conflicts": conflicts, "gaps": gaps, "not_offered": no_price, "unmatched_rows": c.unmatched_rows, "supplier_quotes": supply, "points": _points(c),
            "unread": unread, "owner_todo": _owner_todo(c), "other_terms": [{"provider": s["provider"], "text": s["text"], "reference": s["reference"]} for s in c.statements if s["topic"] == "other" and s["status"] == "note"],
            "statement_notes": [{"provider": s["provider"], "text": n} for s in c.statements for n in s["notes"] if "you confirmed" in n], "problems": c.problems, "notes": c.notes, "buyer_questions": _open_buyer_questions(c), "questions": _questions(c, conflicts, discrepancies),
            "revisions": [{"newer": r["newer"], "older": r["older"], "reference": r["reference"]} for r in c.revisions],
            "sources": [{"id": s.id, "file": s.file_name, "provider": s.provider, "date": s.date, "repeats": s.repeats, "warnings": s.warnings} for s in c.sources.values()]}


def _reason(kind, text, question=None, reference=None, who="provider", about=None):
    return {"kind": kind, "text": text, "question": question, "reference": reference, "for": who, "about": about}


# --- Choosing the row for a weight -----------------------------------------

def _groups(cards):
    groups = {}
    for card in cards:
        groups.setdefault((card["provider"], card["source"], squash(card["service"]), squash(card["goods"]), card["destination"]), []).append(card)
    return list(groups.values())


def _rules(c, card):
    rules, order, wide = {}, _age(c), {}
    for entry in sorted(c.rules, key=lambda e: (order[e["source"]], sum(map(bool, e["limits"].values())))):  # A revision overrides what it repeats, and a rule for one country the general one.
        if entry["provider"] == card["provider"] and c.applies(entry["limits"], card):
            for name, rule in entry["rules"].items():
                scope = (entry["source"], sum(map(bool, entry["limits"].values())))
                if name in rules and wide[name][0] == scope and _rule_value(rules[name]) != _rule_value(rule):
                    wide[name][1].append(rule)
                else:
                    wide[name] = (scope, [])
                rules[name] = rule
    rules["rivals"] = {name: others for name, (_, others) in wide.items() if others and name not in card["rules"]}
    rules.update(card["rules"])
    return rules


def _rule_value(rule):
    return rule.get("value") or (rule.get("min"), rule.get("max")) if "min" in rule or "value" in rule else (rule.get("days"), rule.get("from"))


def _age(c):
    """Sources in reading order, with every revision after the documents it replaces."""
    order = {name: (0, n) for n, name in enumerate(c.sources)}
    for r in c.revisions:
        order[r["newer"]] = (max([order[r["newer"]][0]] + [order[o][0] + 1 for o in r["older"]]), order[r["newer"]][1])
    return order


def _current(c, lane, entries, key):
    """Drop what a revision restates. What it leaves out still applies to its prices, but only with a question."""
    result = []
    for entry in entries:
        newer = [r for r in c.revisions if entry["source"] in r["older"] and c.applies(r["limits"], lane)]
        if any(key(other) == key(entry) and other["source"] == r["newer"] for r in newer for other in entries):
            continue
        if any(r["newer"] == lane["source"] for r in newer):
            lane["reasons"].append(_reason("condition", "%s does not repeat every term of %s. The earlier terms were used where it is silent." % (lane["source"], entry["source"]),
                                           "Do the other terms of your earlier offer still apply to your new prices to %s?" % lane["country"], entry["reference"]))
        result.append(entry)
    return result


def _billed(c, card, option):
    """Billed weight for one parcel, how it was worked out, and what is missing."""
    rules, weight, steps, reasons = _rules(c, card), option["weight"], [grams(option["weight"])], []
    volume = rules.get("volume_divisor")
    if volume:
        if option["size"]:
            volumetric = option["size"][0] * option["size"][1] * option["size"][2] / volume["value"]
            steps.append("volume weight %s kg" % _plain(volumetric.quantize(Decimal("0.001"))))
            weight = max(weight, volumetric)
        else:
            reasons.append(_reason("price", "This quote also bills by volume, and the parcel size is not given.", None, volume["reference"], "owner"))
    minimum = rules.get("minimum_weight")
    if minimum and minimum["billed_per"] == "parcel" and minimum["value"] > weight:
        weight = minimum["value"]
        steps.append("minimum %s" % grams(weight))
    for name in ("minimum_weight", "round_up", "volume_divisor"):
        if rules["rivals"].get(name):
            reasons.append(_reason("conflict", "The same document states two different rules for the %s: “%s”" % ({"minimum_weight": "minimum billed weight", "round_up": "rounding", "volume_divisor": "volume weight"}[name], _short(rules["rivals"][name][0]["reference"])), "Your quote gives two different rules on billed weight. Which one applies?", rules["rivals"][name][0]["reference"]))
    rounding = rules.get("round_up")
    if rounding:
        rounded = (weight / rounding["value"]).to_integral_value(rounding=ROUND_CEILING) * rounding["value"]
        if rounded != weight:
            weight = rounded
            steps.append("rounded up to %s" % grams(weight))
    return {"weight": weight, "steps": steps, "reasons": reasons, "rules": rules}


def _pick(c, group, option):
    """The rows whose weight band contains this parcel. Two rows on an open edge both stay, marked."""
    found = {"yes": [], "edge": []}
    ladder = []
    for card in group:
        billed = _billed(c, card, option)
        if not _charges(card, option):
            continue
        band = card["band"]
        if band is None:
            found["yes"].append((card, billed, []))
        elif band.get("step"):
            if band["low"] >= billed["weight"]:
                ladder.append((card, billed, []))
        else:
            fit = fits(band, billed["weight"])
            if fit != "no":
                found[fit].append((card, billed, []))
    if ladder:
        lowest = min(card["band"]["low"] for card, _, _ in ladder)
        for card, billed, _ in ladder:
            if card["band"]["low"] == lowest:
                extra = []
                if lowest != billed["weight"]:
                    extra = [_reason("condition", "The table lists %s, not %s. This uses the next listed weight." % (grams(lowest), grams(billed["weight"])), "Do you bill %s at the %s price?" % (grams(billed["weight"]), grams(lowest)), _where_band(card))]
                    billed = dict(billed, weight=lowest, steps=billed["steps"] + ["next listed weight %s" % grams(lowest)])
                found["yes"].append((card, billed, extra))
    capped = {card["band"]["high"] for card, _, _ in found["yes"] if card["band"] and card["band"]["low"] == 0 and card["band"]["high"]}
    if len(capped) > 1:  # "Up to 0.3 kg" and "up to 0.5 kg" both hold 300 g. The smaller step is its price.
        found["yes"] = [x for x in found["yes"] if not (x[0]["band"] and x[0]["band"]["low"] == 0 and x[0]["band"]["high"] in capped - {min(capped)})]
    if found["yes"]:
        return found["yes"]
    if len(found["edge"]) > 1:
        text = "%s sits on the edge of two weight bands (%s)." % (grams(found["edge"][0][1]["weight"]), " and ".join(card["band"]["text"] for card, _, _ in found["edge"]))
        return [(card, billed, [_reason("conflict", text, "Which weight band applies to exactly %s?" % grams(billed["weight"]), _where_band(card))]) for card, billed, _ in found["edge"]]
    return found["edge"]


def _where_band(card):
    return card["references"][-1] if card["references"] else card["charges"][0]["reference"] if card["charges"] else None


def _charges(card, option):
    return [ch for ch in card["charges"] if ch["for"] in (None, option["id"])]


# --- What the provider says elsewhere ---------------------------------------

def _share(c, lane):
    """Facts that another current document of the provider states for the same service, so they are not asked again."""
    linked = [{r["newer"], *r["older"]} for r in c.revisions if c.applies(r["limits"], lane)]
    others = [o for o in c.lanes if o["source"] != lane["source"] and (o["provider"], o["destination"], o["parcel"]) == (lane["provider"], lane["destination"], lane["parcel"])
              and all(not lane[k] or not o[k] or squash(o[k]) == squash(lane[k]) for k in ("service", "goods")) and not any({o["source"], lane["source"]} <= pair for pair in linked)]
    if not others:
        return

    def drop(about):
        lane["reasons"] = [r for r in lane["reasons"] if r.get("about") != about]

    times = {o["transit"]["text"]: o for o in others if o["transit"] and not o["transit"].get("shared")}
    if lane["transit"] is None and len(times) == 1:
        other = next(iter(times.values()))
        drop("transit")
        lane["transit"] = dict(other["transit"], shared=True)
        lane["references"] = lane["references"] + [other["transit"]["reference"]]
        lane["reasons"] += [r for r in other["reasons"] if r.get("about") == "transit"]
    if any(o["components"]["minimum"] for o in others):
        drop("minimum")
    if lane["battery"]["state"] == "unconfirmed" and {o["battery"]["state"] for o in others} == {"accepted"}:
        drop("battery")
        lane["battery"] = dict(others[0]["battery"])
        lane["notes"].append("Battery acceptance comes from another document of this provider: %s, %s." % (lane["battery"]["reference"]["source"], lane["battery"]["reference"]["where"]))


# --- One offer --------------------------------------------------------------

def _lane(c, card, option, billed, extra):
    lane = {"id": None, "provider": card["provider"], "service": card["service"], "goods": card["goods"], "destination": card["destination"], "country": NAMES[card["destination"]], "parcel": option["id"], "source": card["source"],
            "band": card["band"]["text"] if card["band"] else None, "billed_weight": grams(billed["weight"]), "billed_steps": billed["steps"], "lines": [], "open_fees": [], "reasons": list(extra) + list(billed["reasons"]),
            "notes": list(card["notes"]), "references": card["references"], "assumed_service": card["assumed_service"], "same_as": None, "also_in": [], "superseded_by": None}
    for text in card["broken"]:
        lane["reasons"].append(_reason("reading", text, None, None, "reader"))
    for text, question, reference in card["repeated"]:
        lane["reasons"].append(_reason("conflict", text, question, reference))
    for charge in _charges(card, option):
        _charge_line(c, lane, charge, billed)
    lane["base_price"] = _sum(c, [l for l in lane["lines"]])
    lane["components"] = {"kg": sorted((l["currency"], _plain(l["rate"]), _plain(l["step"] or 1)) for l in lane["lines"] if l["per"] == "kg"), "fixed": sorted((l["currency"], _plain(l["rate"])) for l in lane["lines"] if l["per"] != "kg"),
                          "minimum": _plain(billed["rules"]["minimum_weight"]["value"]) if billed["rules"].get("minimum_weight") else None}
    _fee_lines(c, lane, card)
    _scope(c, lane, card)
    _conditions(c, lane, card, option, billed)
    for name in ("minimum_weight", "round_up", "volume_divisor"):
        if name in billed["rules"]:
            lane["references"] = lane["references"] + [billed["rules"][name]["reference"]]
    lane["transit"] = None if billed["rules"]["rivals"].get("transit") else _transit(billed["rules"])
    if lane["transit"] and lane["transit"].get("basis_reference"):
        lane["references"] = lane["references"] + [lane["transit"]["basis_reference"]]
    if billed["rules"]["rivals"].get("transit"):
        several = [billed["rules"]["transit"]] + billed["rules"]["rivals"]["transit"]
        lane["reasons"].append(_reason("note", "The document gives several transit times, and the reading does not say which one belongs to this service.", "Which transit time applies to %s to %s?" % (lane["service"] or "your service", lane["country"]), several[0]["reference"], about="transit"))
    elif lane["transit"] is None:
        lane["reasons"].append(_reason("note", "No transit time is stated.", "What is the transit time to %s, in working or calendar days, and when does it start?" % lane["country"], about="transit"))
    elif "not_stated" in (lane["transit"]["days"], lane["transit"]["from"]):
        lane["reasons"].append(_reason("note", "The transit time leaves open %s." % join([t for t, k in (("working or calendar days", "days"), ("when it starts", "from")) if lane["transit"][k] == "not_stated"]),
                                       "For your transit time to %s, %s?" % (lane["country"], " and ".join([t for t, k in (("are these working or calendar days", "days"), ("from which moment do the days count", "from")) if lane["transit"][k] == "not_stated"])), lane["transit"]["reference"], about="transit"))
    if any(l["per"] == "kg" for l in lane["lines"]) and not billed["rules"].get("minimum_weight"):
        lane["reasons"].append(_reason("note", "No minimum billed weight is stated.", "Is there a minimum billed weight per parcel?", about="minimum"))
    return lane


def _transit(rules):
    transit, basis = rules.get("transit"), rules.get("transit_basis")
    if not transit:
        return None
    result = {k: transit[k] for k in ("text", "min", "max", "days", "from", "reference")}
    if basis:
        for name in ("days", "from"):
            if result[name] == "not_stated" and basis[name]:
                result.update({name: basis[name], "basis_reference": basis["reference"]})
        result["text"] = transit_text(result["min"], result["max"], result["days"], result["from"])
    return result


def _line(label, amount, currency, calculation, reference, level="parcel", **more):
    return dict({"label": label, "amount": amount, "currency": currency, "calculation": calculation, "reference": reference, "level": level, "per": None, "rate": None, "step": None, "role": "freight", "covers": [], "notes": [], "unit_reference": None}, **more)


def _charge_line(c, lane, charge, billed):
    if charge["amount"] is None:
        lane["reasons"].append(_reason("price", "%s %s." % (charge["label"], charge["why"]), "What do you charge for %s to %s?" % (charge["label"], lane["country"]), charge["reference"]))
        lane["open_fees"].append({"label": charge["label"], "why": "no price", "candidates": [], "reference": charge["reference"], "part": charge["role"]})
        return
    level, notes, rate = "parcel", list(charge["notes"]), charge["amount"]
    if charge.get("open"):
        lane["reasons"].append(_reason("price", "%s: “%s” is %s, not a fixed one." % (charge["label"], _short(charge["reference"]), charge["open"]), "What is your exact price for %s for our parcels to %s?" % (_lower(charge["label"]), lane["country"]), charge["reference"]))
    if charge["per"] == "kg":
        weight, step, minimum = billed["weight"], charge["step"], billed["rules"].get("minimum_weight")
        if charge["after"] is not None:
            weight = max(Decimal(0), weight - charge["after"])
        if minimum and minimum["billed_per"] == "shipment":
            if c.count is None:
                lane["reasons"].append(_reason("price", "A minimum of %s applies to the whole shipment, and the number of parcels is not given." % grams(minimum["value"]), None, minimum["reference"], "owner"))
            elif weight * c.count < minimum["value"]:
                level, weight = "shipment", minimum["value"]
                notes.append("Billed on the shipment minimum of %s." % grams(weight))
        if step:
            units = weight / step
            if units != units.to_integral_value():
                units = units.to_integral_value(rounding=ROUND_CEILING)
                notes.append("A started %s counts in full." % grams(step))
            amount = cents(rate * units)
            text = "%s %s × %s × %s" % (charge["currency"], _plain(rate), _plain(units), grams(step))
        else:
            amount = cents(rate * weight)
            text = "%s %s/kg × %s kg" % (charge["currency"], _plain(rate), _plain(weight))
        text += " = %s" % show(amount, charge["currency"])
    else:
        level, amount = charge["per"], cents(rate)
        text = "%s per %s" % (show(amount, charge["currency"]), charge["per"])
    if charge["minimum"] is not None and amount < charge["minimum"]:
        amount = charge["minimum"]
        text += ", raised to the minimum of %s" % show(amount, charge["currency"])
    lane["lines"].append(_line(charge["label"], amount, charge["currency"], text, charge["reference"], level, per=charge["per"], rate=rate, step=charge["step"], role=charge["role"], covers=charge["covers"], notes=notes, unit_reference=charge.get("unit_reference"), heading=charge.get("heading")))


def _sum(c, lines):
    """Cost per parcel by currency. Shipment fees are spread over the parcels when their number is known."""
    totals = {}
    for line in lines:
        if line["amount"] is None:
            continue
        share = line["amount"]
        if line["level"] == "shipment":
            if c.count is None:
                continue
            share = line["amount"] / c.count
        totals[line["currency"]] = totals.get(line["currency"], Decimal(0)) + share
    return {k: cents(v) for k, v in sorted(totals.items())}


# --- Surcharges, taxes and percentages --------------------------------------

def _fee_lines(c, lane, card):
    fees = _current(c, lane, [f for f in c.fees if f["provider"] == lane["provider"] and c.applies(f["limits"], lane)], lambda f: squash(f["label"]))
    fees.sort(key=lambda f: bool(f["problem"]))  # Of two equal fees, keep the one whose base is proven.
    kept = []
    for fee in fees:
        same = next((k for k in kept if squash(k["label"]) == squash(fee["label"]) and k["kind"] == fee["kind"]), None)
        if same is None:
            kept.append(fee)
        elif _fee_value(same) != _fee_value(fee):
            lane["reasons"].append(_reason("conflict", "%s is stated as %s and as %s." % (fee["label"], _fee_value(same), _fee_value(fee)), "Which %s applies, %s or %s?" % (fee["label"], _fee_value(same), _fee_value(fee)), fee["reference"]))
        else:
            lane["notes"].append("%s appears in %s and %s. It was counted once." % (fee["label"], same["source"], fee["source"]))
    waiting = sorted(kept, key=lambda f: (f["kind"] == "percent", f["tax"], "duty" in f.get("basis", [])))
    for fee in waiting:
        open_fee = {"label": fee["label"], "why": None, "candidates": [], "reference": fee["reference"], "tax": fee["tax"], "value": _fee_value(fee), "part": "tax" if fee["tax"] else "freight" if FREIGHT_BASE.search(narrow(fee["label"])) and not FIXED_BASE.search(narrow(fee["label"])) else "fixed"}
        lines, why, question = [], None, None
        free = _free_above(c, lane, fee)
        if free == "free":
            continue
        if free == "charged":
            fee = dict(fee, applies="always")
        if fee["kind"] == "unpriced":
            why, question = "has no price", "What do you charge for the %s?" % _lower(fee["label"])
        elif fee["kind"] == "amount":
            charge = fee["charge"]
            holder = dict(lane, lines=[], reasons=[], open_fees=[])
            _charge_line(c, holder, charge, _billed_for_fee(c, card, lane))
            lane["reasons"] += [r for r in holder["reasons"] if charge.get("open")]
            lines = [dict(l, role="fixed", covers=fee["covers"], label=fee["label"]) for l in holder["lines"]]
        else:
            lines, why, question, open_fee["candidates"] = _percent(c, lane, fee)
        if fee["applies"] != "always":
            open_fee["candidates"] = open_fee["candidates"] or ["%s if it applies" % show(l["amount"], l["currency"]) for l in lines]
            open_fee["why"] = "optional" if fee["applies"] == "optional" else "applies only in some cases"
            needed = fee["applies"] == "conditional" and (fee["tax"] or set(fee["covers"]) & set(c.needs))
            lane["open_fees"].append(open_fee)
            lane["reasons"].append(_reason("price" if needed else "condition" if fee["applies"] == "conditional" and not (TOPICS["remote"].search(fee["label"]) or TOPICS["insurance"].search(fee["label"])) else "note", "%s (%s) %s: “%s”" % (fee["label"], _fee_value(fee), "is optional" if fee["applies"] == "optional" else "applies only in some cases", fee["reference"]["text"][:200]),
                                           None if fee["applies"] == "optional" else "Does the %s apply to our parcels to %s, and what would it cost?" % (_lower(fee["label"]), lane["country"]), fee["reference"]))
        elif why:
            open_fee["why"] = why
            lane["open_fees"].append(open_fee)
            lane["reasons"].append(_reason("price", "%s (%s): %s" % (fee["label"], _fee_value(fee), why) if fee["kind"] == "percent" else "%s %s." % (fee["label"], why), question, fee["reference"], "owner" if question is None else "provider"))
        else:
            for line in lines:
                line.update(tax=fee["tax"], fee=True)
                if line["level"] == "shipment" and c.count is None:
                    lane["reasons"].append(_reason("price", "%s is charged per shipment. Give the number of parcels to spread it." % fee["label"], None, fee["reference"], "owner"))
            lane["lines"] += lines
    for line in lane["lines"]:
        if line["level"] == "shipment" and c.count is None and not line.get("fee"):
            lane["reasons"].append(_reason("price", "%s is charged per shipment. Give the number of parcels to spread it." % line["label"], None, line["reference"], "owner"))


def _free_above(c, lane, fee):
    """'满100kg免提货费，不足收80元' charges the fee only below that quantity. 'free', 'charged', or None when the wording has no such limit."""
    for topic in fee["covers"] or [t for t in SCOPE_TOPICS if TOPICS[t].search(fee["label"])]:
        sentence = fee["reference"]["sentence"]
        if floor_in(sentence, topic)[0] and stated_scope(sentence).get(topic) == "included":
            states, missed = _by_quantity(c, lane, topic, [("included", fee["reference"])])
            if missed is None:
                return "free"
            if missed["yours"] is not None:
                return "charged"
    return None


def _lower(label):
    return label[0].lower() + label[1:] if label[1:2].islower() else label


def _billed_for_fee(c, card, lane):
    option = next(o for o in c.options if o["id"] == lane["parcel"])
    return _billed(c, card, option)


def _fee_value(fee):
    if fee["kind"] == "percent":
        return "%s%%" % _plain(fee["percent"])
    if fee["kind"] == "amount":
        return "%s per %s" % (show(fee["charge"]["amount"], fee["charge"]["currency"]), fee["charge"]["per"])
    return "no price"


def _percent(c, lane, fee):
    """Return (lines, why it stays open, question, candidate results)."""
    rate, label = fee["percent"], fee["label"]
    ask = "What exactly is the %s%% %s charged on?" % (_plain(rate), label)
    freight = [l for l in lane["lines"] if l["role"] == "freight" and not l.get("fee")]
    if not freight:  # One price per parcel and nothing else is the freight.
        own = [l for l in lane["lines"] if not l.get("fee")]
        freight = own if len(own) == 1 and not (l_heading(own[0]) and _named_fixed(own[0])) and not FIXED_BASE.search(narrow(own[0]["label"])) else []
    fixed = [l for l in lane["lines"] if l["role"] == "fixed" and not l.get("tax") and l.get("percent_of") is None and l not in freight]
    other = [l for l in lane["lines"] if l.get("percent_of") and not l.get("tax")]

    def total(lines):
        return _sum(c, lines)

    def work(base, names):
        minimum, result = fee["minimum"], []
        for currency, amount in base.items():
            value = cents(amount * rate / 100)
            text = "%s%% of %s (%s) = %s" % (_plain(rate), names, show(amount, currency), show(value, currency))
            if minimum and minimum["currency"] == currency and value < minimum["amount"]:
                value = minimum["amount"]
                text += ", raised to the minimum of %s" % show(value, currency)
            result.append(_line(label, value, currency, text, fee["reference"], percent_of=names, role="percent", covers=fee["covers"], basis_reference=fee["basis_reference"]))
        return result

    if fee["problem"]:
        candidates = []
        if freight:
            candidates = ["%s if on %s" % (" + ".join(show(l["amount"], l["currency"]) for l in work(total(lines), "x")), name) for lines, name in ((freight, "freight only"), (freight + fixed, "freight and fixed fees")) if lines and (name == "freight only" or fixed)] if not fee["tax"] else []
        return [], fee["problem"], ask, candidates
    unpriced = {o.get("part") for o in lane["open_fees"] if any(r["kind"] == "price" and r["reference"] == o["reference"] for r in lane["reasons"])}
    if unpriced & {"freight": {"freight"}, "fixed": {"fixed"}, "duty": {"freight", "fixed"}, "all_charges": {"freight", "fixed", "tax"}}.get(fee["basis"][0] if len(fee["basis"]) == 1 else "all_charges" if "all_charges" in fee["basis"] else "duty", set()):
        return [], "Its base includes a charge that has no price yet.", None, []
    base, names = {}, []
    for part in fee["basis"]:
        if part == "goods_value":
            if c.value is None:
                return [], "The declared value of a parcel is not given.", None, []
            amounts, name = {c.value["currency"]: c.value["amount"]}, "the declared value"
        elif part == "duty":
            duties = [l for l in lane["lines"] if l.get("tax") and re.search(r"(?i)\bdut(?:y|ies)\b|关税|\btariff", l["label"])]
            if not duties:
                return [], "It is also charged on the duty, which is not known.", "What duty applies to our parcels to %s?" % lane["country"], []
            amounts, name = total(duties), "the duty"
        elif part == "fixed":
            if not fixed:
                return [], "The quote has no fixed fee to apply it to.", ask, []
            amounts, name = total(fixed), "the fixed fees"
        elif part == "all_charges":
            if other:
                return [], "It is not clear whether it also applies to %s." % join(sorted({l["label"] for l in other})), ask, []
            if fixed and freight_total_only(fee["basis_reference"]["text"]):
                options = ["%s if on %s" % (" + ".join(show(l["amount"], l["currency"]) for l in work(total(lines), "x")), name) for lines, name in ((freight, "freight only"), (freight + fixed, "freight and fixed fees"))]
                return [], "It is not clear whether “total freight” also covers %s." % join(sorted({l["label"] for l in fixed})), ask, options
            amounts, name = total(freight + fixed), "all charges"
        else:
            separate = all(_named_fixed(l) for l in fixed)
            if fixed and "fixed" not in fee["basis"] and not separate:
                options = ["%s if on %s" % (" + ".join(show(l["amount"], l["currency"]) for l in work(total(lines), "x")), name) for lines, name in ((freight, "freight only"), (freight + fixed, "freight and fixed fees"))]
                return [], "It is not clear whether “freight” also covers the fixed fee.", "Is the %s%% %s charged on the per-kg freight only, or also on the fixed fee?" % (_plain(rate), label), options
            amounts, name = total(freight), "the freight charge"
        if not amounts:
            return [], "Its base has no price yet.", ask, []
        names.append(name)
        for currency, amount in amounts.items():
            base[currency] = base.get(currency, Decimal(0)) + amount
    return work(base, " plus ".join(names)), None, None, []


def l_heading(line):
    return bool(line.get("heading"))


def _named_fixed(line):
    """True when the document itself gives this fee its own name, such as 挂号费 or handling. A label chosen while reading proves nothing."""
    if line.get("fee"):
        return True
    wording = [line["heading"]] if line.get("heading") else [part for part in re.split(r"[，;；+＋、|\n]|,(?!\d{3})|\b(?:and|plus)\b", narrow(line["reference"]["text"])) if line["rate"] in numbers_in(part)]
    return bool(wording) and all(FIXED_BASE.search(narrow(w)) for w in wording)


# --- Scope, batteries, brands and limits ------------------------------------

def _statements(c, lane, *topics):
    return _current(c, lane, [s for s in c.statements if s["topic"] in topics and s["status"] != "not_relevant" and s["provider"] == lane["provider"] and c.applies(s["limits"], lane)], lambda s: s["topic"])


def _scope(c, lane, card):
    found = {topic: list(card["scope"].get(topic, [])) for topic in list(SCOPE_TOPICS) + ["fuel", "export", "insurance", "remote"]}
    special = {topic: [] for topic in found}  # What a document says for this country or service only.
    terms = {}
    for reference in [r for states in card["scope"].values() for _, r in states]:
        for code in TERM.findall(narrow(reference["text"])) + (["DDP"] if DDP.search(narrow(reference["text"])) else []):
            terms.setdefault("DAP" if code.upper() == "DDU" else code.upper(), reference)
    for statement in _statements(c, lane, "term"):
        terms.setdefault("DAP" if statement["status"] == "DDU" else statement["status"], statement["reference"])
        for topic, state in stated_scope(statement["status"]).items():
            found.setdefault(topic, []).append((state, statement["reference"]))
    for statement in _statements(c, lane, *found):
        # Dedicated DAP conditions do not override a DDP row. Keep genuine mixed terms unresolved.
        if statement.get("dap_only") and set(terms) == {"DDP"}:
            continue
        found[statement["topic"]].append((statement["status"], statement["reference"]))
        if any(statement["limits"].values()):
            special[statement["topic"]].append((statement["status"], statement["reference"]))
    lane["scope"], lane["term"] = {}, sorted(terms)
    for topic, states in found.items():
        states, floor = _by_quantity(c, lane, topic, states)
        own = special[topic]
        if len({s for s, _ in own}) == 1 and {s for s, _ in states} == {"included", "excluded"} and {r["source"] for _, r in states} == {own[0][1]["source"]}:
            lane["notes"].append("%s, %s sets its own rule for %s, so the general wording on %s was not used: “%s”" % (own[0][1]["source"], own[0][1]["where"], lane["country"], _is(topic).rsplit(" ", 1)[0], _short(own[0][1])))
            states = own
        kinds = {s for s, _ in states}
        priced = [l for l in lane["lines"] if topic in l["covers"] or (topic in ("fuel", "export", "insurance", "remote") and TOPICS[topic].search(l["label"]))]
        waiting = [f for f in lane["open_fees"] if (topic == "duties" and f.get("tax")) or (topic in ("fuel", "export", "insurance", "remote") and TOPICS[topic].search(f["label"]))]
        if "conflict" in kinds or {"included", "excluded"} <= kinds:
            state = "conflict"
        elif waiting and topic != "remote":
            state = "unresolved"
        else:
            state = "priced" if priced else "conditional" if "conditional" in kinds else "excluded" if "excluded" in kinds else "included" if "included" in kinds else "not_stated"
        if topic not in SCOPE_TOPICS and state == "not_stated":
            continue
        references = [r for _, r in states] or [l["reference"] for l in priced] or [f["reference"] for f in waiting]
        lane["scope"][topic] = {"state": state, "text": SCOPE_WORDS[state], "references": references[:4]}
        name, first = TOPIC_NAMES[topic], references[0] if references else None
        needed = topic in c.needs
        if topic in SCOPE_TOPICS and not needed:
            continue
        if state == "conflict":
            against = {s: next(r for k, r in states if k == s) for s in ("included", "excluded") if s in kinds}
            detail = " and ".join("%s at %s, %s" % (s, r["source"], r["where"]) for s, r in against.items()) or "both ways at %s, %s" % (first["source"], first["where"])
            lane["reasons"].append(_reason("conflict", "%s: the documents contradict each other (%s)." % (name, detail), "Your documents say both that %s included and that %s not. Which is right for %s?" % (_is(topic), _is(topic).split()[-1], lane["country"]), first))
        elif topic in SCOPE_TOPICS and floor and state in ("excluded", "conditional"):
            limit = "%s %s" % (_plain(floor["value"]), floor["unit"])
            if c.count is None:
                lane["reasons"].append(_reason("scope", "%s %s included from %s per shipment. Give the number of parcels." % (name, _is(topic).rsplit(" ", 1)[1], limit), None, first, "owner"))
            else:
                lane["reasons"].append(_reason("scope", "%s %s included only from %s per shipment, and you ship %s." % (name, _is(topic).rsplit(" ", 1)[1], limit, floor["yours"]), "What do you charge for %s below %s per shipment?" % (_is(topic).rsplit(" ", 1)[0], limit), first))
        elif topic in SCOPE_TOPICS and state == "not_stated" and _mention(c, lane, topic):
            place = _mention(c, lane, topic)
            question = (ASK_SCOPE[topic] % (" in %s" % c.pickup_from if c.pickup_from else "")) if topic == "pickup" else ASK_SCOPE[topic]
            lane["reasons"].append(_reason("scope", "%s %s mentioned, but the reading does not settle whether %s included: “%s”" % (name, _is(topic).rsplit(" ", 1)[1], "they are" if topic == "duties" else "it is", _short(place)), "You wrote “%s”. %s" % (_short(place), question), place))
        elif topic in SCOPE_TOPICS and state in ("excluded", "not_stated", "conditional"):
            verb, depend = ("are", "depend") if topic == "duties" else ("is", "depends")
            words = {"excluded": "%s %s not included and %s no price." % (name, verb, "have" if topic == "duties" else "has"), "not_stated": "%s %s not mentioned." % (name, verb), "conditional": "%s %s on a condition." % (name, depend)}
            question = ASK_SCOPE[topic] % (" in %s" % c.pickup_from if c.pickup_from else "") if topic == "pickup" else ASK_SCOPE[topic]
            if state == "excluded":
                question = {"pickup": "What do you charge for pickup%s?" % (" in %s" % c.pickup_from if c.pickup_from else ""), "customs": "What do you charge for import customs clearance?",
                            "duties": "What duties and taxes should we expect for %s, on what value, and who pays them?" % lane["country"], "delivery": "What do you charge for delivery to the recipient's door?"}[topic]
            lane["reasons"].append(_reason("scope", words[state], question, first))
        elif topic in ("fuel", "export") and state == "excluded":
            lane["reasons"].append(_reason("price", "%s is not included and has no price." % name, "What do you charge for the %s?" % name.lower(), first))
        elif topic == "remote" and state in ("excluded", "conditional"):
            lane["reasons"].append(_reason("note", "A remote-area surcharge can apply.", "Which postcodes count as remote, and what is the surcharge?", first))
        elif topic == "insurance" and state == "excluded":
            lane["reasons"].append(_reason("note", "Insurance is not included.", None, first))
    known = set(terms) & {"DDP", "DAP"}
    if len(known) > 1:
        lane["reasons"].append(_reason("conflict", "Both DDP and DAP are stated for this offer.", "Is this price DDP or DAP?", terms["DAP"]))
    if c.wanted_term and terms and c.wanted_term not in terms:
        lane["reasons"].append(_reason("scope", "This is quoted %s, and you asked for %s." % (join(sorted(terms)), c.wanted_term), "Can you quote %s to %s?" % (c.wanted_term, lane["country"]), next(iter(terms.values()))))


def _by_quantity(c, lane, topic, states):
    """Settle 'free from 50 parcels' with the owner's own quantity. Returns (states, the floor when it is not reached or not known)."""
    result, missed = [], None
    for state, reference in states:
        floor = floor_in(reference["sentence"], topic)[0] if state == "included" else None
        if floor is None:
            result.append((state, reference))
            continue
        value = Decimal(floor["value"])
        weight = next(o["weight"] for o in c.options if o["id"] == lane["parcel"])
        yours = None if c.count is None else c.count * weight if floor["unit"] == "kg" else c.count
        if yours is None:
            result.append(("conditional", reference))
        elif yours > value or (yours == value and not floor["open_edge"]):
            result.append((state, reference))
            text = "%s %s included from %s %s per shipment. You ship %s." % (TOPIC_NAMES[topic], _is(topic).rsplit(" ", 1)[1], _plain(value), floor["unit"], "%s %s" % (_plain(yours), floor["unit"]))
            if text not in lane["notes"]:
                lane["notes"].append(text)
            continue
        else:
            result.append(("excluded", reference))
        missed = {"value": value, "unit": floor["unit"], "yours": None if yours is None else "%s %s" % (_plain(yours), floor["unit"])}
    if "included" in {s for s, _ in result} and missed:  # Another sentence includes it without a quantity.
        missed = None
        result = [x for x in result if x[0] == "included"]
    return result, missed


def _mention(c, lane, topic):
    """A provider's own wording on a service that no entry settles, so the report does not claim it was never mentioned."""
    for source in c.sources.values():
        if source.provider != lane["provider"] or source.repeats:
            continue
        for reference in source.statements():
            if (reference["cell"][:2] in source.table_rows) if source.is_sheet else source.line_at(reference["start"]) in source.table_lines:
                continue
            text = narrow(reference["text"])
            places = set(find_places(text)) - {"CN"}
            if not TOPICS[topic].search(text) or TRANSIT.search(text) or source.is_mail_header(reference) or len(text) > 600 or (places and lane["destination"] not in places):
                continue
            if not any(_overlap(reference, r) for r in c.ignored + [s["reference"] for s in c.statements if s["status"] == "not_relevant"]):
                return reference
    return None


def _overlap(one, other):
    if one["source"] != other["source"]:
        return False
    return one["cell"] == other.get("cell") if one.get("cell") else other.get("start") is not None and one["start"] < other["end"] and other["start"] < one["end"]


_ABOUT_PRICES = re.compile(r"(?i)价|报价|表|费率|运费|\b(?:prices?|rates?|quot\w+|offers?|lists?|tables?|cards?|sheets?|mails?|e-?mails?|messages?|tariffs?)\b")
_POINTS_ELSEWHERE = re.compile(r"(?i)附件|附上|如下|见附|\battach\w*|\benclosed\b|\bbelow\b|\bfollowing\b")


def _unsettled_changes(c):
    """Wording that takes earlier prices away counts even if the reading leaves it out: those offers are not ranked."""
    for number, source in enumerate(c.sources.values()):
        if source.repeats or any(r["newer"] == source.id for r in c.revisions):
            continue
        others = [l for l in c.lanes if l["provider"] == source.provider and l["source"] != source.id]
        first = not any(s.provider == source.provider and not s.repeats for s in list(c.sources.values())[:number])
        for reference in source.statements() if others else ():
            text = narrow(reference["text"])
            if source.is_mail_header(reference) or not _ABOUT_PRICES.search(text) or any(_overlap(reference, r) for r in c.ignored):
                continue
            if REPLACES.search(text) or (REVISION.search(text) and not first and not _POINTS_ELSEWHERE.search(text)):
                for lane in others:
                    lane["reasons"].append(_reason("condition", "%s, %s says that prices changed: “%s” No revision entry says which ones. Add it, or list the sentence under ignore with the reason." % (source.id, reference["where"], _short(reference)),
                                                   "You wrote “%s”. Does your price for %s to %s in the other document still apply?" % (_short(reference), lane["service"] or lane["goods"] or "this service", lane["country"]), reference))
                break


def _is(topic):
    return {"pickup": "pickup is", "customs": "import clearance is", "duties": "duties and taxes are", "delivery": "final delivery is"}.get(topic, TOPIC_NAMES[topic].lower() + " is")


def _conditions(c, lane, card, option, billed):
    loose = re.sub(r"\D", "", str(c.battery.get("un_number") or "")) in ("3480", "3090")
    statements = [s for s in _statements(c, lane, "battery") if loose or not s.get("loose_only")]
    states = [(s["status"], s["reference"]) for s in statements] + ([card["battery"]] if card["battery"] else [])
    kinds = {s for s, _ in states}
    first = states[0][1] if states else None
    if c.battery.get("present"):
        state = "conflict" if {"accepted", "refused"} <= kinds else next((k for k in ("refused", "conditional", "accepted", "general", "unconfirmed") if k in kinds), "unconfirmed")
        details = join([x for x in (("%s Wh" % c.battery["wh"]) if c.battery.get("wh") else None, c.battery.get("un_number"), c.battery.get("packing")) if x])
        question = "Do you accept our product with its battery%s on this service to %s, at this price?" % (" (%s)" % details if details else "", lane["country"])
        if state == "refused":
            lane["reasons"].append(_reason("refused", "Batteries are not accepted.", None, next(r for s, r in states if s == "refused")))
        elif state == "conflict":
            lane["reasons"].append(_reason("conflict", "Battery acceptance is stated both ways.", question, first))
        elif state == "conditional" and _within_limit(c, first):
            lane["notes"].append(_within_limit(c, first))
            state = "accepted"
        elif state == "accepted" and _battery_limit(c, lane, [r for s, r in states if s == "accepted"]):
            state = _battery_limit(c, lane, [r for s, r in states if s == "accepted"], tell=True)
        elif state == "general" and any((o["provider"], o["source"], o["destination"]) == (lane["provider"], lane["source"], lane["destination"]) and o["battery"] and o["battery"][0] == "accepted" for o in c.cards):
            lane["reasons"].append(_reason("refused", "This rate is for general cargo. The provider lists its own rate for goods with batteries.", None, first))
        elif state != "accepted":
            words = {"general": "This rate is for general cargo. Battery acceptance is not confirmed.", "conditional": "Battery acceptance depends on a condition.", "unconfirmed": "Battery acceptance is not confirmed."}
            if state == "conditional" and DOCUMENT.search(narrow(first["sentence"])):
                if "battery" not in c.documents:
                    lane["reasons"].append(_reason("condition", "Battery acceptance needs a document: “%s”" % _short(first), None, first, "owner"))
            else:
                lane["reasons"].append(_reason("condition", words[state], question, first, about="battery"))
    elif c.battery.get("present") is None:
        state = "not_asked"
        lane["reasons"].append(_reason("condition", "It is not recorded whether the product contains batteries.", None, None, "owner"))
    else:
        state = "not_needed"
    lane["battery"] = {"state": state, "reference": first}
    if state == "accepted" and first and DOCUMENT.search(narrow(first["sentence"])) and "battery" not in c.documents:
        lane["reasons"].append(_reason("note", "The provider wants a document for the battery: “%s”" % _short(first), None, first, "owner"))

    lane["limits"] = []
    brands = _statements(c, lane, "brand")
    fakes = [s for s in brands if s.get("counterfeit_only")]
    brands = [s for s in brands if not s.get("counterfeit_only")]
    if fakes:
        lane["limits"].append({"text": "No counterfeits", "reference": fakes[0]["reference"]})
    if c.branded and not brands:
        lane["reasons"].append(_reason("note", "Branded goods are not mentioned.", "Our product carries our own brand. Do you accept branded goods, and do you need any documents?"))
    for statement in brands:
        lane["limits"].append({"text": "Branded goods: %s" % statement["status"], "reference": statement["reference"]})
        named = DOCUMENT.search(narrow(statement["reference"]["sentence"])) and statement["status"] == "conditional"
        if named and c.branded and "brand" in c.documents:
            lane["notes"].append("You have the document for branded goods: “%s”" % _short(statement["reference"]))
        elif named and c.branded:
            lane["reasons"].append(_reason("condition", "Branded goods need a document: “%s”" % _short(statement["reference"]), None, statement["reference"], "owner"))
        elif statement["status"] != "accepted" and c.branded is not False:
            lane["reasons"].append(_reason("refused" if statement["status"] == "refused" and c.branded else "condition", "There is a restriction on branded goods: “%s”" % statement["reference"]["text"][:160],
                                           "Our product carries our own brand. Which documents do you need to accept it?" if c.branded else None, statement["reference"], "provider" if c.branded else "owner"))
    for statement in _statements(c, lane, "value_limit"):
        limit = show(statement["max"], statement["currency"])
        lane["limits"].append({"text": "Maximum value %s" % limit, "reference": statement["reference"]})
        if c.value is None:
            lane["reasons"].append(_reason("condition", "The parcel value must stay within %s, and the declared value is not given." % limit, None, statement["reference"], "owner"))
        else:
            value = _convert(c, c.value["amount"], c.value["currency"], statement["currency"])
            if value is None:
                lane["reasons"].append(_reason("condition", "The value limit is %s. An exchange rate is needed to check your declared value of %s." % (limit, show(c.value["amount"], c.value["currency"])), None, statement["reference"], "owner"))
            elif value > statement["max"]:
                lane["reasons"].append(_reason("refused", "The declared value of %s is above the limit of %s." % (show(c.value["amount"], c.value["currency"]), limit), "What applies to parcels worth more than %s?" % limit, statement["reference"]))
    for statement in _statements(c, lane, "weight_limit"):
        lane["limits"].append({"text": "Maximum weight %s" % grams(statement["max"]), "reference": statement["reference"]})
        if option["weight"] > statement["max"]:
            lane["reasons"].append(_reason("refused", "The parcel is heavier than the limit of %s." % grams(statement["max"]), None, statement["reference"]))
    for statement in _statements(c, lane, "minimum_order", "packaging_minimum"):
        text = "%s %s %s" % (TOPIC_NAMES[statement["topic"]], _plain(statement["quantity"]), statement["unit"])
        lane["limits"].append({"text": text, "reference": statement["reference"]})
        if c.count is None or statement["quantity"] > c.count:
            lane["reasons"].append(_reason("condition", "%s applies%s." % (text, "" if c.count is None else ", and you ship %s parcels" % _plain(c.count)), None, statement["reference"], "owner"))
    dates = _statements(c, lane, "validity")
    if dates and max(s["date"] for s in dates) < c.today:
        last = max(dates, key=lambda s: s["date"])
        lane["reasons"].append(_reason("condition", "The price was valid until %s." % last["date"], "Is your price still valid?", last["reference"]))
    lane["valid_until"] = max((s["date"] for s in dates), default=None)


def _short(reference):
    return " ".join(reference["text"].split())[:160]


def _own_wh(c):
    if c.battery.get("wh"):
        return dec(c.battery["wh"], "wh")
    if c.battery.get("mah") and c.battery.get("voltage"):
        return dec(c.battery["mah"], "mah") / 1000 * dec(c.battery["voltage"], "voltage")
    return None


def _battery_limit(c, lane, references, tell=False):
    """'Fine up to 20 Wh' accepts a battery only up to that size. None when no limit stands in the wording."""
    for reference in references:
        text = narrow(reference["sentence"])
        for pattern, unit, own in ((_WH, "Wh", _own_wh(c)), (_MAH, "mAh", dec(c.battery["mah"], "mah") if c.battery.get("mah") else None)):
            limits = sorted({Decimal(n.replace(",", "")) for n in pattern.findall(text)})
            if not limits or not LIMIT.search(text):
                continue
            limit = "%s %s" % (_plain(limits[0]), unit)
            state = "conditional" if own is None or len(limits) > 1 else "accepted" if own <= limits[0] else "refused"
            if tell and state == "accepted":
                lane["notes"].append("Batteries are accepted up to %s (%s, %s). Yours has %s %s." % (limit, reference["source"], reference["where"], _plain(own), unit))
            elif tell and state == "refused":
                lane["reasons"].append(_reason("refused", "Batteries are accepted only up to %s. Yours has %s %s." % (limit, _plain(own), unit), "Your limit is %s. Can you ship our battery of %s %s?" % (limit, _plain(own), unit), reference))
            elif tell:
                lane["reasons"].append(_reason("condition", "Batteries are accepted only up to a limit: “%s” %s" % (_short(reference), "Give the size of your battery in Wh, or in mAh with its voltage." if own is None else "Several limits are named."), None if own is None else "Which battery limit applies to our %s %s?" % (_plain(own), unit), reference, "owner" if own is None else "provider"))
            return state
    return None


def _within_limit(c, reference):
    """'Up to 20 Wh' is settled when that is the only condition and the owner's battery is known to be smaller."""
    text, own = narrow(reference["sentence"]), _own_wh(c)
    limits = [Decimal(n) for n in _WH.findall(text)]
    others = [part for part in re.split(r"[，,;；。]", text) if not _WH.search(part)]
    if own is None or len(limits) != 1 or not LIMIT.search(text) or own > limits[0] or any(CONDITIONAL.search(p) or re.search(r"(?i)需|须|必须|\brequire\w*|\bmust\b|\bneed\w*", p) for p in others):
        return None
    return "The document accepts batteries up to %s Wh (%s, %s). Yours has %s Wh." % (_plain(limits[0]), reference["source"], reference["where"], _plain(own))


def _convert(c, amount, currency, target):
    if currency == target:
        return amount
    to_base = Decimal(1) if currency == c.currency else c.fx.get(currency, {}).get("rate")
    from_base = Decimal(1) if target == c.currency else c.fx.get(target, {}).get("rate")
    return amount * to_base / from_base if to_base and from_base else None


# --- Differences between documents ------------------------------------------

def _describe(lane):
    parts = [l["calculation"].split(" = ")[0] if l["per"] == "kg" else l["calculation"] for l in lane["lines"] if not l.get("fee")]
    return " + ".join(parts) or "no price"


def _place(lane):
    return ", ".join(sorted({"%s %s" % (l["reference"]["source"], l["reference"]["where"]) for l in lane["lines"] if not l.get("fee")}))


def _discrepancies(c):
    """Compare the same service across documents and rows. A price difference stays open until a revision settles it."""
    found, order = [], list(c.sources)

    def add(kind, one, other, text, blocks, question=None):
        found.append({"kind": kind, "provider": one["provider"], "service": one["service"] or other["service"], "destination": one["destination"], "parcel": one["parcel"], "lanes": [one["id"], other["id"]], "text": text,
                      "values": [{"source": x["source"], "where": _place(x), "price": _describe(x), "per_parcel": " + ".join(show(v, k) for k, v in x["base_price"].items())} for x in (one, other)], "blocks": blocks, "question": question})

    for index, one in enumerate(c.lanes):
        for other in c.lanes[index + 1:]:
            if (one["provider"], one["destination"], one["parcel"]) != (other["provider"], other["destination"], other["parcel"]) or other["same_as"] or one["same_as"]:
                continue
            services = {squash(one["service"]), squash(other["service"])}
            goods = {squash(one["goods"]), squash(other["goods"])} - {""}
            named = len(services - {""}) > 1
            if len(goods) > 1 or (named and not ((one["assumed_service"] or other["assumed_service"]) and one["source"] != other["source"])):
                continue
            rivals = [l for l in c.lanes if l is not one and l["source"] == other["source"] and (l["provider"], l["destination"], l["parcel"]) == (one["provider"], one["destination"], one["parcel"])
                      and (not one["service"] or not l["service"] or squash(l["service"]) == squash(one["service"]))]
            same_price = _same_price(one, other)
            if not same_price and one["source"] != other["source"] and any(_same_price(one, r) for r in rivals):
                continue  # Another row of that document has exactly this price.
            older, newer = (one, other) if order.index(one["source"]) < order.index(other["source"]) else (other, one)
            settled = next((r for r in c.revisions if {one["source"], other["source"]} <= {r["newer"], *r["older"]} and one["source"] != other["source"] and c.applies(r["limits"], one) and c.applies(r["limits"], other)), None)
            if settled:
                older, newer = (one, other) if other["source"] == settled["newer"] else (other, one)
                if older["superseded_by"] is None:
                    older["superseded_by"] = newer["id"]
                    if not same_price:
                        add("revision", older, newer, "%s replaces %s: %s." % (newer["source"], older["source"], _parts(older, newer, "changes from %s to %s")), False)
                continue
            if same_price:
                newer["same_as"] = older["id"]
                older["also_in"].append(_place(newer))
                a, b = older["transit"], newer["transit"]
                if a and b and ((a["min"], a["max"]) != (b["min"], b["max"]) or any("not_stated" not in (a[k], b[k]) and a[k] != b[k] for k in ("days", "from"))):
                    add("transit", older, newer, "The transit time differs: %s against %s." % (a["text"], b["text"]), False, "Which transit time to %s is right: %s, or %s?" % (one["country"], a["text"], b["text"]))
                continue
            if any(r["kind"] == "conflict" and "edge of two weight bands" in r["text"] for r in one["reasons"]) and one["source"] == other["source"]:
                continue
            text = _difference(older, newer)
            if named:  # One side only has a sheet name. It may or may not be the same service.
                add("possible", older, newer, "%s “%s” and “%s” may be the same service." % (text, older["service"], newer["service"]), False,
                    "Is “%s” the same service as “%s”? The prices for %s differ." % (older["service"], newer["service"], older["country"]))
                for lane in (older, newer):
                    lane["reasons"].append(_reason("condition", "Another document of this provider shows a different price for a service that may be the same.", None, None, "reader"))
                continue
            question = "For %s to %s, your documents differ: %s (%s against %s). Which one applies?" % (older["service"] or newer["service"] or "your service", older["country"], _parts(older, newer), _own_place(older, c), _own_place(newer, c))
            add("price", older, newer, text, True, question)
            for lane in (older, newer):
                lane["reasons"].append(_reason("conflict", text, question, lane["lines"][0]["reference"] if lane["lines"] else None))
    for lane in c.lanes:
        revision = next((r for r in c.revisions if lane["source"] in r["older"]), None)
        if revision and lane["superseded_by"] is None and not c.applies(revision["limits"], lane):
            if not any(lane["source"] in r["older"] and c.applies(r["limits"], lane) for r in c.revisions):
                lane["reasons"].append(_reason("note", "%s changes only some of this provider's prices: “%s” This price was taken as unchanged." % (revision["newer"], _short(revision["reference"])), "Are your prices for %s to %s unchanged?" % (lane["service"] or lane["goods"] or "this service", lane["country"]), revision["reference"]))
        elif revision and lane["superseded_by"] is None:
            lane["reasons"].append(_reason("condition", "%s updates this provider's prices but does not repeat this one." % revision["newer"], "Does your earlier price for %s to %s still apply?" % (lane["service"] or lane["goods"] or "this service", lane["country"]), revision["reference"]))
    return found + _stated_totals(c)


def _own_place(lane, c):
    """Where the provider can find the price in what they sent. Our own file names and line numbers mean nothing to them."""
    source, lines = c.sources[lane["source"]], [l["reference"] for l in lane["lines"] if not l.get("fee")]
    cells = [r["where"].split(" (")[0].rpartition("!") for r in lines if "!" in r["where"] or source.is_sheet]
    if cells:
        return "your price list%s, cell%s %s" % (" “%s”" % cells[0][0] if cells[0][0] not in ("", "Sheet1", "cells") else "", "s" if len({c for _, _, c in cells}) > 1 else "", join(sorted({c for _, _, c in cells})))
    texts = list(dict.fromkeys(" ".join(r["text"].split()) for r in lines))
    return "“%s”" % (texts[0] if len(texts[0]) <= 90 else texts[0][:90] + "…") if texts else "your message"


def _same_price(one, other):
    a, b = one["components"], other["components"]
    if a["kg"] and b["kg"]:
        return a["kg"] == b["kg"] and a["fixed"] == b["fixed"] and (a["minimum"] == b["minimum"] or one["base_price"] == other["base_price"])
    return bool(one["base_price"]) and one["base_price"] == other["base_price"]


def _difference(one, other):
    return "%s and %s differ: %s." % (_place(one), _place(other), _parts(one, other))


def _parts(one, other, verb="is %s against %s"):
    """What differs, in the document's own units. Prices per weight follow only when no rate per kg explains them."""
    a, b, parts = one["components"], other["components"], []
    if a["kg"] and b["kg"]:
        if a["kg"] != b["kg"]:
            parts.append(("the rate per kg " + verb) % tuple(" + ".join("%s %s" % (k[0], k[1]) for k in x["kg"]) for x in (a, b)))
        if a["fixed"] != b["fixed"]:
            parts.append(("the fixed fee " + verb) % tuple(" + ".join("%s %s" % f for f in x["fixed"]) or "not given" for x in (a, b)))
        if a["minimum"] and b["minimum"] and a["minimum"] != b["minimum"]:
            parts.append(("the minimum billed weight " + verb) % tuple("%s kg" % x["minimum"] for x in (a, b)))
    if not parts:
        parts.append("the price for %s " % one["parcel"] + verb % tuple(" + ".join(show(v, k) for k, v in x["base_price"].items()) or "no price" for x in (one, other)))
    return "; ".join(parts)


def _stated_totals(c):
    found = []
    for card in c.cards:
        for stated in card["stated_totals"]:
            for lane in c.lanes:
                if lane["source"] == card["source"] and lane["destination"] == card["destination"] and squash(lane["service"]) == squash(card["service"]) and stated["for"] in ("", lane["parcel"]):
                    worked = _sum(c, lane["lines"])
                    if worked != {stated["currency"]: cents(stated["amount"])}:
                        text = "%s %s states %s for %s, but its charges add up to %s." % (lane["source"], stated["reference"]["where"], show(stated["amount"], stated["currency"]), lane["parcel"], " + ".join(show(v, k) for k, v in worked.items()) or "nothing")
                        question = "You state %s for %s to %s. Which charges make up that amount?" % (show(stated["amount"], stated["currency"]), lane["parcel"], lane["country"])
                        found.append({"kind": "total", "provider": lane["provider"], "service": lane["service"], "destination": lane["destination"], "parcel": lane["parcel"], "lanes": [lane["id"]], "text": text, "values": [], "blocks": True, "question": question})
                        lane["reasons"].append(_reason("conflict", text, question, stated["reference"]))
    return found


# --- Status and ranking -----------------------------------------------------

def _settle(lane):
    kinds = {r["kind"] for r in lane["reasons"]}
    lane["status"] = ("superseded" if lane["superseded_by"] else "refused" if "refused" in kinds else "incomplete" if kinds & {"price", "scope", "conflict", "reading"} else "conditional" if "condition" in kinds else "complete")
    lane["status_label"] = STATUS[lane["status"]]
    unique = []
    for reason in lane["reasons"]:
        if reason["text"] not in [r["text"] for r in unique]:
            unique.append(reason)
    lane["reasons"] = unique


def finish_totals(c, lane):
    lane["price"] = _sum(c, lane["lines"])
    lane["price_text"] = " + ".join(show(v, k) for k, v in lane["price"].items()) or "No price"
    lane["priced_fully"] = bool(lane["lines"]) and not any(r["kind"] in ("price", "reading") for r in lane["reasons"])
    converted = [_convert(c, v, k, c.currency) for k, v in lane["price"].items()]
    lane["in_currency"] = cents(sum(converted)) if converted and all(v is not None for v in converted) else None
    lane["shipment_price"] = {k: cents(sum((l["amount"] * (c.count if l["level"] == "parcel" else 1) for l in lane["lines"] if l["currency"] == k), Decimal(0))) for k in lane["price"]} if c.count else None
    missing = [k for k in lane["price"] if k != c.currency and k not in c.fx]
    if len(lane["price"]) > 1 and missing:
        lane["reasons"].append(_reason("price", "The price mixes %s. An exchange rate for %s is needed for one total." % (join(sorted(lane["price"])), join(missing)), None, None, "owner"))


def _rank(c, destination, parcel):
    lanes = [l for l in c.lanes if l["destination"] == destination and l["parcel"] == parcel]
    complete = [l for l in lanes if l["status"] == "complete" and not l["same_as"]]
    result = {"destination": destination, "country": NAMES[destination], "parcel": parcel, "ranked": [], "why_not": None, "not_ranked": [{"lane": l["id"], "status": l["status_label"]} for l in lanes if l["status"] not in ("complete", "superseded") and not l["same_as"]]}
    if not complete:
        result["why_not"] = "No offer is complete yet."
        return result
    if all(l["in_currency"] is not None for l in complete):
        currency, values = c.currency, {l["id"]: l["in_currency"] for l in complete}
    elif len({tuple(l["price"]) for l in complete}) == 1 and len(complete[0]["price"]) == 1:
        currency = next(iter(complete[0]["price"]))
        values = {l["id"]: l["price"][currency] for l in complete}
    else:
        result["why_not"] = "The complete offers are in %s. Add exchange rates to compare them." % join(sorted({k for l in complete for k in l["price"]}))
        result["not_ranked"] += [{"lane": l["id"], "status": l["status_label"]} for l in complete]
        return result
    ordered = sorted(complete, key=lambda l: (values[l["id"]], l["provider"], l["service"]))
    best = values[ordered[0]["id"]]
    result["ranked"] = [{"lane": l["id"], "price": show(values[l["id"]], currency), "more": show(values[l["id"]] - best, currency) if values[l["id"]] > best else None} for l in ordered]
    return result


# --- Everything the owner should still see ----------------------------------

_BARE = re.compile(r"(?i)^\W{0,2}\d[\d,]*(?:\.\d+)?\s*(?:元|rmb|cny|usd|eur|gbp|aud|美元|美金|欧元|英镑|澳元)?$")


def _stray_rows(c, source):
    """Rows that name one of the owner's countries beside bare numbers, but belong to no table. Their figures carry no currency, so nothing else would notice them."""
    found = []
    for sheet in source.sheets if source.is_sheet else source.grids:
        for row in range(1, sheet.last_row + 1):
            cells = sheet.row(row)
            if (sheet.name, row) in source.table_rows or not any(len(t) <= 40 and set(find_places(t, cell=True)) & set(c.destinations) for _, t in cells):
                continue
            numbers = [(column, text) for column, text in cells if _BARE.match(narrow(text).strip())]
            if not numbers:
                continue
            if source.is_sheet:
                read = any(source.is_cell_cited((sheet.name, row, column)) for column, _ in numbers)
                where = source.cell(sheet, row, numbers[0][0])["where"]
            else:
                shown = [source.grid_cell(sheet, row, column) for column, _ in numbers]
                read = any(source.is_cited(s["start"], s["end"]) or s["author"] != "vendor" for s in shown)
                where = "line %d" % sheet.line_of[row]
            if not read:
                found.append({"source": source.id, "provider": source.provider, "where": where, "text": " | ".join(t for _, t in cells)[:200]})
    return found


def _unread(c):
    found = list(c.unread)
    for source in c.sources.values():
        if source.repeats:
            continue
        matched = {card["row"] for card in c.cards if card["source"] == source.id and card["row"]}
        for reference in source.statements():
            if source.is_sheet and reference["cell"][:2] in source.table_rows - matched:
                continue
            row = None if source.is_sheet else source.table_lines.get(source.line_at(reference["start"]))
            if row and row not in matched:
                continue
            others = find_places(reference["text"], cell=True)
            if others and not set(others) & set(c.destinations) and set(others) != {"CN"}:
                continue
            for figure in source.figures(reference):
                if not source.is_used(figure):
                    where = reference["where"] if source.is_sheet else "line %d" % source.line_at(figure["start"])
                    found.append({"source": source.id, "provider": source.provider, "where": where, "text": figure["text"]})
        found += _stray_rows(c, source)
    unique = []
    for item in found:
        if item not in unique:
            unique.append(item)
    lanes = {card["provider"] for card in c.cards}
    for item in unique:
        item["for"] = "lanes" if item["provider"] in lanes else "supply"
    return unique


POINTS = (("battery", lambda t: BATTERY.search(t)), ("brand", lambda t: BRAND.search(t)), ("value_limit", lambda t: VALUE.search(t) and LIMIT.search(t)), ("weight_limit", lambda t: WEIGHT_LIMIT.search(t) and not weight_title(t)),
          ("packaging_minimum", lambda t: PACKAGING.search(t) and MINIMUM.search(t)), ("minimum", lambda t: MIN_WEIGHT.search(t) and re.search(r"(?i)\d\s*(?:kg|g\b|公斤|克)", t)), ("minimum_order", lambda t: re.search(r"(?i)\bMOQ\b|起订|\b(?:need|require|order)\w*\s+(?:at least\s+)?\d[\d,]*\s*(?:units?|pcs|pieces|sets)\b|需要?\s*\d+\s*[个件套台]", t)),
          ("volume_weight", lambda t: VOLUME.search(t)), ("rounding", lambda t: ROUND_UP.search(t)), ("remote", lambda t: TOPICS["remote"].search(t)), ("delivery_term", lambda t: DDP.search(t) or DAP.search(t)),
          ("transit", lambda t: DAYS.search(t) and TRANSIT.search(t) and not NOT_TRANSIT.search(t)), ("condition", lambda t: CONDITIONAL.search(t) and re.search(r"(?i)费|税|charge|fee|tax|dut|surcharge", t)), ("revision", lambda t: REVISION.search(t)))
POINT_NAMES = {"battery": "Battery", "brand": "Brand", "value_limit": "Value limit", "weight_limit": "Weight limit", "packaging_minimum": "Packaging minimum", "minimum": "Minimum weight", "minimum_order": "Minimum order", "volume_weight": "Volume weight",
               "rounding": "Rounding", "remote": "Remote area", "delivery_term": "DDP or DAP", "condition": "Condition", "revision": "Revision", "transit": "Transit time"}


def _points(c):
    """Wording about batteries, brands, limits and conditions, with a mark when no reading quotes it."""
    found = []
    for source in c.sources.values():
        if source.repeats:
            continue
        matched = {card["row"] for card in c.cards if card["source"] == source.id and card["row"]}
        skipped = source.header_lines | {line for grid in source.grids for repeats in grid.repeats.values() for _, line in repeats}  # Repeated rows have their own warning.
        for reference in source.statements():
            if source.is_sheet and reference["cell"][:2] in source.table_rows:
                if reference["cell"][:2] not in matched or any(reference["where"] == x["where"] and x["source"] == source.id for x in found):
                    continue
            row = None if source.is_sheet else source.table_lines.get(source.line_at(reference["start"]))
            if row and row not in matched:
                continue
            if source.is_mail_header(reference) or (not source.is_sheet and source.line_at(reference["start"]) in skipped):
                continue
            text = narrow(reference["text"])
            kinds = [name for name, test in POINTS if test(text)]
            if kinds and len(text) > 3:
                read = source.is_cell_cited(reference["cell"]) if source.is_sheet else source.is_cited(reference["start"], reference["end"])
                if row or (source.is_sheet and reference["cell"][:2] in matched):
                    read = True  # Row notes are read together with the row.
                found.append({"kinds": [POINT_NAMES[k] for k in kinds], "source": source.id, "provider": source.provider, "where": reference["where"], "text": reference["text"][:300], "read": read})
    return found


_MAH = re.compile(r"(?i)(\d[\d,]*)\s*mah(?![a-z])")
_WH = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*w[·⋅ ]?h(?![a-z])")
_VOLT = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*v(?![a-z])")
_UN = re.compile(r"(?i)\bUN\s?(3480|3481|3090|3091)\b")
_UNITS = {"mah": "mAh", "wh": "Wh", "voltage": "V"}
SPEC_NAMES = {"mah": "capacity in mAh", "wh": "energy in Wh", "voltage": "voltage", "un_number": "UN number"}


def _spec_references(source):
    """Include the buyer's descriptions for consistency checks only, never for acceptance."""
    yield from source.statements()
    if not source.is_sheet:
        for start, end in source.spans:
            ref = source.span(start, end)
            if ref["author"] == "buyer" and not ref["question"]:
                yield ref


def _battery_specs(c):
    """Battery figures that disagree between your details and the documents. Limits are not specifications."""
    values = {name: {} for name in SPEC_NAMES}

    def add(name, value, who, where, text):
        values[name].setdefault(value, []).append({"who": who, "where": where, "text": text[:200]})

    for name, unit in (("mah", " mAh"), ("wh", " Wh"), ("voltage", " V")):
        if c.battery.get(name) not in (None, ""):
            add(name, _plain(dec(c.battery[name], name)), "your details", "", "%s%s" % (c.battery[name], unit))
    if c.battery.get("un_number"):
        add("un_number", re.sub(r"\D", "", str(c.battery["un_number"])), "your details", "", str(c.battery["un_number"]))
    found = []
    for source in c.sources.values():
        if source.repeats:
            continue
        for reference in _spec_references(source):
            buyer = reference["author"] == "buyer"
            who = "buyer (%s)" % source.id if buyer else "%s (%s)" % (source.provider, source.id)
            text = narrow(reference["text"])
            if len(text) > 600:
                continue
            for name, pattern in (("mah", _MAH), ("wh", _WH), ("voltage", _VOLT), ("un_number", _UN)):
                numbers = {m.replace(",", "") for m in pattern.findall(text)}
                if name == "voltage" and not BATTERY.search(text) and not _MAH.search(text):
                    continue
                if len(numbers) == 1 and not (name != "un_number" and LIMIT.search(text)):
                    add(name, _plain(Decimal(next(iter(numbers)))), who, reference["where"], reference["text"])
                elif not buyer and numbers and name == "wh" and LIMIT.search(text) and c.battery.get("wh") and max(Decimal(n) for n in numbers) < dec(c.battery["wh"], "wh"):
                    found.append({"kind": "battery_limit", "text": "%s, %s limits batteries to %s Wh. Yours has %s Wh." % (source.id, reference["where"], max(numbers, key=Decimal), c.battery["wh"]), "values": [], "providers": [source.provider], "question": "Your limit is %s Wh. Can you ship our battery of %s Wh?" % (max(numbers, key=Decimal), c.battery["wh"])})
    for name, options in values.items():
        if len(options) > 1:
            flat = [dict(place, value=value) for value, places in options.items() for place in places]
            own = next((f["value"] for f in flat if f["who"] == "your details"), None)
            differing = [f for f in flat if f["who"] != "your details" and not f["who"].startswith("buyer (") and f["value"] != own]
            theirs = sorted({f["value"] for f in differing})
            found.append({"kind": "battery_spec", "text": "The battery %s is stated differently: %s." % (SPEC_NAMES[name], "; ".join("%s in %s" % (f["value"], ", ".join(x for x in (f["who"], f["where"]) if x)) for f in flat)), "values": flat,
                          "providers": sorted({f["who"].rsplit(" (", 1)[0] for f in differing}), "question": "Our battery has %s %s. You state %s. Do your price and terms also hold for ours?" % (own, _UNITS[name], join(theirs)) if own and theirs and name != "un_number" else "Which battery %s does your price assume?" % SPEC_NAMES[name]})
    mah, wh, volt = (next(iter(values[n])) if len(values[n]) == 1 else None for n in ("mah", "wh", "voltage"))
    if mah and wh and volt:
        worked = Decimal(mah) / 1000 * Decimal(volt)
        if abs(worked - Decimal(wh)) > Decimal("0.05") * worked:
            found.append({"kind": "battery_spec", "text": "%s mAh at %s V is %s Wh, but %s Wh is stated." % (mah, volt, _plain(worked.quantize(Decimal("0.01"))), wh), "values": [], "providers": [], "question": None})
    return found


def _open_buyer_questions(c):
    """Your questions about a topic on which the provider has stated nothing."""
    found = []
    for source in c.sources.values():
        if source.repeats:
            continue
        for reference in source.buyer_questions():
            text = narrow(reference["text"])
            topics = [t for t in SCOPE_TOPICS if TOPICS[t].search(text)] + (["battery"] if BATTERY.search(text) else []) + (["brand"] if BRAND.search(text) else []) + (["term"] if DDP.search(text) or DAP.search(text) else [])
            for topic in topics:
                answered = any(s["provider"] == source.provider and (s["topic"] == topic or (topic in ("duties", "customs", "term") and s["topic"] in ("term", "duties"))) for s in c.statements) or any(
                    card["provider"] == source.provider and (card["scope"].get(topic) or (topic == "battery" and card["battery"])) for card in c.cards) or any(f["provider"] == source.provider and topic in f["covers"] for f in c.fees)
                if not answered:
                    found.append({"provider": source.provider, "source": source.id, "where": reference["where"], "topic": TOPIC_NAMES[topic], "text": reference["text"][:240]})
    return found


def _owner_todo(c):
    """What only the owner can settle, each point once, with the providers it concerns."""
    found = {}
    for lane in c.lanes:
        for reason in lane["reasons"]:
            if reason["for"] == "owner" and not lane["same_as"] and lane["status"] != "superseded":
                providers = found.setdefault(reason["text"], [])
                if lane["provider"] not in providers:
                    providers.append(lane["provider"])
    for quote in c.supplier:
        if not c.data.get("supplier_needs"):
            found.setdefault("Say which parts and quantities you need. Without them the product quote is not checked for gaps.", []).append(quote["provider"])
    return [{"text": text, "providers": providers} for text, providers in found.items()]


def _questions(c, conflicts, discrepancies):
    """Questions for each provider, from that provider's own documents only."""
    found = {}

    def ask(provider, question, country=None):
        """The same question about several countries is asked once."""
        if question:
            key = question.replace(country, "\0") if country else question
            places = found.setdefault(provider, {}).setdefault(key, [])
            if country and country not in places:
                places.append(country)

    for lane in c.lanes:
        if lane["same_as"] or lane["status"] == "superseded":
            continue
        for reason in lane["reasons"]:
            if reason["for"] == "provider":
                ask(lane["provider"], reason["question"], lane["country"])
    for item in discrepancies:
        ask(item["provider"], item["question"], NAMES[item["destination"]])
    for item in conflicts:
        for provider in item["providers"]:
            ask(provider, item["question"])
    for quote in c.supplier:
        for question in quote["questions"]:
            ask(quote["provider"], question)
    return {provider: [key.replace("\0", join(places)) for key, places in entries.items()] for provider, entries in sorted(found.items())}
