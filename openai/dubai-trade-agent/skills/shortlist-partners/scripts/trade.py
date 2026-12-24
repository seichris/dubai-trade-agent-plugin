#!/usr/bin/env python3
"""Dubai Trade Agent engine. Local files only: no network, no sending, no booking."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

if sys.version_info < (3, 9):
    sys.exit('{"ok": false, "error": {"code": "old_python", "message": "Python 3.9 or later is needed."}}')

import argparse
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tradelib import __version__, formats, ratebook
from tradelib.actions import Session
from tradelib.demo import Demo
from tradelib.errors import TradeError
from tradelib.store import dumps


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise TradeError("bad_command", message, usage=self.format_usage().strip())


def build_parser():
    parser = Parser(prog="trade.py", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)

    def command(name, text, project=True):
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("--workspace", default=".", help="working folder that holds trade-agent-data (default: current folder)")
        sub.add_argument("--at", help=argparse.SUPPRESS)
        if project:
            sub.add_argument("--project", help="project id, needed only when there are several")
        return sub

    sub = commands.add_parser("format", help="show an input format")
    sub.add_argument("name", choices=sorted(formats.ALL))
    sub.add_argument("--workspace", help=argparse.SUPPRESS)  # Accepted so every command can be called the same way.

    sub = command("setup", "create the local data folder and list projects", project=False)
    sub.add_argument("--temporary", action="store_true", help="use a new temporary folder and print its path")
    sub = command("init", "start a project", project=False)
    sub.add_argument("--id", required=True)
    sub.add_argument("--input", required=True)
    sub.add_argument("--request")
    sub = command("requirements", "replace the shipment requirements")
    sub.add_argument("--input", required=True)
    sub.add_argument("--request")
    command("status", "show progress, open items and next steps")
    sub = command("partner", "add a supplier or forwarder")
    sub.add_argument("--input", required=True)
    sub = command("assess", "record how a partner meets the criteria")
    sub.add_argument("--party", required=True)
    sub.add_argument("--file", required=True)
    sub.add_argument("--input", required=True)
    sub.add_argument("--url")
    sub = command("shortlist", "rank partners by evidence")
    sub.add_argument("--kind", required=True, choices=["supplier", "forwarder"])
    sub = command("inspect", "read a document safely before recording it")
    sub.add_argument("--file", required=True)
    for name, text in (("quote", "record a partner's first quote"), ("reply", "apply a partner's reply")):
        sub = command(name, text)
        sub.add_argument("--party", required=True)
        sub.add_argument("--file", required=True)
        sub.add_argument("--terms", required=name == "quote")
        sub.add_argument("--offer")
        sub.add_argument("--external-id")
        sub.add_argument("--received-at")
        sub.add_argument("--original")
    sub.add_argument("--confirm", action="append", default=[], choices=["changed-reply", "older-reply", "reverted-term"])
    sub = command("compare", "compare offers and refresh the report")
    sub.add_argument("--lane", default="freight", choices=["freight", "supply"])
    sub = command("draft", "save an enquiry draft for one partner")
    sub.add_argument("--party", required=True)
    sub.add_argument("--kind", required=True, choices=["rfq", "follow-up"])
    sub.add_argument("--text")
    sub.add_argument("--subject")
    sub.add_argument("--allow-amount", action="append", default=[], help="a target price of the owner's own that may appear; another partner's figure stays blocked")
    command("drafts", "re-check and list current drafts")
    sub = command("decide", "record the owner's decision")
    sub.add_argument("--kind", required=True, choices=["select", "wait"])
    sub.add_argument("--offer")
    sub.add_argument("--note")
    sub.add_argument("--acknowledge-open-issues", action="store_true")
    command("history", "show what changed and when")
    sub = command("read", "show documents with line and cell references and propose a reading for rates", project=False)
    sub.add_argument("--file", action="append", required=True, help="repeat for each document")
    sub.add_argument("--provider", action="append", default=[], help="who sent it, once per --file, in the same order")
    sub.add_argument("--destinations", default="", help="countries, for example GB,DE,US")
    sub.add_argument("--parcels", default="", help="weights to compare, for example 300g,500g")
    sub.add_argument("--battery", choices=["yes", "no"], help="does the product contain a battery")
    sub.add_argument("--owner", action="append", default=[], help="the buyer's name or address as it appears in the emails")
    sub.add_argument("--currency", default="USD", help="currency for the ranking")
    sub.add_argument("--id", default="comparison")
    sub.add_argument("--sheet")
    sub.add_argument("--rows", help="show only these lines or rows, for example 40-80")
    sub.add_argument("--all-rows", action="store_true")
    sub = command("rates", "compare every provider, country and weight in one run", project=False)
    sub.add_argument("--input", required=True)
    sub.add_argument("--json", action="store_true")
    sub = command("rate-book", "reuse dated service offers", project=False)
    sub.add_argument("--input", required=True)
    sub = command("demo", "replay the synthetic shipment offline")
    sub.add_argument("--assets", required=True)
    sub.add_argument("--step", default="all", choices=["start", "reply", "repeat", "change", "sourcing", "rates", "all"])
    return parser


def run(argv):
    a = build_parser().parse_args(argv)
    if a.command == "format":
        return formats.ALL[a.name]
    if a.command == "setup" and a.temporary:
        a.workspace = tempfile.mkdtemp(prefix="trade-agent-")
    s = Session(a.workspace, getattr(a, "project", None), a.at)
    actions = {
        "setup": s.setup,
        "init": lambda: s.init(a.id, a.input, a.request),
        "requirements": lambda: s.requirements(a.input, a.request),
        "status": s.status,
        "partner": lambda: s.partner(a.input),
        "assess": lambda: s.assess(a.party, a.file, a.input, a.url),
        "shortlist": lambda: s.shortlist(a.kind),
        "inspect": lambda: s.inspect(a.file),
        "quote": lambda: s.quote(a.party, a.file, a.terms, a.offer, a.external_id, a.received_at, a.original),
        "reply": lambda: s.reply(a.party, a.file, a.terms, a.offer, a.external_id, a.received_at, a.original, a.confirm),
        "compare": lambda: s.compare(a.lane),
        "draft": lambda: s.draft(a.party, a.kind, a.text, a.subject, a.allow_amount),
        "drafts": s.drafts,
        "decide": lambda: s.decide(a.kind, a.offer, a.note, a.acknowledge_open_issues),
        "history": s.history,
        "read": lambda: s.read(a.file, a.provider, a.destinations, a.parcels, a.battery, a.owner, a.currency, a.id, a.sheet, a.rows, a.all_rows),
        "rates": lambda: s.rates(a.input, a.json),
        "rate-book": lambda: ratebook.run(s.store, ratebook.read_json(a.input)),
        "demo": lambda: Demo(s, a.assets).run(a.step),
    }
    return actions[a.command]()


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = run(sys.argv[1:] if argv is None else argv)
        if isinstance(result, str):
            print(result)
        else:
            print(dumps(dict({"ok": True}, **result), indent=1))
            if result.get("passed") is False:
                return 1
        return 0
    except TradeError as error:
        print(dumps({"ok": False, "error": dict({"code": error.code, "message": error.message}, **error.details)}, indent=1))
        return error.exit_code
    except OSError as error:
        print(dumps({"ok": False, "error": {"code": "file_problem", "message": "A file could not be read or written: %s" % error}}, indent=1))
        return 2


if __name__ == "__main__":
    sys.exit(main())
