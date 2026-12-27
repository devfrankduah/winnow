"""
docx_reader.py: the text of a Word document. A .docx is a zip, and the text is in its
word/document.xml, which is read directly, with no python-docx.
"""

from __future__ import annotations

import re
import zipfile
import zlib
from typing import BinaryIO
from xml.etree import ElementTree as ET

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


def document_xml(file: str | BinaryIO) -> str:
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


def every_text(xml: str) -> str:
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


def read(xml: str) -> str:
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
    return "\n\n".join(lines)
