"""
Property tests: rules that have to hold for any input, tried on inputs that
Hypothesis makes up. tests/test_winnow.py checks chosen examples and needs
nothing installed; this needs pytest and hypothesis:

    pip install --group dev
    pytest tests/test_properties.py
"""

import collections
import html.parser
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from unittest import mock
from xml.sax.saxutils import escape

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from winnow import confusables, convert, files, html_reader, pins, scan, server, shown

settings.register_profile("winnow", settings.default, deadline=None, max_examples=200)
settings.load_profile("winnow")

# any text, with half of a surrogate pair in it now and then
TEXT = st.text(st.characters() | st.sampled_from("\ud800\udfff \n\t<>&;\"'{}[]\\,"))
VALUE = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | TEXT,
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(TEXT, inner, max_size=4),
    max_leaves=10)


# --------------------------------------------------------------------------
# JSON-RPC over stdio
# --------------------------------------------------------------------------

def _mostly(usual, odd=VALUE):
    return st.one_of(usual, usual, usual, odd)


VERSIONS = st.sampled_from(["2026-07-28", "2025-11-25", "2025-06-18", "1999-01-01"])
META = st.fixed_dictionaries({}, optional={
    "io.modelcontextprotocol/protocolVersion": _mostly(VERSIONS),
    "io.modelcontextprotocol/clientCapabilities": _mostly(st.just({}))})
ARGUMENTS = st.fixed_dictionaries({}, optional={
    "text": _mostly(TEXT), "path": _mostly(TEXT),
    "format": _mostly(st.sampled_from(["auto", "html", "csv", "json", "text"]))})
PARAMS = st.fixed_dictionaries({}, optional={
    "_meta": _mostly(META), "protocolVersion": _mostly(VERSIONS), "arguments": _mostly(ARGUMENTS),
    "name": _mostly(st.sampled_from([*server.TOOLS, "no_such_tool"]))})
MESSAGE = st.fixed_dictionaries({}, optional={
    "jsonrpc": _mostly(st.just("2.0")), "id": _mostly(st.integers() | TEXT),
    "method": _mostly(st.sampled_from([
        "initialize", "ping", "tools/list", "tools/call", "server/discover",
        "subscriptions/listen", "notifications/initialized", "no/such/method"])),
    "params": _mostly(PARAMS), "result": VALUE, "error": VALUE})
LINE = st.one_of(
    MESSAGE.map(lambda m: json.dumps(m).encode()),
    MESSAGE.map(lambda m: json.dumps(m, ensure_ascii=False).encode("utf-8", "surrogatepass")),
    VALUE.map(lambda v: json.dumps(v).encode()),
    st.binary().map(lambda b: b.replace(b"\n", b"")))


def _serve(lines):
    """The replies of a whole server session to these lines of bytes."""
    stdin = io.TextIOWrapper(io.BytesIO(b"\n".join(lines) + b"\n"), encoding="ascii")
    written = io.BytesIO()
    with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stderr", io.StringIO()), \
            mock.patch.object(sys, "stdout", io.TextIOWrapper(written, encoding="ascii")):
        server.main([])
        # str.splitlines, because it also splits where only some clients do
        return [json.loads(line) for line in written.getvalue().decode("ascii").splitlines()]


def _expected(line):
    """What JSON-RPC 2.0 says about the answer to one line: None for no answer,
    or (its id, whether it has to be an error)."""
    if not line.strip():
        return None
    try:
        message = json.loads(line.decode("utf-8"))
    except ValueError:
        return None, True
    if not isinstance(message, dict):
        return None, True
    if "method" not in message and ("result" in message or "error" in message):
        return None                                         # an answer, not a request
    valid = message.get("jsonrpc") == "2.0" and isinstance(message.get("method"), str)
    mid = message.get("id")
    if "id" in message and type(mid) not in (str, int):
        return None, True
    if not valid:
        return mid, True
    return (mid, False) if "id" in message else None        # no id: a notification


@given(st.lists(LINE, max_size=6))
def test_every_line_gets_the_answer_json_rpc_asks_for(lines):
    replies = _serve([*lines, b'{"jsonrpc": "2.0", "id": "last", "method": "ping"}'])
    assert replies.pop() == {"jsonrpc": "2.0", "id": "last", "result": {}}
    expected = [e for e in map(_expected, lines) if e is not None]
    assert len(replies) == len(expected)
    for reply, (mid, is_error) in zip(replies, expected):
        assert reply["jsonrpc"] == "2.0"
        if reply.get("method") == "notifications/subscriptions/acknowledged":
            mid_sent = reply["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"]
            assert mid_sent == mid and not is_error
            continue
        assert reply["id"] == mid and type(reply["id"]) is type(mid)
        assert ("result" in reply) != ("error" in reply)
        assert "error" in reply or not is_error


# --------------------------------------------------------------------------
# The converters
# --------------------------------------------------------------------------

@given(TEXT, st.sampled_from(["html", "csv", "json", "text"]))
@example("&#" + "9" * 5000 + ";", "html")
@example("<![foo[", "html")
def test_any_text_converts_and_scans(text, kind):
    markdown = convert.convert_text(text, kind)
    assert len(markdown) <= 4 * len(text) + 20
    assert scan.scan_conversion(text, markdown)["risk"] in ("none", "low", "medium", "high")


@given(TEXT)
def test_text_keeps_every_word(text):
    assert convert.text_to_markdown(text).split() == text.split()


def _exactly(text):
    """JSON as Python values that keep what json.loads drops: repeated keys, and
    how each number was written."""
    return json.loads(text, object_pairs_hook=lambda pairs: ("object", pairs),
                      parse_float=lambda s: ("number", s), parse_int=lambda s: ("number", s),
                      parse_constant=lambda s: ("number", s))


SPACE = st.text(" \t\r\n", max_size=3)
NUMBER = st.from_regex(r"-?(0|[1-9][0-9]{0,30})(\.[0-9]{1,30})?([eE][+-]?[0-9]{1,3})?", fullmatch=True)
STRING = st.builds(json.dumps, TEXT, ensure_ascii=st.booleans())


def _json_text(inner):
    def join(brackets, items):
        return brackets[0] + ",".join(items) + brackets[1]
    member = st.tuples(SPACE, STRING, SPACE, inner).map(lambda t: t[0] + t[1] + t[2] + ":" + t[3])
    return st.one_of(st.lists(inner, max_size=4).map(lambda items: join("[]", items)),
                     st.lists(member, max_size=4).map(lambda items: join("{}", items)))


JSON_TEXT = st.recursive(
    st.tuples(SPACE, NUMBER | STRING | st.sampled_from(["true", "false", "null"]), SPACE).map("".join),
    _json_text, max_leaves=10)


@given(JSON_TEXT)
@example('{"a": 1, "a": 2}')
@example("[1e400, 0.10, 12345678901234567890.123456789]")
def test_minified_json_is_the_same_json(text):
    fenced = convert.json_to_markdown(text)
    assert fenced.startswith("```json\n") and fenced.endswith("\n```")
    minified = fenced[len("```json\n"):-len("\n```")]
    assert _exactly(minified) == _exactly(text)
    assert len(minified) <= len(text)


@given(st.lists(st.lists(TEXT, min_size=2, max_size=4), max_size=8))
def test_csv_under_the_limit_comes_back_as_it_was(rows):
    text = "".join(",".join('"' + cell.replace('"', '""') + '"' for cell in row) + "\r\n" for row in rows)
    assert convert.convert_text(text, "csv") == text


@pytest.mark.parametrize("pattern", scan._COMPILED, ids=lambda pattern: pattern[3])
@given(data=st.data())
def test_a_text_that_matches_a_pattern_has_one_of_its_words(pattern, data):
    text = data.draw(st.from_regex(pattern[0]))
    # what IGNORECASE reads as i, s and k besides the capitals
    for letter, others in ("i", "\u0130\u0131"), ("s", "\u017f"), ("k", "\u212a"):
        text = text.replace(letter, data.draw(st.sampled_from([letter, *others])))
    assert pattern[0].search(text)
    assert [match is not None for _, match in scan._matches([pattern], text)] == [True]


@given(TEXT, st.sampled_from([("", ""), ("<p>", "</p>"), ("<div>", "")]))
def test_html_keeps_every_word(text, tags):
    markdown = convert.html_to_markdown(tags[0] + html.escape(text) + tags[1])
    assert markdown.split() == text.split()


# Pages the way people write them: elements that never close (<meta>), ones left
# open, and nesting that makes no sense. Each piece comes with what a reader sees
# in its place: a word, a gap between words, or nothing.
def _tags(names, seen):
    return st.sampled_from(names).map(lambda name: (f"<{name}>", seen))


PIECE = st.one_of(
    st.integers(0, 99).map(lambda n: (f"w{n}", f"w{n}")),
    st.sampled_from([(" ", " "), ("\n  ", " ")]),
    _tags(["p", "/p", "div", "/div", "h2", "/h2", "ul", "/ul", "ol", "/ol", "li", "/li", "table",
           "/table", "tr", "/tr", "td", "/td", "pre", "/pre", "section", "body", "/body", "nav",
           "/nav", "dt", "dd", "br", "button", "option"], " "),
    _tags(["span", "/span", "b", "/b", "i", "a", "a href='/1'", "/a", "code", "html", "head",
           "/head", "img", "svg", "meta charset='utf-8'", "link rel='stylesheet' href='/2'"], ""),
    st.sampled_from(["<style>w1 {}</style>", "<script>w2('</p>')</script>", "<!-- w3 -->",
                     "<title>w4</title>", "<noscript>w5</noscript>", "<!DOCTYPE w6>", "<![if w7]>"]
                    ).map(lambda piece: (piece, "")))


@given(st.lists(PIECE, max_size=20))
@example([('<head><meta charset="utf-8"></head>', ""), ("w1", "w1")])
def test_html_keeps_the_words_a_reader_sees_and_no_others(pieces):
    markdown = convert.html_to_markdown("".join(piece for piece, _ in pieces))
    # two words with only marks like ** between them are one word on the page too
    words = re.findall(r"(?:w\d+)+", re.sub(r"\]\(/1\)|[][*`]", "", markdown))
    assert words == "".join(seen for _, seen in pieces).split()


# winnow reads a tag's attributes itself and gives Python only the name and the link. Older
# versions of Python end some tags elsewhere.
@pytest.mark.skipif(not hasattr(html.parser, "locatetagend"), reason="an older html.parser")
@given(st.lists(st.sampled_from(["<p", "<b", "</b", "</p", "<script", "</script", "<li", "<br", "<a", "</a", " ", "\n",
                                 ">", "=", "'", '"', "/", "  // ", "w1 ", " c=d", " e='>'", ' f= "g>"', " h= 'i",
                                 " href=", "HREF='/1'", '"&amp;/2"', "file:////3", "\0", "\v", "\xa0"]), max_size=20)
       .map("".join))
@example("<p b='>x")
@example("<p b= '>x")
@example("<script b=  /  />x")
@example("<script b=x////>x")
@example("""<a href='"&quot;'>x</a>""")
@example("<a href=/1 href=/2 href>x</a>")
def test_a_tag_reads_the_same_as_when_python_reads_all_of_it(page):
    with mock.patch.object(html_reader._HTMLToMarkdown, "_parse_tag", lambda self, i, parse: parse(i)):
        expected = convert.html_to_markdown(page)
    assert convert.html_to_markdown(page) == expected


def _around(template, parts):
    return template.format("".join(page for page, _ in parts)), [line for _, lines in parts for line in lines]


# Well-formed pages, each with the lines a reader sees, as lists of words.
WORD = st.integers(0, 99).map("w{}".format)
IN_A_CELL = st.one_of(
    WORD.map(lambda word: (word, [[word]])),
    st.tuples(st.sampled_from(["<b>{}</b>", "<a href='/1'>{}</a>", "<a name='x'>{}</a>", " {} "]), WORD)
    .map(lambda pair: (pair[0].format(pair[1]), [[pair[1]]])),
    st.sampled_from(["", " ", "<img src='/2'>"]).map(lambda nothing: (nothing, [])))
IN_A_ROW = IN_A_CELL | st.tuples(st.sampled_from([
    "<table><tr><td>{}</td></tr></table>", "<table><tr></tr><tr><td>{}</td></tr></table>",
    "<table><tr><td>{}</td></tr></table><table></table>", "<table></table><table><tr><td>{}</td></tr></table>",
    "<a href='/1'><table><tr><td><img src='/2'></td></tr></table></a><table><tr><td>{}</td></tr></table>",
    "<table><tr><td><table><tr></tr></table>{}</td></tr></table>"]), IN_A_CELL
    ).map(lambda pair: _around(pair[0], [pair[1]])) | st.sampled_from(
    ["<table></table>", "<table><tr></tr></table>",
     "<a href='/1'><table><tr><td><img src='/2'></td></tr></table></a>"]).map(lambda nothing: (nothing, []))
INLINE = IN_A_CELL | st.tuples(WORD, WORD).map(lambda two: ("<br>".join(two), [[two[0]], [two[1]]]))


def _table(rows):
    page = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell, _ in row) + "</tr>" for row in rows)
    lines = [[word for _, lines in row for line in lines for word in line] for row in rows]
    return f"<table>{page}</table>", [line for line in lines if line]


BLOCKS = st.recursive(
    st.tuples(st.sampled_from(["<p>{}</p>", "<h2>{}</h2>", "<div>{}</div>", "<pre>{}</pre>"]), INLINE)
    .map(lambda pair: _around(pair[0], [pair[1]]))
    | st.lists(INLINE.map(lambda item: _around("<li>{}</li>", [item])), min_size=1, max_size=3)
    .map(lambda items: _around("<ol>{}</ol>", items))
    | st.lists(st.lists(IN_A_ROW, min_size=1, max_size=3), min_size=1, max_size=3).map(_table),
    lambda inner: st.tuples(st.sampled_from(["<div>{}</div>", "<section>{}</section>", "{}",
                                             "<ul><li>{}</li></ul>"]), st.lists(inner, max_size=4))
    .map(lambda pair: _around(*pair)), max_leaves=8)


@given(BLOCKS)
def test_html_puts_words_on_the_lines_a_reader_sees(case):
    page, expected = case
    lines = [re.findall(r"w\d+", line) for line in convert.html_to_markdown(page).split("\n")]
    assert [line for line in lines if line] == expected


XML_TEXT = st.text(st.characters(exclude_categories=["Cs"], min_codepoint=32, max_codepoint=0xFFFD))


@given(st.lists(XML_TEXT, max_size=6))
def test_a_word_file_keeps_every_word(paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                   f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    markdown, _, _ = convert.convert_bytes(file.getvalue(), "x.docx")
    assert markdown.split() == " ".join(paragraphs).split()


# --------------------------------------------------------------------------
# Tool definitions
# --------------------------------------------------------------------------

# short texts that are easy to mistake for one another, next to any text at all
ODD_TEXT = st.lists(st.sampled_from(
    ["a", "\u0430", "l", "1", " ", "  ", "\u00a0", "\n", "\t", "\r", "\u200b", "\u200d", "\ufe0f", "\u26a0", "\u00e9",
     "e\u0301", "\U000e0061", "\x1b[2K", "[U+200B ZERO WIDTH SPACE]", "[tag characters that say \"a\"]", "x2]",
     "    + | "]), max_size=6).map("".join) | TEXT
LEAF = st.none() | st.booleans() | st.integers(0, 2) | st.sampled_from([0.0, 1.0]) | ODD_TEXT
DEFINITION = st.recursive(LEAF, lambda inner: st.lists(inner, max_size=3)
                          | st.dictionaries(ODD_TEXT, inner, max_size=3), max_leaves=6)


def _shown(definition):
    return [shown.visible(path) + "\n" + "\n".join(shown.lines(value))
            for path, value in shown.leaves(definition).items()]


# a definition with odd names all over it, a tool with odd names for its parameters, or one with
# schemas in schemas
TOOL = st.dictionaries(ODD_TEXT, DEFINITION, max_size=3)
TOOL |= st.builds(lambda text, inner: {"description": text, "inputSchema": {"properties": inner}}, ODD_TEXT, TOOL)
_NAMED = st.sampled_from(["a", "b", "properties"])
TOOL |= st.builds(lambda schema: {"inputSchema": schema}, st.recursive(LEAF, lambda inner: st.fixed_dictionaries(
    {}, optional={"properties": st.dictionaries(_NAMED, inner, max_size=3), "$defs": st.dictionaries(_NAMED, inner, max_size=2),
                  "anyOf": st.lists(inner, max_size=2), "items": inner, "default": inner, "title": ODD_TEXT}), max_leaves=8))


@given(TOOL, TOOL)
@example({"a": {"b": 1}}, {"a.b": 1})
@example({"a": {}}, {"a": []})
@example({"a": "1"}, {"a": 1})
def test_every_difference_shows_and_reads_differently(old, new):
    changes = shown.diff(old, new)
    assert (changes == []) == (pins.definition_hash(old) == pins.definition_hash(new))
    assert (sorted(_shown(old)) == sorted(_shown(new))) == (changes == [])
    parts = {}
    for line in changes:
        assert "\n" not in line and shown._unseen_positions(line) == []
        if line.startswith("    "):
            parts[heading].append(line)
        else:
            heading = line
            assert heading not in parts
            parts[heading] = []
    # each field that differs is told once: under its own name, or in the new parameter that it's part of
    before, after = shown.leaves(old), shown.leaves(new)
    told = collections.Counter()
    for path in {**before, **after}:
        if path in before and path in after and repr(before[path]) == repr(after[path]):
            continue
        own = {"  " + (name or "(the definition)") for name in _names(path)} & parts.keys()
        if own:
            told.update(own)
            for line in parts[own.pop()]:
                assert re.match(r"    (?:[-+]|gone|new ) [|=] |    \(\d+ unchanged character\(s\)\)\Z", line)
            continue
        found = [(heading, lines) for end in range(1, len(path) + 1) for name in _names(path[:end])
                 for rest in _names(path[end:].removeprefix(".")) for value in [shown.lines(after[path])]
                 for lines in [[f"    + {rest} {value[0]}"] if rest and len(value) == 1 else
                               [f"    + {rest}", *(f"    +     {line}" for line in value)] if rest else
                               [f"    + {line}" for line in value]]
                 for heading in [f"  A new parameter: {name}"] if "\n".join(lines) in "\n".join(parts.get(heading, []))]
        assert found
        told[found[0][0]] += len(found[0][1])
    assert told == {heading: len(lines) if heading.startswith("  A new parameter: ") else 1 for heading, lines in parts.items()}
    # the two sides of one change never look alike
    for lines in parts.values():
        sides = [[line[6:] for line in lines if line[4] == side] for side in "-+"]
        assert sides[0] != sides[1]


def _names(path):
    return {shown.visible(path), shown.visible(path, every=True)}


def _on_the_screen(ch):
    # a script Python hasn't heard of yet is drawn too, given a font
    return ch.isprintable() or confusables.script(ch) != "Zzzz"


@given(ODD_TEXT, ODD_TEXT, st.booleans())
def test_two_texts_are_never_spelled_the_same(one, other, every):
    spelled = shown.visible(one, every), shown.visible(other, every)
    assert (spelled[0] == spelled[1]) == (one == other)
    assert all(_on_the_screen(ch) for ch in spelled[0])


@given(ODD_TEXT)
def test_text_without_a_gap_is_all_on_the_screen(text):
    if shown.gaps({"d": text}):
        return
    drawn = re.sub("[\ufe0e\ufe0f\u200d\U000e0020-\U000e007f]", "", text)     # an emoji's own, checked by hand
    assert all(_on_the_screen(ch) or ch in "\n\t\r" for ch in drawn)
    assert not re.search("\r(?!\n)", text) and "<!--" not in text
    assert not re.search(r"\n{10}.|[ \t]{40}\S", text)
    assert sum(len(line) // 80 + 1 for line in text.rstrip().split("\n")) <= 25


# --------------------------------------------------------------------------
# Reading files
# --------------------------------------------------------------------------

PART = st.sampled_from(["..", ".", "", "docs", "docs2", "sub", "in.txt", "out.txt", "link", "~"]) | TEXT


@given(st.lists(PART, max_size=7).map("/".join), st.booleans())
def test_no_path_reads_a_file_outside_the_root(path, absolute):
    path = os.path.join(FOLDER, path) if absolute else path
    try:
        assert files.read_confined(path, os.path.join(FOLDER, "docs")) == b"inside"
    except ValueError:
        pass            # the only error it may raise


def _make_folder():
    folder = tempfile.mkdtemp()
    for name in ("docs", os.path.join("docs", "sub"), "docs2"):
        os.mkdir(os.path.join(folder, name))
        with open(os.path.join(folder, name, "in.txt"), "w") as f:
            f.write("inside" if name != "docs2" else "outside")
        os.symlink(os.path.join(folder, "docs2"), os.path.join(folder, name, "link"))
    with open(os.path.join(folder, "out.txt"), "w") as f:
        f.write("outside")
    return folder


FOLDER = _make_folder()
