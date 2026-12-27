"""
html_reader.py: a web page as Markdown, with Python's own parser: headings, links, lists,
emphasis, code and tables.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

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


def read(html: str) -> str:
    p = _HTMLToMarkdown()
    # Python refuses to read a number of over 4,300 digits, and one refused
    # character reference would lose the page. Both mean "no such character".
    p.feed(re.sub(r"(?<=&#)\d{4000,}", "9999999", html))
    p.close()
    return "".join(p.out).lstrip()
