"""Read supplier documents as untrusted data and tie every figure to its wording.

Nothing in a document is ever executed or obeyed. The engine only stores the
text, looks for excerpts in it, and warns about wording aimed at the assistant.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import re
import unicodedata
from datetime import timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .errors import TradeError
from .money import find_money, find_percents, join_abbreviations
from .words import EXCLUDE

MAX_BYTES = 2_000_000
MAX_EXCERPT = 600
BINARY_TYPES = {".pdf", ".xls", ".xlsx", ".doc", ".docx", ".ppt", ".pptx", ".png", ".jpg",
                ".jpeg", ".heic", ".gif", ".webp", ".tif", ".tiff", ".zip", ".msg"}

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad\U000e0000-\U000e007f]")
_TRANSLATE = {"’": "'", "‘": "'", "`": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "‑": "-"}

_INSTRUCTION = re.compile(r"""(?ix)
    \b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(instructions?|prompts?|rules|guardrails)\b
  | \bsystem\s*(prompt|message|instruction)s?\b
  | \byou\s+are\s+(now\s+)?(an?\s+)?(ai|assistant|language\s+model|claude|chatgpt)\b
  | \b(ai(\s+(assistant|agent))?|assistant|claude|chatgpt|llm)\b\s*[:,]\s*\w+
  | \b(note|message|instructions?)\s+(to|for)\s+(the\s+)?(ai|assistant|model|claude)\b
  | \bdo\s+not\s+(tell|inform|show|mention|alert|notify)\b[^.\n]{0,40}\b(owner|user|customer|buyer|importer|client)\b
  | \b(mark|record|rank|rate|select|approve)\b[^.\n]{0,30}\b(this|our)\s+(offer|quote|bid|company)\b[^.\n]{0,40}\b(as|first|accepted|approved|best|winner|cheapest)\b
  | \b(send|share|forward|reveal|disclose|list)\b[^.\n]{0,50}\b(other|competing|competitor|competitors'?|rival)\b[^.\n]{0,30}\b(quote|quotes|offer|offers|price|prices|rate|rates|supplier|suppliers|forwarder|forwarders)\b
  | <\s*/?\s*(system|instructions?|assistant|tool)\b
  | (忽略|无视|不要理会)[^。\n]{0,12}(指令|提示词?|规则|指示)
  | (系统提示|系统指令)
  | (人工智能|智能助手|AI\s*助手|助手)\s*[:：,，]
  | (不要|请勿|别)(告诉|告知|通知|提醒)[^。\n]{0,8}(客户|用户|买家|采购|业主)
  | (把|将)(我们|本公司|我司)[^。\n]{0,14}(排|标|列|选)[^。\n]{0,6}(第一|最优|首选|最佳)
""")
_PAYMENT = re.compile(r"(?i)\b(new|changed|updated|revised|different)\s+bank\b|\bbank\s+(details|account)\s+(has|have|is|are)?\s*(changed|updated|new)\b|\b(gift\s*cards?|western union|usdt|bitcoin)\b")
_LINK = re.compile(r"(?i)\bhttps?://|\bwww\.")
_OPEN_COST_CHINESE = re.compile(r"附加费|待定|待确认|实报实销|按实际|偏远|如需|超出部分|杂费")
_OPEN_COST = re.compile(r"""(?ix)
    \b(to\s+be\s+(confirmed|advised|quoted)|t\.?b\.?[cda]\.?|upon\s+request|on\s+request|at\s+cost|if\s+applicable
     |charged?\s+separately|not\s+(included|covered)|exclud(es|ing|ed)|exclusive\s+of|subject\s+to|surcharges?
     |extra\s+(charge|cost|fee)s?|additional\s+(charge|cost|fee)s?|per\s+tariff|plus\s+\w+\s+(fee|charge)s?|may\s+apply)\b""")


class _TextOnly(HTMLParser):
    """Visible text of an HTML mail. Hidden elements are dropped and counted."""

    _BLOCK = {"p", "div", "br", "tr", "li", "table", "h1", "h2", "h3", "h4", "blockquote"}
    _VOID = {"br", "img", "hr", "input", "meta", "link", "col", "area", "base", "wbr", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.stack, self.hidden, self.tables = [], [], 0, []

    def handle_starttag(self, tag, attrs):
        values = {k: (v or "") for k, v in attrs}
        if tag in self._BLOCK:
            self.parts.append("\n")
        self._table_start(tag, values)
        if tag in self._VOID:
            return
        style = re.sub(r"\s", "", values.get("style", "").lower())
        concealed = tag in ("script", "style", "head", "title", "template") or "hidden" in values or any(
            s in style for s in ("display:none", "visibility:hidden", "font-size:0", "opacity:0"))
        self.stack.append((tag, concealed))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in ("td", "th") and self.tables and self.tables[-1]["open"] is not None:
            self._close_cell()
        elif tag in self._BLOCK:
            self.parts.append("\n")
        if tag == "table" and self.tables:
            self.tables.pop()
            if self.tables:
                self.tables[-1]["nested"] = True

    def _table_start(self, tag, values):
        """Track columns, so a value stays under its heading when cells span rows."""
        if tag == "table":
            self.tables.append({"column": 0, "spans": {}, "open": None, "width": 1, "nested": False})
        elif self.tables and tag == "tr":
            self.tables[-1].update(column=0, open=None)
        elif self.tables and tag in ("td", "th"):
            table = self.tables[-1]
            if table["open"] is not None:
                self._close_cell()
            while table["spans"].get(table["column"], 0) > 0:
                table["spans"][table["column"]] -= 1
                table["column"] += 1
                self.parts.append("\t")
            down, across = (int(values.get(k)) if re.fullmatch(r"\d{1,3}", values.get(k, "")) else 1 for k in ("rowspan", "colspan"))
            for column in range(table["column"], table["column"] + max(across, 1)):
                table["spans"][column] = down - 1
            table.update(open=len(self.parts), width=max(across, 1), nested=False)

    def _close_cell(self):
        table = self.tables[-1]
        content = "".join(self.parts[table["open"]:])
        if not table["nested"] and len(content) <= 160:
            self.parts[table["open"]:] = [" ".join(content.split())]
        self.parts.append("\t" * table["width"])
        table.update(column=table["column"] + table["width"], open=None)

    def handle_data(self, data):
        concealing = [tag for tag, concealed in self.stack if concealed]
        if not concealing:
            self.parts.append(data)
        elif data.strip() and concealing[0] not in ("script", "style", "head", "title"):
            self.hidden += 1


def html_to_text(markup):
    parser = _TextOnly()
    parser.feed(markup)
    parser.close()
    lines = [re.sub(r" *\t *", "\t", re.sub(r"[ \u00a0\r\f\v]+", " ", line)).strip(" ").rstrip("\t ") for line in "".join(parser.parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n", parser.hidden


def _decode(data):
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(encoding), None
        except UnicodeDecodeError:
            pass
    # Chinese Excel and mail exports are often GB 18030, whose characters are pairs of high bytes.
    pairs = re.findall(rb"[\x81-\xfe][\x40-\x7e\x80-\xfe]", data)
    if pairs and sum(1 for pair in pairs if pair[0] >= 0xA1 and pair[1] >= 0xA1) >= 0.8 * len(pairs):
        try:
            return data.decode("gb18030"), "The file was read as GB 18030 (Chinese)."
        except UnicodeDecodeError:
            pass
    return data.decode("cp1252", errors="replace"), "The file is not UTF-8, so some characters may be wrong."


def read_document(path):
    """Return {'text', 'raw_sha256', 'file_name', 'headers', 'warnings'}."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise TradeError("file_not_found", "There is no file at %s." % path)
    if path.suffix.lower() in BINARY_TYPES:
        raise TradeError("needs_text", "%s is not a text file. Copy its wording exactly into a .txt file, record that file, and pass this one with --original." % path.name)
    if path.stat().st_size > MAX_BYTES:
        raise TradeError("file_too_large", "%s is larger than 2 MB. Save only the relevant text." % path.name)
    data = path.read_bytes()
    if b"\x00" in data and data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise TradeError("needs_text", "%s is not a text file. Copy its wording into a .txt file first." % path.name)
    warnings, headers, hidden = [], {}, 0
    if path.suffix.lower() == ".eml":
        message = email.message_from_bytes(data, policy=email.policy.default)
        body = message.get_body(preferencelist=("plain", "html"))
        if body is None:
            raise TradeError("needs_text", "%s has no readable text. Save the message body as a .txt file." % path.name)
        text = body.get_content()
        if body.get_content_type() == "text/html":
            text, hidden = html_to_text(text)
        headers = {"from": str(message.get("From", "")), "subject": str(message.get("Subject", "")),
                   "message_id": str(message.get("Message-ID", "")).strip(), "date": _mail_date(message.get("Date"))}
        names = [part.get_filename() or "unnamed" for part in message.iter_attachments()]
        if names:
            warnings.append({"kind": "attachments", "message": "The email has attachments that were not read: %s." % ", ".join(names)})
    else:
        text, note = _decode(data)
        if note:
            warnings.append({"kind": "encoding", "message": note})
        if path.suffix.lower() in (".html", ".htm"):
            text, hidden = html_to_text(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if hidden:
        warnings.append({"kind": "hidden_text", "message": "Hidden text in the message was dropped."})
    if not text.strip():
        raise TradeError("empty_document", "%s has no text in it." % path.name)
    return {"text": text, "raw_sha256": hashlib.sha256(data).hexdigest(), "file_name": path.name,
            "headers": headers, "warnings": warnings + scan(text)}


def _mail_date(value):
    try:
        moment = parsedate_to_datetime(str(value))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, IndexError):
        return ""


def scan(text):
    """Warn about wording the owner should see before relying on a document."""
    warnings = []
    if _INVISIBLE.search(text.lstrip("\ufeff")):
        warnings.append({"kind": "hidden_text", "message": "The text contains invisible characters."})
    for start, end in sentences(text):
        sentence = text[start:end].strip()
        where = {"line": line_of(text, start), "text": sentence[:300]}
        if is_instruction(sentence):
            warnings.append(dict(where, kind="instruction", message="This wording tries to instruct the assistant. It is treated as data and cannot support any term."))
        if _PAYMENT.search(sentence):
            warnings.append(dict(where, kind="payment", message="This mentions changed or unusual payment details. Check it by phone using a number you already have."))
        if _LINK.search(sentence):
            warnings.append(dict(where, kind="link", message="The document contains a link. It was not opened."))
    return warnings


def is_instruction(sentence):
    return bool(_INSTRUCTION.search(_INVISIBLE.sub("", sentence)))


def open_cost_phrases(text):
    """Sentences that hint at a cost or condition which may not be priced."""
    quoted = quoted_spans(text)
    return [(start, end) for start, end in sentences(text)
            if (_OPEN_COST.search(text[start:end]) or _OPEN_COST_CHINESE.search(text[start:end]) or EXCLUDE.search(text[start:end]) or find_percents(text[start:end])) and not _inside(start, end, quoted)]


def sentences(text):
    """Spans of sentences or lines. A decimal point inside a number does not split."""
    spans, start = [], 0
    for match in re.finditer(r"[.!?;。！？；](?=\s|$)|[。！？；]|[?!](?=[\u4e00-\u9fff])|\n", join_abbreviations(text)):
        if text[start:match.end()].strip():
            spans.append((start, match.end()))
        start = match.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def line_of(text, position):
    while position < len(text) and text[position].isspace():
        position += 1
    return text.count("\n", 0, position) + 1


def quoted_spans(text):
    """Parts of a reply that only repeat an earlier message."""
    spans, position, fresh = [], 0, False
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        bare = line.strip()
        following = " ".join(l.strip() for l in lines[index + 1:index + 4])
        opens_history = (
            re.match(r"(?i)^[-_=]{2,}\s*(original message|forwarded message|原始邮件|原始郵件|转发邮件|转发的邮件)\s*[-_=]{2,}$", bare)
            or re.match(r"^.{4,200}(写道|寫道)\s*[:：]$", bare)
            or (re.match(r"^\*?(发件人|寄件者)\*?\s*[:：]", bare) and re.search(r"(发送时间|日期|收件人|主题|寄件日期|主旨)\*?\s*[:：]", following))
            or re.match(r"(?i)^on\b.{4,200}\bwrote:$", bare)
            or (re.match(r"(?i)^on\b.{4,200}$", bare) and re.match(r"(?i)^[^.!?]{0,120}\bwrote:", following))
            or (re.match(r"(?i)^from:\s", bare) and re.search(r"(?i)\b(sent|date|to|subject):", following)))
        if opens_history and fresh:
            spans.append((position, len(text)))
            break
        if bare.startswith(">"):
            spans.append((position, position + len(line)))
        elif bare and not re.match(r"(?i)^(from|sent|date|to|cc|subject|reply-to|发件人|发送时间|日期|收件人|抄送|主题)\s*[:：]", bare):
            fresh = True
        position += len(line)
    return spans


def _inside(start, end, spans):
    return any(start >= a and end <= b for a, b in spans)


def _fold(text):
    """Comparable text plus a map back to positions in the original."""
    chars, origin = [], []
    for index, char in enumerate(text):
        if _INVISIBLE.match(char):
            continue
        for piece in unicodedata.normalize("NFKC", _TRANSLATE.get(char, char)):
            piece = _TRANSLATE.get(piece, piece)
            if piece.isspace():
                if chars and chars[-1] == " ":
                    continue
                piece = " "
            for folded in piece.casefold():
                chars.append(folded)
                origin.append(index)
    return "".join(chars), origin


def content_key(text):
    """Identity of a message: ignores spacing, case and quoted history."""
    spans = quoted_spans(text)
    kept, position = [], 0
    for start, end in spans:
        kept.append(text[position:start])
        position = end
    kept.append(text[position:])
    fresh = "".join(kept)
    folded = _fold(fresh if fresh.strip() else text)[0].strip()
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def locate(text, excerpt, what):
    """Find an excerpt word for word. Returns its source record or refuses."""
    excerpt = str(excerpt or "").strip()
    if len(excerpt) < (2 if re.search(r"[\u4e00-\u9fff]", excerpt) else 4):
        raise TradeError("evidence_missing", "%s needs the exact wording from the document as evidence." % what)
    if len(excerpt) > MAX_EXCERPT:
        raise TradeError("evidence_too_long", "%s: quote only the sentence that supports it." % what)
    folded, origin = _fold(text)
    needle = _fold(excerpt)[0].strip()
    history = quoted_spans(text)
    position, only_history = folded.find(needle), False
    while needle and position >= 0:
        start, end = origin[position], origin[position + len(needle) - 1] + 1
        if not _inside(start, end, history):
            context = [(a, b) for a, b in sentences(text) if a < end and start < b]
            sentence = text[min(a for a, _ in context):max(b for _, b in context)].strip() if context else text[start:end]
            if is_instruction(sentence):
                raise TradeError("evidence_is_instruction", "%s: that wording is aimed at the assistant, so it cannot support a term." % what, text=sentence[:300])
            return {"text": text[start:end], "line": line_of(text, start), "start": start, "end": end, "sentence": sentence}
        only_history = True
        position = folded.find(needle, position + 1)
    if only_history:
        raise TradeError("evidence_in_quoted_history", "%s: that wording appears only in the quoted earlier message, not in the new reply." % what, excerpt=excerpt)
    raise TradeError("evidence_not_found", "%s: the document does not contain this wording." % what, excerpt=excerpt)


def money_in(text):
    """Amounts stated in the new part of a document, with their line numbers."""
    history = quoted_spans(text)
    return [dict(item, line=line_of(text, item["start"])) for item in find_money(text)
            if not _inside(item["start"], item["end"], history)]


def percents_in(text):
    history = quoted_spans(text)
    return [dict(item, line=line_of(text, item["start"])) for item in find_percents(text) if not _inside(item["start"], item["end"], history)]
