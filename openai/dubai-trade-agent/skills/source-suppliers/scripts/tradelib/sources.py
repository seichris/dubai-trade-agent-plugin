"""One supplier document with exact line or cell references, and who wrote each line.

A buyer's question or an earlier message by someone unknown never supports a supplier's claim.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import documents
from .errors import TradeError
from .money import find_percents, find_rates, narrow
from .sheets import address, read_csv, read_xlsx, split_address
from .textgrid import text_grids
from .words import is_question

SHEET_TYPES = {".csv", ".tsv", ".xlsx", ".xlsm"}
_FROM = re.compile(r"(?i)^\W*(?:from|发件人|寄件者)\W{0,3}[:：]\s*(?P<who>.+)$")
_WROTE = re.compile(r"(?i)^\W*(?:on\b|在|于|\d{4}[-/年]).{4,200}?(?:\bwrote|写道|寫道)\s*[:：]\s*$")
_HEADER = re.compile(r"(?i)^\W*(?:from|to|cc|date|sent|subject|reply-to|发件人|收件人|抄送|日期|发送时间|主题|寄件者|收件者)\s*[:：]")
_SPEAKER = re.compile(r"(?i)^\W{0,3}(?:(?P<buyer>buyer|customer|client|our question|your question|客户|买家|买方|采购方?|我方提问|客户提问)|(?P<vendor>supplier|vendor|seller|forwarder|our (?:reply|answer)|供应商|货代|卖家|卖方|我司回复|我司))"
                      r"(?:'s)?(?:\s*(?:questions?|repl(?:y|ies)|answers?|response|问题|提问|回复|答复))?\s*\d*\s*[:：]")
_LINES = re.compile(r"(?i)^L(\d+)(?:\s*-\s*L?(\d+))?$")


class Source:
    def __init__(self, source_id, path, provider=None, owner=(), buyer_lines=(), vendor_lines=(), date=None):
        self.id, self.provider, self.path = source_id, provider, Path(path).expanduser()
        self.sheets, self.text, self.authors, self.headers = [], "", [], {}
        suffix = self.path.suffix.lower()
        if suffix in SHEET_TYPES:
            self._load_sheet(suffix)
        else:
            document = documents.read_document(self.path)
            self.text, self.warnings, self.headers = document["text"], document["warnings"], document["headers"]
        self.file_name, self.date = self.path.name, date or self.headers.get("date", "")[:10] or None
        self.is_sheet = bool(self.sheets)
        self.lines = self.text.split("\n")
        self.starts = [0]
        for line in self.lines[:-1]:
            self.starts.append(self.starts[-1] + len(line) + 1)
        if not self.is_sheet:
            self._assign_authors([o.casefold() for o in owner if o], buyer_lines, vendor_lines)
        self.key = documents.content_key(self.text)
        self.spans = [] if self.is_sheet else documents.sentences(self.text)
        self.table_rows, self.table_lines, self.header_lines = set(), {}, set()
        self.grids = [] if self.is_sheet else text_grids(self)
        for grid in self.grids:
            for (row, column), found in sorted(grid.repeats.items()):
                self.warnings = self.warnings + [{"kind": "repeated_cell", "line": address(row, column), "message": "%s stands more than once in table %s: %s. Its row stays open until you know which one is right." % (
                    address(row, column), grid.name, " and ".join("“%s” on line %d" % (text, line) for text, line in found))}]
        self.cited = []  # What the reading quotes: text spans or cells, with the figures it used.

    def _load_sheet(self, suffix):
        if not self.path.is_file():
            raise TradeError("file_not_found", "There is no file at %s." % self.path)
        data = self.path.read_bytes()
        if len(data) > documents.MAX_BYTES * 5:
            raise TradeError("file_too_large", "%s is larger than 10 MB. Save only the relevant sheets." % self.path.name)
        if suffix in (".xlsx", ".xlsm"):
            self.sheets, self.warnings = read_xlsx(data)
        else:
            text, note = documents._decode(data)
            self.warnings = [{"kind": "encoding", "message": note}] if note else []
            self.sheets = read_csv(text.lstrip("\ufeff"), "Sheet1", "\t" if suffix == ".tsv" else None)
        if not any(s.cells for s in self.sheets):
            raise TradeError("empty_document", "%s has no cells with text." % self.path.name)
        rows = []
        for sheet in self.sheets:
            rows += ["%s!%s\t%s" % (sheet.name, address(r, 1), "\t".join(t for _, t in sheet.row(r))) for r in sorted({r for r, _ in sheet.cells})]
        self.text = "\n".join(rows)
        for sheet in self.sheets:
            for (row, column), text in sorted(sheet.cells.items()):
                if len(text) > 8:
                    self.warnings += [dict(w, line="%s!%s" % (sheet.name, address(row, column))) for w in documents.scan(text) if w["kind"] != "link"]

    # -- who wrote what --

    def _assign_authors(self, owner, buyer_lines, vendor_lines):
        """Follow headers, 'wrote:' lines, quote marks and speaker labels. Lines given by hand win."""
        def who(name):
            return "buyer" if any(o in name.casefold() for o in owner) else None

        top = who(self.headers.get("from", "")) or "vendor"
        current, top_seen = top, False
        for number, line in enumerate(self.lines):
            bare = line.strip()
            following = self.lines[number + 1].strip() if number + 1 < len(self.lines) else ""
            header, wrote = _FROM.match(bare), _WROTE.match(bare) or (re.match(r"(?i)^on\b", bare) and re.match(r"(?i)^[^.!?]{0,120}\bwrote:$", following))
            label = _SPEAKER.match(bare.lstrip("> "))
            if label and not header:
                current = "buyer" if label.group("buyer") or any(o in label.group(0).casefold() for o in owner) else "vendor"
                top_seen = True
                self.authors.append(current)
                continue
            if header or wrote:
                name = header.group("who") if header else bare + " " + following
                current = who(name) or ("vendor" if owner or not (top_seen or any(l.strip() for l in self.lines[:number])) else "unknown")
                if not top_seen and not any(l.strip() for l in self.lines[:number]):
                    top = current
            elif bare:
                top_seen = True
            if bare.startswith(">"):
                depth = len(re.match(r"[>\s]+", bare).group(0).replace(" ", ""))
                author = "unknown" if depth > 1 else (current if current != top else "buyer" if owner and top == "vendor" else "unknown")
            elif current != top and any(l.lstrip().startswith(">") for l in self.lines[max(0, number - 12):number]):
                author = top  # An answer typed between the quoted lines.
            else:
                author = current
            self.authors.append(author)
        for lines, author in ((buyer_lines, "buyer"), (vendor_lines, "vendor")):
            for item in lines or []:
                first, last = (item, item) if isinstance(item, int) else item
                for number in range(int(first), int(last) + 1):
                    if 1 <= number <= len(self.authors):
                        self.authors[number - 1] = author

    def author_at(self, start, end):
        lines = range(self.line_at(start), self.line_at(max(start, end - 1)) + 1)
        found = {self.authors[n - 1] for n in lines if self.lines[n - 1].strip()}
        # A question quoted together with its answer belongs to whoever answered.
        return found.pop() if len(found) == 1 else self.authors[lines[-1] - 1] if found else "vendor"

    def line_at(self, position):
        low, high = 0, len(self.starts) - 1
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if self.starts[middle] <= position else (low, middle - 1)
        return low + 1

    # -- evidence --

    def find(self, evidence, what):
        """Resolve a quote, 'L12', 'L12-14' or 'Rates!C5' to a checked reference."""
        line = None
        if isinstance(evidence, dict):
            line, evidence = evidence.get("line"), evidence.get("text") or evidence.get("cell") or ""
        evidence = str(evidence or "").strip()
        if not evidence:
            raise TradeError("evidence_missing", "%s needs evidence: exact wording, a line such as L12, or a cell such as Rates!C5." % what)
        reference = self._find_cell(evidence, what) if self.is_sheet else self._find_text(evidence, what, line)
        if documents.is_instruction(reference["sentence"]):
            raise TradeError("evidence_is_instruction", "%s: that wording is aimed at the assistant, so it cannot support a term." % what, text=reference["sentence"][:300])
        return reference

    def cell(self, sheet, row, column):
        """Reference to one cell. A blank part of a merged cell points to the cell that holds the text."""
        text, (real_row, real_column) = sheet.get(row, column)
        return self._reference("%s!%s" % (sheet.name, address(real_row, real_column)), text, text, "vendor",
                               text.strip() != "" and is_question(text), cell=(sheet.name, real_row, real_column), hidden=sheet.is_hidden(real_row, real_column))

    def grid_cell(self, grid, row, column):
        """Reference to a cell of a table inside the text."""
        _, place = grid.get(row, column)
        if place in grid.spans:
            return dict(self.span(*grid.spans[place]), where=grid.where(*place))
        start = self.starts[grid.line_of.get(row, 1) - 1]
        return self._reference(grid.where(row, column), "", "", "vendor", False, start=start, end=start)

    def _reference(self, where, text, sentence, author, question, **more):
        return dict({"source": self.id, "file": self.file_name, "where": where, "text": text, "sentence": sentence, "author": author, "question": question}, **more)

    def sheet(self, name=None):
        if name:
            match = next((s for s in self.sheets if s.name.casefold() == str(name).casefold()), None)
            if match is None:
                raise TradeError("unknown_sheet", "%s has no sheet called %s." % (self.file_name, name), sheets=[s.name for s in self.sheets])
            return match
        filled = [s for s in self.sheets if s.cells]
        if len(filled) != 1:
            raise TradeError("choose_sheet", "%s has several sheets. Write the sheet name, as in %s!A1." % (self.file_name, filled[0].name), sheets=[s.name for s in filled])
        return filled[0]

    def _find_cell(self, evidence, what):
        name, _, place = evidence.rpartition("!")
        spot = split_address(place)
        if spot:
            reference = self.cell(self.sheet(name.strip("'") or None), *spot)
            if not reference["text"]:
                raise TradeError("evidence_not_found", "%s: cell %s of %s is empty." % (what, evidence, self.id))
            return reference
        needle = documents._fold(evidence)[0].strip()
        matches = [(s, r, c) for s in self.sheets for (r, c), text in sorted(s.cells.items()) if needle in documents._fold(text)[0]]
        if not matches:
            raise TradeError("evidence_not_found", "%s: no cell of %s contains this wording." % (what, self.id), excerpt=evidence[:200])
        exact = [m for m in matches if documents._fold(m[0].cells[(m[1], m[2])])[0].strip() == needle]
        return self.cell(*(exact or matches)[0])

    def _find_text(self, evidence, what, line):
        name, _, place = evidence.rpartition("!")
        spot = split_address(place)
        labelled = [g for g in self.grids if g.labelled and (not name or g.name.casefold() == name.strip("'").casefold())]
        if spot and labelled and (name or not _LINES.match(evidence)):  # L12 always means line 12.
            holders = [g for g in labelled if g.get(*spot)[0]]
            if len(holders) != 1:
                raise TradeError("evidence_not_found" if not holders else "choose_sheet", "%s: cell %s of %s %s." % (what, evidence, self.id, "is empty" if not holders else "exists in several tables. Write the table name first"))
            return self.grid_cell(holders[0], *spot)
        whole = _LINES.match(evidence)
        if whole:
            first, last = int(whole.group(1)), int(whole.group(2) or whole.group(1))
            if not 1 <= first <= last <= len(self.lines) or not "".join(self.lines[first - 1:last]).strip():
                raise TradeError("evidence_not_found", "%s: %s has no text at %s." % (what, self.id, evidence))
            start, end = self.starts[first - 1], self.starts[last - 1] + len(self.lines[last - 1])
            if end - start > 1200:
                raise TradeError("evidence_too_long", "%s: %s is long. Quote only the wording that supports it." % (what, evidence))
            return self.span(start, end)
        if spot and self.grids and not labelled:
            raise TradeError("evidence_not_found", "%s: a pasted table has no cell names. Quote the line, such as L%d." % (what, spot[0]))
        if len(evidence) > documents.MAX_EXCERPT:
            raise TradeError("evidence_too_long", "%s: quote only the sentence that supports it." % what)
        folded, origin = documents._fold(self.text)
        needle = documents._fold(evidence)[0].strip()
        found, position = [], folded.find(needle)
        while needle and position >= 0:
            found.append(self.span(origin[position], origin[position + len(needle) - 1] + 1))
            position = folded.find(needle, position + 1)
        if line:
            found = [f for f in found if self.line_at(f["start"]) == int(line)]
        if not found:
            raise TradeError("evidence_not_found", "%s: %s does not contain this wording." % (what, self.id), excerpt=evidence[:200])
        return min(found, key=lambda f: (f["author"] != "vendor", f["question"], f["start"]))

    def span(self, start, end):
        around = [(a, b) for a, b in self.spans if a < end and start < b] or [(start, end)]
        first, last = self.line_at(start), self.line_at(max(start, end - 1))
        final = self.text[around[-1][0]:around[-1][1]]
        clauses = [c for c in re.split(r"[，,;；]", final) if c.strip()]
        asks = narrow(final).strip().endswith("?") or all(is_question(c) for c in clauses)
        return self._reference("line %d" % first if first == last else "lines %d to %d" % (first, last), self.text[start:end].strip(), self.text[around[0][0]:around[-1][1]].strip(),
                               self.author_at(start, end), asks, start=start, end=end)

    def claim(self, evidence, what):
        """Evidence that has to be the supplier's own statement."""
        reference = self.find(evidence, what)
        if reference["author"] == "buyer":
            raise TradeError("buyer_wording", "%s: %s is the buyer's own wording, not the supplier's answer." % (what, reference["where"]), excerpt=reference["text"][:200])
        if reference["author"] == "unknown":
            raise TradeError("earlier_message", "%s: %s is in an earlier message and it is not clear who wrote it. Check the thread, then list those lines under vendor_lines or buyer_lines." % (what, reference["where"]), excerpt=reference["text"][:200])
        if reference["question"]:
            raise TradeError("question_not_claim", "%s: %s asks a question. It does not state a term." % (what, reference["where"]), excerpt=reference["text"][:200])
        return reference

    @staticmethod
    def is_mail_header(reference):
        return "cell" not in reference and bool(_HEADER.match(reference["text"]))

    # -- what is still unread --

    def cite(self, reference, values=(), all_figures=False):
        self.cited.append({"cell": reference.get("cell"), "start": reference.get("start"), "end": reference.get("end"), "values": set(values), "all": all_figures})

    def is_cited(self, start, end):
        return any(c["start"] is not None and c["start"] < end and start < c["end"] for c in self.cited)

    def is_cell_cited(self, cell):
        return any(c["cell"] == cell for c in self.cited)

    def statements(self):
        """Supplier sentences, or cells, that are not questions: (reference, position)."""
        if self.is_sheet:
            for sheet in self.sheets:
                for row, column in sorted(sheet.cells):
                    reference = self.cell(sheet, row, column)
                    if not reference["question"]:
                        yield reference
        else:
            for start, end in self.spans:
                reference = self.span(start, end)
                if reference["author"] == "vendor" and not reference["question"] and reference["text"]:
                    yield reference

    def buyer_questions(self):
        if not self.is_sheet:
            for start, end in self.spans:
                reference = self.span(start, end)
                if reference["author"] == "buyer" and reference["question"]:
                    yield reference

    def figures(self, reference):
        """Prices, rates and percentages in a reference that a reader has to account for."""
        base = reference.get("start") or 0
        found = []
        for item in [r for r in find_rates(reference["text"]) if r["currencies"]] + find_percents(reference["text"]):
            found.append({"text": item["text"], "values": item["values"], "start": base + item["start"], "end": base + item["end"], "reference": reference})
        return found

    def is_used(self, figure):
        for cited in self.cited:
            same = cited["cell"] == figure["reference"].get("cell") if self.is_sheet else cited["start"] < figure["end"] and figure["start"] < cited["end"]
            if same and (cited["all"] or cited["values"] & figure["values"]):
                return True
        return False
