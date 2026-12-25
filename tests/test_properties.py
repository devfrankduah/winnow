"""
Property tests: rules that have to hold for any input, tried on inputs that
Hypothesis makes up. tests/test_winnow.py checks chosen examples and needs
nothing installed; this needs pytest and hypothesis:

    pip install --group dev
    pytest tests/test_properties.py
"""

import html
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from unittest import mock
from xml.sax.saxutils import escape

from hypothesis import example, given, settings
from hypothesis import strategies as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from winnow import convert, files, scan, server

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


@given(TEXT, st.sampled_from([("", ""), ("<p>", "</p>"), ("<div>", "")]))
def test_html_keeps_every_word(text, tags):
    markdown = convert.html_to_markdown(tags[0] + html.escape(text) + tags[1])
    assert markdown.split() == text.split()


# Pages the way people write them: elements that never close (<meta>), ones left
# open, and nesting that makes no sense. Words a reader sees start with "w",
# and words they don't with "x".
SEEN = st.integers(0, 999).map(lambda n: f" w{n} ")
OPEN_TAG = st.sampled_from([
    "p", "div", "span", "b", "i", "h2", "ul", "ol", "li", "table", "tr", "td", "a", "a href='/1'",
    "code", "pre", "section", "head", "body", "html", "br", "img", "meta charset='utf-8'",
    "link rel='stylesheet' href='/2'", "nav", "svg", "button"]).map("<{}>".format)
CLOSE_TAG = st.sampled_from(["p", "div", "span", "b", "ul", "ol", "li", "table", "td", "a", "pre",
                             "head", "body", "html", "nav"]).map("</{}>".format)
UNSEEN = st.sampled_from(["<style>x1 {}</style>", "<script>x2('</p>')</script>", "<!-- x3 -->",
                          "<title>x4</title>", "<noscript>x5</noscript>", "<!DOCTYPE x6>"])


@given(st.lists(SEEN | OPEN_TAG | CLOSE_TAG | UNSEEN, max_size=20).map("".join))
@example('<head><meta charset="utf-8"></head> w1 ')
def test_html_keeps_the_words_a_reader_sees_and_no_others(page):
    markdown = convert.html_to_markdown(page)
    assert re.findall(r"[wx]\d+", markdown) == re.findall(r"w\d+", page)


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
