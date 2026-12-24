"""Owner-only comparison report. All supplier text is escaped before display."""

from __future__ import annotations

import html
import re

from .compare import join

NOTICE = "For the owner only. It contains every partner's terms, so do not forward it to a supplier or forwarder."


def _cell(text):
    text = " ".join(str(text).split())
    return re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", text)


def _source(evidence, project):
    document = project["documents"].get(evidence["doc"], {})
    origin = " (copied from %s)" % document["original"]["file_name"] if document.get("original") else ""
    return "%s, line %s%s" % (evidence["doc"], evidence["line"], origin)


def _decision_lines(state):
    if state["status"] == "none":
        return ["No decision is recorded."]
    decision = state["decision"]
    chosen = "Select offer %s" % decision["offer"] if decision["kind"] == "select" else "Wait" + (" for offer %s" % decision["offer"] if decision["offer"] else "")
    figure = (decision["total"] or decision["known"] or {}).get("text")
    line = "%s, recorded %s%s." % (chosen, decision["at"][:10], " at %s" % figure if figure and decision["kind"] == "select" else "")
    if state["status"] == "needs_renewed_approval":
        return ["This decision needs your approval again. " + " ".join(state["reasons"]), "Earlier decision: " + line]
    return [line + " Its terms have not changed since."]


def markdown(project, comparison, state):
    out = ["# %s" % _cell(project["requirements"]["title"]), "", "_%s_" % NOTICE, ""]
    if project["requirements"]["synthetic"]:
        out += ["**Synthetic example data.**", ""]
    out += ["## Where things stand", ""] + ["- %s" % _cell(line) for line in comparison["summary"]]
    out += ["", "## Comparison", "", "| Offer | Known cost | Status | Transit | Questions to ask |", "| --- | ---: | --- | --- | --- |"]
    for r in comparison["offers"]:
        questions = " ".join(i["question"] for i in r["issues"] if i["question"]) or "None"
        out.append("| %s | %s | %s | %s | %s |" % tuple(_cell(x) for x in ("%s, %s" % (r["offer"], r["name"]), r["price"], r["status_label"], r["transit"]["text"], questions)))
    if comparison["excluded_costs"]:
        out += ["", "All figures exclude %s." % _cell(join(comparison["excluded_costs"]))]
    out += ["", *[_cell(r) for r in comparison["reminders"]]]
    out += ["", "## Coverage", "", "| Part of the journey | %s |" % " | ".join(_cell(r["offer"]) for r in comparison["offers"]), "| --- |" + " --- |" * len(comparison["offers"])]
    words = {"covered": "Included", "unpriced": "Price missing", "excluded": "Not included", "not_stated": "Not mentioned"}
    for index, item in enumerate(comparison["offers"][0]["coverage"] if comparison["offers"] else []):
        out.append("| %s | %s |" % (_cell(item["label"]), " | ".join(words[r["coverage"][index]["state"]] for r in comparison["offers"])))
    out += ["", "## Decision", ""] + ["- %s" % _cell(line) for line in _decision_lines(state)]
    out += ["", "## Sources", ""]
    for r in comparison["offers"]:
        out += ["### Offer %s" % _cell(r["offer"]), ""]
        for what, evidence, extra in _evidence_rows(r):
            out.append("- %s: “%s” (%s)%s" % (_cell(what), _cell(evidence["text"]), _cell(_source(evidence, project)), " " + _cell(extra) if extra else ""))
        for what, old in _replaced(project, r["offer"]):
            out.append("- Replaced: %s, “%s” (%s), replaced by %s" % (_cell(what), _cell(old["evidence"]["text"]), _cell(_source(old["evidence"], project)), _cell(old["replaced_by"])))
        for item in r["ignored_amounts"]:
            out.append("- Left out: “%s”. %s" % (_cell(item["text"]), _cell(item["reason"])))
        out.append("")
    return "\n".join(out)


def _evidence_rows(result):
    for line in result["lines"]:
        yield ("%s, %s" % (line["label"], line.get("text") or {"unpriced": "price missing", "included": "included"}.get(line["status"], "not calculated")), line["evidence"], line["calculation"])
        for source in line["more_sources"]:
            yield "%s, %s" % (line["label"], source["what"][0].lower() + source["what"][1:]), source["evidence"], None
    for item in result["coverage"]:
        if item["state"] == "excluded":
            yield "%s, not included" % item["label"], item["evidence"], None
    for check in result["checks"]:
        if check["evidence"]:
            yield "%s, %s: %s" % (check["label"], check["item_label"], check["status"]), check["evidence"], "Confirmed by the owner." if check["owner_confirmed"] else None
    for part in result["transit"]["parts"]:
        yield "Transit, " + part["text"], part["evidence"], None
    if result["validity"]:
        yield "Valid until %s" % result["validity"]["date"], result["validity"]["evidence"], None
    for issue in result["issues"]:
        if issue["key"] == "withdrawn":
            yield "Withdrawn", issue["evidence"], None
    for note in result["notes"]:
        yield "Note: %s" % note["text"], note["evidence"], None


def _replaced(project, offer_id):
    from .money import dec, show
    for key, term in project["offers"][offer_id]["terms"].items():
        for old in term["previous"]:
            if key.startswith("charge:"):
                figure = old.get("amount") or old.get("rate")
                yield "%s, %s" % (old["label"], show(dec(figure), old["currency"]) if figure else old["percent"] + "%" if old.get("percent") else "price missing"), old
            elif "days" in old:
                yield "Transit, %s days" % old["days"], old
            else:
                yield key.replace(":", " ").replace("-", " "), old


STYLE = """
:root{color-scheme:light dark;--bg:#fbfaf7;--card:#fff;--ink:#1d2527;--soft:#5b676b;--line:#dcdfdc;--accent:#0b6b62;--warn:#8a4b00;--warnbg:#fff4e0;--okbg:#e4f3ef}
@media (prefers-color-scheme:dark){:root{--bg:#14191a;--card:#1c2324;--ink:#e8ecea;--soft:#a3b0b2;--line:#344043;--accent:#6fd0c2;--warn:#f3c078;--warnbg:#38290f;--okbg:#143530}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 20px 64px}h1{font-size:1.7rem;line-height:1.2;margin:0 0 4px}h2{font-size:1.15rem;margin:36px 0 12px}
.notice{color:var(--soft);margin:0 0 20px;font-size:.92rem}.summary{padding:14px 18px 14px 36px;margin:0;background:var(--card);border:1px solid var(--line);border-radius:10px}.summary li+li{margin-top:6px}
.offers{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}.offer{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px}
.offer h3{margin:0;font-size:1rem}.price{font-size:1.35rem;font-weight:650;margin:8px 0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.tag{display:inline-block;font-size:.82rem;font-weight:600;border-radius:6px;padding:3px 8px;background:var(--warnbg);color:var(--warn)}.tag.ready{background:var(--okbg);color:var(--accent)}
details{border-top:1px solid var(--line);padding:8px 0}details:last-of-type{border-bottom:1px solid var(--line)}summary{cursor:pointer;display:flex;gap:12px;justify-content:space-between}summary::after{content:"Source";color:var(--accent);font-size:.82rem;align-self:center}
summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}blockquote{margin:8px 0 2px;padding:8px 12px;border-left:3px solid var(--accent);background:var(--bg);overflow-wrap:anywhere}.where{color:var(--soft);font-size:.85rem;margin:4px 0}
.ask{margin:12px 0 0;padding:10px 12px;background:var(--warnbg);border-radius:8px}.ask p{margin:4px 0}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--card)}th,td{border:1px solid var(--line);padding:8px 12px;text-align:left}
td.gap{color:var(--warn);font-weight:600}.old{color:var(--soft)}@media print{details{break-inside:avoid}}
"""


def page(project, comparison, state):
    e = html.escape

    def fact(what, evidence, extra=None, old=False):
        note = '<p class="where">%s</p>' % e(extra) if extra else ""
        return '<details%s><summary><span>%s</span></summary><blockquote>%s</blockquote><p class="where">%s</p>%s</details>' % (
            ' class="old"' if old else "", e(what), e(evidence["text"]), e(_source(evidence, project)), note)

    cards = []
    for r in comparison["offers"]:
        facts = "".join(fact(*row) for row in _evidence_rows(r))
        facts += "".join(fact("Replaced: " + what, old["evidence"], "Replaced by %s on %s." % (old["replaced_by"], old["replaced_at"][:10]), True) for what, old in _replaced(project, r["offer"]))
        questions = "".join("<p>%s</p>" % e(i["question"] or i["text"]) for i in r["issues"] if i["question"] or i["blocks"])
        cards.append('<section class="offer"><h3>%s, %s</h3><p class="price">%s</p><span class="tag%s">%s</span>%s<p>Transit: %s</p>%s%s</section>' % (
            e(r["offer"]), e(r["name"]), e(r["price"]), " ready" if r["status"] == "ready" else "", e(r["status_label"]),
            "".join('<p class="where">Rate used: %s</p>' % e(x) for x in r["exchange_rates"]), e(r["transit"]["text"]), facts,
            '<div class="ask"><strong>To settle</strong>%s</div>' % questions if questions else ""))
    words = {"covered": "Included", "unpriced": "Price missing", "excluded": "Not included", "not_stated": "Not mentioned"}
    rows = "".join("<tr><th scope=\"row\">%s</th>%s</tr>" % (e(item["label"]), "".join(
        '<td%s>%s</td>' % ("" if r["coverage"][n]["state"] == "covered" else ' class="gap"', words[r["coverage"][n]["state"]]) for r in comparison["offers"]))
        for n, item in enumerate(comparison["offers"][0]["coverage"] if comparison["offers"] else []))
    synthetic = " Synthetic example data." if project["requirements"]["synthetic"] else ""
    excluded = "<p class=\"where\">All figures exclude %s.</p>" % e(join(comparison["excluded_costs"])) if comparison["excluded_costs"] else ""
    excluded += "".join('<p class="where">%s</p>' % e(r) for r in comparison["reminders"])
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>%s</title><style>%s</style></head>
<body><main><h1>%s</h1><p class="notice">%s%s</p><ul class="summary">%s</ul>
<h2>Offers</h2><div class="offers">%s</div>%s
<h2>Coverage</h2><div class="scroll"><table><thead><tr><th scope="col">Part of the journey</th>%s</tr></thead><tbody>%s</tbody></table></div>
<h2>Decision</h2><ul class="summary">%s</ul></main></body></html>
""" % (e(project["requirements"]["title"]), STYLE, e(project["requirements"]["title"]), e(NOTICE), synthetic,
       "".join("<li>%s</li>" % e(x) for x in comparison["summary"]), "".join(cards), excluded,
       "".join('<th scope="col">%s</th>' % e(r["offer"]) for r in comparison["offers"]), rows, "".join("<li>%s</li>" % e(x) for x in _decision_lines(state)))


def history(project):
    lines = ["# History of %s" % _cell(project["requirements"]["title"]), "", "_%s_" % NOTICE, ""]
    for entry in project["history"]:
        lines.append("%d. %s: %s" % (entry["seq"], entry["at"], _cell(entry["summary"])))
        totals = entry.get("totals")
        if totals:
            text = totals["total"]["text"] if totals["total"] else (totals["known"]["text"] + " known, " if totals["known"] else "") + "open: " + " ".join(totals["unknown"] or ["scope"])
            lines.append("   - Cost after this step: %s" % _cell(text))
        for change in entry.get("changes", []):
            lines.append("   - %s: %s to %s" % (_cell(change["term"]), _cell(_brief(change["before"])), _cell(_brief(change["after"]))))
    return "\n".join(lines) + "\n"


def _brief(value):
    if value is None:
        return "not set"
    for field in ("amount", "rate"):
        if field in value:
            return "%s %s" % (value.get("currency", ""), value[field])
    if value.get("percent"):
        return "%s%% of %s" % (value["percent"], ", ".join(value["of"]))
    return value.get("status") or value.get("date") or (value["days"] + " days" if "days" in value else "set")
