"""Compare many providers, countries and parcel weights in one run.

The input is one reading of all documents. Every figure in it is checked against
a line or a cell. A mistake in one entry is listed and blocks only the offers it
touches, so a single run shows everything that needs attention.
"""

from __future__ import annotations

import re
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from .bands import bands_beside, fits, parse_band
from .errors import TradeError
from .money import cents, check_currency, currencies_in, dec, find_numbers, find_percents, find_rates, find_units, join_abbreviations, narrow, show
from .percent import BASES, basis_problem, is_conditional, named_bases
from .places import NAMES, REGION, country, excepts, find_places, place_spans
from .sources import Source
from .words import (ACCEPT, BATTERY, BRAND, BUSINESS_DAYS, CALENDAR_DAYS, CONDITIONAL, DAP, DAYS, DDP, DUTY_SERVICE, EXCLUDE, FIXED_BASE, FREIGHT_BASE, GENERAL_CARGO, LIMIT, MIN_WEIGHT, MINIMUM,
                    PACKAGING, PIECE_PRICE, REFUSE, REVISION, ROUND_UP, SCOPE_TOPICS, START_NAMES, TERM, TOPIC_NAMES, TOPICS, TRANSIT, VALUE, VOLUME, WEIGHT_LIMIT, brand_stance, day_type, floor_in, is_question, polarity, refuses_only_loose_batteries, squash, start_of)

FIELDS = {"id", "title", "synthetic", "currency", "fx", "shipment", "destinations", "owner", "sources", "regions", "tables", "lanes", "rules", "fees", "statements", "revisions", "supplier_needs", "supplier_quotes", "ignore", "checked"}
PER = {"kg": {"kg"}, "parcel": {"parcel", "ticket", "unit"}, "shipment": {"shipment", "ticket"}}
CONFIRMED = "%s was entered as %s because you confirmed this wording: “%s”"
PER_TEXT = {"kg": "kg", "parcel": "parcel", "shipment": "shipment"}
STATEMENTS = {"pickup", "customs", "duties", "delivery", "export", "fuel", "remote", "insurance", "term", "battery", "brand", "value_limit", "weight_limit", "packaging_minimum", "minimum_order", "validity", "other"}
_YES = re.compile(r"(?i)^\W*(?:[^\W\d_][^:：\n]{0,30}[:：.]\s*)?(?:yes|yep|sure|correct|included|是的?|有的?|可以|能|包含|包括|含|对|没问题|都?包)")
_NO = re.compile(r"(?i)^\W*(?:[^\W\d_][^:：\n]{0,30}[:：.]\s*)?(?:no\b|not\b|sorry|不|没有|无|否|需另|另)")
_IF = re.compile(r"(?i)如果|如(?![下上图附何题期])|若|假如|除非|\bif\b|\bwhen\b|\bunless\b|\bsubject to\b|低于|高于|超过|(?<=\d)\D{0,4}以[上下内]|\bover\b|\bunder\b|\babove\b|\bbelow\b")
DAY_NAMES = {"business": "working days", "calendar": "calendar days"}
_UNIT_PRICE = re.compile(r"(?i)单价|\bunit price\b|\brates?\b(?! (?:card|sheet|list|table|overview)s?\b)")
_EMPTY = re.compile(r"(?i)^(?:|[-–—/\\*]+|n/?a|无|不(?:接|支持|走|提供)|暂停|none|no service|tbc|tba|询价|待定)$")


def _fields(data, allowed, where):
    if not isinstance(data, dict):
        raise TradeError("bad_field", "%s must be an object." % where)
    extra = sorted(set(data) - set(allowed))
    if extra:
        raise TradeError("unknown_field", "%s has unknown fields: %s." % (where, ", ".join(extra)), allowed=sorted(allowed))
    return data


def _label(value, field, limit=160):
    value = " ".join(str(value or "").split())
    if not value or len(value) > limit:
        raise TradeError("missing_field", "%s is required, up to %d characters." % (field, limit))
    return value


def _plain(number):
    text = format(Decimal(number), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def grams(kilograms):
    return "%s g" % _plain(kilograms * 1000) if kilograms < 1 else "%s kg" % _plain(kilograms)


def numbers_in(text):
    return {v for n in find_numbers(text) for v in n["values"]}


def _clauses(text):
    return [c for c in re.split(r"[，,;；。!！?？\n]|\.(?=\s|$)", join_abbreviations(narrow(text))) if c.strip()]


class Comparison:
    """Reads the input, collects problems instead of stopping, then prices every offer."""

    def __init__(self, data, base_folder, today):
        self.data, self.base, self.today = _fields(data, FIELDS, "The comparison file"), Path(base_folder), today
        self.problems, self.notes, self.sources, self.cards = [], [], {}, []
        self.fees, self.statements, self.rules, self.revisions, self.lanes, self.supplier = [], [], [], [], [], []
        self.unmatched_rows, self.regions, self.unread, self.ignored = [], {}, [], []

    # -- collecting --

    def attempt(self, path, action, provider=None, source=None):
        """Run one reading step. A refusal becomes a listed problem."""
        try:
            return action()
        except TradeError as error:
            owner = provider or (self.sources[source].provider if source in self.sources else None)
            self.problems.append({"at": path, "code": error.code, "message": error.message, "provider": owner, "source": source, **{k: v for k, v in error.details.items() if k in ("excerpt", "allowed", "sheets")}})
            return None

    def each(self, name, action):
        entries = self.data.get(name) or []
        if not isinstance(entries, list):
            raise TradeError("bad_field", "%s must be a list." % name)
        for index, entry in enumerate(entries):
            source = entry.get("source") if isinstance(entry, dict) else None
            self.attempt("%s[%d]" % (name, index), lambda: action(entry, "%s[%d]" % (name, index)), source=source)

    def run_sources(self):
        """Read the shipment and the documents, without any of the reading."""
        self.currency = check_currency(self.data.get("currency") or "USD")
        self._shipment(self.data.get("shipment") or {})
        self._fx(self.data.get("fx") or {})
        self.destinations = []
        for name in self.data.get("destinations") or []:
            code = country(name)
            if code is None:
                raise TradeError("unknown_country", "%s is not a country this plugin knows. Use an ISO code such as GB." % name)
            if code not in self.destinations:
                self.destinations.append(code)
        self._sources(self.data.get("sources") or [])

    def run(self):
        self.run_sources()
        self.each("regions", self._region)
        self.each("tables", self._table)
        self.each("lanes", self._lane)
        self.each("rules", self._rule)
        self.each("fees", self._fee)
        self.each("statements", self._statement)
        self.each("revisions", self._revision)
        from .supply import read_supplier_quotes
        read_supplier_quotes(self)
        self.each("ignore", self._ignore)
        self._automatic_exclusions()
        from .pricing import price_everything
        return price_everything(self)

    def _shipment(self, data):
        _fields(data, {"product", "parcels", "parcels_per_shipment", "declared_value", "battery", "branded", "documents", "needs", "term", "pickup_from"}, "shipment")
        self.options = []
        for item in data.get("parcels") or []:
            _fields(item, {"id", "weight_kg", "size_cm"}, "A parcel")
            weight = dec(item.get("weight_kg"), "weight_kg")
            if weight == 0:
                raise TradeError("bad_number", "A parcel weight must be more than zero.")
            size = [dec(x, "size_cm") for x in item.get("size_cm") or []]
            if size and len(size) != 3:
                raise TradeError("bad_field", "size_cm needs length, width and height.")
            self.options.append({"id": _label(item.get("id") or grams(weight).replace(" ", ""), "parcel id", 40), "weight": weight, "size": size})
        if len({o["id"].casefold() for o in self.options}) != len(self.options):
            raise TradeError("duplicate_id", "Each parcel weight needs its own id.")
        count = data.get("parcels_per_shipment")
        self.count = dec(count, "parcels_per_shipment") if count not in (None, "") else None
        if self.count is not None and (self.count == 0 or self.count != self.count.to_integral_value()):
            raise TradeError("bad_number", "parcels_per_shipment must be a whole number.")
        value = data.get("declared_value")
        self.value = {"amount": dec(value.get("amount"), "declared_value"), "currency": check_currency(value.get("currency"))} if value else None
        battery = dict(data.get("battery") or {})
        _fields(battery, {"present", "wh", "mah", "voltage", "un_number", "packing"}, "battery")
        self.battery = battery
        self.branded = data.get("branded")
        self.documents = {name for name, held in _fields(data.get("documents") or {}, {"battery", "brand"}, "shipment.documents").items() if held is True}
        needs = data.get("needs")
        self.needs = list(SCOPE_TOPICS) if needs is None else list(needs)
        if set(self.needs) - set(SCOPE_TOPICS):
            raise TradeError("bad_field", "needs may contain pickup, customs, duties and delivery.")
        self.wanted_term = str(data.get("term") or "").upper() or None
        self.product, self.pickup_from = data.get("product"), data.get("pickup_from")

    def _fx(self, rates):
        self.fx = {}
        for code, rate in rates.items():
            _fields(rate, {"rate", "as_of", "source"}, "fx." + code)
            value = dec(rate.get("rate"), "fx rate")
            if value == 0:
                raise TradeError("bad_number", "An exchange rate cannot be zero.")
            self.fx[check_currency(code)] = {"rate": value, "as_of": _label(rate.get("as_of"), "fx as_of", 40), "source": _label(rate.get("source"), "fx source", 120)}

    def _sources(self, entries):
        if not entries:
            raise TradeError("missing_field", "List at least one source with id, file and provider.")
        seen = {}
        self.owner = [str(o) for o in self.data.get("owner") or []]
        for index, item in enumerate(entries):
            _fields(item, {"id", "file", "provider", "date", "buyer_lines", "vendor_lines"}, "sources[%d]" % index)
            source_id = str(item.get("id") or "S%d" % (index + 1))
            if source_id in self.sources:
                raise TradeError("duplicate_id", "Two sources are called %s." % source_id)
            path = Path(str(item.get("file") or "")).expanduser()
            path = path if path.is_absolute() else self.base / path
            source = Source(source_id, path, _label(item.get("provider"), "provider", 80), self.owner, item.get("buyer_lines"), item.get("vendor_lines"), item.get("date"))
            source.repeats = None
            if source.key in seen:
                earlier = seen[source.key]
                if earlier.provider != source.provider:
                    raise TradeError("wrong_provider", "%s and %s hold the same text but name different providers. Check who sent it." % (earlier.id, source_id))
                source.repeats = earlier.id
                self.notes.append("%s repeats %s, so it was counted once." % (source_id, earlier.id))
            seen.setdefault(source.key, source)
            self.sources[source_id] = source

    def source(self, item):
        source = self.sources.get(item.get("source"))
        if source is None:
            raise TradeError("unknown_source", "%s is not one of the listed sources." % item.get("source"), allowed=sorted(self.sources))
        return source

    def claim(self, source, evidence, what, values=(), all_figures=False):
        reference = source.claim(evidence, what)
        source.cite(reference, values, all_figures)
        return reference

    def where(self, item):
        """Optional limits: which services, countries, goods or parcel weights an entry applies to."""
        countries = []
        for name in item.get("destinations") or []:
            code = country(name)
            if code is None:
                raise TradeError("unknown_country", "%s is not a country this plugin knows." % name)
            countries.append(code)
        return {"services": [squash(s) for s in item.get("services") or []], "destinations": countries, "goods": [squash(g) for g in item.get("goods") or []]}

    @staticmethod
    def applies(limits, lane):
        return ((not limits["services"] or squash(lane["service"]) in limits["services"]) and (not limits["destinations"] or lane["destination"] in limits["destinations"])
                and (not limits["goods"] or squash(lane["goods"]) in limits["goods"]))

    # -- figures --

    def figure(self, reference, amount, per, currency, what, unit_reference=None, header=None, option=None, flat=None, product=False):
        """Check one price: the number, its currency and the unit it is charged on. Returns (currency, step, notes)."""
        text = reference["text"]
        rates = [r for r in find_rates(text) if amount in r["values"]]
        if not rates and amount not in numbers_in(text):
            raise TradeError("evidence_mismatch", "%s: %s is not in the quoted wording at %s." % (what, _plain(amount), reference["where"]), excerpt=text[:200])
        others = [t for t in (header, unit_reference["text"] if unit_reference else None) if t]
        notes = []
        # Currency: next to the figure, then the column heading or unit note, then the rest of the quoted wording.
        close = next((r["currencies"] for r in rates if r["currencies"] and (currency is None or currency in r["currencies"])), None) or next((r["currencies"] for r in rates if r["currencies"]), None)
        options = close
        if options is None:
            for candidate in others + [text]:
                marks = currencies_in(candidate)
                if marks:
                    options = set.intersection(*marks) or set.union(*marks)
                    break
        if options is None:
            raise TradeError("currency_missing", "%s: no currency is written beside %s, in its column heading or in unit_evidence. Quote the line or cell that states it, or ask." % (what, _plain(amount)), excerpt=text[:200])
        if currency is None:
            if len(options) > 1:
                raise TradeError("currency_unclear", "%s: the currency could be %s. Set currency after checking the document." % (what, " or ".join(sorted(options))), excerpt=text[:200])
            currency = next(iter(options))
        elif currency not in options:
            raise TradeError("currency_mismatch", "%s: the document says %s, not %s." % (what, " or ".join(sorted(options)), currency), excerpt=text[:200])
        elif len(options) > 1:
            notes.append("The mark beside %s could mean %s. It was read as %s." % (_plain(amount), " or ".join(sorted(options)), currency))
        # Unit: the same order.
        step = None
        units = [(r["per"], r["step"]) for r in rates if r["per"]]
        if not units:
            for candidate in others:
                units = find_units(candidate)
                if units:
                    break
        if not units and per == "parcel" and flat is not None:
            wording = " ".join(others + [text])
            if _UNIT_PRICE.search(narrow(wording)):
                raise TradeError("unit_unclear", "%s: %s stands beside a weight of %s, but it is called a rate or unit price. It could be per kg or for the whole parcel. Quote the wording that settles it with unit_evidence, or ask." % (what, _plain(amount), grams(flat)), excerpt=wording[:200])
            units = [("parcel", Decimal(1))]
            notes.append("One price for a chargeable weight of %s. It is not used for any heavier weight." % grams(flat))
        if not units and per == "parcel" and option is not None and _names_weight(text + " " + " ".join(others), option["weight"]):
            units = [("parcel", Decimal(1))]
        if not units and per == "parcel" and re.search(r"(?i)挂号|\bregist", narrow(" ".join([what] + ([header] if header else [])))):
            units = [("parcel", Decimal(1))]
            notes.append("A registration fee is charged for each parcel.")
        if not units and product and PIECE_PRICE.search(narrow(" ".join(others + [text]))):
            units = [("unit", Decimal(1))]
        if not units:
            raise TradeError("unit_missing", "%s: the document does not say what %s is charged on. Quote the unit with unit_evidence, or ask." % (what, _plain(amount)), excerpt=text[:200])
        fitting = [u for u in units if u[0] in PER[per]]
        if not fitting:
            raise TradeError("unit_mismatch", "%s: the document prices this per %s, not per %s." % (what, units[0][0], per), excerpt=text[:200])
        if fitting[0][0] == "kg" and fitting[0][1] != 1:
            step = fitting[0][1]
        if fitting[0][0] == "ticket":
            notes.append("票 or 单 was read as one %s." % per)
        for reading in rates:
            if len(reading["values"]) > 1:
                notes.append("%s could be read as %s. It was read as %s." % (reading["text"], " or ".join(sorted(_plain(v) for v in reading["values"])), _plain(amount)))
        return currency, step, notes

    def charge(self, item, source, what, flat=None):
        _fields(item, {"label", "per", "amount", "currency", "evidence", "unit_evidence", "for", "minimum", "minimum_evidence", "after_kg", "role", "covers"}, what)
        per = item.get("per")
        if per not in PER:
            raise TradeError("bad_field", "%s: per must be kg, parcel or shipment." % what)
        option = next((o for o in self.options if o["id"].casefold() == str(item.get("for")).casefold()), None) if item.get("for") else None
        if item.get("for") and option is None:
            raise TradeError("bad_field", "%s: for must be one of the parcel ids." % what)
        amount = dec(item.get("amount"), what)
        reference = source.claim(item.get("evidence"), what)
        unit_reference = source.find(item["unit_evidence"], what + " unit") if item.get("unit_evidence") else None
        currency, step, notes = self.figure(reference, amount, per, check_currency(item["currency"]) if item.get("currency") else None, what, unit_reference, option=option, flat=flat)
        if option and not _names_weight(reference["text"] + " " + (unit_reference["text"] if unit_reference else ""), option["weight"]):
            raise TradeError("evidence_mismatch", "%s: the quoted wording does not name %s." % (what, grams(option["weight"])), excerpt=reference["text"][:200])
        source.cite(reference, {amount})
        label = _label(item.get("label") or ("Freight" if per == "kg" else "Fee per %s" % per), what + " label")
        open_price = _open_price(reference["text"], amount)
        charge = {"open": open_price, "label": label, "per": per, "amount": amount, "currency": currency, "step": step, "after": None, "for": option["id"] if option else None, "minimum": None, "reference": reference,
                  "unit_reference": unit_reference, "notes": notes, "covers": _covers(item.get("covers"), what), "role": _role(item.get("role"), per, label, reference["text"], bool(option))}
        if item.get("after_kg") is not None:
            charge["after"] = dec(item["after_kg"], "after_kg")
            if not _names_weight(source.text if source.is_sheet else reference["sentence"], charge["after"]):
                raise TradeError("evidence_mismatch", "%s: the wording does not name %s." % (what, grams(charge["after"])), excerpt=reference["sentence"][:200])
        if item.get("minimum") is not None:
            minimum = dec(item["minimum"], what + " minimum")
            found = self.claim(source, item.get("minimum_evidence") or item.get("evidence"), what + " minimum", {minimum})
            if minimum not in numbers_in(found["text"]) or not MINIMUM.search(narrow(found["text"])):
                raise TradeError("evidence_mismatch", "%s: the wording does not state a minimum of %s." % (what, _plain(minimum)), excerpt=found["text"][:200])
            charge["minimum"], charge["minimum_reference"] = minimum, found
        return charge

    def weight_rules(self, item, source, what, destinations=()):
        """Minimum billed weight, rounding, volume weight and transit, each with its own evidence."""
        rules = {}
        for name, field, pattern, meaning in (("minimum_weight", "kg", MIN_WEIGHT, "a minimum billed weight"), ("round_up", "kg", ROUND_UP, "a rounding step"), ("volume_divisor", "divisor", VOLUME, "a volume weight rule")):
            if item.get(name):
                _fields(item[name], {field, "evidence", "billed_per"}, name)
                number, reference = dec(item[name].get(field), name), self.claim(source, item[name].get("evidence"), what + " " + name.replace("_", " "))
                text = reference["text"]
                stated = _names_weight(text, number) if field == "kg" else number in numbers_in(text)
                if not stated or number == 0:
                    raise TradeError("evidence_mismatch", "%s: the wording does not state %s of %s." % (what, meaning, _plain(number)), excerpt=text[:200])
                if not pattern.search(narrow(text)) and not pattern.search(narrow(reference["sentence"])):
                    raise TradeError("evidence_too_weak", "%s: the wording does not describe %s." % (what, meaning), excerpt=text[:200])
                rules[name] = {"value": number, "reference": reference, "billed_per": item[name].get("billed_per") or "parcel"}
                if rules[name]["billed_per"] not in ("parcel", "shipment"):
                    raise TradeError("bad_field", "%s: billed_per must be parcel or shipment." % what)
        if item.get("transit"):
            rules["transit"] = self._transit(item["transit"], source, what)
            text = narrow(rules["transit"]["reference"]["text"])
            spans = list(DAYS.finditer(text))
            holders = _holders(text, [m.start() for m in spans], [m.start() for m in spans if Decimal(m.group(1)) == rules["transit"]["min"]])
            if holders and (not destinations or not set(destinations) <= holders):
                raise TradeError("wrong_country", "%s: in this wording, %s days belongs to %s. Give each country its own transit." % (what, _plain(rules["transit"]["min"]), join_names(holders)), excerpt=text[:200])
        if item.get("transit_basis"):
            rules["transit_basis"] = self._transit_basis(item["transit_basis"], source, what)
        return rules

    def _transit(self, item, source, what):
        _fields(item, {"min", "max", "days", "from", "evidence"}, "transit")
        reference = self.claim(source, item.get("evidence"), what + " transit")
        low = dec(item.get("min"), "transit min")
        return make_transit(low, dec(item["max"], "transit max") if item.get("max") is not None else low, item.get("days"), item.get("from"), reference, what)

    def _transit_basis(self, item, source, what):
        """'Transit times count from departure, in working days' stands apart from the days themselves."""
        _fields(item, {"days", "from", "evidence", "owner_confirmed"}, "transit_basis")
        reference = self.claim(source, item.get("evidence"), what + " transit basis")
        text = narrow(reference["text"])
        if not (item.get("days") or item.get("from")) or not TRANSIT.search(narrow(reference["sentence"])):
            raise TradeError("evidence_too_weak", "%s: the wording does not explain the transit time." % what, excerpt=text[:200])
        for given, found in ((item.get("days"), day_type(text)), (item.get("from"), start_of(text))):
            if given not in (None, found) and not (found == "not_stated" and item.get("owner_confirmed") is True and given in {**START_NAMES, **DAY_NAMES}):
                raise TradeError("evidence_mismatch", "%s: the engine does not recognise “%s” in this wording. If it clearly says so, show the owner the sentence. After their yes, set owner_confirmed to true." % (what, given), excerpt=text[:200])
        return {"days": item.get("days"), "from": item.get("from"), "reference": reference}

    # -- sections of the input --

    def _region(self, item, path):
        _fields(item, {"source", "name", "destinations", "evidence"}, path)
        source = self.source(item)
        reference = self.claim(source, item.get("evidence"), "Region")
        codes, named = [country(d) for d in item.get("destinations") or []], find_places(reference["text"], cell=True)
        missing = [str(d) for d, c in zip(item.get("destinations") or [], codes) if c not in named]
        if missing or not codes:
            raise TradeError("evidence_mismatch", "The quoted wording does not put %s in %s." % (", ".join(missing) or "any country", item.get("name")), excerpt=reference["text"][:200])
        self.regions.setdefault(source.provider, {}).setdefault(squash(item.get("name")), set()).update(codes)

    def _lane(self, item, path):
        _fields(item, {"source", "service", "goods", "destination", "destination_evidence", "charges", "minimum_weight", "round_up", "volume_divisor", "transit", "stated_totals", "band", "band_evidence"}, path)
        source = self.source(item)
        code = country(item.get("destination"))
        if code is None:
            raise TradeError("unknown_country", "%s: destination must be a country, such as GB." % path)
        card = _card(source, item.get("service"), item.get("goods"), code, path)
        proof = [source.find(item["destination_evidence"], "Destination")] if item.get("destination_evidence") else []
        if item.get("band"):
            card["band"] = parse_band(item["band"])
            shown = [source.find(item["band_evidence"], "Weight band")] if item.get("band_evidence") else [source.find(e["evidence"], "Weight band") for e in item.get("charges") or [] if e.get("evidence")]
            if card["band"] is None:
                raise TradeError("bad_field", "%s: band must look like 0-0.5kg, or 0.5 kg for the price of one weight." % path)
            if not shown or not all(any(_names_weight(s["text"], w) for s in shown) for w in {card["band"]["low"], card["band"]["high"]} - {None, Decimal(0)}):
                raise TradeError("evidence_mismatch", "%s: the quoted wording does not show the weight %s. Add band_evidence." % (path, item["band"]))
            card["references"] += shown[:1]
        flat = card["band"]["low"] if card["band"] and card["band"].get("step") else None
        for index, entry in enumerate(item.get("charges") or []):
            charge = self.attempt("%s.charges[%d]" % (path, index), lambda: self.charge(entry, source, "Charge %d" % (index + 1), flat), source=source.id)
            if charge:
                before = _before_amount(charge["reference"]["text"], charge["amount"])
                limited = _band_of(charge["reference"]["text"], charge["amount"]) if not charge["for"] else None
                wrong = card["band"] and limited and (parse_band(limited)["low"], parse_band(limited)["high"]) != (card["band"]["low"], card["band"]["high"])
                if wrong:
                    card["broken"].append("One of its prices is for “%s”, not for “%s”." % (limited, card["band"]["text"]))
                    self.problems.append({"at": path, "code": "band_mismatch", "provider": source.provider, "source": source.id, "message": "The wording gives %s for “%s”, not for “%s”. Make one lane for each weight range." % (_plain(charge["amount"]), limited, card["band"]["text"])})
                holders = _holders(charge["reference"]["text"], [r["start"] for r in find_rates(charge["reference"]["text"])], [r["start"] for r in find_rates(charge["reference"]["text"]) if charge["amount"] in r["values"]])
                if holders and code not in holders:
                    card["broken"].append("One of its prices belongs to %s." % join_names(holders))
                    self.problems.append({"at": path, "code": "wrong_country", "provider": source.provider, "source": source.id, "message": "In this wording, %s belongs to %s, not %s." % (_plain(charge["amount"]), join_names(holders), NAMES[code])})
                if limited and not card["band"]:
                    card["broken"].append("Its price holds only for “%s”. The reading leaves that out." % limited)
                    self.problems.append({"at": path, "code": "band_missing", "provider": source.provider, "source": source.id, "message": "The wording gives this price for “%s” only. Set band to that wording." % limited})
                _goods_class(card, charge["reference"], before)
                card["charges"].append(charge)
                proof.append(charge["reference"])
            else:
                card["broken"].append("One of its prices could not be checked.")
        rates = [c for c in card["charges"] if c["per"] == "kg" and c["after"] is None and not c["for"] and not c["covers"]]
        if len(rates) > 1 and len({c["reference"]["text"] for c in rates}) == 1 and not _added(rates[0]["reference"]["text"], [c["amount"] for c in rates]):
            card["broken"].append("It holds two rates per kg that the document does not add together.")
            self.problems.append({"at": path, "code": "two_rates", "provider": source.provider, "source": source.id, "message": "This lane has %d rates per kg, and nothing in the wording adds them together. Make one lane for each, with its band or service." % len(rates)})
        rules = self.attempt(path, lambda: self.weight_rules(item, source, "Lane", [code]), source=source.id)
        if rules is None:
            card["broken"].append("One of its weight or transit terms could not be checked.")
        card["rules"].update(rules or {})
        if proof and not any(code in find_places(p["text"], cell=True) or code in find_places(p["sentence"]) for p in proof):
            card["broken"].append("The quoted wording does not name %s. Add destination_evidence." % NAMES[code])
            self.problems.append({"at": path, "code": "destination_not_shown", "provider": source.provider, "source": source.id, "message": "The quoted wording does not name %s. Quote the line that does with destination_evidence." % NAMES[code]})
        if card["service"] and squash(card["service"]) not in squash(source.text):
            card["notes"].append("The service name “%s” is not written in %s. It was assigned while reading." % (card["service"], source.id))
        for entry in item.get("stated_totals") or []:
            total = self.attempt(path + ".stated_totals", lambda: self._stated_total(entry, source), source=source.id)
            if total:
                card["stated_totals"].append(total)
        if not card["charges"] and not card["broken"]:
            raise TradeError("missing_field", "%s has no charges." % path)
        self.cards.append(card)

    def _stated_total(self, entry, source):
        _fields(entry, {"for", "amount", "currency", "evidence"}, "stated_totals")
        amount, currency = dec(entry.get("amount"), "stated total"), check_currency(entry.get("currency"))
        reference = self.claim(source, entry.get("evidence"), "Stated total", {amount})
        if amount not in numbers_in(reference["text"]):
            raise TradeError("evidence_mismatch", "The stated total is not in the quoted wording.", excerpt=reference["text"][:200])
        return {"for": str(entry.get("for") or ""), "amount": amount, "currency": currency, "reference": reference}

    def _table(self, item, path):
        from .tables import read_table
        read_table(self, item, path)

    def _rule(self, item, path):
        _fields(item, {"source", "services", "destinations", "goods", "minimum_weight", "round_up", "volume_divisor", "transit", "transit_basis"}, path)
        source = self.source(item)
        self.rules.append({"provider": source.provider, "source": source.id, "limits": self.where(item), "rules": self.weight_rules(item, source, "Rule", self.where(item)["destinations"])})

    def _fee(self, item, path):
        _fields(item, {"source", "label", "percent", "basis", "basis_evidence", "amount", "currency", "per", "unit_evidence", "minimum", "minimum_evidence", "unpriced", "applies", "covers", "evidence", "services", "destinations", "goods"}, path)
        source = self.source(item)
        label, what = _label(item.get("label"), path + " label"), "Fee %s" % (item.get("label") or path)
        covers, applies = _covers(item.get("covers"), what), item.get("applies") or "always"
        if applies not in ("always", "conditional", "optional"):
            raise TradeError("bad_field", "%s: applies must be always, conditional or optional." % what)
        kinds = [k for k in (item.get("percent") is not None, item.get("amount") is not None, bool(item.get("unpriced"))) if k]
        if len(kinds) != 1:
            raise TradeError("bad_field", "%s needs exactly one of percent, amount or unpriced." % what)
        fee = {"id": path, "label": label, "provider": source.provider, "source": source.id, "limits": self.where(item), "covers": covers, "applies": applies, "kind": "unpriced", "notes": [], "problem": None, "minimum": None}
        service = bool(DUTY_SERVICE.search(narrow(label)))
        if service and "duties" in fee["covers"]:
            raise TradeError("evidence_mismatch", "%s pays for a service around the duties, not for the duties. Leave covers out." % what)
        if re.search(r"(?i)\bdut(?:y|ies)\b|关税|\btariff", label) and "duties" not in fee["covers"] and not service:
            fee["covers"].append("duties")
        fee["tax"] = "duties" in fee["covers"] or bool(TOPICS["duties"].search(label) and not service)
        if item.get("percent") is not None:
            percent = dec(item["percent"], what)
            reference = self.claim(source, item.get("evidence"), what, {percent})
            if percent not in {v for p in find_percents(reference["text"]) for v in p["values"]}:
                raise TradeError("evidence_mismatch", "%s: %s%% is not in the quoted wording." % (what, _plain(percent)), excerpt=reference["text"][:200])
            base = self.claim(source, item["basis_evidence"], what + " basis") if item.get("basis_evidence") else reference
            basis = [str(b) for b in item.get("basis") or []]
            if set(basis) - set(BASES):
                raise TradeError("bad_field", "%s: basis may contain %s." % (what, ", ".join(BASES)))
            fee.update(kind="percent", percent=percent, basis=basis, reference=reference, basis_reference=base, problem=basis_problem(base["text"], basis, label), named=sorted(named_bases(base["text"], label)))
        elif item.get("amount") is not None:
            charge = self.charge({k: item[k] for k in ("label", "per", "amount", "currency", "evidence", "unit_evidence", "minimum", "minimum_evidence") if k in item}, source, what)
            fee.update(kind="amount", charge=charge, reference=charge["reference"], notes=charge["notes"])
        else:
            fee["reference"] = self.claim(source, item.get("evidence"), what)
        if item.get("percent") is not None and item.get("minimum") is not None:
            minimum = dec(item["minimum"], what + " minimum")
            found = self.claim(source, item.get("minimum_evidence") or item.get("evidence"), what + " minimum", {minimum})
            code, _, _ = self.figure(found, minimum, "parcel", check_currency(item["currency"]) if item.get("currency") else None, what + " minimum") if find_units(found["text"]) else (check_currency(item.get("currency")), None, None)
            if minimum not in numbers_in(found["text"]):
                raise TradeError("evidence_mismatch", "%s: the minimum is not in the quoted wording." % what, excerpt=found["text"][:200])
            fee["minimum"] = {"amount": minimum, "currency": code}
        if applies == "always" and fee["kind"] != "unpriced" and _depends(fee["reference"]):
            fee["applies"] = "conditional"
            fee["notes"] = fee["notes"] + ["The wording makes this fee depend on something, so it is not in the total."]
        if fee["applies"] == "always" and TOPICS["remote"].search(narrow(label)):
            fee["applies"] = "conditional"
            fee["notes"] = fee["notes"] + ["A remote-area fee applies only to some addresses, so it is not in the total."]
        if applies == "optional" and not re.search(r"(?i)可选|选择|如需|自愿|\boption\w*|\bif (?:you )?(?:need|require|want)\w*|\bon request\b|\bupon request\b|\bavailable\b", narrow(fee["reference"]["sentence"])):
            fee["applies"] = "conditional"
            fee["notes"] = fee["notes"] + ["The wording does not call this fee optional."]
        if fee["applies"] == "conditional":  # "5% if the value is over 150 EUR": the 150 is part of the condition, not a price.
            wording = narrow(fee["reference"]["text"])
            for rate in find_rates(wording):
                if rate["values"] and re.search(r"(?i)(?:\b(?:over|above|exceed(?:s|ing)?|more than|under|below|up to)|超过|高于|大于|低于|小于|不足|[<>≤≥])\s*$", wording[:rate["start"]]):
                    source.cite(fee["reference"], rate["values"])
        self.fees.append(fee)

    def _statement(self, item, path):
        _fields(item, {"source", "topic", "status", "evidence", "services", "destinations", "goods", "max", "currency", "per", "quantity", "unit", "date", "text", "reason", "owner_confirmed"}, path)
        source, topic = self.source(item), item.get("topic")
        if topic not in STATEMENTS:
            raise TradeError("bad_field", "%s: topic must be one of %s." % (path, ", ".join(sorted(STATEMENTS))))
        status, what = str(item.get("status") or ""), "%s statement" % TOPIC_NAMES.get(topic, topic)
        entry = {"id": path, "topic": topic, "status": status, "provider": source.provider, "source": source.id, "limits": self.where(item), "automatic": False, "notes": []}
        if status == "not_relevant":
            entry.update(reference=source.find(item.get("evidence"), what), text=_label(item.get("reason"), "reason", 300))
            source.cite(entry["reference"], all_figures=True)
            self.statements.append(entry)
            return
        reference = entry["reference"] = self.claim(source, item.get("evidence"), what)
        text = reference["text"]
        if topic in ("pickup", "customs", "duties", "delivery", "export", "fuel", "remote", "insurance"):
            if status not in ("included", "excluded", "conditional"):
                raise TradeError("bad_field", "%s: status must be included, excluded, conditional or not_relevant." % what)
            stated = stated_scope(text).get(topic) or stated_scope(reference["sentence"]).get(topic)
            if stated is None and item.get("owner_confirmed") is True and TOPICS[topic].search(narrow(reference["sentence"])):
                stated = status  # Wording the patterns do not know. The owner has seen the sentence. A contradiction is still refused below.
                entry["notes"].append(CONFIRMED % (TOPIC_NAMES[topic], status, reference["text"][:160]))
            if stated is None:
                raise TradeError("evidence_too_weak", "%s: the engine does not recognise that this wording says whether it is included. If it clearly does, show the owner the sentence. After their yes, set owner_confirmed to true on this statement." % what, excerpt=text[:200])
            if stated == "included" and status == "conditional" and floor_in(reference["sentence"], topic)[0]:
                status = entry["status"] = "included"  # "Free from 50 parcels" is settled by the number of parcels.
            if status != "conditional" and stated != status:
                raise TradeError("evidence_mismatch", "%s: this wording says it is %s." % (what, "both included and excluded" if stated == "conflict" else stated), excerpt=text[:200])
            if status == "included" and _topic_depends(floor_in(reference["sentence"], topic)[1], topic):
                entry["status"] = "conditional"
                entry["notes"].append("The wording makes this depend on something.")
        elif topic == "term":
            code = status.upper()
            named = {m.upper() for m in TERM.findall(narrow(text))} | ({"DDP"} if DDP.search(narrow(text)) else set())
            if code not in named:
                raise TradeError("evidence_mismatch", "%s: the wording does not state %s." % (what, code or "a delivery term"), excerpt=text[:200])
            entry["status"] = code
        elif topic == "battery":
            entry["status"] = self._battery(status, reference, entry, what)
        elif topic == "brand":
            if status not in ("accepted", "refused", "conditional"):
                raise TradeError("bad_field", "%s: status must be accepted, refused or conditional." % what)
            if not BRAND.search(narrow(reference["sentence"])):
                raise TradeError("evidence_too_weak", "%s: this wording does not mention brands or logos." % what, excerpt=text[:200])
            stance = _answer(text) is None and brand_stance(text)
            if stance == "counterfeit":
                entry.update(status="conditional", counterfeit_only=True)  # "No fakes" says nothing about the owner's own brand.
            elif status == "refused" and stance == "accepted":
                raise TradeError("evidence_mismatch", "%s: this wording accepts branded goods and refuses only counterfeits." % what, excerpt=text[:200])
            elif status == "accepted" and stance != "accepted" and (REFUSE.search(narrow(text)) or is_conditional(text)):
                raise TradeError("evidence_mismatch", "%s: this wording limits branded goods." % what, excerpt=text[:200])
        elif topic in ("value_limit", "weight_limit"):
            field = "currency" if topic == "value_limit" else None
            limit = entry["max"] = dec(item.get("max"), what)
            if topic == "value_limit":
                entry["currency"] = check_currency(item.get(field))
                if limit not in numbers_in(text) or not any(entry["currency"] in m for m in currencies_in(text)):
                    raise TradeError("evidence_mismatch", "%s: the wording does not state %s." % (what, show(limit, entry["currency"])), excerpt=text[:200])
            elif not _names_weight(text, limit):
                raise TradeError("evidence_mismatch", "%s: the wording does not state %s." % (what, grams(limit)), excerpt=text[:200])
            if not LIMIT.search(narrow(reference["sentence"])):
                raise TradeError("evidence_too_weak", "%s: the wording does not describe a maximum." % what, excerpt=text[:200])
            source.cite(reference, {limit})
            entry["status"] = "limit"
        elif topic in ("packaging_minimum", "minimum_order"):
            quantity = entry["quantity"] = dec(item.get("quantity"), what)
            entry["unit"] = _label(item.get("unit") or "pieces", "unit", 30)
            if quantity not in numbers_in(text) or not MINIMUM.search(narrow(reference["sentence"])):
                raise TradeError("evidence_mismatch", "%s: the wording does not state a minimum of %s." % (what, _plain(quantity)), excerpt=text[:200])
            if topic == "packaging_minimum" and not PACKAGING.search(narrow(reference["sentence"])):
                raise TradeError("evidence_too_weak", "%s: the wording does not mention packaging." % what, excerpt=text[:200])
            entry["status"] = "minimum"
        elif topic == "validity":
            from .store import parse_time
            entry["date"] = parse_time(item.get("date"), "date")[:10]
            if int(entry["date"][8:10]) not in numbers_in(text) and entry["date"] not in text:
                raise TradeError("evidence_mismatch", "%s: the wording does not contain that date." % what, excerpt=text[:200])
            entry["status"] = "until"
        else:
            entry["text"], entry["status"] = _label(item.get("text"), "text", 300), "note"
        self.statements.append(entry)

    def _battery(self, status, reference, entry, what):
        if status not in ("accepted", "refused", "conditional", "unconfirmed"):
            raise TradeError("bad_field", "%s: status must be accepted, refused, conditional or unconfirmed." % what)
        text = narrow(reference["text"])
        if status == "accepted":
            answer = _answer(reference["text"])
            if not BATTERY.search(text) or (GENERAL_CARGO.search(text) and not ACCEPT.search(text)):
                raise TradeError("evidence_too_weak", "%s: this wording does not say that batteries are accepted." % what, excerpt=text[:200])
            if answer == "no" or (REFUSE.search(text) and not refuses_only_loose_batteries(text)):
                raise TradeError("evidence_mismatch", "%s: this wording refuses or limits batteries." % what, excerpt=text[:200])
            # "德国带电 61元/公斤" is a price for battery goods, and "带电加收3元/件" a price for carrying them.
            offered = any(r["per"] in ("kg", "parcel", "ticket", "unit") and r["currencies"] and (_goods_word(text[:r["start"]]) or (BATTERY.search(re.split(r"[。；;\n]|\.\s", text[:r["start"]])[-1]) and _EXTRA.search(text[:r["start"]]) and not GENERAL_CARGO.search(text))) for r in find_rates(text))
            if answer != "yes" and not ACCEPT.search(text) and not reference.get("cell") and not offered:
                raise TradeError("evidence_too_weak", "%s: this wording mentions batteries but does not accept them." % what, excerpt=text[:200])
            if any(BATTERY.search(c) and CONDITIONAL.search(c) for c in _clauses(reference["sentence"])) or _IF.search(narrow(reference["sentence"])):
                entry["notes"].append("The wording makes this depend on something.")
                return "conditional"
        elif status == "refused" and refuses_only_loose_batteries(text):
            entry["loose_only"] = True
        return status

    def _revision(self, item, path):
        _fields(item, {"newer", "older", "evidence", "services", "destinations", "goods"}, path)
        newer = self.source({"source": item.get("newer")})
        older = [self.source({"source": o}) for o in item.get("older") or []]
        if not older or any(o.provider != newer.provider or o is newer for o in older):
            raise TradeError("bad_field", "%s: a revision replaces earlier sources from the same provider." % path)
        reference = self.claim(newer, item.get("evidence"), "Revision")
        if not REVISION.search(narrow(reference["text"])):
            raise TradeError("evidence_too_weak", "%s: this wording does not say that it replaces earlier prices. Leave the difference open and ask." % path, excerpt=reference["text"][:200])
        limits, sentence = self.where(item), reference["sentence"]
        unnamed = [NAMES[d] for d in limits["destinations"] if d not in find_places(sentence)] + [str(x) for k in ("services", "goods") for x in item.get(k) or [] if squash(x) not in squash(sentence)]
        if unnamed:
            raise TradeError("evidence_mismatch", "%s: the quoted wording does not limit the change to %s." % (path, ", ".join(unnamed)), excerpt=reference["text"][:200])
        self.revisions.append({"newer": newer.id, "older": [o.id for o in older], "reference": reference, "limits": limits})

    def _ignore(self, item, path):
        _fields(item, {"source", "evidence", "reason"}, path)
        source = self.source(item)
        reference = source.find(item.get("evidence"), "Ignored wording")
        source.cite(reference, all_figures=True)
        self.ignored.append(reference)
        self.notes.append("Left out of %s, %s: “%s”. %s" % (source.id, reference["where"], reference["text"][:120], _label(item.get("reason"), "reason", 300)))

    # -- what the document says even if the reading missed it --

    def _automatic_exclusions(self):
        """Apply every 'not included' the reading did not mention. This can only make an offer more cautious."""
        for source in self.sources.values():
            if source.repeats:
                continue
            services = {squash(c["service"]) for c in self.cards if c["provider"] == source.provider and c["service"]}
            # Each rate sheet can have its own small print, including in a labelled text export.
            by_sheet = {}
            for card in self.cards:
                if card["source"] == source.id and card.get("row"):
                    by_sheet.setdefault(card["row"][0], set()).add(squash(card["service"]))
            line_sheet = {line: grid.name for grid in source.grids if grid.labelled for line in grid.line_of.values()}
            for reference in source.statements():
                if (reference["cell"][:2] in source.table_rows) if source.is_sheet else source.line_at(reference["start"]) in source.table_lines:
                    continue  # Cells in a price row belong to that row and are read there.
                excluded = [f["topic"] for f in polarity(reference["text"]) if f["state"] == "excluded"]
                wording = narrow(reference["text"])
                dap, ddp = DAP.search(wording), DDP.search(wording)
                if dap and not ddp and "duties" not in excluded and not source.is_cited(reference.get("start") or 0, reference.get("end") or 0):
                    excluded.append("duties")
                for topic in excluded:
                    if any(s["topic"] == topic and s["source"] == source.id and _same_place(s["reference"], reference) for s in self.statements) or any(
                            topic in f["covers"] + ([t for t in ("fuel", "export", "insurance", "remote") if TOPICS[t].search(f["label"])]) and f["source"] == source.id and _same_place(f["reference"], reference) for f in self.fees):
                        continue
                    compact = squash(reference["text"])
                    named = [s for s in services if len(s) > 1 and s in compact]
                    sheet = reference["cell"][0] if source.is_sheet else line_sheet.get(source.line_at(reference["start"]))
                    if not named and sheet in by_sheet:
                        named = sorted(by_sheet[sheet])
                    places = [p for p in find_places(reference["text"]) if p != "CN"]
                    status = "excluded"
                    if topic == "delivery" and re.search(r"岛屿|离岛|偏远|\bislands?\b|\bremote areas?\b", wording, re.I):
                        status = "conditional"
                    self.statements.append({"id": "%s %s" % (source.id, reference["where"]), "topic": topic, "status": status, "provider": source.provider, "source": source.id, "reference": reference,
                                            "dap_only": bool(topic == "duties" and dap and not ddp),
                                            "limits": {"services": named, "destinations": places, "goods": []}, "automatic": True, "notes": []})


# -- shared readings ---------------------------------------------------------

def _names_weight(text, weight):
    """True when a text writes this weight in g or kg, for example '300g', '0.3KG' or '0.3公斤'."""
    text = narrow(text)
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(kgs?(?![a-z])|公斤|千克|g(?![a-z])|grams?\b|克)?", text, re.I):
        unit = (match.group(2) or "").lower()
        number = Decimal(match.group(1))
        if unit and number / (1000 if unit[0] == "g" or unit == "克" else 1) == weight:
            return True
        if not unit and number == weight and re.search(r"(?i)kg|公斤|千克", text):
            return True
    return False


def join_names(codes):
    names = sorted(NAMES[c] for c in codes)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _holders(text, starts, chosen):
    """In 'US 38/kg, UK 52/kg' every figure belongs to the country in front of it. None when the wording does not show that."""
    spots = [s for s in place_spans(text) if s[0] != "CN"]
    if len({s[0] for s in spots}) < 2 or len(starts) < 2 or not chosen or spots[0][1] > min(starts):
        return None
    holders = set()
    for start in chosen:
        before = [s for s in spots if s[1] < start]
        holders.add(before[-1][0])
        for one, following in zip(before[-2::-1], before[:0:-1]):
            if re.search(r"[\d.。;；\n]", text[one[2]:following[1]]):
                break  # Another figure or sentence stands between them.
            holders.add(one[0])
    return holders


_EXTRA = re.compile(r"(?i)加收?|另收?|附加|\bsurcharge\b|\bextra\b|\badditional\b|\bplus\b|\+")


def _added(text, amounts):
    """True when a plus sign or a word such as 'plus' or 'surcharge' joins the rates."""
    text = narrow(text)
    rates = [r for r in find_rates(text) if r["values"] & set(amounts)]
    return len(rates) > 1 and all(re.search(r"(?i)[+加另]|附加|燃油|\bplus\b|\band\b|\bfuel\b|\bsurcharge\b", text[a["end"]:b["start"]]) for a, b in zip(rates, rates[1:]))


def _open_price(text, amount):
    """'from EUR 25', '25元起' and 'approx. EUR 5' are not final prices."""
    text = narrow(text)
    for rate in find_rates(text):
        if amount not in rate["values"]:
            continue
        before, after = text[max(0, rate["start"] - 14):rate["start"]], text[rate["end"]:rate["end"] + 4]
        if re.search(r"(?i)\b(?:from|starting (?:at|from)|as low as)\s*$|起步价?\s*[:：]?\s*$|最低\s*$", before) or re.match(r"\s*起(?!重|运|飞|订)", after):
            return "a starting price"
        if re.search(r"(?i)\b(?:approx\w*|about|around|roughly|circa|ca|est(?:imated)?)\b\W*$|约\s*$|预估\s*$", join_abbreviations(before)) or re.match(r"\s*左右", after):
            return "an approximate price"
    return None


def _band_of(text, amount):
    rates = find_rates(text)
    return next((b for r, b in zip(rates, bands_beside(text, [(r["start"], r["end"]) for r in rates])) if amount in r["values"]), None)


def _before_amount(text, amount):
    """The wording between the previous price in a line and this one."""
    text, end = narrow(text), 0
    for rate in find_rates(text):
        if amount in rate["values"]:
            return text[end:rate["start"]]
        end = rate["end"]
    return ""


_GOODS_WORD = re.compile(r"(?i)不带电(?:货物?)?|普货|普通货物?|(?<!不)带电(?:货物?)?|(?:内置|配套)电池?|\bgeneral (?:cargo|goods)\b|\bnon[- ]battery(?: goods)?\b|\bbattery goods\b|\bwith batter(?:y|ies)\b")


def _goods_word(before):
    """The kind of goods a price line names in front of its price, unless it speaks of acceptance or a surcharge."""
    words = {m.group(0) for m in _GOODS_WORD.finditer(narrow(before))}
    return words.pop() if len(words) == 1 and not re.search(r"(?i)加收?|附加|另|\bsurcharge\b|\bextra\b|\badditional\b", before) and not REFUSE.search(before) else None


def _goods_class(card, reference, before):
    word = _goods_word(before)
    if word is None and card["goods"] and squash(card["goods"]) in squash(reference["text"]) and _GOODS_WORD.search(narrow(card["goods"])):
        word = card["goods"]
    if word and card["battery"] is None:
        card["goods"] = card["goods"] or word
        card["battery"] = ("general" if GENERAL_CARGO.search(narrow(word)) else "accepted", reference)


def _covers(values, what):
    values = list(values or [])
    if set(values) - set(SCOPE_TOPICS):
        raise TradeError("bad_field", "%s: covers may contain pickup, customs, duties and delivery." % what)
    return values


def _role(given, per, label, text, for_weight=False):
    """Is this the freight itself or a separately named fixed fee? It decides what 'x% of freight' means."""
    if given not in (None, "freight", "fixed"):
        raise TradeError("bad_field", "role must be freight or fixed.")
    if FIXED_BASE.search(narrow(label)) or (given == "fixed"):
        return "fixed"
    if per == "kg" or for_weight or given == "freight" or FREIGHT_BASE.search(narrow(label)):
        return "freight"
    return "fixed"


def _card(source, service, goods, destination, path):
    return {"id": path, "provider": source.provider, "source": source.id, "service": " ".join(str(service or "").split()), "goods": " ".join(str(goods or "").split()), "destination": destination, "band": None,
            "charges": [], "rules": {}, "scope": {}, "row": None, "stated_totals": [], "notes": [], "broken": [], "repeated": [], "references": [], "battery": None, "assumed_service": False}


def _depends(reference):
    return is_conditional(reference["text"]) or bool(_IF.search(narrow(reference["sentence"])) and not re.search(r"以上报价", reference["sentence"]))


def _answer(text):
    """'yes' or 'no' when the wording is a question followed by its answer."""
    parts = [p.strip() for p in re.split(r"(?<=[?？])|\n", text) if p.strip()]
    if len(parts) > 1 and any(is_question(p) for p in parts[:-1]) and not is_question(parts[-1]):
        return "no" if _NO.search(parts[-1]) else "yes" if _YES.search(parts[-1]) else None
    return None


def stated_scope(text):
    """What one wording says about each service: included, excluded or conflict."""
    plain, found = narrow(text), {}
    answer = _answer(text)
    if answer:
        question = plain[:max(plain.rfind("?"), plain.rfind("\n"))]
        for topic in TOPICS:
            if TOPICS[topic].search(question) or (DDP.search(question) and topic in (("duties", "customs", "delivery") if answer == "yes" else ("duties",))):
                found[topic] = "included" if answer == "yes" else "excluded"
        return found
    parts = [p for p in re.split(r"(?<=[?？])|\n", text) if p.strip()]
    if len(parts) > 1:  # A question that stands beside a statement says nothing itself.
        plain = narrow("\n".join(p for p in parts if not is_question(p.strip())))
    plain = join_abbreviations(plain)
    if DDP.search(plain) and not re.search(r"(?i)(?:not|no|不是|非|不做|不接)\s*(?:DDP|双清包税)", plain):
        found.update(customs="included", duties="included")
        if re.search(r"(?i)\bDDP\b", plain):  # 双清包税 covers clearance and tax. It does not mention delivery.
            found["delivery"] = "included"
    if DAP.search(plain):
        found["duties"] = "conflict" if "duties" in found else "excluded"
        found["delivery"] = "included"
    for item in polarity(plain):
        before = found.get(item["topic"])
        found[item["topic"]] = item["state"] if before in (None, item["state"]) else "conflict"
    return found


def _topic_depends(sentence, topic):
    clauses = _clauses(sentence)
    for index, clause in enumerate(clauses):
        if TOPICS[topic].search(clause) or (topic != "pickup" and (DDP.search(clause) or DAP.search(clause))):
            if _IF.search(clause) or (index and _IF.search(clauses[index - 1])):
                return True
    return False


def _same_place(one, other):
    if one["source"] != other["source"]:
        return False
    if one.get("cell") or other.get("cell"):
        return one.get("cell") == other.get("cell")
    return one["start"] < other["end"] and other["start"] < one["end"]


def make_transit(low, high, days, start, reference, what="Transit"):
    """Check a transit time. The wording decides working or calendar days and when the clock starts."""
    text, sentence = narrow(reference["text"]), narrow(reference["sentence"])
    if low not in numbers_in(text) or high not in numbers_in(text) or high < low:
        raise TradeError("evidence_mismatch", "%s: the wording does not contain those days." % what, excerpt=text[:200])
    found = day_type(text) if day_type(text) != "not_stated" else day_type(sentence)
    begins = start_of(text) if start_of(text) != "not_stated" else start_of(sentence)
    names = DAY_NAMES
    if days not in (None, "not_stated", found):
        raise TradeError("evidence_mismatch", "%s: the wording does not say %s." % (what, names.get(days, days)), excerpt=text[:200])
    if start not in (None, "not_stated", begins):
        raise TradeError("evidence_mismatch", "%s: the wording does not say that the time runs %s." % (what, START_NAMES.get(start, start)), excerpt=text[:200])
    return {"min": low, "max": high, "days": found, "from": begins, "reference": reference, "text": transit_text(low, high, found, begins)}


def transit_text(low, high, days, start):
    span = _plain(low) if low == high else "%s to %s" % (_plain(low), _plain(high))
    return "%s %s, %s" % (span, DAY_NAMES.get(days, "days (working or calendar not stated)"), START_NAMES[start])
