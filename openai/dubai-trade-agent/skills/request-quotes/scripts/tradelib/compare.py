"""Like-for-like comparison. Pure calculations, no files and no guesses."""

from __future__ import annotations

from decimal import Decimal

from .money import cents, dec, show

UNITS = {"unit": ("product.quantity", "units"), "kg": ("product.gross_weight_kg", "kg"), "cbm": ("product.volume_cbm", "m³")}
LABELS = {"ready": "Ready to decide", "conditional": "Full price, conditions open", "price_open": "Total not known yet",
          "refused": "Not available", "partial": "Covers part of the route"}


def _money(amount, currency):
    return {"amount": format(cents(amount), "f"), "currency": currency, "text": show(amount, currency)}


def join(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1] if words else ""


def expired(offer, today):
    term = offer["terms"].get("validity", {}).get("current")
    return bool(term and today and term["date"] < today)


def evaluate(project, offer, today=None):
    """Work out one offer's coverage, exact totals and open issues."""
    from .project import active, cargo_changes, cargo_name, conditions, scope

    requirements = project["requirements"]
    base = requirements["currency"]
    items = scope(requirements, offer["lane"])
    labels = {i["id"]: i["label"] for i in items}
    terms = active(offer)
    charges = {k[7:]: v for k, v in terms.items() if k.startswith("charge:")}
    issues = []

    def issue(key, text, question=None, blocks=None, evidence=None, owner=False):
        issues.append({"key": key, "text": text, "question": question, "blocks": blocks, "evidence": evidence, "for": "owner" if owner else "partner"})

    # Price each charge.
    lines, sums, unpriced = [], {}, set()
    for charge_id, term in _in_order(charges):
        line = {"id": charge_id, "label": term["label"], "covers": term["covers"], "status": term["status"], "additional": term["additional"],
                "outside_scope": term["outside_scope"], "amount": None, "currency": term.get("currency"), "calculation": None,
                "evidence": term["evidence"], "notes": term.get("notes", []), "more_sources": _more_sources(term)}
        if term["status"] == "priced" and "percent" in term:
            _percent_line(line, term, lines, charges, sums, unpriced, issue, requirements)
        elif term["status"] == "priced":
            amount = _amount(term, requirements, line)
            if amount is None:
                field, unit = UNITS[term["per"]]
                issue("quantity-missing:" + charge_id, "%s is priced per %s, but the shipment's figure is not recorded." % (term["label"], term["per"]), blocks="price", owner=True)
                unpriced.update(term["covers"])
            else:
                line["amount"], line["text"] = format(amount, "f"), show(amount, term["currency"])
                if term.get("per") == "kg" and "quantity" not in term and offer["lane"] == "freight":
                    issue("chargeable-weight:" + charge_id, "%s uses the gross weight of %s kg. The forwarder may bill by volume instead." % (term["label"], requirements["product"]["gross_weight_kg"]),
                          "Which chargeable weight will you bill for %s, and what is the resulting amount?" % _named(term["label"], requirements), "condition", term["evidence"])
                if not term["outside_scope"]:
                    sums[term["currency"]] = sums.get(term["currency"], Decimal(0)) + amount
        elif term["status"] == "unpriced" and not term["outside_scope"]:
            unpriced.update(term["covers"])
            issue("price-missing:" + charge_id, "%s has no price." % term["label"], "What will you charge for %s?" % _named(term["label"], requirements), "price", term["evidence"])
        lines.append(line)

    # Map every required item to a state.
    coverage = []
    for item in items:
        on = [c for c in charges if item["id"] in charges[c]["covers"]]
        exclusion = terms.get("exclusion:" + item["id"])
        state = "excluded" if exclusion else "unpriced" if item["id"] in unpriced else "covered" if on else "not_stated"
        coverage.append({"item": item["id"], "label": item["label"], "kind": item["kind"], "state": state, "charges": on,
                         "evidence": exclusion["evidence"] if exclusion else charges[on[0]]["evidence"] if on else None})
    excluded = [c for c in coverage if c["state"] == "excluded"]
    silent = [c for c in coverage if c["state"] == "not_stated"]
    known = conditions(requirements, offer["lane"])
    if excluded:
        issue("excluded:" + "+".join(c["item"] for c in excluded), "Not included: %s." % join(_the(c) for c in excluded),
              _coverage_question(excluded, requirements, cargo_name(requirements), known), "scope", excluded[0]["evidence"])
    if silent:
        issue("not-stated:" + "+".join(c["item"] for c in silent), "The quote does not mention %s." % join(_the(c) for c in silent),
              "Does your price include %s? If not, what would you charge?" % join(_the(c) for c in silent), "price")

    # Confirmations such as battery acceptance.
    outside = {c["item"] for c in excluded}
    checks = []
    for rule in known:
        groups = {}
        for scope_id in rule["covers"]:
            term = terms.get("condition:%s:%s" % (rule["id"], scope_id))
            state = "not_offered" if scope_id in outside else term["status"] if term else "unconfirmed"
            checks.append({"condition": rule["id"], "label": rule["label"], "item": scope_id, "item_label": labels[scope_id], "status": state,
                           "evidence": term["evidence"] if term else None, "owner_confirmed": bool(term and term.get("owner_confirmed"))})
            if state in ("unconfirmed", "conditional", "refused"):
                groups.setdefault(state, []).append((scope_id, term))
        for state, members in groups.items():
            ids = [m[0] for m in members]
            where = _legs(ids, rule, labels)
            nowhere = "on either leg" if where == "on both legs" else "on any leg" if where == "on every leg" else where
            evidence = next((t["evidence"] for _, t in members if t), None)
            key = "condition:%s:%s" % (rule["id"], "+".join(ids))
            if state == "unconfirmed":
                question = rule.get("question") or "Does this rate cover %s %s?" % (cargo_name(requirements), where)
                issue(key, "%s is not confirmed %s." % (rule["label"], nowhere), question, "condition", evidence)
            elif state == "conditional":
                issue(key, "%s is conditional %s." % (rule["label"], where),
                      "You wrote: \"%s\" What do you need from us to confirm this %s?" % (evidence["text"], where), "condition", evidence)
            else:
                issue(key, "%s was refused %s." % (rule["label"], where), None, "refused", evidence)
    if requirements["battery"]["present"] is None:
        issue("battery-unknown", "It is not recorded whether the product contains batteries.", blocks="condition", owner=True)

    # Convert and total.
    rates, missing = [], []
    known_sum = Decimal(0)
    for currency in sorted(sums):
        if currency == base:
            known_sum += sums[currency]
        elif currency in requirements["fx"]:
            rate = requirements["fx"][currency]
            known_sum += sums[currency] * dec(rate["rate"])
            rates.append("%s 1 = %s %s, %s, %s" % (currency, base, rate["rate"], rate["as_of"], rate["source"]))
        else:
            missing.append(currency)
            issue("fx-missing:" + currency, "%s charges need an exchange rate to %s." % (currency, base), blocks="price", owner=True)
    known_total = None if missing else _money(known_sum, base)
    price_open = any(i["blocks"] == "price" for i in issues)
    total = known_total if not price_open and not excluded and sums else None

    stated = terms.get("stated-total")
    if stated and not price_open:
        same_currency = sums.get(stated["currency"]) if len(sums) == 1 else None
        if same_currency is None or cents(same_currency) != cents(dec(stated["amount"])):
            issue("total-mismatch", "The quote states a total of %s, but its charges add up to %s." % (show(stated["amount"], stated["currency"]), (known_total or {"text": "a different figure"})["text"]),
                  "Your quote states a total of %s. Can you list the charges that make up that figure?" % show(stated["amount"], stated["currency"]), "condition", stated["evidence"])

    quantity = terms.get("quantity")
    wanted = requirements["product"]["quantity"]
    if quantity and wanted and dec(quantity["quantity"]) != dec(wanted):
        issue("quantity-differs", "The quote is for %s units, not %s." % (quantity["quantity"], wanted), "Please confirm your price for %s units." % wanted, "condition", quantity["evidence"])
    changed, added = cargo_changes(offer, requirements)
    if changed:
        issue("requirements-changed", "These cargo details changed after the quote: %s." % join(changed), "Our cargo details have changed. Do your price and terms still apply to %s%s?" % ((wanted + " ") if wanted else "", cargo_name(requirements)), "condition")
    if added:
        issue("details-added", "The partner may not know these details yet: %s." % join(added), "We can now confirm these details: %s. Do your price and terms still apply?" % join(added))
    if "withdrawn" in terms:
        issue("withdrawn", "The partner withdrew this offer.", None, "refused", terms["withdrawn"]["evidence"])
    validity = terms.get("validity")
    if expired(offer, today):
        issue("expired", "The quote was valid until %s." % validity["date"], "Your quote was valid until %s. Do the same price and terms still apply?" % validity["date"], "condition", validity["evidence"])

    transit = _transit(terms, items, excluded)
    if offer["lane"] == "freight" and not transit["parts"]:
        issue("transit-missing", "No transit time is stated.", "What is the transit time for the whole route?")
    for line in lines:
        for note in line["notes"]:
            if "two ways" in note:
                issue("number-format:" + line["id"], "%s Check it is %s." % (note, line.get("text") or "correct"),
                      "Please confirm that the charge for %s is %s." % (line["label"], line.get("text")), "condition", line["evidence"])

    blocks = {i["blocks"] for i in issues}
    status = next((s for s, b in (("refused", "refused"), ("partial", "scope"), ("price_open", "price"), ("conditional", "condition")) if b in blocks), "ready")
    unknown = [i for i in issues if i["blocks"] == "price"]
    if not sums:
        price = "No price yet"
    elif total:
        price = total["text"]
    elif known_total is None:
        price = " + ".join(show(sums[c], c) for c in sorted(sums))
    else:
        price = known_total["text"]
    if unknown and sums:
        names = [l["label"] for l in lines if l["status"] == "unpriced" and not l["outside_scope"]] + [c["label"] for c in silent]
        price += " plus unknown: %s" % join(names) if names else " (incomplete)"
    return {"offer": offer["id"], "party": offer["party"], "name": project["parties"][offer["party"]]["name"], "lane": offer["lane"], "status": status,
            "status_label": LABELS[status], "price": price, "known": known_total, "total": total, "by_currency": {c: format(cents(a), "f") for c, a in sums.items()},
            "exchange_rates": rates, "lines": lines, "coverage": coverage, "checks": checks, "transit": transit, "issues": issues,
            "validity": validity, "notes": [{"id": k[5:], **v} for k, v in terms.items() if k.startswith("note:")], "ignored_amounts": offer["ignored_amounts"]}


def _in_order(charges):
    """Charges in the order given, with each percentage after everything it is based on."""
    done, waiting = [], list(charges.items())
    while waiting:
        ready = [(k, v) for k, v in waiting if all(b in dict(done) or b not in charges for b in v.get("of", []))]
        done += ready or waiting
        waiting = [w for w in waiting if w not in ready] if ready else []
    return done


def _percent_line(line, term, lines, charges, sums, unpriced, issue, requirements):
    base = [next((l for l in lines if l["id"] == charge_id), None) for charge_id in term["of"]]
    names = join(charges[c]["label"] if c in charges else c for c in term["of"])
    currencies = {l["currency"] for l in base if l and l["amount"] is not None}
    if any(l is None or l["amount"] is None for l in base) or len(currencies) != 1:
        unpriced.update(term["covers"])
        why = "its base has no price yet" if len(currencies) < 2 else "its base is in more than one currency"
        issue("price-missing:" + line["id"], "%s is %s%% of %s, but %s." % (term["label"], term["percent"], names, why), "What will you charge for %s?" % _named(term["label"], requirements), "price", term["evidence"])
        return
    currency, total = currencies.pop(), sum(dec(l["amount"]) for l in base)
    amount = cents(total * dec(term["percent"]) / 100)
    line.update(currency=currency, amount=format(amount, "f"), text=show(amount, currency),
                calculation="%s%% of %s (%s) = %s" % (term["percent"], names, show(total, currency), show(amount, currency)))
    if not term["outside_scope"]:
        sums[currency] = sums.get(currency, Decimal(0)) + amount


def _more_sources(term):
    """Wording behind a minimum, a billed quantity or the base of a percentage."""
    found = []
    if "percent" in term and term["basis_source"]["text"] != term["evidence"]["text"]:
        found.append({"what": "Base of the percentage", "evidence": term["basis_source"]})
    if "minimum" in term:
        found.append({"what": "Minimum %s" % show(term["minimum"], term["currency"]), "evidence": term["minimum_source"]})
    if "quantity" in term:
        found.append({"what": "Billed quantity %s %s" % (term["quantity"], UNITS[term["per"]][1]), "evidence": term["quantity_source"]})
    return found


def _amount(term, requirements, line):
    if "amount" in term:
        return dec(term["amount"])
    quantity = term.get("quantity") or requirements["product"].get(UNITS[term["per"]][0].split(".")[1])
    if quantity is None:
        return None
    amount = cents(dec(term["rate"]) * dec(quantity))
    line["calculation"] = "%s %s × %s %s = %s" % (term["currency"], term["rate"], quantity, UNITS[term["per"]][1], show(amount, term["currency"]))
    if "minimum" in term and amount < dec(term["minimum"]):
        amount = dec(term["minimum"])
        line["calculation"] += ", raised to the minimum of %s" % show(amount, term["currency"])
    return amount


def _named(label, requirements):
    """A charge label inside a sentence: 'the fuel surcharge', 'the Dubai transfer'."""
    if label.lower().startswith("the "):
        return "the " + label[4:]
    places = {w.casefold() for s in requirements["route"]["stops"] for w in (s["name"] + " " + s["short"]).split()}
    ordinary = label[1:2].islower() and label.split()[0].casefold() not in places
    return "the " + (label[0].lower() + label[1:] if ordinary else label)


def _the(item):
    label = item["label"]
    return "the " + label if item["kind"] == "transfer" else label[0].lower() + label[1:] if item["kind"] in ("pickup", "delivery") else \
        "transport from " + label if item["kind"] == "leg" else label


def _legs(ids, rule, labels):
    if ids == rule["covers"] and len(ids) == 2:
        return "on both legs"
    if ids == rule["covers"] and len(ids) > 2:
        return "on every leg"
    return "for " + join(labels[i] for i in ids)


def _coverage_question(excluded, requirements, cargo, known):
    kinds = [c["kind"] for c in excluded]
    parts = [_the(c) for c in excluded if c["kind"] == "transfer"]
    if "leg" in kinds:
        final = requirements["route"]["stops"][-1]
        last = [c for c in excluded if c["kind"] == "leg"][-1]
        if "delivery" in kinds and last["label"].endswith(final["short"]):
            parts.append("onward delivery to %s" % final["name"])
        else:
            parts += [_the(c) for c in excluded if c["kind"] in ("leg", "delivery")]
    else:
        parts += [_the(c) for c in excluded if c["kind"] == "delivery"]
    parts += [_the(c) for c in excluded if c["kind"] in ("pickup", "extra", "goods")]
    question = "Can you quote %s" % join(parts)
    if "leg" in kinds:
        question += ", including timing"
        if any(r["id"] == "battery-acceptance" for r in known):
            question += " and acceptance of %s" % cargo
    return question + "?"


def _transit(terms, items, excluded):
    parts = [v for k, v in terms.items() if k.startswith("transit:")]
    order = [i["id"] for i in items]
    parts.sort(key=lambda p: order.index(p["covers"][0]))
    legs = {i["id"] for i in items if i["kind"] in ("leg", "transfer")}
    labels = {i["id"]: i["label"] for i in items}

    def days(part):
        return part["days"] if part["days"] == part["max_days"] else "%s to %s" % (part["days"], part["max_days"])

    shown = []
    for part in parts:
        whole = legs <= set(part["covers"])
        first = [i for i in part["covers"] if i in legs]
        where = "whole route" if whole else join(labels[i] for i in first or part["covers"])
        shown.append({"days": part["days"], "max_days": part["max_days"], "whole_route": whole, "where": where, "text": "%s days, %s" % (days(part), where), "evidence": part["evidence"]})
    return {"parts": shown, "text": "; ".join(s["text"] for s in shown) or "Not stated"}


ORDER = ("ready", "conditional", "price_open", "partial", "refused")


def compare(project, lane="freight", today=None):
    """Compare a lane's offers. Only full, fully priced offers get a difference."""
    results = [evaluate(project, o, today) for o in project["offers"].values() if o["lane"] == lane]
    results.sort(key=lambda r: (ORDER.index(r["status"]), dec(r["total"]["amount"]) if r["total"] else Decimal(0), r["offer"]))
    comparable = [r for r in results if r["total"] and r["status"] in ("ready", "conditional")]
    ready = [r for r in comparable if r["status"] == "ready"]
    differences = []
    base = (ready or comparable or [None])[0]
    for other in comparable:
        if other is base:
            continue
        gap = dec(other["total"]["amount"]) - dec(base["total"]["amount"])
        open_points = [i["text"] for r in (base, other) for i in r["issues"] if i["blocks"]]
        size = show(abs(gap), other["total"]["currency"])
        differences.append({"offer": other["offer"], "versus": base["offer"], "amount": format(gap, "f"), "conditional": bool(open_points), "depends_on": open_points,
                            "text": ("Offer %s costs the same as offer %s" % (other["offer"], base["offer"]) if gap == 0 else
                                     "Offer %s %s %s %s than offer %s" % (other["offer"], "would be" if open_points else "is", size, "cheaper" if gap < 0 else "more expensive", base["offer"]))
                                    + (", but only once this is settled: %s" % " ".join(open_points) if open_points else ".")})
    undated = [r["offer"] for r in results if not r["validity"] and r["status"] != "refused"]
    reminders = ["No validity date is recorded for offer%s %s. Check that the price still holds before you book." % ("s" if len(undated) > 1 else "", join(undated))] if undated else []
    quoted = {r["party"] for r in results}
    waiting = [p["name"] for p in project["parties"].values() if p["id"] not in quoted and (p["kind"] == "forwarder") == (lane == "freight")]
    if waiting:
        reminders.append("No quote is recorded for %s, so this comparison leaves them out." % join(waiting))
    return {"reminders": reminders, "lane": lane, "currency": project["requirements"]["currency"], "excluded_costs": project["requirements"]["excluded_costs"], "offers": results,
            "differences": differences, "summary": _summary(results, ready, comparable, differences), "ready_offers": [r["offer"] for r in ready]}


def _summary(results, ready, comparable, differences):
    if not results:
        return ["No quotes are recorded yet."]
    lines = []
    if not ready:
        lines.append("No offer is ready for a final comparison.")
    elif len(ready) == 1:
        lines.append("Offer %s is the only one with full coverage, a complete price and every condition confirmed: %s." % (ready[0]["offer"], ready[0]["total"]["text"]))
    else:
        lowest = [r["offer"] for r in ready if dec(r["total"]["amount"]) == dec(ready[0]["total"]["amount"])]
        lines.append("%s offers are ready. %s the lowest complete price: %s." % (len(ready), "Offer %s has" % lowest[0] if len(lowest) == 1 else "Offers %s share" % join(lowest), ready[0]["total"]["text"]))
        differences = [d for d in differences if d["offer"] not in lowest]
    lines += [d["text"] for d in differences]
    for result in results:
        if result["status"] == "partial":
            lines.append("Offer %s is not comparable. %s" % (result["offer"], next(i["text"] for i in result["issues"] if i["blocks"] == "scope")))
        elif result["status"] == "price_open":
            lines.append("Offer %s has no final total. %s" % (result["offer"], " ".join(i["text"] for i in result["issues"] if i["blocks"] == "price")))
        elif result["status"] == "refused":
            lines.append("Offer %s is not available. %s" % (result["offer"], next(i["text"] for i in result["issues"] if i["blocks"] == "refused")))
        elif result["status"] == "conditional" and not any(result["offer"] in (d["offer"], d["versus"]) for d in differences):
            lines.append("Offer %s is %s, but only once this is settled: %s" % (result["offer"], result["total"]["text"], " ".join(i["text"] for i in result["issues"] if i["blocks"])))
    return lines


def shortlist(project, kind):
    """Rank candidates by agreed criteria. Missing evidence stays visible."""
    criteria = project["requirements"]["criteria"].get(kind, [])
    rows = []
    for party in project["parties"].values():
        if party["kind"] != kind:
            continue
        found = {c["id"]: party["assessments"].get(c["id"]) for c in criteria}
        failed = [c["label"] for c in criteria if c["must"] and found[c["id"]] and found[c["id"]]["status"] == "not_met"]
        to_check = [c["label"] for c in criteria if not found[c["id"]] or found[c["id"]]["status"] == "unclear"]
        met = [c for c in criteria if found[c["id"]] and found[c["id"]]["status"] == "met"]
        must_open = [c for c in criteria if c["must"] and not (found[c["id"]] and found[c["id"]]["status"] == "met")]
        rows.append({"party": party["id"], "name": party["name"], "status": "ruled_out" if failed else "to_verify" if must_open else "shortlisted", "met": len(met), "criteria": len(criteria),
                     "must_met": sum(1 for c in met if c["must"]), "failed": failed, "to_check": to_check,
                     "details": [{"criterion": c["id"], "label": c["label"], "must": c["must"], "status": found[c["id"]]["status"] if found[c["id"]] else "no_evidence",
                                  "evidence": found[c["id"]]["evidence"] if found[c["id"]] else None} for c in criteria]})
    rows.sort(key=lambda r: (("shortlisted", "to_verify", "ruled_out").index(r["status"]), -r["must_met"], -r["met"], r["party"]))
    return {"kind": kind, "criteria": criteria, "candidates": rows}
