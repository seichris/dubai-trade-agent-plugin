"""Offline replay of the synthetic bike computer shipment."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .actions import Session
from .errors import TradeError
from .store import read_json

PREFIX = "demo-bike-computers"


class Demo:
    def __init__(self, session, assets):
        assets = Path(assets)
        self.session, self.assets = session, assets
        self.shipment = read_json(assets / "shipment.json", "demo shipment")
        self.prepared = read_json(assets / "prepared-terms.json", "demo terms")
        self.sourcing_data = read_json(assets / "sourcing.json", "demo sourcing")
        self.texts = {q["id"]: q for q in self.shipment["quotes"]}
        self.replies = {r["id"]: r for r in self.shipment["replies"] + self.prepared["extra_replies"]}

    def _files(self, **contents):
        """Hand the engine real files, exactly as a user would."""
        folder = Path(self._temp.name)
        paths = {}
        for name, content in contents.items():
            path = folder / (name + (".txt" if isinstance(content, str) else ".json"))
            path.write_text(content if isinstance(content, str) else json.dumps(content, default=str), encoding="utf-8")
            paths[name] = str(path)
        return paths

    def _demo_projects(self):
        found = [p for p in self.session.store.projects() if p == PREFIX or p.startswith(PREFIX + "-")]
        return sorted(found, key=lambda p: int(p[len(PREFIX) + 1:] or 1))

    def _use_latest(self):
        found = self._demo_projects()
        if self.session.project_id is None:
            if not found:
                raise TradeError("no_project", "Start the demo first with --step start.")
            self.session.project_id = found[-1]

    def run(self, step):
        with tempfile.TemporaryDirectory(prefix="trade-demo-") as folder:
            self._temp = type("Folder", (), {"name": folder})
            if step == "all":
                return self.all()
            if step == "rates":
                return self.rates()
            result = getattr(self, step)()
        return dict(result, step=step, project=self.session.project_id, synthetic=True, about=self.prepared["about"])

    def start(self):
        count = len(self._demo_projects())
        project_id = PREFIX if count == 0 else "%s-%d" % (PREFIX, count + 1)
        requirements = dict(self.prepared["requirements"], criteria=self.sourcing_data["criteria"])
        files = self._files(request=self.shipment["request"], requirements=requirements)
        self.session.init(project_id, files["requirements"], files["request"])
        for quote in self.shipment["quotes"]:
            files = self._files(partner={"id": quote["id"], "name": "Forwarder %s" % quote["id"], "kind": "forwarder"}, quote=quote["text"], terms=self.prepared["quotes"][quote["id"]])
            self.session.partner(files["partner"])
            self.session.quote(quote["id"], files["quote"], files["terms"], external_id=quote["id"] + "-quote")
        made = [self.session.draft(q["id"], "follow-up") for q in self.shipment["quotes"]]
        return {"request": self.shipment["request"], "comparison": self.session.compare(), "drafts": [{k: d[k] for k in ("draft", "to", "file", "text", "sent")} for d in made]}

    def _reply(self, reply_id):
        self._use_latest()
        reply = self.replies[reply_id]
        files = self._files(reply=reply["text"], terms=self.prepared["replies"][reply_id])
        return dict(self.session.reply(reply["quote"], files["reply"], files["terms"], external_id=reply_id), reply_text=reply["text"])

    def reply(self):
        return self._reply("B1")

    def repeat(self):
        return self._reply("B1")

    def change(self):
        self._use_latest()
        decision = self.session.decide("select", "B", "Simulated owner decision for the demo")
        return dict(self._reply("B2"), simulated_decision=decision["decision"]["decision"])

    def sourcing(self):
        self._use_latest()
        for supplier in self.sourcing_data["suppliers"]:
            files = self._files(partner={"id": supplier["id"], "name": supplier["name"], "kind": "supplier"}, profile=supplier["profile"], assessments={"assessments": supplier["assessments"]})
            self.session.partner(files["partner"])
            self.session.assess(supplier["id"], files["profile"], files["assessments"])
        shortlist = self.session.shortlist("supplier")
        made = [self.session.draft(c["party"], "rfq") for c in shortlist["candidates"] if c["status"] != "ruled_out"]
        return {"shortlist": shortlist, "drafts": [{k: d[k] for k in ("draft", "to", "file", "text", "sent")} for d in made]}

    def rates(self):
        """Compare several invented providers, countries and weights in one run."""
        return self.session.rates(self.assets / "rates" / "reading.json")

    def all(self):
        """Run every step and check the documented results."""
        checks = []

        def check(what, passed):
            checks.append({"check": what, "passed": bool(passed)})

        def offers(result):
            return {o["offer"]: o for o in result["comparison"]["offers"]}

        first = self.start()
        o = offers(first)
        check("Before B1, offer B is USD 2,100 plus an unknown transfer", o["B"]["known"]["text"] == "USD 2,100" and o["B"]["total"] is None and o["B"]["coverage"]["transfer-1"] == "unpriced")
        check("Before B1, no offer is ready", not first["comparison"]["ready_offers"] and not first["comparison"]["differences"])
        check("Offer A covers only the leg to Dubai", o["A"]["status"] == "partial" and o["A"]["known"]["text"] == "USD 840")
        check("Offer C needs battery acceptance on both legs", o["C"]["total"]["text"] == "USD 2,350" and o["C"]["status"] == "conditional")
        check("Each forwarder has a separate draft and nothing was sent", len({d["file"] for d in first["drafts"]}) == 3 and not any(d["sent"] for d in first["drafts"]))
        second = self.reply()
        o = offers(second)
        check("After B1, offer B is USD 2,420", o["B"]["total"]["text"] == "USD 2,420" and second["comparison"]["ready_offers"] == ["B"])
        gap = second["comparison"]["differences"]
        check("Offer C is USD 70 cheaper only if batteries are accepted", len(gap) == 1 and gap[0]["amount"] == "-70.00" and gap[0]["conditional"])
        third = self.repeat()
        check("B1 a second time changes nothing", third["result"] == "duplicate" and offers(third)["B"]["total"]["text"] == "USD 2,420")
        fifth = self.sourcing()
        # A price change is tried in a throwaway copy, so the demo report keeps the documented result.
        with tempfile.TemporaryDirectory(prefix="trade-demo-change-") as folder:
            other = Demo(Session(folder), self.assets)
            other.run("start")
            other.run("reply")
            fourth = other.run("change")
        check("A later price change updates B and reopens the decision", offers(fourth)["B"]["total"]["text"] == "USD 2,450" and fourth["comparison"]["decision"]["status"] == "needs_renewed_approval")
        check("The supplier shortlist keeps missing evidence visible", [c["status"] for c in fifth["shortlist"]["candidates"]] == ["shortlisted", "to_verify", "ruled_out"])
        return {"step": "all", "project": self.session.project_id, "synthetic": True, "about": self.prepared["about"], "passed": all(c["passed"] for c in checks), "checks": checks,
                "files": third["comparison"]["files"]}
