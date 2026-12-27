"""
convert.py: turn bloated documents into compact Markdown, pure standard lib.

The token-saving idea (inspired by Microsoft's MarkItDown, but dependency-free):
the *content* of a document is small; the *encoding* is what's expensive. A .docx
is zipped XML, an .html page is mostly tags, exported JSON is mostly whitespace
and punctuation. Strip all that down to clean Markdown and you keep the meaning
while cutting the token count a lot.

Everything here uses only the standard library:
  * HTML  -> Markdown, in html_reader.py
  * DOCX  -> Markdown, in docx_reader.py
  * CSV   -> as it is, cut after 200 rows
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
from typing import BinaryIO

from . import docx_reader, html_reader


def html_to_markdown(html: str) -> str:
    return _tidy(html_reader.read(html))


def docx_to_markdown(file: str | BinaryIO) -> str:
    """Extract text from a .docx, given as a path or an open file."""
    return _tidy(docx_reader.read(docx_reader.document_xml(file)))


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
        xml = docx_reader.document_xml(io.BytesIO(data))
        return _tidy(docx_reader.read(xml)), kind, xml
    raw = decode_text(data, name)
    return convert_text(raw, kind), kind, raw


def convert_file(path: str):
    """Read a file and convert it to compact Markdown. Returns (markdown, kind)."""
    with open(path, "rb") as f:
        return convert_bytes(f.read(), path)[:2]
