"""Report of a multi-country comparison. One list of blocks is printed as Markdown and as HTML."""

from __future__ import annotations

import html

from .compare import join
from .money import show
from .report import NOTICE, STYLE, _cell
from .places import NAMES
from .words import TOPIC_NAMES

QUESTIONS_NOTICE = "Questions for %s only. They use nothing from other providers. Nothing has been sent."


def place(reference):
    return "%s, %s" % (reference["source"], reference["where"]) if reference else ""


def quoted(reference, limit=160):
    if not reference or not reference["text"]:
        return place(reference)
    text = " ".join(reference["text"].split())
    return "“%s” (%s)" % (text if len(text) <= limit else text[:limit] + "…", place(reference))


def name(lane):
    return ", ".join(x for x in (lane["provider"], lane["service"], lane["goods"]) if x)


def _price(lane, currency):
    text = lane["price_text"] if lane["priced_fully"] and lane["status"] != "incomplete" else "%s so far" % lane["price_text"] if lane["price"] else "No price"
    if lane["in_currency"] is not None and list(lane["price"]) != [currency]:
        text += " (%s)" % show(lane["in_currency"], currency)
    return text


def _where(result, ids):
    """'France 300g, 500g; Germany 300g' for a list of offers."""
    places = {}
    for lane in result["lanes"]:
        if lane["id"] in ids:
            parcels = places.setdefault(lane["country"], [])
            if lane["parcel"] not in parcels:
                parcels.append(lane["parcel"])
    return "; ".join("%s %s" % (country, ", ".join(parcels)) for country, parcels in places.items())


def blocks(result, changes=()):
    lanes = {l["id"]: l for l in result["lanes"]}
    yield "h1", result["title"]
    yield "note", NOTICE
    if result["synthetic"]:
        yield "strong", "Synthetic example data."
    if not result["checked"]:
        yield "strong", "This reading was proposed by the engine. Compare it with the documents, correct it, set \"checked\" to true and run rates again."
    if changes:
        yield "h2", "Changes since the last run"
        yield "ul", list(changes)

    if result["lanes"]:
        yield "h2", "Result"
        lines = []
        for entry in result["ranking"]:
            title = "%s, %s: " % (entry["country"], entry["parcel"])
            if entry["ranked"]:
                parts = ["%s (%s) %s" % (name(lanes[r["lane"]]), r["lane"], r["price"] + (", %s more" % r["more"] if r["more"] else "")) for r in entry["ranked"]]
                waiting = len(entry["not_ranked"])
                text = title + ("; then ".join(parts) if len(parts) > 1 else "%s is the only complete offer" % parts[0]) + "."
                lines.append(text + (" %d other %s not complete." % (waiting, "offer is" if waiting == 1 else "offers are") if waiting else ""))
            else:
                lines.append(title + entry["why_not"])
            priced = [lanes[n["lane"]] for n in entry["not_ranked"] if lanes[n["lane"]]["status"] == "conditional"]
            if priced:
                lines[-1] += " Price known, but a condition is open: %s." % "; ".join("%s (%s) %s" % (name(l), l["id"], _price(l, result["currency"])) for l in priced)
        yield "ul", lines
        yield "p", "Only complete offers are ranked. A price marked “so far” is not final, because something is missing, unclear or contradictory."
        yield "h2", "All matched offers"
        rows = []
        for l in result["lanes"]:
            state = l["status_label"] + (" (%s)" % l["superseded_by"] if l["superseded_by"] else "") + (", same as %s" % l["same_as"] if l["same_as"] else "")
            rows.append([l["id"], l["country"], l["parcel"], name(l), l["source"], _price(l, result["currency"]), " → ".join(l["billed_steps"]), " / ".join(l["term"]) or "Not stated", l["transit"]["text"] if l["transit"] else "Not stated", state])
        yield "table", ["Offer", "Country", "Parcel", "Provider and service", "Source", "Price per parcel", "Billed weight", "Term", "Transit", "Status"], rows
        if result["parcels_per_shipment"]:
            yield "p", "You ship %s parcels at a time.%s" % (result["parcels_per_shipment"], " Shipment fees are spread over them." if any(l["level"] == "shipment" for x in result["lanes"] for l in x["lines"]) else "")
    if result["gaps"]:
        yield "h3", "No price for this weight"
        yield "ul", ["%s to %s, %s: the documents list no price for this weight. Nothing was estimated." % (name(g), g["destination"], g["parcel"]) for g in result["gaps"]]
    if result["not_offered"]:
        yield "h3", "No price for this country"
        yield "ul", ["%s: %s" % (", ".join(x for x in key if x), join([NAMES[n["destination"]] for n in result["not_offered"] if (n["provider"], n.get("service")) == key])) for key in dict.fromkeys((n["provider"], n.get("service")) for n in result["not_offered"])]

    open_points = {}
    for l in result["lanes"]:
        if l["status"] != "superseded" and not l["same_as"]:
            for r in l["reasons"]:
                open_points.setdefault((r["kind"] != "note", l["provider"], r["text"]), [r, []])[1].append(l["id"])
    for blocking, title in ((True, "What keeps offers open"), (False, "Also check")):
        entries = [(k, r, ids) for k, (r, ids) in open_points.items() if k[0] == blocking]
        if entries:
            yield "h2", title
            yield "table", ["Provider", "Open point", "Applies to", "Source"], [[k[1], r["text"], _where(result, ids), quoted(r["reference"])] for k, r, ids in entries]

    if result["discrepancies"]:
        yield "h2", "Differences between documents"
        merged = {}
        for d in result["discrepancies"]:
            merged.setdefault((d["provider"], d["kind"], d["text"]), []).extend(d["lanes"])
        yield "table", ["Provider", "Difference", "Offers", "Effect"], [[p, text, ", ".join(dict.fromkeys(ids)), {"price": "Both stay open", "total": "Stays open", "revision": "Newer price used", "transit": "Ask", "possible": "May be the same service"}[kind]] for (p, kind, text), ids in merged.items()]
        yield "p", "Prices per parcel for each of these offers are in the table of all matched offers."
    remarks = {}
    for l in result["lanes"]:
        for text in l["notes"]:
            remarks.setdefault((l["provider"], text), []).append(l["id"])
    if remarks:
        yield "h3", "Notes on single offers"
        yield "ul", ["%s: %s (%s)" % (p, text, _where(result, ids)) for (p, text), ids in remarks.items()]
    confirmed = [l for l in result["lanes"] if l["also_in"]]
    if confirmed:
        yield "h3", "Same price in more than one document"
        yield "ul", ["%s, %s %s, %s: also at %s" % (l["id"], name(l), l["country"], l["parcel"], join(l["also_in"])) for l in confirmed]

    if result["lanes"]:
        yield "h2", "Calculation and source of every price"
        rows, seen = [], {}
        for l in result["lanes"]:
            for line in l["lines"]:
                notes = " ".join(line["notes"])
                head = " under “%s”" % " ".join(line["heading"].split()) if line.get("heading") else ""
                proof = quoted(line["reference"]) + head
                if line.get("unit_reference"):
                    proof += ". Unit: %s" % quoted(line["unit_reference"])
                if line.get("basis_reference") and line["basis_reference"] is not line["reference"]:
                    proof += ". Base: %s" % quoted(line["basis_reference"])
                key = (l["provider"], line["label"], line["calculation"], proof, notes)
                if key in seen:
                    rows[seen[key]][0] += ", " + l["id"]
                else:
                    seen[key] = len(rows)
                    rows.append([l["id"], line["label"], line["calculation"], proof, notes])
        yield "table", ["Offer", "Charge", "Calculation", "Source", "Note"], rows
        proofs = {}
        for l in result["lanes"]:
            for r in l["references"]:
                if r and r["text"]:
                    proofs.setdefault(quoted(r), []).append(l["id"])
        if proofs:
            yield "h3", "Rows, weights and rules used"
            yield "ul", ["%s: %s" % (", ".join(dict.fromkeys(ids)), text) for text, ids in proofs.items()]
        waiting = {}
        for l in result["lanes"]:
            for f in l["open_fees"]:
                waiting.setdefault((l["provider"], f["label"], f.get("value") or "", f["why"], "; ".join(f["candidates"]), quoted(f["reference"])), []).append(l["id"])
        if waiting:
            yield "h3", "Fees not in the prices above"
            yield "table", ["Provider", "Fee", "Stated as", "Why it is open", "Would be", "Source", "Offers"], [list(k) + [", ".join(ids)] for k, ids in waiting.items()]

        yield "h2", "What each price includes"
        topics = [t for t in TOPIC_NAMES if any(t in l["scope"] for l in result["lanes"])]
        merged = {}
        for l in result["lanes"]:
            merged.setdefault((name(l), l["source"]) + tuple((l["scope"][t]["text"] + (" (%s)" % "; ".join(dict.fromkeys(place(r) for r in l["scope"][t]["references"][:2])) if l["scope"][t]["references"] else "")) if t in l["scope"] else "" for t in topics)
                              + ({"accepted": "Accepted", "refused": "Refused", "conditional": "Depends", "general": "General cargo only", "unconfirmed": "Not confirmed", "conflict": "Contradictory", "not_asked": "Not recorded", "not_needed": "No battery"}[l["battery"]["state"]]
                                 + (" (%s)" % place(l["battery"]["reference"]) if l["battery"]["reference"] else ""), "; ".join(x["text"] for x in l["limits"]) or "None stated"), []).append(l["id"])
        yield "table", ["Offer", "Source"] + [TOPIC_NAMES[t] for t in topics] + ["Battery", "Limits", "Rows"], [list(k) + [", ".join(ids)] for k, ids in merged.items()]
    if result["fx"]:
        yield "p", "Exchange rates used: %s." % "; ".join(result["fx"])

    if result["conflicts"]:
        yield "h2", "Conflicting specifications"
        yield "ul", [c["text"] for c in result["conflicts"]]
    yield from _supply(result)

    if result["owner_todo"]:
        yield "h2", "What you need to provide or decide"
        yield "ul", ["%s (%s)" % (t["text"], join(t["providers"])) for t in result["owner_todo"]]
    if result["questions"]:
        yield "h2", "Questions to ask"
        for provider, questions in result["questions"].items():
            yield "h3", provider
            yield "ol", questions
    if result["buyer_questions"]:
        yield "h3", "Your questions without an answer in the documents"
        yield "ul", ["%s, %s: “%s” (%s, %s)" % (q["provider"], q["topic"].lower(), q["text"], q["source"], q["where"]) for q in result["buyer_questions"]]

    todo = ["%s: %s%s" % (p["at"], p["message"], " “%s”" % p["excerpt"] if p.get("excerpt") else "") for p in result["problems"]]
    todo += ["%s, %s: the figure “%s” was not read. Add it to the reading, or list it under ignore with a reason." % (u["source"], u["where"], u["text"]) for u in result["unread"]]
    todo += ["%s, %s: “%s” is %s." % (u["source"], u["where"], u["text"], u["why"]) for u in result["unmatched_rows"]]
    if todo:
        yield "h2", "Reading still to finish"
        yield "ul", todo
    unread = [p for p in result["points"] if not p["read"]]
    if unread:
        yield "h3", "Wording that no entry uses"
        yield "ul", ["%s: “%s” (%s, %s)" % (", ".join(p["kinds"]), p["text"], p["source"], p["where"]) for p in unread]
    if result["other_terms"] or result["statement_notes"]:
        yield "h3", "Other terms"
        yield "ul", ["%s: %s %s" % (t["provider"], t["text"], quoted(t["reference"])) for t in result["other_terms"]] + ["%s: %s" % (t["provider"], t["text"]) for t in result["statement_notes"]]
    if result["notes"] or result["revisions"]:
        yield "h3", "Notes"
        yield "ul", ["%s replaces %s: %s" % (r["newer"], join(r["older"]), quoted(r["reference"])) for r in result["revisions"]] + result["notes"]
    yield "h2", "Sources"
    yield "ul", ["%s: %s, from %s%s%s" % (s["id"], s["file"], s["provider"], ", dated %s" % s["date"] if s["date"] else "", ", same text as %s" % s["repeats"] if s["repeats"] else "") for s in result["sources"]]
    warnings = ["%s%s: %s" % (s["id"], ", %s" % w["line"] if w.get("line") else "", w["message"]) for s in result["sources"] for w in s["warnings"]]
    if warnings:
        yield "h3", "Warnings about the files"
        yield "ul", warnings


def _supply(result):
    if not result["supplier_quotes"]:
        return
    yield "h2", "Product quotes"
    yield "p", "These prices are for the product only. They are not added to any shipping price."
    for q in result["supplier_quotes"]:
        yield "h3", "%s: %s" % (q["provider"], q["product"])
        if q["prices"]:
            yield "table", ["Quantity", "Unit price", "Source"], [[p["quantity"], p["text"], quoted(p["reference"])] for p in q["prices"]]
        if q["one_off"]:
            yield "table", ["One-off cost", "Amount", "Source"], [[o["label"], o["text"], quoted(o["reference"])] for o in q["one_off"]]
        if q["lots"]:
            yield "table", ["Price for one lot", "Total", "Works out at", "Source"], [[l["label"], l["text"], l["each"], quoted(l["reference"])] for l in q["lots"]]
        if q["estimates"]:
            yield "table", ["Order", "Cost", "Calculation", "Covers"], [["%s units" % e["quantity"], e["text"], e["calculation"] or "", e.get("covers", "")] for e in q["estimates"]]
        if q["scope"]:
            yield "table", ["Part", "Asked for", "Status", "Source"], [[s["name"], "Yes" if s["needed"] else "No", s["text"], quoted(s["reference"])] for s in q["scope"]]
        facts = ["%s (%s)" % (l["text"], place(l["reference"])) for l in q["limits"]]
        facts += ["Delivery term: %s (%s)" % (q["term"]["code"], place(q["term"]["reference"]))] if q["term"] else []
        facts += ["Production time: %s (%s)" % (q["lead_time"]["text"], place(q["lead_time"]["reference"]))] if q["lead_time"] else []
        facts += [f["text"] + (" %s" % quoted(f["reference"]) if f["reference"] else "") for f in q["flags"]]
        facts += ["Part of this quote could not be checked. See “Reading still to finish”."] if q["broken"] else []
        if facts:
            yield "ul", facts


def markdown(result, changes=()):
    out = []
    for block in blocks(result, changes):
        kind, body = block[0], block[1]
        if kind in ("h1", "h2", "h3"):
            out += ["#" * int(kind[1]) + " " + _cell(body), ""]
        elif kind == "note":
            out += ["_%s_" % _cell(body), ""]
        elif kind == "strong":
            out += ["**%s**" % _cell(body), ""]
        elif kind == "p":
            out += [_cell(body), ""]
        elif kind in ("ul", "ol"):
            out += ["%s %s" % ("-" if kind == "ul" else "%d." % n, _cell(x)) for n, x in enumerate(body, 1)] + [""]
        else:
            out += ["| %s |" % " | ".join(_cell(h) for h in body), "|" + " --- |" * len(body)] + ["| %s |" % " | ".join(_cell(x) for x in row) for row in block[2]] + [""]
    return "\n".join(out)


def page(result, changes=()):
    e, out = html.escape, []
    for block in blocks(result, changes):
        kind, body = block[0], block[1]
        if kind in ("h1", "h2", "h3"):
            out.append("<%s>%s</%s>" % (kind, e(str(body)), kind))
        elif kind == "note":
            out.append('<p class="notice">%s</p>' % e(body))
        elif kind == "strong":
            out.append("<p><strong>%s</strong></p>" % e(body))
        elif kind == "p":
            out.append("<p>%s</p>" % e(body))
        elif kind in ("ul", "ol"):
            out.append('<%s class="summary">%s</%s>' % (kind, "".join("<li>%s</li>" % e(str(x)) for x in body), kind))
        else:
            out.append('<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
                "".join('<th scope="col">%s</th>' % e(str(h)) for h in body), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(str(x)) for x in row) for row in block[2])))
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>%s</title><style>%smain{max-width:1280px}h3{font-size:1rem;margin:24px 0 8px}td{vertical-align:top;min-width:90px;overflow-wrap:anywhere}</style></head>
<body><main>%s</main></body></html>
""" % (e(str(result["title"])), STYLE, "\n".join(out))


def questions(provider, entries):
    """A plain list to copy into a message, so nothing is escaped. One line each keeps document wording from adding lines."""
    provider = " ".join(provider.split())
    return "\n".join(["Questions for %s" % provider, "", QUESTIONS_NOTICE % provider, ""] + ["%d. %s" % (n, " ".join(q.split())) for n, q in enumerate(entries, 1)]) + "\n"


def changes(before, after):
    """What moved between two runs of the same comparison."""
    if not before:
        return []

    def index(result):
        found = {}
        for lane in result["lanes"]:
            found.setdefault((lane["provider"], lane["service"], lane["goods"], lane["country"], lane["parcel"], lane["source"]), []).append((lane["price_text"], lane["status_label"]))
        return found

    old, new, out = index(before), index(after), []
    for key in list(old) + [k for k in new if k not in old]:
        title = "%s to %s, %s (%s)" % (", ".join(x for x in key[:3] if x), key[3], key[4], key[5])
        if key not in new:
            out.append("%s: no longer matched. It was %s." % (title, old[key][0][0]))
        elif key not in old:
            out.append("%s: new, %s, %s." % (title, new[key][0][0], new[key][0][1].lower()))
        elif old[key] != new[key]:
            (p1, s1), (p2, s2) = old[key][0], new[key][0]
            out.append("%s: %s." % (title, "; ".join(x for x in ("%s is now %s" % (p1, p2) if p1 != p2 else "", "%s is now %s" % (s1.lower(), s2.lower()) if s1 != s2 else "") if x) or "changed"))
    return out
