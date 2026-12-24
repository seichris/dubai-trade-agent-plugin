"""Project changes: requirements, partners, quotes, replies and decisions."""

from __future__ import annotations

import copy
import hashlib
import json
import re

from . import compare
from .documents import content_key, is_instruction, locate, money_in, open_cost_phrases
from .errors import NeedsConfirmation, TradeError
from .money import check_currency, dec, find_money, find_numbers, find_percents, mentions_currency, show
from .percent import freight_total_only, is_conditional, named_bases
from .store import SCHEMA, dumps, parse_time, slug

BATTERY_WORDS = (r"batter(y|ies|ie|ien)|lithium|\bli[- ]?ion\b|\bun\s?(3480|3481|3090|3091)\b|\bpi\s?96[5-9]\b|\bpi\s?970\b"
                 r"|dangerous goods|\bdg\b|class 9|akku|bateria|电池|電池|锂|بطاري")
BATTERY_DOC_WORDS = r"un\s?38\.?3|test (summary|report)|msds|\bsds\b|safety data sheet"
_DOUBT = re.compile(r"(?i)\b(not|no|never|cannot|can't|won't|don't|doesn't|unable|refuse[sd]?|except|unless|until|subject to|provided|"
                    r"only if|if|once|pending|tbc|to be confirmed|may|might|should|check|review|standard cargo|general cargo)\b|不|需|待|无法|如|若|视|可能|除|暂|普货|吗|能否|是否|[?？]\s*$")
_ONE_LEG = re.compile(r"(?i)\b(this|that|first|second|one|1st|2nd) (leg|sector|section|flight)\b|\bonly\b|\b(sea|air|road|ocean) (leg|sector) only\b")

REQUIREMENT_KEYS = {"title", "synthetic", "product", "battery", "route", "extra_scope", "extra_conditions", "currency",
                    "excluded_costs", "ready_date", "deliver_by", "incoterm", "fx", "criteria", "private", "evidence"}
PRODUCT_KEYS = {"description", "quantity", "unit", "gross_weight_kg", "volume_cbm", "packages", "hs_code", "value", "notes"}
BATTERY_KEYS = {"present", "description", "chemistry", "watt_hours", "un_number", "packing"}
KIND_LANE = {"forwarder": "freight", "supplier": "supply"}


def _known(data, allowed, where):
    extra = sorted(set(data) - set(allowed))
    if extra:
        raise TradeError("unknown_field", "%s has fields this plugin does not know: %s." % (where, ", ".join(extra)), allowed=sorted(allowed))


def _text(value, field, limit=400):
    value = " ".join(str(value or "").split())
    if not value:
        raise TradeError("missing_field", "%s is required." % field)
    if len(value) > limit:
        raise TradeError("too_long", "%s is longer than %d characters." % (field, limit))
    return value


def _optional(value, field, limit=400):
    return _text(value, field, limit) if value not in (None, "") else None


def log(project, at, action, summary, **details):
    project["history"].append(dict({"seq": len(project["history"]) + 1, "at": at, "action": action, "summary": summary}, **details))


# --- Requirements -----------------------------------------------------------

def clean_requirements(data, request_text=None):
    _known(data, REQUIREMENT_KEYS, "The requirements")
    product = dict(data.get("product") or {})
    _known(product, PRODUCT_KEYS, "product")
    product["description"] = _text(product.get("description"), "product.description")
    for field in ("quantity", "gross_weight_kg", "volume_cbm"):
        if product.get(field) not in (None, ""):
            product[field] = format(dec(product[field], "product." + field), "f")
        else:
            product[field] = None
    battery = dict(data.get("battery") or {})
    _known(battery, BATTERY_KEYS, "battery")
    if battery.get("present") not in (True, False, None):
        raise TradeError("bad_field", "battery.present must be true, false or null when unknown.")
    battery.setdefault("present", None)

    route = dict(data.get("route") or {})
    _known(route, {"stops", "pickup", "delivery"}, "route")
    stops = []
    for stop in route.get("stops") or []:
        stop = {"name": stop} if isinstance(stop, str) else dict(stop)
        _known(stop, {"name", "short"}, "A route stop")
        name = _text(stop.get("name"), "stop name", 80)
        stops.append({"name": name, "short": _optional(stop.get("short"), "stop short name", 40) or name})
    if len(stops) < 2:
        raise TradeError("missing_field", "route.stops needs at least an origin and a destination.")

    fx = {}
    for code, rate in (data.get("fx") or {}).items():
        _known(rate, {"rate", "as_of", "source"}, "fx." + code)
        value = dec(rate.get("rate"), "fx rate")
        if value == 0:
            raise TradeError("bad_number", "An exchange rate cannot be zero.")
        fx[check_currency(code)] = {"rate": format(value, "f"), "as_of": _text(rate.get("as_of"), "fx as_of", 40),
                                    "source": _text(rate.get("source"), "fx source", 120)}
    extra_scope = []
    for item in data.get("extra_scope") or []:
        _known(item, {"id", "label", "lane"}, "extra_scope")
        extra_scope.append({"id": slug(item.get("id"), "extra_scope id"), "label": _text(item.get("label"), "extra_scope label", 80),
                            "lane": _lane(item.get("lane", "freight"))})
    extra_conditions = []
    for item in data.get("extra_conditions") or []:
        _known(item, {"id", "label", "question", "lane", "covers", "keywords"}, "extra_conditions")
        words = [_text(w, "keyword", 60) for w in item.get("keywords") or []]
        if not words:
            raise TradeError("missing_field", "Each extra condition needs keywords that confirming wording must contain.")
        extra_conditions.append({"id": slug(item.get("id"), "condition id"), "label": _text(item.get("label"), "condition label", 120),
                                 "question": _text(item.get("question"), "condition question", 300), "lane": _lane(item.get("lane", "freight")),
                                 "covers": list(item.get("covers") or []), "keywords": words})
    criteria = {}
    for kind, items in (data.get("criteria") or {}).items():
        if kind not in KIND_LANE:
            raise TradeError("bad_field", "criteria must be grouped under forwarder or supplier.")
        criteria[kind] = []
        for item in items:
            _known(item, {"id", "label", "must"}, "criteria")
            criteria[kind].append({"id": slug(item.get("id"), "criterion id"), "label": _text(item.get("label"), "criterion label", 160),
                                   "must": bool(item.get("must", False))})
    private = dict(data.get("private") or {})
    _known(private, {"budget", "notes"}, "private")
    if private.get("budget") not in (None, ""):
        private["budget"] = format(dec(private["budget"], "private.budget"), "f")

    result = {
        "title": _optional(data.get("title"), "title", 160) or product["description"],
        "synthetic": bool(data.get("synthetic", False)),
        "product": product, "battery": battery,
        "route": {"stops": stops, "pickup": bool(route.get("pickup", True)), "delivery": bool(route.get("delivery", True))},
        "extra_scope": extra_scope, "extra_conditions": extra_conditions,
        "currency": check_currency(data.get("currency") or "USD"),
        "excluded_costs": [_text(x, "excluded cost", 80) for x in data.get("excluded_costs") or []],
        "ready_date": _optional(data.get("ready_date"), "ready_date", 40), "deliver_by": _optional(data.get("deliver_by"), "deliver_by", 40),
        "incoterm": _optional(data.get("incoterm"), "incoterm", 80), "fx": fx, "criteria": criteria, "private": private, "evidence": {},
    }
    for field, excerpt in (data.get("evidence") or {}).items():
        if request_text is None:
            raise TradeError("evidence_missing", "Pass --request with the owner's request so its wording can be checked.")
        source = locate(request_text, excerpt, field)
        value = result
        for part in field.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if re.fullmatch(r"\d+(\.\d+)?", str(value or "")) and dec(value) not in {v for n in find_numbers(source["text"]) for v in n["values"]}:
            raise TradeError("evidence_mismatch", "%s is %s, but the quoted wording does not contain that number." % (field, value), excerpt=source["text"])
        result["evidence"][field] = {"doc": "request", "line": source["line"], "text": source["text"]}
    ids = [item["id"] for lane in ("freight", "supply") for item in scope(result, lane)]
    if len(ids) != len(set(ids)):
        raise TradeError("duplicate_id", "An extra_scope id repeats an existing scope item.", scope=ids)
    for condition in extra_conditions:
        _scope_ids(condition["covers"], scope(result, condition["lane"]), "extra condition " + condition["id"])
    return result


def _lane(value):
    if value not in ("freight", "supply"):
        raise TradeError("bad_field", "lane must be freight or supply.")
    return value


def scope(requirements, lane="freight"):
    """The items every offer in a lane is compared on."""
    items = []
    if lane == "freight":
        stops, route = requirements["route"]["stops"], requirements["route"]
        if route["pickup"]:
            items.append({"id": "pickup", "kind": "pickup", "label": "Pickup at %s" % stops[0]["name"]})
        for index in range(len(stops) - 1):
            items.append({"id": "leg-%d" % (index + 1), "kind": "leg", "label": "%s to %s" % (stops[index]["short"], stops[index + 1]["short"])})
            if index < len(stops) - 2:
                items.append({"id": "transfer-%d" % (index + 1), "kind": "transfer", "label": "%s transfer" % stops[index + 1]["short"]})
        if route["delivery"]:
            items.append({"id": "delivery", "kind": "delivery", "label": "Delivery to %s" % stops[-1]["name"]})
    else:
        items.append({"id": "goods", "kind": "goods", "label": requirements["product"]["description"]})
    return items + [{"id": x["id"], "kind": "extra", "label": x["label"]} for x in requirements["extra_scope"] if x["lane"] == lane]


def cargo_name(requirements):
    extra = requirements["battery"].get("description") if requirements["battery"]["present"] else None
    if extra and extra.casefold() in requirements["product"]["description"].casefold():
        extra = None
    return requirements["product"]["description"] + (" with %s" % extra if extra else "")


def conditions(requirements, lane="freight"):
    """Confirmations an offer needs before its price can be relied on."""
    found, items = [], scope(requirements, lane)
    if requirements["battery"]["present"]:
        if lane == "freight":
            found.append({"id": "battery-acceptance", "label": "Battery acceptance", "pattern": BATTERY_WORDS,
                          "covers": [i["id"] for i in items if i["kind"] == "leg"]})
        else:
            found.append({"id": "battery-documents", "label": "UN 38.3 battery test summary", "pattern": BATTERY_DOC_WORDS, "covers": ["goods"],
                          "question": "Can you provide the UN 38.3 test summary and safety data sheet for the battery?"})
    for item in requirements["extra_conditions"]:
        if item["lane"] == lane:
            found.append({"id": item["id"], "label": item["label"], "pattern": "|".join(re.escape(w) for w in item["keywords"]),
                          "covers": item["covers"], "question": item["question"]})
    return found


def create(project_id, requirements, at, request=None):
    project = {"schema": SCHEMA, "id": slug(project_id, "project"), "created_at": at, "revision": 0, "requirements": requirements,
               "request": request, "parties": {}, "documents": {}, "offers": {}, "drafts": {}, "decisions": [], "history": []}
    log(project, at, "project_created", "Started %s." % requirements["title"])
    return project


def update_requirements(project, requirements, at):
    before = project["requirements"]
    if project["offers"] and any(scope(before, lane) != scope(requirements, lane) for lane in ("freight", "supply")):
        raise TradeError("route_locked", "Quotes are already recorded against the current route and scope. Start a new project for a different route.")
    changed = sorted(k for k in REQUIREMENT_KEYS - {"evidence"} if before.get(k) != requirements.get(k))
    if not changed:
        return {"result": "no_change", "changed": []}
    # Keep wording recorded earlier for facts that did not change.
    kept = {f: e for f, e in before["evidence"].items() if f.split(".")[0] not in changed}
    requirements["evidence"] = dict(kept, **requirements["evidence"])
    project["requirements"] = requirements
    public = [c for c in changed if c != "private"]
    log(project, at, "requirements_changed", "Changed %s." % ", ".join(changed), before={c: before.get(c) for c in public})
    return {"result": "updated", "changed": changed}


# --- Documents and partners -------------------------------------------------

def find_document(project, key):
    return next((d for d in project["documents"].values() if d["content_key"] == key), None)


def add_document(project, party, kind, document, at, external_id=None, received_at=None, original=None, source=None):
    key = content_key(document["text"])
    base = external_id if external_id and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", external_id) else None
    if base is None:
        base, count = "%s-%s" % (party, kind), sum(1 for d in project["documents"].values() if d["party"] == party and d["kind"] == kind)
        base = base if count == 0 else "%s-%d" % (base, count + 1)
    doc_id, version = base, 2
    while doc_id.casefold() in {d.casefold() for d in project["documents"]}:
        doc_id, version = "%s-v%d" % (base, version), version + 1
    project["documents"][doc_id] = {
        "id": doc_id, "party": party, "kind": kind, "external_id": external_id, "received_at": received_at, "recorded_at": at,
        "file_name": document["file_name"], "raw_sha256": document["raw_sha256"], "content_key": key,
        "stored_as": "sources/%s.txt" % doc_id, "original": original, "source": source, "warnings": document["warnings"], "applied_to": [], "repeats": 0}
    return doc_id


def add_party(project, data, at):
    _known(data, {"id", "name", "kind", "contact", "evidence"}, "The partner")
    party_id = slug(data.get("id"), "partner id", r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
    kind = data.get("kind")
    if kind not in KIND_LANE:
        raise TradeError("bad_field", "kind must be supplier or forwarder.")
    clash = next((p for p in project["parties"] if p.casefold() == party_id.casefold()), None)
    if clash:
        raise TradeError("duplicate_partner", "%s is already in this project." % clash)
    name = _text(data.get("name"), "partner name", 120)
    if is_instruction(name):
        raise TradeError("evidence_is_instruction", "That partner name contains wording aimed at the assistant.")
    if any(p["name"].casefold() == name.casefold() for p in project["parties"].values()):
        raise TradeError("duplicate_partner", "A partner called %s is already in this project." % name)
    project["parties"][party_id] = {"id": party_id, "name": name, "kind": kind, "contact": _optional(data.get("contact"), "contact", 200),
                                    "added_at": at, "assessments": {}}
    log(project, at, "partner_added", "Added %s %s." % (kind, name), party=party_id)
    return project["parties"][party_id]


def get_party(project, party_id):
    match = next((p for key, p in project["parties"].items() if key.casefold() == str(party_id or "").casefold()), None)
    if match is None:
        raise TradeError("unknown_partner", "There is no partner called %s in this project." % party_id, partners=sorted(project["parties"]))
    return match


def assess_party(project, party_id, doc_id, text, items, at):
    """Record how a partner meets each criterion, with the wording behind it."""
    party = get_party(project, party_id)
    known = {c["id"]: c for c in project["requirements"]["criteria"].get(party["kind"], [])}
    results = {}
    for item in items:
        _known(item, {"criterion", "status", "evidence", "note"}, "assessment")
        if item.get("criterion") not in known:
            raise TradeError("unknown_criterion", "%s is not one of the agreed %s criteria." % (item.get("criterion"), party["kind"]), criteria=sorted(known))
        if item.get("status") not in ("met", "not_met", "unclear"):
            raise TradeError("bad_field", "status must be met, not_met or unclear.")
        source = locate(text, item.get("evidence"), item["criterion"])
        results[item["criterion"]] = {"status": item["status"], "note": _optional(item.get("note"), "note"),
                                      "evidence": {"doc": doc_id, "line": source["line"], "text": source["text"]}, "at": at}
    for criterion, value in results.items():
        previous = party["assessments"].get(criterion)
        if previous:
            value["previous"] = previous.pop("previous", []) + [previous]
        party["assessments"][criterion] = value
    log(project, at, "partner_assessed", "Checked %s against %d criteria." % (party["name"], len(results)), party=party["id"], doc=doc_id)
    return results


# --- Quote terms ------------------------------------------------------------

TERM_KEYS = {"charges", "not_covered", "conditions", "transit", "valid_until", "quoted_quantity", "stated_total", "notes",
             "ignored_amounts", "remove", "confirms_current_requirements", "withdrawn", "billed_quantities"}


def _scope_ids(covers, items, what):
    known = [i["id"] for i in items]
    covers = list(covers or [])
    wrong = [c for c in covers if c not in known]
    if wrong or not covers or len(set(covers)) != len(covers):
        raise TradeError("bad_scope", "%s must list the scope items it covers, each once." % what, given=covers, scope=known)
    return [k for k in known if k in covers]


def _reference(source, doc_id):
    return {"doc": doc_id, "line": source["line"], "text": source["text"]}


def _check_amount(amount, currency, source, text, what):
    """The figure must be written in the quoted wording, in that currency."""
    marked = find_money(source["text"])
    if marked:
        same = [m for m in marked if amount in m["values"]]
        if not same:
            raise TradeError("evidence_mismatch", "%s: %s is not the amount in the quoted wording." % (what, show(amount, currency)), excerpt=source["text"])
        if not any(currency in m["currencies"] for m in same):
            raise TradeError("currency_mismatch", "%s: the quoted wording uses a different currency." % what, excerpt=source["text"])
        reading = next(m for m in same if currency in m["currencies"])
        notes = []
        if len(reading["values"]) > 1:
            notes.append("The document writes %s, which could be read two ways." % reading["text"])
        if len(reading["currencies"]) > 1 and not re.search(r"\b%s\b" % currency, text):
            notes.append("%s was read as %s." % (reading["text"], currency))
        return notes
    if amount not in {v for n in find_numbers(source["text"]) for v in n["values"]}:
        raise TradeError("evidence_mismatch", "%s: %s is not in the quoted wording." % (what, show(amount)), excerpt=source["text"])
    if not mentions_currency(text, currency):
        raise TradeError("currency_missing", "%s: the document never states %s. Ask which currency applies and record the charge as unpriced." % (what, currency))
    return ["The currency comes from elsewhere in the document."]


def _charge(item, items, text, doc_id):
    _known(item, {"id", "label", "status", "covers", "outside_scope", "amount", "rate", "per", "quantity", "quantity_evidence", "minimum",
                  "minimum_evidence", "currency", "evidence", "additional", "replaces", "percent", "of", "basis_evidence"}, "charge")
    charge_id = slug(item.get("id"), "charge id")
    what = "Charge %s" % charge_id
    status = item.get("status") or "priced"
    if status not in ("priced", "unpriced", "included"):
        raise TradeError("bad_field", "%s: status must be priced, unpriced or included." % what)
    source = locate(text, item.get("evidence"), what)
    value = {"status": status, "label": _text(item.get("label"), what + " label", 100), "additional": bool(item.get("additional", False)),
             "outside_scope": bool(item.get("outside_scope", False)),
             "covers": [] if item.get("outside_scope") else _scope_ids(item.get("covers"), items, what)}
    notes = []
    if status == "priced" and item.get("percent") is not None:
        _percentage(item, value, source, text, doc_id, what)
    elif status == "priced":
        if (item.get("amount") is None) == (item.get("rate") is None):
            raise TradeError("bad_field", "%s needs either an amount or a rate, not both. If a reply only confirms the billed weight or quantity, use billed_quantities." % what)
        currency = value["currency"] = check_currency(item.get("currency"))
        figure = dec(item["amount"] if item.get("amount") is not None else item["rate"], what)
        notes = _check_amount(figure, currency, source, text, what)
        if item.get("amount") is not None:
            value["amount"] = format(figure, "f")
        else:
            value["rate"] = format(figure, "f")
            if item.get("per") not in ("unit", "kg", "cbm"):
                raise TradeError("bad_field", "%s: per must be unit, kg or cbm." % what)
            value["per"] = item["per"]
            # A reply that repeats only the rate keeps the earlier minimum and weight.
            value["keeps"] = [f for f in ("minimum", "quantity") if f not in item]
            if item.get("quantity") is not None:
                quantity = dec(item["quantity"], what + " quantity")
                found = locate(text, item.get("quantity_evidence") or item.get("evidence"), what + " quantity")
                if quantity not in {v for n in find_numbers(found["text"]) for v in n["values"]}:
                    raise TradeError("evidence_mismatch", "%s: the quoted wording does not contain quantity %s." % (what, quantity))
                value["quantity"], value["quantity_source"] = format(quantity, "f"), _reference(found, doc_id)
            if item.get("minimum") is not None:
                minimum = dec(item["minimum"], what + " minimum")
                found = locate(text, item.get("minimum_evidence") or item.get("evidence"), what + " minimum")
                notes += _check_amount(minimum, currency, found, text, what + " minimum")
                value["minimum"], value["minimum_source"] = format(minimum, "f"), _reference(found, doc_id)
    elif item.get("amount") is not None or item.get("rate") is not None:
        raise TradeError("bad_field", "%s: only a priced charge may have an amount." % what)
    value["evidence"] = _reference(source, doc_id)
    if notes:
        value["notes"] = notes
    return "charge:" + charge_id, value, ["charge:" + slug(r, "replaces") for r in item.get("replaces") or []]


def _percentage(item, value, source, text, doc_id, what):
    """A percentage of other charges in the same quote. The base has to be in the wording."""
    if any(item.get(f) is not None for f in ("amount", "rate", "minimum", "quantity")):
        raise TradeError("bad_field", "%s: give a percentage or an amount, not both." % what)
    percent = dec(item["percent"], what + " percentage")
    if percent not in {v for p in find_percents(source["text"]) for v in p["values"]}:
        raise TradeError("evidence_mismatch", "%s: %s%% is not in the quoted wording." % (what, percent), excerpt=source["text"])
    base = locate(text, item["basis_evidence"], what + " basis") if item.get("basis_evidence") else source
    if is_conditional(base["sentence"]) or is_conditional(source["sentence"]):
        raise TradeError("percentage_is_conditional", "%s: the wording makes this fee depend on something. Record it as unpriced and ask." % what, sentence=source["sentence"][:400])
    of = [slug(x, "of") for x in item.get("of") or []]
    if not of or not named_bases(base["text"], value["label"]):
        raise TradeError("basis_not_stated", "%s: the document does not say what %s%% applies to. Record it as unpriced and ask." % (what, percent), excerpt=base["text"])
    value.update(percent=format(percent, "f"), of=of, additional=True, basis_source=_reference(base, doc_id))


def _condition(item, items, known, text, doc_id):
    _known(item, {"id", "covers", "status", "evidence", "owner_confirmed"}, "condition")
    rule = next((c for c in known if c["id"] == item.get("id")), None)
    if rule is None:
        raise TradeError("unknown_condition", "%s is not a condition this project checks." % item.get("id"), conditions=[c["id"] for c in known])
    status, what = item.get("status"), rule["label"]
    if status not in ("accepted", "conditional", "refused", "unconfirmed"):
        raise TradeError("bad_field", "%s: status must be accepted, conditional, refused or unconfirmed." % what)
    covers = _scope_ids(item.get("covers"), [i for i in items if i["id"] in rule["covers"]], what)
    source = locate(text, item.get("evidence"), what)
    confirmed = bool(item.get("owner_confirmed", False))
    if status == "accepted":
        if not re.search(rule["pattern"], source["text"], re.I):
            raise TradeError("evidence_too_weak", "%s: this wording does not mention it, so it cannot count as confirmation. Record it as unconfirmed." % what, excerpt=source["text"])
        if _DOUBT.search(source["sentence"]) and not confirmed:
            raise TradeError("evidence_is_conditional", "%s: the full sentence contains a condition or a negative. Record it as conditional or refused, or show the owner the sentence and set owner_confirmed." % what, sentence=source["sentence"][:400])
        if len(covers) > 1 and _ONE_LEG.search(source["sentence"]) and not confirmed:
            raise TradeError("evidence_covers_less", "%s: the wording seems to cover one leg only. List only that leg." % what, sentence=source["sentence"][:400])
    result = []
    for scope_id in covers:
        value = {"status": status, "evidence": _reference(source, doc_id)}
        if confirmed:
            value["owner_confirmed"] = True
        result.append(("condition:%s:%s" % (rule["id"], scope_id), value))
    return result


def parse_terms(project, lane, terms, text, doc_id):
    """Check one extraction against its document. Returns term updates."""
    _known(terms, TERM_KEYS, "The terms")
    requirements = project["requirements"]
    items, known = scope(requirements, lane), conditions(requirements, lane)
    updates, removals = {}, {}

    def put(key, value):
        if key in updates:
            raise TradeError("duplicate_term", "The same term appears twice: %s." % key)
        updates[key] = value

    for item in terms.get("charges") or []:
        key, value, replaced = _charge(item, items, text, doc_id)
        put(key, value)
        for old in replaced:
            if old != key:
                removals[old] = value["evidence"]
    for item in terms.get("billed_quantities") or []:
        _known(item, {"charge", "quantity", "evidence"}, "billed_quantities")
        source, quantity = locate(text, item.get("evidence"), "Billed quantity"), dec(item.get("quantity"), "billed quantity")
        if quantity not in {v for n in find_numbers(source["text"]) for v in n["values"]}:
            raise TradeError("evidence_mismatch", "Billed quantity: %s is not in the quoted wording." % quantity, excerpt=source["text"])
        put("charge:" + slug(item.get("charge"), "charge id"), {"only_quantity": format(quantity, "f"), "evidence": _reference(source, doc_id)})
    for item in terms.get("not_covered") or []:
        _known(item, {"covers", "evidence"}, "not_covered")
        source = locate(text, item.get("evidence"), "Excluded service")
        for scope_id in _scope_ids(item.get("covers"), items, "Excluded service"):
            put("exclusion:" + scope_id, {"evidence": _reference(source, doc_id)})
    for item in terms.get("conditions") or []:
        for key, value in _condition(item, items, known, text, doc_id):
            put(key, value)
    for item in terms.get("transit") or []:
        _known(item, {"covers", "days", "max_days", "evidence", "replaces"}, "transit")
        covers = _scope_ids(item.get("covers"), items, "Transit time")
        source = locate(text, item.get("evidence"), "Transit time")
        days = dec(item.get("days"), "days")
        longest = dec(item["max_days"], "max_days") if item.get("max_days") is not None else days
        written = {v for n in find_numbers(source["text"]) for v in n["values"]}
        if days not in written or longest not in written or longest < days:
            raise TradeError("evidence_mismatch", "Transit time: the quoted wording does not contain those days.", excerpt=source["text"])
        put("transit:" + "+".join(covers), {"covers": covers, "days": format(days, "f"), "max_days": format(longest, "f"), "evidence": _reference(source, doc_id)})
        for old in item.get("replaces") or []:
            removals["transit:" + old] = _reference(source, doc_id)
    if terms.get("valid_until"):
        item = terms["valid_until"]
        _known(item, {"date", "evidence"}, "valid_until")
        source = locate(text, item.get("evidence"), "Validity")
        date = parse_time(item.get("date"), "valid_until.date")[:10]
        if int(date[8:10]) not in {v for n in find_numbers(source["text"]) for v in n["values"]} and date not in source["text"]:
            raise TradeError("evidence_mismatch", "Validity: the quoted wording does not contain that date.", excerpt=source["text"])
        put("validity", {"date": date, "evidence": _reference(source, doc_id)})
    if terms.get("quoted_quantity"):
        item = terms["quoted_quantity"]
        _known(item, {"quantity", "evidence"}, "quoted_quantity")
        source, quantity = locate(text, item.get("evidence"), "Quoted quantity"), dec(item.get("quantity"), "quoted quantity")
        if quantity not in {v for n in find_numbers(source["text"]) for v in n["values"]}:
            raise TradeError("evidence_mismatch", "Quoted quantity is not in the quoted wording.", excerpt=source["text"])
        put("quantity", {"quantity": format(quantity, "f"), "evidence": _reference(source, doc_id)})
    if terms.get("stated_total"):
        item = terms["stated_total"]
        _known(item, {"amount", "currency", "evidence"}, "stated_total")
        source, amount, currency = locate(text, item.get("evidence"), "Stated total"), dec(item.get("amount"), "stated total"), check_currency(item.get("currency"))
        _check_amount(amount, currency, source, text, "Stated total")
        put("stated-total", {"amount": format(amount, "f"), "currency": currency, "evidence": _reference(source, doc_id)})
    if terms.get("withdrawn"):
        _known(terms["withdrawn"], {"evidence"}, "withdrawn")
        put("withdrawn", {"withdrawn": True, "evidence": _reference(locate(text, terms["withdrawn"].get("evidence"), "Withdrawal"), doc_id)})
    for item in terms.get("notes") or []:
        _known(item, {"id", "text", "evidence"}, "note")
        source = locate(text, item.get("evidence"), "Note")
        put("note:" + slug(item.get("id"), "note id"), {"text": _text(item.get("text"), "note text"), "evidence": _reference(source, doc_id)})
    for item in terms.get("remove") or []:
        _known(item, {"term", "evidence"}, "remove")
        removals[str(item.get("term"))] = _reference(locate(text, item.get("evidence"), "Removed term"), doc_id)
    if terms.get("confirms_current_requirements"):
        item = terms["confirms_current_requirements"]
        _known(item, {"evidence"}, "confirms_current_requirements")
        locate(text, item.get("evidence"), "Confirmation")
    return updates, removals


def _value(term):
    """What a term says, without where it was said."""
    return None if term is None else {k: v for k, v in term.items() if k not in ("evidence", "notes", "quantity_source", "minimum_source", "basis_source", "owner_confirmed")}


def active(offer):
    return {key: term["current"] for key, term in offer["terms"].items() if term["current"] is not None}


def _complete(offer, updates):
    """Fill in what a short reply leaves unsaid about a rate already on record."""
    for key, value in updates.items():
        before = offer["terms"].get(key, {}).get("current") or {}
        if "only_quantity" in value:
            if "rate" not in before:
                raise TradeError("unknown_term", "%s is not a current charge with a rate, so it has no billed quantity." % key, current=sorted(active(offer)))
            updates[key] = dict(before, quantity=value["only_quantity"], quantity_source=value["evidence"])
            continue
        for field in value.pop("keeps", []):
            if field in before and before.get("currency") == value["currency"] and before.get("per") == value["per"]:
                value[field], value[field + "_source"] = before[field], before[field + "_source"]


def _apply(offer, updates, removals, at, doc_id, first):
    """Set terms by key. Setting the same value again changes nothing."""
    changes = []

    def set_term(key, value, source=None):
        term = offer["terms"].setdefault(key, {"current": None, "previous": []})
        if _value(term["current"]) == _value(value):
            return
        before = term["current"]
        if before is not None:
            term["previous"].append(dict(before, replaced_by=doc_id, replaced_at=at))
        term["current"] = value
        change = {"term": key, "before": _value(before), "after": _value(value), "doc": doc_id}
        if source or value:
            change["evidence"] = (source or value["evidence"])["text"]
        changes.append(change)

    for key, source in removals.items():
        if key in offer["terms"] and offer["terms"][key]["current"] is None:
            continue  # Already replaced earlier, for example by a reworded copy.
        if key not in offer["terms"]:
            raise TradeError("unknown_term", "There is no current term called %s to replace." % key, current=sorted(active(offer)))
        set_term(key, None, source)
    for key, value in updates.items():
        # Quote the new wording when only the billed quantity came from this document.
        newer = value.get("quantity_source") if value.get("evidence", {}).get("doc") != doc_id else None
        set_term(key, value, newer)
    # A service that is now priced is no longer excluded.
    for key, value in updates.items():
        if key.startswith("charge:"):
            for scope_id in value["covers"]:
                if "exclusion:" + scope_id in active(offer):
                    if first or "exclusion:" + scope_id in updates:
                        raise TradeError("contradiction", "%s is both charged for and excluded." % scope_id)
                    set_term("exclusion:" + scope_id, None, value["evidence"])
    _check_overlaps(offer)
    _check_percentages(offer)
    return changes


def _check_percentages(offer):
    """A percentage of 'the freight' must count every freight charge, and only charges that exist."""
    charges = {k[7:]: v for k, v in active(offer).items() if k.startswith("charge:")}
    for charge_id, value in charges.items():
        if "percent" not in value:
            continue
        unknown = [c for c in value["of"] if c not in charges or c == charge_id]
        if unknown:
            raise TradeError("unknown_term", "Charge %s is a percentage of %s, which is not a current charge." % (charge_id, ", ".join(unknown)), current=sorted(charges))
        named = named_bases(value["basis_source"]["text"], value["label"])
        fixed = [c for c, v in charges.items() if v["additional"] and "percent" not in v and v["status"] == "priced"]
        needed = [c for c, v in charges.items() if not v["additional"] and not v["outside_scope"] and v["status"] != "included"] if named & {"freight", "all_charges"} else []
        if "all_charges" in named and fixed and freight_total_only(value["basis_source"]["text"]):
            raise TradeError("basis_unclear", "Charge %s is a percentage of the \"total freight\". The document does not say whether that contains %s. Record it as unpriced and ask." % (charge_id, ", ".join(charges[f]["label"] for f in fixed)))
        needed += fixed if "all_charges" in named else []
        left_out = [c for c in needed if c not in value["of"] and charges[c]["label"].casefold() not in value["basis_source"]["text"].casefold()]
        if left_out and not any(charges[c]["label"].casefold() in value["basis_source"]["text"].casefold() for c in value["of"]):
            raise TradeError("basis_incomplete", "Charge %s applies to the freight as a whole, but these charges are missing from its base: %s. List them under of, or record the fee as unpriced and ask." % (charge_id, ", ".join(left_out)))
        extra = [charges[c]["label"] for c in value["of"] if c in fixed and "all_charges" not in named and "fixed" not in named and charges[c]["label"].casefold() not in value["basis_source"]["text"].casefold()]
        if extra:
            raise TradeError("basis_not_stated", "The wording does not say that charge %s also applies to %s. Record it as unpriced and ask." % (charge_id, ", ".join(extra)))
        seen, waiting = set(), [charge_id]
        while waiting:
            current = waiting.pop()
            for other in charges[current].get("of", []):
                if other == charge_id:
                    raise TradeError("bad_field", "Charge %s is a percentage of itself." % charge_id)
                if other in charges and other not in seen:
                    seen.add(other)
                    waiting.append(other)

def _check_reverts(offer, updates):
    """A reworded copy of an old reply must not quietly bring back old terms."""
    for key, value in updates.items():
        term = offer["terms"].get(key)
        if term and _value(term["current"]) != _value(value):
            old = next((p for p in term["previous"] if _value({k: v for k, v in p.items() if not k.startswith("replaced_")}) == _value(value)), None)
            if old:
                raise NeedsConfirmation("reverts_to_earlier", "This reply would bring back a term that was already replaced: %s. It may be an old message. Ask the owner, then repeat with --confirm reverted-term." % key,
                                        replaced_by=old["replaced_by"], nothing_saved=True)


def _check_overlaps(offer):
    current = active(offer)
    owner, extras = {}, {}
    for key, value in current.items():
        if not key.startswith("charge:"):
            continue
        if not value["additional"]:
            for scope_id in value["covers"]:
                if scope_id in owner:
                    raise TradeError("double_charge", "%s and %s both charge for %s. To change a price, reuse its charge id or list it under replaces. Set additional only when the document says the fee is on top."
                                     % (owner[scope_id], key, scope_id), terms=sorted([owner[scope_id], key]))
                owner[scope_id] = key
        identity = json.dumps([value["covers"], value.get("amount"), value.get("rate"), value.get("percent"), value.get("currency"), value["label"].casefold()], sort_keys=True)
        if value["status"] == "priced" and identity in extras:
            raise TradeError("double_charge", "%s and %s are the same charge." % (extras[identity], key))
        extras[identity] = key
        for scope_id in value["covers"]:
            if "exclusion:" + scope_id in current:
                raise TradeError("contradiction", "%s is both charged for and excluded." % scope_id)
    spans = {}
    for key, value in current.items():
        if key.startswith("transit:"):
            for scope_id in value["covers"]:
                if scope_id in spans:
                    raise TradeError("transit_overlap", "Two transit times cover %s. List the old one under replaces." % scope_id,
                                     replaces=[spans[scope_id][8:], key[8:]])
                spans[scope_id] = key


def _account_for_amounts(project, offer, terms, text):
    """Every amount in the document must be used or set aside with a reason."""
    used = set()
    for value in active(offer).values():
        for field in ("amount", "rate", "minimum"):
            if value.get(field) is not None:
                used.add(dec(value[field]))
    for term in offer["terms"].values():
        used.update(dec(p[f]) for p in term["previous"] for f in ("amount", "rate", "minimum") if p.get(f) is not None)
    result = compare.evaluate(project, offer)
    used.update(dec(result[f]["amount"]) for f in ("known", "total") if result.get(f))
    used.update(dec(line["amount"]) for line in result["lines"] if line["amount"] is not None)
    ignored = []
    for item in terms.get("ignored_amounts") or []:
        _known(item, {"evidence", "reason"}, "ignored_amounts")
        source = locate(text, item.get("evidence"), "Ignored amount")
        ignored.append({"start": source["start"], "end": source["end"], "text": source["text"], "reason": _text(item.get("reason"), "reason")})
    missed = [m for m in money_in(text) if not (m["values"] & used) and not any(i["start"] <= m["start"] and m["end"] <= i["end"] for i in ignored)]
    if missed:
        raise TradeError("unaccounted_amount", "The document states amounts that no term uses. Add each as a charge, or list it under ignored_amounts with a reason.",
                         amounts=[{"line": m["line"], "text": m["text"]} for m in missed])
    return [{"text": i["text"], "reason": i["reason"]} for i in ignored]


def _unreviewed(text, updates, removals):
    """Sentences hinting at costs that no recorded term quotes."""
    quoted = " ".join(" ".join(v["evidence"]["text"].split()).casefold() for v in updates.values())
    quoted += " ".join(" ".join(v["text"].split()).casefold() for v in removals.values())
    found = []
    for start, end in open_cost_phrases(text):
        sentence = " ".join(text[start:end].split())
        core = sentence.rstrip(".!?;").casefold()
        if core not in quoted and not any(" ".join(v["evidence"]["text"].split()).rstrip(".").casefold() in core for v in updates.values()):
            found.append(sentence[:300])
    return found


CARGO_LABELS = {"description": "goods", "quantity": "quantity", "gross_weight_kg": "gross weight", "volume_cbm": "volume", "packages": "packages",
                "present": "contains batteries", "chemistry": "battery chemistry", "watt_hours": "watt-hours per battery", "un_number": "battery UN number", "packing": "battery packing"}


def cargo_facts(requirements):
    """The cargo details a quote was based on."""
    facts = {k: requirements["product"].get(k) for k in ("description", "quantity", "gross_weight_kg", "volume_cbm", "packages")}
    facts.update({k: requirements["battery"].get(k) for k in ("present", "chemistry", "watt_hours", "un_number", "packing")})
    return {k: v for k, v in facts.items() if v not in (None, "")}


def cargo_changes(offer, requirements):
    """Details that changed since the quote, and details added since."""
    then, today = offer["cargo"], cargo_facts(requirements)
    changed = [CARGO_LABELS[k] for k in then if today.get(k) != then[k]]
    units = {"gross_weight_kg": " kg", "volume_cbm": " m³"}
    added = [CARGO_LABELS[k] if today[k] is True else "%s %s%s" % (CARGO_LABELS[k], today[k], units.get(k, "")) for k in today if k not in then]
    return changed, added


def _snapshot(project, offer, doc_id, at):
    result = compare.evaluate(project, offer)
    entry = {"doc": doc_id, "at": at, "known": result["known"], "total": result["total"], "unknown": [i["text"] for i in result["issues"] if i["blocks"] == "price"]}
    offer["totals"].append(entry)
    return entry


def check_new_document(project, party, document, external_id=None):
    """Return the earlier copy if this exact message was already recorded."""
    earlier = find_document(project, content_key(document["text"]))
    if earlier and earlier["party"] != party["id"]:
        raise TradeError("wrong_partner", "This text is already recorded for a different partner. Check who sent it.", recorded_for=earlier["party"])
    return earlier


def record_quote(project, party_id, offer_id, document, terms, at, external_id=None, received_at=None, original=None):
    party = get_party(project, party_id)
    offer_id = slug(offer_id or party["id"], "offer id", r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
    earlier = check_new_document(project, party, document)
    existing = next((o for o in project["offers"] if o.casefold() == offer_id.casefold()), None)
    if existing:
        if earlier and existing in earlier["applied_to"]:
            return _repeat(project, earlier, existing, at)
        raise TradeError("offer_exists", "%s already has a quote. Record changes with reply so the earlier terms are kept, or name a second option with --offer." % existing)
    lane = KIND_LANE[party["kind"]]
    doc_id = earlier["id"] if earlier else add_document(project, party["id"], "quote", document, at, external_id, received_at, original)
    offer = {"id": offer_id, "party": party["id"], "lane": lane, "terms": {}, "totals": [], "ignored_amounts": [], "cargo": cargo_facts(project["requirements"])}
    updates, removals = parse_terms(project, lane, terms, document["text"], doc_id)
    if not updates:
        raise TradeError("no_terms", "No terms were given for this quote.")
    _complete(offer, updates)
    changes = _apply(offer, updates, removals, at, doc_id, True)
    project["documents"][doc_id]["applied_to"].append(offer_id)
    offer["ignored_amounts"] = _account_for_amounts(project, offer, terms, document["text"])
    project["offers"][offer_id] = offer
    snapshot = _snapshot(project, offer, doc_id, at)
    log(project, at, "quote_recorded", "Recorded the quote from %s." % party["name"], party=party["id"], offer=offer_id, doc=doc_id, totals=snapshot)
    return {"result": "recorded", "offer": offer_id, "document": doc_id, "changes": changes, "warnings": document["warnings"],
            "unreviewed_phrases": _unreviewed(document["text"], updates, removals)}


def _repeat(project, earlier, offer_id, at):
    earlier["repeats"] += 1
    log(project, at, "duplicate_ignored", "%s arrived again. Nothing changed." % earlier["id"], party=earlier["party"], offer=offer_id, doc=earlier["id"])
    return {"result": "duplicate", "offer": offer_id, "document": earlier["id"], "changes": [], "warnings": [],
            "message": "This message was already recorded as %s. No term or total changed." % earlier["id"]}


def pick_offer(project, party, offer_id):
    offers = [o for o in project["offers"].values() if o["party"] == party["id"]]
    if offer_id:
        offers = [o for o in offers if o["id"].casefold() == offer_id.casefold()]
    if len(offers) != 1:
        raise TradeError("choose_offer" if offers else "no_offer", "Name one of this partner's offers with --offer." if offers else "%s has no matching quote yet. Record the quote first." % party["name"],
                         offers=[o["id"] for o in project["offers"].values() if o["party"] == party["id"]])
    return offers[0]


def record_reply(project, party_id, offer_id, document, terms, at, external_id=None, received_at=None, original=None, confirm=()):
    party = get_party(project, party_id)
    offer = pick_offer(project, party, offer_id)
    earlier = check_new_document(project, party, document)
    if earlier and offer["id"] in earlier["applied_to"]:
        return _repeat(project, earlier, offer["id"], at)
    if terms is None:
        raise TradeError("missing_field", "This reply is new. Pass the terms it changes with --terms.")
    if external_id and "changed-reply" not in confirm:
        same = [d for d in project["documents"].values() if d["party"] == party["id"] and d["external_id"] == external_id]
        if same:
            raise NeedsConfirmation("changed_reply", "Reply %s was recorded before with different wording. Show the owner both versions, then repeat with --confirm changed-reply." % external_id,
                                    earlier=same[-1]["stored_as"], nothing_saved=True)
    if received_at and "older-reply" not in confirm:
        newest = max((d["received_at"] for d in project["documents"].values() if d["party"] == party["id"] and d["received_at"]), default=None)
        if newest and received_at < newest:
            raise NeedsConfirmation("older_reply", "This reply is dated before one already recorded (%s). Applying it could bring back old terms. Ask the owner, then repeat with --confirm older-reply." % newest, nothing_saved=True)
    before = compare.evaluate(project, offer)
    doc_id = earlier["id"] if earlier else add_document(project, party["id"], "reply", document, at, external_id, received_at, original)
    updates, removals = parse_terms(project, offer["lane"], terms, document["text"], doc_id)
    _complete(offer, updates)
    if "reverted-term" not in confirm:
        _check_reverts(offer, updates)
    changes = _apply(offer, updates, removals, at, doc_id, False)
    project["documents"][doc_id]["applied_to"].append(offer["id"])
    offer["ignored_amounts"] += _account_for_amounts(project, offer, terms, document["text"])
    if terms.get("confirms_current_requirements"):
        offer["cargo"] = cargo_facts(project["requirements"])
    snapshot = _snapshot(project, offer, doc_id, at) if changes else None
    after = compare.evaluate(project, offer)
    log(project, at, "reply_applied" if changes else "reply_without_changes", "Applied %s from %s." % (doc_id, party["name"]) if changes else "Recorded %s from %s. It changed no terms." % (doc_id, party["name"]),
        party=party["id"], offer=offer["id"], doc=doc_id, changes=changes, totals=snapshot)
    return {"result": "applied" if changes else "no_change", "offer": offer["id"], "document": doc_id, "changes": changes,
            "before": {"known": before["known"], "total": before["total"]}, "after": {"known": after["known"], "total": after["total"]},
            "warnings": document["warnings"], "unreviewed_phrases": _unreviewed(document["text"], updates, removals)}


# --- Decisions --------------------------------------------------------------

def fingerprint(project, offer):
    values = {key: _value(value) for key, value in active(offer).items() if not key.startswith("note:")}
    return hashlib.sha256(dumps([values, offer["cargo"]], sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _public_requirements(project):
    data = copy.deepcopy(project["requirements"])
    for field in ("private", "evidence", "criteria", "title"):
        data.pop(field, None)
    return hashlib.sha256(dumps(data, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def decide(project, kind, offer_id, note, at, today, acknowledge=False):
    if kind not in ("select", "wait"):
        raise TradeError("bad_field", "A decision is select or wait.")
    if not project["offers"]:
        raise TradeError("no_offer", "There are no quotes to decide on yet.")
    offer = None
    if offer_id:
        offer = next((o for o in project["offers"].values() if o["id"].casefold() == offer_id.casefold()), None)
        if offer is None:
            raise TradeError("no_offer", "There is no offer called %s." % offer_id, offers=sorted(project["offers"]))
    elif kind == "select":
        raise TradeError("missing_field", "Name the selected offer with --offer.")
    result = compare.evaluate(project, offer, today) if offer else None
    open_issues = [i["text"] for i in result["issues"] if i["blocks"]] if result else []
    if kind == "select" and open_issues and not acknowledge:
        raise NeedsConfirmation("open_issues", "Offer %s still has open issues. Show them to the owner, then repeat with --acknowledge-open-issues." % offer["id"], issues=open_issues, nothing_saved=True)
    for decision in project["decisions"]:
        if decision["status"] == "current":
            decision["status"], decision["replaced_at"] = "replaced", at
    lane = offer["lane"] if offer else "freight"
    entry = {"id": len(project["decisions"]) + 1, "at": at, "kind": kind, "offer": offer["id"] if offer else None, "lane": lane, "note": _optional(note, "note", 600), "status": "current",
             "acknowledged_issues": open_issues, "total": result["total"] if result else None, "known": result["known"] if result else None,
             "basis": {"requirements": _public_requirements(project), "offers": {o["id"]: fingerprint(project, o) for o in project["offers"].values() if o["lane"] == lane},
                       "expired": sorted(o["id"] for o in project["offers"].values() if o["lane"] == lane and compare.expired(o, today))}}
    project["decisions"].append(entry)
    log(project, at, "decision_recorded", "Owner chose to %s." % ("select offer %s" % offer["id"] if kind == "select" else "wait"), offer=entry["offer"])
    return entry


def decision_state(project, today):
    """Is the owner's last decision still based on the current terms?"""
    entry = next((d for d in reversed(project["decisions"]) if d["status"] == "current"), None)
    if entry is None:
        return {"status": "none", "reasons": []}
    reasons, basis = [], entry["basis"]
    if basis["requirements"] != _public_requirements(project):
        reasons.append("The shipment requirements changed.")
    for offer in project["offers"].values():
        if offer["lane"] != entry["lane"]:
            continue
        if offer["id"] not in basis["offers"]:
            reasons.append("Offer %s is new." % offer["id"])
        elif basis["offers"][offer["id"]] != fingerprint(project, offer):
            reasons.append("The terms of offer %s changed." % offer["id"])
        elif compare.expired(offer, today) and offer["id"] not in basis["expired"]:
            reasons.append("Offer %s has expired." % offer["id"])
    return {"status": "needs_renewed_approval" if reasons else "approved", "reasons": reasons, "decision": entry}
