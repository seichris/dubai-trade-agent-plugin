"""Read CSV, TSV and XLSX rate sheets into cells, using the standard library only.

Every cell keeps its address, so a figure can be traced back to 'Rates!C5'.
Formulas are not run: the value saved in the file is used.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime, timedelta
from decimal import Decimal
from xml.etree import ElementTree

from .errors import TradeError

MAX_UNPACKED = 40_000_000
MAX_CELLS = 200_000
_ADDRESS = re.compile(r"\$?([A-Z]{1,3})\$?(\d{1,7})")


def column_number(letters):
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - 64
    return number


def column_letters(number):
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def address(row, column):
    return "%s%d" % (column_letters(column), row)


def split_address(text):
    match = _ADDRESS.fullmatch(str(text).strip().upper())
    return (int(match.group(2)), column_number(match.group(1))) if match else None


class Sheet:
    def __init__(self, name):
        self.name, self.cells, self.merged, self.hidden_rows, self.hidden_columns, self.hidden = name, {}, {}, set(), set(), False

    def put(self, row, column, text):
        if text != "":
            self.cells[(row, column)] = text

    def get(self, row, column):
        """Cell text and the address it really stands in, following merged cells."""
        row, column = self.merged.get((row, column), (row, column))
        return self.cells.get((row, column), ""), (row, column)

    @property
    def last_row(self):
        return max((r for r, _ in self.cells), default=0)

    @property
    def last_column(self):
        return max((c for _, c in self.cells), default=0)

    def row(self, number):
        return [(column, self.cells[(number, column)]) for column in range(1, self.last_column + 1) if (number, column) in self.cells]

    def is_hidden(self, row, column):
        return self.hidden or row in self.hidden_rows or column in self.hidden_columns


def read_csv(text, name="Sheet1", delimiter=None):
    sample = "\n".join(text.splitlines()[:20])
    if delimiter is None:
        counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
        delimiter = max(counts, key=counts.get)
        if not counts[delimiter]:
            delimiter = ","
    sheet = Sheet(name)
    for number, values in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), 1):
        for column, value in enumerate(values, 1):
            sheet.put(number, column, " ".join(value.split()))
        if len(sheet.cells) > MAX_CELLS:
            raise TradeError("file_too_large", "The sheet has more than %d cells. Keep only the relevant part." % MAX_CELLS)
    return [sheet]


# --- XLSX -------------------------------------------------------------------

def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _children(element, name):
    return [c for c in element if _tag(c) == name]


def _attribute(element, name):
    return next((v for k, v in element.attrib.items() if k.rsplit("}", 1)[-1] == name), None)


def _text(element):
    """Text of a shared or inline string, without pronunciation guides."""
    parts = []
    for child in element:
        if _tag(child) == "t":
            parts.append(child.text or "")
        elif _tag(child) == "r":
            parts += [t.text or "" for t in _children(child, "t")]
    return " ".join("".join(parts).split())


def _clean(raw):
    """0.28999999999999998 in the file is 0.29 on screen."""
    number = Decimal(format(float(raw), ".15g"))
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _formatted(raw, code, base_1904):
    """Show the unit, currency or percent sign that lives in the number format."""
    code = (code or "General").split(";")[0]
    literal = re.sub(r'"([^"]*)"|\\(.)', lambda m: "", code)
    if re.search(r"(?i)[ymdhs]", re.sub(r"\[[^\]]*\]|(?i:general)", "", literal)) and not re.search(r"[#0]", literal):
        day = datetime(1904, 1, 1) if base_1904 else datetime(1899, 12, 30)
        try:
            return (day + timedelta(days=float(raw))).strftime("%Y-%m-%d")
        except (OverflowError, ValueError):
            return raw
    number = _clean(raw)
    if "%" in literal:
        return format((Decimal(number) * 100).normalize(), "f") + "%"
    code = re.sub(r"\[\$([^\]-]*)(?:-[^\]]*)?\]", lambda m: '"%s"' % m.group(1), code)
    code = re.sub(r"\[[^\]]*\]|_.|\*.", "", code)
    body = re.search(r"[#0?][#0?,.\s]*", code)
    if not body:
        return number

    def words(part):
        return "".join(m.group(1) if m.group(1) is not None else m.group(2) or m.group(3) for m in re.finditer(r'"([^"]*)"|\\(.)|([$€£¥￥])', part)).strip()

    return (words(code[:body.start()]) + number + words(code[body.end():])).strip()


def read_xlsx(data):
    """Return (sheets, warnings)."""
    try:
        bundle = zipfile.ZipFile(io.BytesIO(data))
        names = set(bundle.namelist())
        if sum(i.file_size for i in bundle.infolist()) > MAX_UNPACKED:
            raise TradeError("file_too_large", "The workbook is too large. Save only the relevant sheets.")
        if "xl/workbook.xml" not in names:
            raise TradeError("needs_text", "This is not an Excel workbook (.xlsx). Export the sheet as CSV.")

        def load(name):
            raw = bundle.read(name)
            if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                raise TradeError("needs_text", "The workbook contains unusual markup and was not opened. Export the sheet as CSV.")
            return ElementTree.fromstring(raw)

        book = load("xl/workbook.xml")
        links = {r.get("Id"): r.get("Target", "") for r in load("xl/_rels/workbook.xml.rels")} if "xl/_rels/workbook.xml.rels" in names else {}
        strings = [_text(s) for s in _children(load("xl/sharedStrings.xml"), "si")] if "xl/sharedStrings.xml" in names else []
        codes = _number_formats(load("xl/styles.xml")) if "xl/styles.xml" in names else []
        properties = next((e for e in book if _tag(e) == "workbookPr"), None)
        base_1904 = properties is not None and properties.get("date1904") in ("1", "true")
        sheets, warnings = [], []
        for entry in next((e for e in book if _tag(e) == "sheets"), []):
            target = links.get(_attribute(entry, "id"), "").lstrip("/")
            path = target if target.startswith("xl/") else "xl/" + target
            if path not in names:
                continue
            sheet = Sheet(entry.get("name", "Sheet"))
            sheet.hidden = entry.get("state") in ("hidden", "veryHidden")
            uncached = _fill(sheet, load(path), strings, codes, base_1904)
            if uncached:
                warnings.append({"kind": "formula", "message": "%s: %d formula cells have no saved result, such as %s. Open the file in Excel, save it and export it again." % (sheet.name, len(uncached), uncached[0])})
            if sum(len(s.cells) for s in sheets) + len(sheet.cells) > MAX_CELLS:
                raise TradeError("file_too_large", "The workbook has more than %d cells. Keep only the relevant sheets." % MAX_CELLS)
            if sheet.hidden and sheet.cells:
                warnings.append({"kind": "hidden_cells", "message": "Sheet %s is hidden in the workbook. Ask the sender whether it still applies." % sheet.name})
            elif any(sheet.is_hidden(r, c) for r, c in sheet.cells):
                warnings.append({"kind": "hidden_cells", "message": "Sheet %s has hidden rows or columns. They are marked as hidden." % sheet.name})
            sheets.append(sheet)
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError, NotImplementedError, RuntimeError) as error:
        raise TradeError("needs_text", "The workbook could not be read (%s). Export the sheet as CSV." % type(error).__name__)
    if any(n.startswith("xl/comments") or n.startswith("xl/threadedComments") for n in names):
        warnings.append({"kind": "not_read", "message": "The workbook has cell comments, which were not read. Copy any that matter into a text file."})
    if any(n.startswith("xl/media/") for n in names):
        warnings.append({"kind": "not_read", "message": "The workbook has pictures, which were not read."})
    return sheets, warnings


def _number_formats(styles):
    custom = {}
    for group in _children(styles, "numFmts"):
        custom.update({f.get("numFmtId"): f.get("formatCode", "") for f in group})
    built_in = {"9": "0%", "10": "0.00%", **{str(n): "yyyy-mm-dd" for n in (14, 15, 16, 17, 22)}}
    return [custom.get(x.get("numFmtId"), built_in.get(x.get("numFmtId"), "General")) for group in _children(styles, "cellXfs") for x in group]


def _fill(sheet, root, strings, codes, base_1904):
    uncached = []
    for part in root:
        name = _tag(part)
        if name == "cols":
            for column in part:
                if column.get("hidden") in ("1", "true"):
                    sheet.hidden_columns.update(range(int(column.get("min")), min(int(column.get("max")), 1000) + 1))
        elif name == "sheetData":
            previous_row = 0
            for row in part:
                number = int(row.get("r") or previous_row + 1)
                previous_row, previous_column = number, 0
                if row.get("hidden") in ("1", "true"):
                    sheet.hidden_rows.add(number)
                for cell in row:
                    place = split_address(cell.get("r") or "")
                    column = place[1] if place else previous_column + 1
                    previous_column = column
                    value = next(iter(_children(cell, "v")), None)
                    kind = cell.get("t", "n")
                    raw = value.text if value is not None and value.text is not None else ""
                    if kind == "inlineStr":
                        text = " ".join(_text(i) for i in _children(cell, "is"))
                    elif kind == "s":
                        text = strings[int(raw)] if raw else ""
                    elif kind == "b":
                        text = "TRUE" if raw == "1" else "FALSE"
                    elif kind in ("str", "e"):
                        text = " ".join(raw.split())
                    else:
                        style = int(cell.get("s") or 0)
                        text = _formatted(raw, codes[style] if style < len(codes) else None, base_1904) if raw else ""
                    if not text and _children(cell, "f"):
                        uncached.append(address(number, column))
                    sheet.put(number, column, text)
        elif name == "mergeCells":
            for merge in part:
                first, _, last = (merge.get("ref") or "").partition(":")
                a, b = split_address(first), split_address(last)
                if a and b and (b[0] - a[0] + 1) * (b[1] - a[1] + 1) <= 20_000:
                    for row in range(a[0], b[0] + 1):
                        for column in range(a[1], b[1] + 1):
                            sheet.merged[(row, column)] = a
    return uncached
