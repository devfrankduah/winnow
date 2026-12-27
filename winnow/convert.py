"""
convert.py: turn bloated documents into compact Markdown, pure standard lib.

The token-saving idea (inspired by Microsoft's MarkItDown, but dependency-free):
the *content* of a document is small; the *encoding* is what's expensive. A .docx
is zipped XML, an .html page is mostly tags, exported JSON is mostly whitespace
and punctuation. Strip all that down to clean Markdown and you keep the meaning
while cutting the token count a lot.

Everything here uses only the standard library:
  * HTML  -> Markdown via html.parser (headings, links, lists, emphasis, code)
  * DOCX  -> Markdown by reading the zip's word/document.xml with ElementTree
  * CSV   -> a Markdown table
  * JSON  -> minified (same data, far fewer tokens than pretty-printed)
  * text  -> whitespace-normalized Markdown

Formats that genuinely need heavy machinery (PDF text extraction, image OCR) are
out of scope on purpose. Winnow degrades gracefully and says so rather than
pulling in a large dependency tree.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import zipfile
import zlib
from html.parser import HTMLParser
from typing import BinaryIO
from xml.etree import ElementTree as ET


# --------------------------------------------------------------------------
# HTML -> Markdown
# --------------------------------------------------------------------------

# The start of a tag, and one attribute of it, each with the spaces and slashes after it.
# A ">" in a quoted value doesn't end a tag. This is how current versions of Python read one.
_TAG = re.compile(r"(</?[a-zA-Z][^\t\n\r\f />]*)([\t\n\r\f /]*)")
_ATTRIBUTE = re.compile(r"""((?<=['"\t\n\r\f /])[^\t\n\r\f />][^\t\n\r\f /=>]*)
    (?:[\t\n\r\f ]*=[\t\n\r\f ]*('[^']*'|"[^"]*"|(?!['"])[^>\t\n\r\f ]*))?
    ([\t\n\r\f /]*)""", re.VERBOSE)


class _HTMLToMarkdown(HTMLParser):
    """A small, forgiving HTML->Markdown converter. Not a full spec engine:
    it handles the tags that carry meaning and drops the rest, which is exactly
    what we want for token reduction."""

    # The elements of a page's head that hold text. Not <head> itself, whose
    # closing tag is optional, nor <meta> and <link>, which never have one.
    _SKIP = {"script", "style", "title", "noscript"}
    # Elements that start and end on a line of their own,
    _BLOCK = {"address", "article", "aside", "blockquote", "body", "button", "caption",
              "center", "dd", "details", "dialog", "dir", "div", "dl", "dt", "fieldset",
              "figcaption", "figure", "footer", "form", "header", "hgroup", "hr", "legend",
              "li", "main", "menu", "nav", "optgroup", "option", "search", "section",
              "select", "summary", "table", "textarea", "tr"}
    # and, outside a list, with a blank line around them.
    _HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
    _APART = _HEADINGS | {"ol", "p", "pre", "ul"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self._line_empty = True   # nothing on this line yet but list or heading marks
        self._mark_ends = ()      # the tags that end such a line all the same
        self._breaks_owed = 0     # line breaks to write before the next text
        self.skip_depth = 0
        self.list_stack = []      # 'ul' or 'ol'
        self.ol_counter = []
        self._href = None
        self._link_text = []
        self._link_empty = True
        self._pre = 0
        self._in_row = False      # a table row that already has a cell
        self._rows_around = []    # the same, for each table around this one

    # helpers
    def _emit(self, s):
        """Write text, or a mark that belongs to it."""
        if self._href is not None:
            self._link_text.append(s)
            self._link_empty = self._link_empty and not s.strip()
            return
        if not self._pre and (self._line_empty or self._breaks_owed):
            s = s.lstrip(" ")
        if s:
            self._write(s)
            self._line_empty = False

    def _write(self, s):
        self.out.append("\n" * self._breaks_owed + s)
        self._breaks_owed = 0

    def _end_line(self, breaks):
        if not self._line_empty:
            self._breaks_owed = max(self._breaks_owed, breaks)

    def _start_line(self, breaks, mark, ends=()):
        """Start a line with a list or heading mark. What follows stays on it, unless
        it's one of the tags in ends: then the item or heading was empty."""
        if self._href is not None and not self._link_empty:
            return                          # halfway through a link's text
        self._end_line(breaks)
        self._write(mark)
        self._line_empty, self._mark_ends = True, ends

    def _boundary(self, tag):
        """Keep the text before the start or end of an element off the text after."""
        if self._href is not None:
            self._link_text.append(" ")     # a link has to stay on one line
        else:
            if tag in self._mark_ends:
                self._line_empty = False
            lists_around = len(self.list_stack) - (tag in ("ul", "ol"))
            self._end_line(2 if tag in self._APART and lists_around < 1 else 1)

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in ("ul", "ol"):
            self.list_stack.append(tag)
            if tag == "ol":
                self.ol_counter.append(0)
        if tag == "table":
            self._rows_around.append(self._in_row)
            if tag in self._mark_ends:
                self._mark_ends = ("/table",)   # a table in a cell: its first text goes on here
        if tag in ("table", "tr"):
            self._in_row = False
        if tag in self._BLOCK or tag in self._APART:
            self._boundary(tag)
        if tag in self._HEADINGS:
            self._start_line(2, "#" * int(tag[1]) + " ", self._HEADINGS)
        elif tag == "br":
            if self._href is not None:
                self._link_text.append(" ")
            elif not self._line_empty:
                self._breaks_owed += 1
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag in ("code", "tt"):
            self._emit("`")
        elif tag == "pre" and self._href is None:
            self._pre += 1
            self._start_line(2, "```\n")
        elif tag == "li":
            # one level is enough: lists nested 10,000 deep would come to 100 MB of spaces
            indent = "  " if len(self.list_stack) > 1 else ""
            if self.list_stack and self.list_stack[-1] == "ol":
                self.ol_counter[-1] += 1
                self._start_line(1, f"{indent}{self.ol_counter[-1]}. ", ("li", "ol", "ul"))
            else:
                self._start_line(1, f"{indent}- ", ("li", "ol", "ul"))
        elif tag == "a":
            self._end_link()        # a link can't hold another, so this ends it
            self._href = dict(attrs).get("href") or None
            self._link_empty = True
        elif tag in ("td", "th"):
            self._start_cell()

    def _start_cell(self):
        if self._href is not None:
            self._link_text.append(" ")
            return
        if self._in_row:
            self._breaks_owed = 0       # the cell before may end in a paragraph
        self._in_row = True
        self._write(" | ")
        self._line_empty, self._mark_ends = True, ("table", "tr")

    def handle_endtag(self, tag):
        if tag in self._SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag == "br":
            self.handle_starttag(tag, [])       # browsers read </br> as <br>
        if tag in self._BLOCK or tag in self._APART:
            if tag == "pre" and self._pre:
                self._end_link()
                self._pre -= 1
                self._write("\n```")
                self._line_empty = False
            self._boundary(tag)
            if tag == "tr":
                self._in_row = False        # the next cell can come without a <tr>
            if tag == "table":
                self._in_row = self._rows_around.pop() if self._rows_around else False
                if "/table" in self._mark_ends:
                    self._mark_ends = ("table", "tr")   # it was empty, and so the cell still is
        if tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag in ("code", "tt"):
            self._emit("`")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                popped = self.list_stack.pop()
                if popped == "ol" and self.ol_counter:
                    self.ol_counter.pop()
        elif tag == "a":
            self._end_link()
        elif tag in ("td", "th"):
            self._emit(" ")

    def _end_link(self):
        """Write out the link that's open, if one is."""
        text, href = "".join(self._link_text), self._href
        self._link_text, self._href = [], None
        if text.strip():
            text = text.replace(text.strip(), f"[{text.strip()}]({href})", 1)
        self._emit(text)

    # Python matches a whole tag at once and remembers each attribute it passed, and each
    # slash between two, in over 300 bytes: a 10 MB tag took 1.7 GB. So a tag is read here,
    # one attribute at a time, and Python gets it with only what's used: its name and link.
    def parse_starttag(self, i):
        return self._parse_tag(i, super().parse_starttag)

    def parse_endtag(self, i):
        return self._parse_tag(i, super().parse_endtag)

    def _parse_tag(self, i, parse):
        page = self.rawdata
        part = _TAG.match(page, i)
        if part is None or not part[2] and page.startswith(">", part.end()):
            return parse(i)             # it has no attributes, or isn't a tag
        tag, link = part[1].replace("\0", "\ufffd"), ""
        while attribute := _ATTRIBUTE.match(page, part.end()):
            part = attribute
            if part[1].lower() == "href":
                link = part[2] or ""
        end = part.end()
        if not page.startswith(">", end):
            return len(page)            # it never ends, so the rest of the page is in it
        if link:
            tag += " href=" + link      # still in its quotes, if it had any
        self.rawdata = tag + (" />" if part[part.lastindex].endswith("/") else ">")
        try:
            parse(0)
        finally:
            self.rawdata = page
        return end + 1

    def parse_marked_section(self, i, report=1):
        # Python 3.12.4 raises an error for <![ and an unknown word. HTML calls it a
        # comment, and so do newer versions.
        return self.parse_bogus_comment(i, report)

    def close(self):
        super().close()             # text after a last "&" waits for this
        self._end_link()

    def handle_data(self, data):
        if self.skip_depth:
            return
        # collapse runs of whitespace in flowing text
        self._emit(data if self._pre else re.sub(r"[ \t\r\n]+", " ", data))


def html_to_markdown(html: str) -> str:
    p = _HTMLToMarkdown()
    # Python refuses to read a number of over 4,300 digits, and one refused
    # character reference would lose the page. Both mean "no such character".
    p.feed(re.sub(r"(?<=&#)\d{4000,}", "9999999", html))
    p.close()
    return _tidy("".join(p.out).lstrip())


# --------------------------------------------------------------------------
# DOCX -> Markdown  (read the zip's XML directly, no python-docx)
# --------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# the same, in a file saved as "Strict Open XML"
_STRICT_W = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
# elements that stand for a character
_WORD_CHARACTERS = {f"{_W}tab": " ", f"{_W}ptab": " ", f"{_W}br": " ", f"{_W}cr": " ",
                    f"{_W}noBreakHyphen": "-"}

# A .docx of a few kilobytes can unpack to gigabytes.
MAX_XML_BYTES = 10_000_000
MAX_ZIP_ENTRIES = 10_000
# The parser writes a namespace's name out in full for every element in it, so
# a few kilobytes of zip can take hours. Word's own are under 100 characters.
# A name can't hold a "<", so text that only mentions xmlns doesn't match for long.
_LONG_NAMESPACE = re.compile(r"""\sxmlns(?::[^\s=]*+)?\s*+=\s*+(?:"[^"<]{300}|'[^'<]{300})""")


def docx_xml(file: str | BinaryIO) -> str:
    """The raw word/document.xml of a .docx, given as a path or an open file: the
    encoding its text lives in."""
    try:
        with zipfile.ZipFile(file) as z:
            if len(z.infolist()) > MAX_ZIP_ENTRIES:
                raise ValueError(f"the .docx holds over {MAX_ZIP_ENTRIES} files")
            # Word only writes these two, and the others can't be unpacked bit by bit
            if z.getinfo("word/document.xml").compress_type not in (
                    zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError("the .docx is compressed in a way Word doesn't use")
            with z.open("word/document.xml") as f:
                xml = f.read(MAX_XML_BYTES + 1)     # the size in the header can lie
    # it's damaged, encrypted or made by a newer zip than Python knows
    except (zipfile.BadZipFile, RuntimeError, zlib.error, EOFError) as e:
        raise ValueError(f"not a valid .docx file: {type(e).__name__}: {e}") from e
    except KeyError as e:
        raise ValueError("not a valid .docx file: missing word/document.xml "
                         "(no such entry in the archive)") from e
    if len(xml) > MAX_XML_BYTES:
        raise ValueError(f"the text of the .docx is over {MAX_XML_BYTES} bytes once "
                         "unpacked, the most winnow reads")
    # The format allows these two encodings. Decoding here means the checks below
    # and the parser read the same text, whatever encoding the file claims.
    try:
        text = xml.decode("utf-16" if xml[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError(f"not a valid .docx file: its text isn't {e.encoding}") from e
    # A DOCTYPE can define entities that repeat their text many times over.
    if "<!DOCTYPE" in text or _LONG_NAMESPACE.search(text):
        raise ValueError("the .docx has a DOCTYPE or a very long namespace name, "
                         "which Word doesn't write")
    return text


# not part of a paragraph's text: another paragraph, in a text box, which gets a
# line of its own, and what tracked changes deleted or moved elsewhere
_APART_FROM_TEXT = {f"{_W}p", f"{_W}del", f"{_W}moveFrom"}


def _own_text(para) -> str:
    """The text of a paragraph, on one line."""
    text, todo = [], [para]
    while todo:
        element = todo.pop()
        if element.tag == f"{_W}t":
            text.append(element.text or "")
        text.append(_WORD_CHARACTERS.get(element.tag, ""))
        todo.extend(child for child in reversed(element) if child.tag not in _APART_FROM_TEXT)
    return "".join(text)


def docx_to_markdown(file: str | BinaryIO) -> str:
    """Extract text from a .docx, given as a path or an open file."""
    return _docx_xml_to_markdown(docx_xml(file))


def _parse(xml):
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError(f"not a valid .docx file: its text isn't XML: {e}") from e
    if _STRICT_W[1:-1] in xml:
        for element in root.iter():
            element.tag = element.tag.replace(_STRICT_W, _W)
            element.attrib = {k.replace(_STRICT_W, _W): v for k, v in element.attrib.items()}
    return root


# text the scanner reads, and attributes that hold some: a picture's description and WordArt
_DRAWING = ("{http://schemas.openxmlformats.org/drawingml/2006/main}", "{http://purl.oclc.org/ooxml/drawingml/main}")
_SCANNED_TEXT = {f"{_W}t", f"{_W}delText", *(f"{namespace}t" for namespace in _DRAWING)}
_SCANNED_ATTRIBUTES = ("descr", "title", "alt", "string")
# kept off the text on both sides, as it isn't part of the same words
_ON_ITS_OWN = {*_APART_FROM_TEXT, f"{_MC}Choice", f"{_MC}Fallback", *(f"{namespace}p" for namespace in _DRAWING)}


def docx_every_text(xml: str) -> str:
    """The text in a word/document.xml for the scanner: paragraphs, what tracked changes
    deleted or moved, every version of a text box, WordArt, and pictures' descriptions.
    Not equations, the names of authors, links' addresses or anything else in the markup."""
    text, todo = [], [_parse(xml)]
    while todo:
        element = todo.pop()
        if element is None:             # the end of something on its own
            text.append("\n")
            continue
        if element.tag in _ON_ITS_OWN:
            text.append("\n")
            todo.append(None)
        if element.tag in _SCANNED_TEXT:
            text.append(element.text or "")
        text.append(_WORD_CHARACTERS.get(element.tag, ""))
        text += [f"\n{element.get(name)}\n" for name in _SCANNED_ATTRIBUTES if element.get(name)]
        todo.extend(reversed(element))
    return "".join(text)


def _docx_xml_to_markdown(xml: str) -> str:
    """Walk the paragraphs of a word/document.xml. Detects heading styles and list
    items so the result is real Markdown, not a flat blob."""
    root = _parse(xml)
    # Word writes a text box twice: once for itself and once for older programs. An
    # emoji only has text the second time. So keep the first version that has any,
    # or the first of all, which can still hold a tab.
    with_text = set()
    for element in reversed(list(root.iter())):     # what's inside an element first
        if element.tag == f"{_MC}AlternateContent":
            element[:] = ([version for version in element if version in with_text] or list(element))[:1]
        if element.tag == f"{_W}t" or any(child in with_text for child in element):
            with_text.add(element)
    body = root.find(f"{_W}body")
    lines = []
    for para in body.iter(f"{_W}p") if body is not None else []:
        text = _own_text(para)
        if not text.strip():
            lines.append("")
            continue
        # heading? look at the paragraph style
        style = para.find(f"{_W}pPr/{_W}pStyle")
        style_val = style.get(f"{_W}val", "") if style is not None else ""
        m = re.search(r"[Hh]eading(\d)", style_val)
        is_list = para.find(f"{_W}pPr/{_W}numPr") is not None
        if m:
            level = min(int(m.group(1)), 6)
            lines.append("#" * level + " " + text.strip())
        elif is_list:
            lines.append("- " + text.strip())
        else:
            lines.append(text.strip())
    return _tidy("\n\n".join(lines))


# --------------------------------------------------------------------------
# CSV / JSON / text
# --------------------------------------------------------------------------

def csv_to_markdown(text: str, max_rows: int = 200) -> str:
    """CSV/TSV -> a Markdown table (truncated if very long, with a note).

    Compaction doesn't call this: a table adds a pipe between every cell and
    measured about 40% bigger than the CSV, so convert_text uses
    csv_passthrough. It stays for callers who want a table anyway."""
    sniff = "\t" if text.count("\t") > text.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=sniff))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return ""
    head = rows[0]
    out = ["| " + " | ".join(head) + " |",
           "| " + " | ".join(["---"] * len(head)) + " |"]
    truncated = len(rows) - 1 > max_rows
    for r in rows[1:max_rows + 1]:
        r = r + [""] * (len(head) - len(r))
        out.append("| " + " | ".join(c.strip() for c in r[:len(head)]) + " |")
    if truncated:
        out.append(f"\n_(+{len(rows) - 1 - max_rows} more rows omitted)_")
    return "\n".join(out)


def _csv_rows(lines):
    """Yield CSV rows exactly as stored. A row ends at a line break outside
    double quotes, so a quoted field with line breaks stays in one row."""
    # shortcut: an unclosed quote makes the rest of the file one row, so a
    # malformed CSV escapes the row cap; parse properly if that ever matters
    row, in_quotes = [], False
    for line in lines:
        row.append(line)
        if line.count('"') % 2:
            in_quotes = not in_quotes
        if not in_quotes:
            yield "".join(row)
            row = []
    if row:
        yield "".join(row)


def csv_passthrough(text: str, max_rows: int = 200) -> str:
    """CSV exactly as given, cut after the header and max_rows rows with a
    note, so a huge export can't fill the context. Blank lines don't count."""
    rows = _csv_rows(io.StringIO(text, newline=""))
    kept, seen = [], 0
    for row in rows:
        if row.strip():
            if seen > max_rows:
                omitted = 1 + sum(1 for rest in rows if rest.strip())
                return "".join(kept) + f"(+{omitted} more rows omitted)\n"
            seen += 1
        kept.append(row)
    return text


_JSON_STRING_OR_SPACE = re.compile(r'"(?:[^"\\]++|\\.)*+"|[ \t\r\n]++')


def json_to_markdown(text: str) -> str:
    """Minify JSON: identical data, far fewer tokens than a pretty-printed dump.
    Text that isn't valid JSON, or is nested too deep to read, comes back as it is,
    since changing its spaces could change a string."""
    try:
        json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return text
    # Writing the parsed value back out would drop a repeated key and round a
    # long number, so this edits the text.
    return "```json\n" + _JSON_STRING_OR_SPACE.sub(_shorten_json, text) + "\n```"


def _shorten_json(match):
    """No space between tokens, and \\u00e9 in a string as the letter it stands for."""
    token = match[0]
    if token[0] != '"':
        return ""
    return json.dumps(json.loads(token), ensure_ascii=False) if "\\u" in token else token


def text_to_markdown(text: str) -> str:
    """Plain text / already-markdown: drop trailing spaces, and shorten a run of blank
    lines, or of spaces inside a line, to one. Indentation stays: code needs it."""
    return _tidy(text)


# --------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------

def _tidy(md: str) -> str:
    md = md.replace("\r\n", "\n").replace("\r", "\n")
    # trailing spaces; the lookbehind starts each run once, so long ones stay fast
    md = re.sub(r"(?<![ \t])[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)          # excess blank lines
    md = re.sub(r"(?<=[^ \t\n\f])[ \t]{2,}", " ", md)   # runs of spaces, but not indentation
    return md.lstrip("\n").rstrip() + "\n"


EXT_MAP = {
    ".html": "html", ".htm": "html",
    ".docx": "docx",
    ".csv": "csv", ".tsv": "csv",
    ".json": "json",
    ".md": "text", ".markdown": "text", ".txt": "text", ".text": "text",
    ".log": "text", ".rst": "text",
}

# formats we deliberately don't handle in a stdlib-only tool
NEEDS_HEAVY = {".pdf": "PDF text extraction", ".png": "image OCR",
               ".jpg": "image OCR", ".jpeg": "image OCR", ".gif": "image OCR",
               ".xlsx": "spreadsheet parsing", ".pptx": "slide parsing"}


def detect_kind(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in EXT_MAP:
        return EXT_MAP[ext]
    if ext in NEEDS_HEAVY:
        return "unsupported"
    return "text"          # unknown extension: treat as text, best effort


def convert_text(text: str, kind: str) -> str:
    """Convert an in-memory string of a known kind to compact Markdown."""
    if kind == "html":
        return html_to_markdown(text)
    if kind == "csv":
        return csv_passthrough(text)     # already compact; see csv_to_markdown
    if kind == "json":
        return json_to_markdown(text)
    return text_to_markdown(text)


def decode_text(data: bytes, name: str) -> str:
    """The text of a file with this name. Raises ValueError for a binary file, which would
    come out as noise. Nearly all of them have a zero byte, and ordinary text doesn't. A
    few PDFs have none, so the commonest kinds are known by name too."""
    ext = os.path.splitext(name)[1].lower()
    if ext in NEEDS_HEAVY:
        raise ValueError(
            f"{ext} needs {NEEDS_HEAVY[ext]}, which Winnow keeps out of scope to "
            f"stay dependency-free. Convert it to text/HTML/DOCX first, or use a "
            f"dedicated extractor.")
    if b"\0" in data:
        raise ValueError(
            "this file isn't plain text: it has zero bytes in it. Convert it to "
            "text/HTML/DOCX first. If it is text, save it as UTF-8 with no zero bytes.")
    # -sig: Windows programs start a file with a mark that isn't part of its text,
    # and in the middle of a text the same character is a way to hide something.
    return data.decode("utf-8-sig", errors="replace")


def convert_bytes(data: bytes, name: str) -> tuple[str, str, str]:
    """Convert the contents of a file with this name to compact Markdown.

    Returns (markdown, kind, the text before conversion). That last one is for the
    scanner and the token estimate: for a .docx it's the XML inside, because the
    zip's compressed bytes are noise to both. Raises ValueError for formats out of
    scope, with a message meant to be shown to the user."""
    kind = detect_kind(name)
    if kind == "docx":
        xml = docx_xml(io.BytesIO(data))
        return _docx_xml_to_markdown(xml), kind, xml
    raw = decode_text(data, name)
    return convert_text(raw, kind), kind, raw


def convert_file(path: str):
    """Read a file and convert it to compact Markdown. Returns (markdown, kind)."""
    with open(path, "rb") as f:
        return convert_bytes(f.read(), path)[:2]
