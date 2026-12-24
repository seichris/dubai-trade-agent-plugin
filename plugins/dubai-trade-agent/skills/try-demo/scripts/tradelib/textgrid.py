"""Tables inside plain text, read as rows and columns.

Two layouts are understood: lines with separated columns, and spreadsheet exports
where every value carries its cell, such as "A5 France | C5 38.00 | D5 15.00".
"""

from __future__ import annotations

import re

from .sheets import Sheet, address, column_number

_LABEL = re.compile(r"(?:^|(?<=[|\t;,；，])|(?<=  ))[ \u3000]*(?:(?P<sheet>'[^'!|\t]{1,40}'|[^\s!|\t;,]{1,40})!)?\$?(?P<column>[A-Z]{1,3})\$?(?P<row>[1-9]\d{0,5})(?:\s*[:：=]\s*|\s+|$)")
_NAME = re.compile(r"(?i)^\W*(?:sheet|tab|worksheet|工作表|表)\s*(?:name)?\s*[:：]?\s*['\"“]?(?P<name>[^'\"”|]{1,40}?)['\"”]?\W*$|^\s*(?:\[|=+\s*|#+\s*)(?P<other>[^\]=#|]{1,40}?)\s*(?:\]|=+)?\s*$")
_RULE = re.compile(r"^[\s|:+=\-–—_]+$")


class TextGrid(Sheet):
    """Cells that remember where they stand in the text."""

    def __init__(self, name, labelled):
        super().__init__(name)
        self.labelled, self.spans, self.line_of, self.repeats = labelled, {}, {}, {}

    def add(self, row, column, text, start, line):
        lead = len(text) - len(text.lstrip())
        body = text.strip()
        if body and (row, column) in self.cells:
            # The same cell twice in one table. Keep the first and say so: neither may win silently.
            if self.cells[(row, column)] != body:
                self.repeats.setdefault((row, column), [(self.cells[(row, column)], self.line_of[row])]).append((body, line))
        elif body:
            self.put(row, column, body)
            self.spans[(row, column)] = (start + lead, start + lead + len(body))
        self.line_of.setdefault(row, line)

    def where(self, row, column):
        line = self.line_of.get(row, row)
        return "%s%s (line %d)" % ("" if self.name == "cells" else self.name + "!", address(row, column), line) if self.labelled else "line %d" % line


def _labels(line):
    found = list(_LABEL.finditer(line))
    if not found or line[:found[0].start()].strip(" >|"):
        return []
    return found if len({m.group("row") for m in found}) == 1 and len({m.group("column") for m in found}) == len(found) else []


def text_grids(source):
    """Every table layout found in a text source. Only the supplier's own lines count."""
    lines = [(n, line) for n, line in enumerate(source.lines, 1) if source.authors[n - 1] == "vendor" and line.strip()]
    labelled = {n: _labels(line) for n, line in lines}
    labelled = {n: marks for n, marks in labelled.items() if marks}
    several = sum(len(marks) > 1 for marks in labelled.values())
    columns, rows = {m.group("column") for marks in labelled.values() for m in marks}, [marks[0].group("row") for marks in labelled.values()]
    if not (len(columns) > 1 and (several >= 2 or (several and len(labelled) >= 3) or len(rows) - len(set(rows)) >= 2)):
        labelled = {}
    grids, name, current = [], "cells", {}
    for position, (number, line) in enumerate(lines):
        marks = labelled.get(number)
        if not marks:
            title = _NAME.match(line)
            if title and position + 1 < len(lines) and lines[position + 1][0] in labelled:
                name = (title.group("name") or title.group("other")).strip()
            elif grids and position + 1 < len(lines) and 0 < len(line.strip()) <= 48 and not re.search(r"[|。!?！？]", line):
                # Selected ranges may start well below row 1. Require a separate heading,
                # a backwards jump and several repeated addresses, never a single duplicate.
                following = labelled.get(lines[position + 1][0], [])
                previous = current.get(name)
                if previous and len(following) >= 2 and int(following[0].group("row")) < previous.last_row:
                    repeated = sum((int(m.group("row")), column_number(m.group("column"))) in previous.cells for m in following)
                    if repeated >= 2:
                        name = line.strip()
            continue
        for index, mark in enumerate(marks):
            own, row, column = (mark.group("sheet") or name).strip("'"), int(mark.group("row")), column_number(mark.group("column"))
            end = marks[index + 1].start() if index + 1 < len(marks) else len(line)
            text = line[mark.end():end].rstrip(" \t|;,；，\u3000")
            grid = current.get(own)
            # A second A1, or the first row coming round again, starts the next sheet of the export.
            if grid is None or (index == 0 and grid.cells and row <= min(r for r, _ in grid.cells) and ((row, column) == (1, 1) or (row, column) in grid.cells)):
                heading = text.strip() if (row, column) == (1, 1) and len(marks) == 1 and own == "cells" and 0 < len(text.strip()) <= 40 and "!" not in text else own
                taken = [g.name.casefold() for g in grids]
                label = next(n for n in [heading] + ["%s (%d)" % (heading, k) for k in range(2, len(grids) + 3)] if n.casefold() not in taken)
                grid = current[own] = TextGrid(label, True)
                grids.append(grid)
            grid.add(row, column, text, source.starts[number - 1] + mark.end(), number)
    plain = TextGrid("text", False)
    for number, line in lines:
        if number in labelled or _RULE.match(line):
            continue
        splitter = r"\t" if "\t" in line else r"\|" if line.count("|") >= 2 else r" {2,}|\u3000+" if len(re.findall(r"\S(?: {2,}|\u3000+)(?=\S)", line)) >= 2 else None
        if splitter is None:
            continue
        offset, column = 0, 0 if splitter == r"\|" and line.lstrip().startswith("|") else 1
        for part in re.split("(%s)" % splitter, line):
            if re.fullmatch(splitter, part):
                column += 1
            elif part.strip():
                plain.add(number, column, part, source.starts[number - 1] + offset, number)
            offset += len(part)
    return grids + ([plain] if plain.cells else [])
