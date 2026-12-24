"""Enquiry drafts, one recipient each, checked for other partners' information."""

from __future__ import annotations

import hashlib
import re

from . import compare
from .errors import TradeError
from .money import dec, find_money, find_numbers, find_percents
from .project import KIND_LANE, cargo_name, conditions, get_party, log, scope

_COMPETITION = re.compile(r"(?i)\b(another|other|competing|competitor'?s?|rival|cheaper|lower|better)\s+(quote|quotes|offer|offers|price|prices|rate|rates|forwarder|forwarders|supplier|suppliers|bid|bids)\b|\bcompetitors?\b")
_TRANSIT_TALK = re.compile(r"(?i)\b(transit|door[- ]to[- ]door|deliver\w*|arriv\w*|transport)\b")


def _battery_details(requirements):
    battery = requirements["battery"]
    details = [str(battery[k]) for k in ("chemistry", "un_number", "packing") if battery.get(k)]
    return ", ".join(details + (["%s Wh each" % battery["watt_hours"]] if battery.get("watt_hours") else []))


def _facts(requirements):
    product = requirements["product"]
    unit = product.get("unit")
    counted = " %s of" % unit if unit and unit.lower() not in ("unit", "units", "pc", "pcs", "piece", "pieces") else ""
    lines = ["- Goods: %s%s" % ("%s%s " % (product["quantity"], counted) if product["quantity"] else "", cargo_name(requirements))]
    if _battery_details(requirements):
        lines.append("- Battery details: %s" % _battery_details(requirements))
    for field, label, unit in (("packages", "Packages", ""), ("gross_weight_kg", "Gross weight", " kg"), ("volume_cbm", "Volume", " m³"), ("hs_code", "HS code", "")):
        if product.get(field):
            lines.append("- %s: %s%s" % (label, product[field], unit))
    return lines


def _dates(requirements):
    return ["- %s: %s" % (label, requirements[field]) for field, label in (("ready_date", "Goods ready"), ("deliver_by", "Needed by"), ("incoterm", "Incoterm")) if requirements[field]]


def missing_details(requirements):
    """Facts partners normally need before they can quote properly."""
    product, battery, gaps = requirements["product"], requirements["battery"], []
    for field, label in (("quantity", "quantity"), ("gross_weight_kg", "gross weight"), ("volume_cbm", "volume"), ("packages", "number and size of packages")):
        if not product.get(field):
            gaps.append(label)
    if battery["present"] is None:
        gaps.append("whether the product contains batteries")
    elif battery["present"]:
        gaps += [label for field, label in (("un_number", "battery UN number"), ("watt_hours", "watt-hours per battery")) if not battery.get(field)]
    if not requirements["ready_date"]:
        gaps.append("date the goods are ready")
    return gaps


def write_rfq(project, party):
    requirements = project["requirements"]
    route = " to ".join([requirements["route"]["stops"][0]["name"], requirements["route"]["stops"][-1]["name"]])
    via = [s["name"] for s in requirements["route"]["stops"][1:-1]]
    if via:
        route += " via " + compare.join(via)
    lane = KIND_LANE[party["kind"]]
    amount = " ".join(x for x in (requirements["product"]["quantity"], requirements["product"]["description"]) if x)
    body = ["Hello %s," % party["name"], ""]
    if lane == "freight":
        subject = "Quote request: %s, %s" % (amount, route)
        body += ["Please send a freight quote for this shipment.", ""] + _facts(requirements) + ["- Route: %s" % route] + _dates(requirements)
        body += ["", "Please price each item separately, or say which items your rate includes:", ""]
        body += ["%d. %s" % (n, item["label"]) for n, item in enumerate(scope(requirements, lane), 1)]
        asks = ["Transit time for each leg and for the whole route"]
        if requirements["battery"]["present"]:
            asks.append("Whether you accept %s on each leg, and any documents or packing you need" % cargo_name(requirements))
        asks += ["Any surcharge, minimum or fee that is not in the price"]
    else:
        subject = "Request for quotation: %s" % amount
        body += ["Please quote for this order.", ""] + _facts(requirements) + _dates(requirements)
        asks = ["Unit price and total price", "Minimum order quantity", "Production lead time", "Packing details with carton size and gross weight", "Delivery term and named place"]
        asks += [item["label"] for item in scope(requirements, lane) if item["kind"] == "extra"]
        asks += [c["label"] for c in conditions(requirements, lane)]
    asks += [c["question"] for c in requirements["extra_conditions"] if c["lane"] == lane]
    asks += ["Quote validity date"]
    body += ["", "Please also tell us:", ""] + ["- %s" % a for a in asks]
    closing = "Please quote in %s" % requirements["currency"]
    if requirements["excluded_costs"]:
        closing += " and leave out %s" % compare.join(requirements["excluded_costs"])
    body += ["", closing + ".", "", "This is a request for a quote only. It is not an order or a booking.", "", "Kind regards,", "[Your name]"]
    return subject, "\n".join(body) + "\n", []


def write_follow_up(project, party, today=None):
    offers = [o for o in project["offers"].values() if o["party"] == party["id"]]
    if not offers:
        raise TradeError("no_offer", "%s has no quote yet, so there is nothing to follow up." % party["name"])
    requirements, questions, keys = project["requirements"], [], []
    for offer in offers:
        for issue in compare.evaluate(project, offer, today)["issues"]:
            if issue["question"] and issue["for"] == "partner":
                keys.append("%s|%s" % (offer["id"], issue["key"]))
                if issue["question"] not in questions:
                    questions.append(issue["question"])
    if not questions:
        raise TradeError("nothing_to_ask", "There are no open questions for %s." % party["name"])
    amount = " ".join(x for x in (requirements["product"]["quantity"], requirements["product"]["description"]) if x)
    body = ["Hello %s," % party["name"], "", "Thank you for your quote for %s. Before we decide, please answer %s:" % (amount, "this question" if len(questions) == 1 else "these questions"), ""]
    body += ["%d. %s" % (n, q) for n, q in enumerate(questions, 1)] if len(questions) > 1 else questions
    if _battery_details(requirements) and any("|condition:battery" in k or "|excluded:" in k for k in keys):
        body += ["", "Battery details: %s." % _battery_details(requirements)]
    body += ["", "This is a question about your quote. It is not an order or a booking.", "", "Kind regards,", "[Your name]"]
    return "Question about your quote: %s" % amount, "\n".join(body) + "\n", keys


def check_private(project, party, text, read_source, allow=()):
    """List anything in a draft that this recipient should not see.

    A figure is fine only if it comes from this recipient's own documents, from
    the shipment facts, or from the owner's explicit approval.
    """
    requirements, problems = project["requirements"], []
    own_text = "\n".join([read_source(d) for d in project["documents"].values() if d["party"] == party["id"]] + [_public_text(requirements)])
    own_numbers = {v for n in find_numbers(own_text) for v in n["values"]}
    for offer in (o for o in project["offers"].values() if o["party"] == party["id"]):
        result = compare.evaluate(project, offer)
        own_numbers.update(dec(x["amount"]) for x in [result["known"], result["total"]] + result["lines"] if x and x["amount"] is not None)
    others = [p for p in project["parties"].values() if p["id"] != party["id"]]
    folded = " ".join(text.split()).casefold()

    secret, secret_days, secret_percents = {}, set(), set()
    for offer in (o for o in project["offers"].values() if o["party"] != party["id"]):
        for term in offer["terms"].values():
            for value in [term["current"]] + term["previous"]:
                if value:
                    secret.update({dec(value[f]): offer["party"] for f in ("amount", "rate", "minimum") if value.get(f) is not None})
                    if value.get("percent"):
                        secret_percents.add(dec(value["percent"]))
                    if "days" in value:
                        secret_days.update({dec(value["days"]), dec(value["max_days"])})
        for entry in offer["totals"]:
            secret.update({dec(entry[f]["amount"]): offer["party"] for f in ("known", "total") if entry[f]})
    budget = requirements["private"].get("budget")

    def add(kind, detail):
        if (kind, detail) not in [(p["kind"], p["detail"]) for p in problems]:
            problems.append({"kind": kind, "detail": detail})

    for other in others:
        name = other["name"].casefold()
        if re.search(r"(?<!\w)%s(?!\w)" % re.escape(" ".join(name.split())), folded) or re.search(r"\b(offer|quote|option|forwarder|supplier|bidder)\s+%s\b" % re.escape(other["id"].casefold()), folded):
            add("other_partner", "Names another partner: %s." % other["name"])
        if other.get("contact") and other["contact"].casefold() in folded:
            add("other_partner", "Contains contact details for %s." % other["name"])
    allowed = {dec(a, "allowed amount") for a in allow}
    marked = find_money(text)
    for found in marked + [n for n in find_numbers(text) if max(n["values"], default=0) >= 100 and not any(m["start"] <= n["start"] < m["end"] for m in marked)]:
        values = found["values"]
        if values & own_numbers:
            continue
        source = next((secret[v] for v in values if v in secret), None)
        if source:
            add("other_figure", "%s comes from %s." % (found["text"], project["parties"][source]["name"]))
        elif budget and dec(budget) in values:
            add("private_budget", "%s is your private budget." % found["text"])
        elif "currencies" in found and not values & allowed:
            add("unsourced_figure", "%s is not in this partner's quote or your request." % found["text"])
    own_percents = {v for p in find_percents(own_text) for v in p["values"]}
    for found in find_percents(text):
        if found["values"] & (secret_percents - own_percents):
            add("other_figure", "%s matches another partner's percentage." % found["text"])
    for sentence in re.split(r"(?<=[.!?])\s|\n", text):
        if _TRANSIT_TALK.search(sentence):
            for match in re.finditer(r"(?i)\b(\d+)[- ]?days?\b", sentence):
                if dec(match.group(1)) in secret_days - own_numbers:
                    add("other_figure", "%s matches another partner's transit time." % match.group(0))
    own_words = _shingles(own_text)
    for document in project["documents"].values():
        if document["party"] not in (party["id"], None) and (_shingles(read_source(document)) & _shingles(text)) - own_words:
            add("other_wording", "Repeats wording from %s." % project["parties"][document["party"]]["name"])
    notes = requirements["private"].get("notes")
    if notes and (_shingles(notes, 4) & _shingles(text, 4)) - _shingles(own_text, 4):
        add("private_note", "Repeats your private notes.")
    warnings = ["The draft says you are comparing offers. Keep that only if you want this partner to know: \"%s\"" % m.group(0) for m in _COMPETITION.finditer(text)]
    return problems, warnings


def _public_text(requirements):
    parts = []

    def walk(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                if key not in ("private", "criteria", "fx"):
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
        elif value not in (None, True, False):
            parts.append(str(value))

    walk(requirements)
    return "\n".join(parts)


def _shingles(text, size=6):
    words = re.findall(r"\w+", text.casefold())
    return {tuple(words[i:i + size]) for i in range(len(words) - size + 1)}


def save(project, store, party_id, kind, at, today=None, text=None, subject=None, allow=()):
    """Write a draft for one partner after the privacy check passes."""
    party = get_party(project, party_id)
    standard_subject, body, keys = write_rfq(project, party) if kind == "rfq" else write_follow_up(project, party, today)
    subject = " ".join((subject or standard_subject).split())
    body = (text if text is not None else body).strip() + "\n"
    folder = store.folder(project["id"])
    problems, warnings = check_private(project, party, subject + "\n" + body, lambda d: (folder / d["stored_as"]).read_text(encoding="utf-8"), allow)
    if problems:
        raise TradeError("private_information", "This draft was not saved because it shows %s something they should not see." % party["name"], problems=problems)
    content = "Subject: %s\n\n%s" % (subject, body)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    for draft in project["drafts"].values():
        if draft["party"] == party["id"] and draft["sha256"] == digest and draft["status"] == "draft" and (folder / draft["file"]).is_file():
            draft["issues"] = keys
            return draft, content, warnings, False
    number = 1 + sum(1 for d in project["drafts"].values() if d["party"] == party["id"])
    draft_id = "%s-%d" % (party["id"], number)
    for draft in project["drafts"].values():
        if draft["party"] == party["id"] and draft["kind"] == kind and draft["status"] == "draft":
            draft["status"] = "replaced"
    draft = {"id": draft_id, "party": party["id"], "kind": kind, "file": "drafts/%s/%02d-%s.txt" % (party["id"], number, kind), "sha256": digest,
             "issues": keys, "created_at": at, "status": "draft", "allowed_amounts": [str(a) for a in allow], "own_wording": text is not None}
    store.write(folder / draft["file"], content)
    project["drafts"][draft_id] = draft
    log(project, at, "draft_saved", "Saved a %s draft for %s. Nothing was sent." % ("quote request" if kind == "rfq" else "follow-up", party["name"]), party=party["id"], draft=draft_id)
    return draft, content, warnings, True


def review(project, store, today=None):
    """Current drafts, re-checked against the file as it is now."""
    folder, rows = store.folder(project["id"]), []
    asking = {}
    for offer in project["offers"].values():
        asking.setdefault(offer["party"], set()).update("%s|%s" % (offer["id"], i["key"]) for i in compare.evaluate(project, offer, today)["issues"] if i["question"] and i["for"] == "partner")
    for draft in project["drafts"].values():
        if draft["status"] != "draft":
            continue
        party, path = project["parties"][draft["party"]], folder / draft["file"]
        row = {"id": draft["id"], "party": party["id"], "name": party["name"], "kind": draft["kind"], "file": str(path), "sent": False}
        if not path.is_file():
            rows.append(dict(row, state="missing"))
            continue
        text = path.read_text(encoding="utf-8")
        problems, warnings = check_private(project, party, text, lambda d: (folder / d["stored_as"]).read_text(encoding="utf-8"), draft["allowed_amounts"])
        still_open = asking.get(party["id"])
        if problems:
            state = "do_not_send"
        elif draft["kind"] == "rfq":
            state = "ready_to_review" if still_open is None else "answered"
        else:
            same = set(draft["issues"]) == (still_open or set())
            # Wording the owner changed may ask more than the engine tracks, so it is never called answered.
            state = "answered" if not still_open and not draft["own_wording"] else "ready_to_review" if same else "outdated"
        rows.append(dict(row, state=state, edited=hashlib.sha256(text.encode("utf-8")).hexdigest() != draft["sha256"], problems=problems, warnings=warnings, text=text))
    return rows
