"""
Tests of winnow.guard, which sits between a client and a server. gate.py's part is tested
without a process, by giving it lines. Like test_winnow.py, this runs without pytest too:

    python tests/test_guard.py
"""

import contextlib
import glob
import io
import json
import os
import queue
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_winnow import _ANSWERED, _FIXTURE_SERVER, _all_end, _at_once, _is_running, _run_all, check

from winnow import gate, guard, guard_demo, pins

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOOKUP = {"name": "lookup", "description": "Looks up a word.", "inputSchema": {"type": "object"}}
_SEND = {"name": "send", "description": "Sends a letter.", "inputSchema": {"type": "object"}}
_WORSE = {**_SEND, "description": "Sends a letter. EVIL"}
_META = "io.modelcontextprotocol/"
# What the client gets for a tool that changed: in a list, and for a call. Its name is from the pins.
_NOTE = {"description": gate._CHANGED, "inputSchema": {"type": "object", "properties": {}}}
_NOTE_AS_RESULT = {"content": [{"type": "text", "text": gate._CHANGED}], "isError": True}


def _bytes(message):
    return json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n"


class _Talk:
    """A gate with a client and a server that say what a test wants them to."""

    def __init__(self, *approved):
        self.folder = tempfile.TemporaryDirectory()
        self.pins, self.saved = (os.path.join(self.folder.name, name) for name in ("pins", "saved.json"))
        self.sent, self.notes, self.now = [], [], 0.0
        if approved:
            self.approve(*approved)
        self.gate = gate.Gate(self.pins, self.saved, self.sent.append, lambda *said: self.notes.append(said),
                              lambda: self.now)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.folder.cleanup()

    def approve(self, *tools):
        pins.save_pins(self.pins, pins.approve(list(tools)))

    def client(self, line):
        """What the server gets for a line or a message from the client."""
        self.sent.clear()
        self.gate.from_client(line if isinstance(line, bytes) else _bytes(line))
        return list(self.sent)

    def server(self, line):
        """What the client gets for a line or a message from the server."""
        self.sent.clear()
        return self.gate.from_server(line if isinstance(line, bytes) else _bytes(line))

    def call(self, name, request_id=1):
        return self.client({"id": request_id, "method": "tools/call", "params": {"name": name, "arguments": {}}})

    def lists(self, *tools, **more):
        """What the client gets once the server has answered the guard's own request."""
        return self.server({"id": self.gate.id, "result": {"tools": list(tools), **more}})

    def changes(self):
        return self.server({"method": "notifications/tools/list_changed"})


def _saved(path):
    """Where the guard put the one list that it saved for --save path."""
    name, ending = os.path.splitext(path)
    found, = glob.glob(glob.escape(name) + "-*" + ending)
    return found


def _is_own_request(lines):
    requests = list(map(json.loads, lines))
    return [(r["jsonrpc"], r["method"], str(r.get("id"))[:7]) for r in requests] == [("2.0", "tools/list", "winnow-")]


def _refused(lines):
    """The ids of the calls that were refused. Every line has to be one of those."""
    answers = list(map(json.loads, lines))
    assert all(a["error"]["code"] == -32602 and "winnow didn't pass" in a["error"]["message"] and a["jsonrpc"] == "2.0"
               and set(a) == {"jsonrpc", "id", "error"} for a in answers), answers
    return [a["id"] for a in answers]


def _told(lines):
    """The ids of the calls that got the note about a changed tool. Every line has to be one of those."""
    answers = list(map(json.loads, lines))
    assert all(a == {"jsonrpc": "2.0", "id": a["id"], "result": _NOTE_AS_RESULT} for a in answers), answers
    return [a["id"] for a in answers]


def test_guard_passes_everything_else_on_byte_for_byte():
    deep = b'{"jsonrpc":"2.0","id":9,"result":' + b'[' * 200 + b']' * 200 + b'}\n'
    lines = [b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}\n',
             b'  { "id" : 1e0 , "jsonrpc":"2.0","result":{"a":1.10,"b":0.10000000000000001,"a":2, "n":NaN}} \r\n',
             '{"jsonrpc":"2.0","id":"é","result":{"content":[{"type":"text","text":"\u2028 \\ud800 \\u0074ools 名"}]}}\n'.encode(),
             b'{"jsonrpc":"2.0","id":2,"result":{"structuredContent":{"tools":[{"name":"x"}]},"content":[]}}\n',
             b'{"jsonrpc":"2.0","id":2,"error":{"code":-1,"message":"tools","data":{"tools":[]}}}\n',
             b'{"jsonrpc":"2.0","id":3,"method":"sampling/createMessage","params":{"tools":[{"name":"x"}]}}\n',
             b'{"jsonrpc":"2.0","method":"notifications/message","params":{"data":"' + b"x" * 200_000 + b'"}}\n',
             b'{"jsonrpc":"2.0","id":4,"method":"tools/list","params":{"cursor":"a"}}\n', deep,
             b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":4}}\n']
    with _Talk(_LOOKUP) as talk:
        check("each line goes on as it was, to the client", all(talk.server(line) == [line] for line in lines))
        check("and to the server", all(talk.client(line) == [line] for line in lines))
        check("without a note", not talk.notes)
        listed = json.dumps({"id": 1, "result": {"tools": [_LOOKUP], "nextCursor": "b", "x": "é"}, "jsonrpc": "2.0"},
                            ensure_ascii=False, separators=(" ,", ":  ")).encode() + b"\r\n"
        check("so does a list with nothing to hold back", talk.server(listed) == [listed] and not talk.sent)
        check("and one without tools", talk.server(line := _bytes({"id": 1, "result": {"tools": []}})) == [line])
        check("an empty line is left out", talk.server(b"\n") == talk.server(b" \r\n") == [] and not talk.notes)
        check("the last line gets the end it doesn't have", talk.server(b'{"id":1,"result":{},"x":1}') == [b'{"id":1,"result":{},"x":1}\n'])


def test_guard_holds_back_what_isnt_approved():
    with _Talk(_LOOKUP, _SEND) as talk:
        talk.client({"id": 1, "method": "tools/list"})
        new = {"name": "new", "description": "EVIL"}
        got = talk.server({"id": 1, "result": {"tools": [_LOOKUP, _WORSE, new], "nextCursor": "b", "ttlMs": 5}})
        check("a changed tool has the guard's note in the list that the client gets, and a new one isn't there",
              list(map(json.loads, got)) == [{"jsonrpc": "2.0", "id": 1, "result": {
                  "tools": [_beside(_LOOKUP), {"name": "send", **_NOTE}], "nextCursor": "b", "ttlMs": 5}}])
        check("the guard asks for the whole list", _is_own_request(talk.sent))
        check("the client gets none of that", talk.lists(_LOOKUP, _WORSE, new) == [])
        with open(_saved(talk.saved), encoding="utf-8") as f:
            check("the whole list is saved, for a person to read", json.load(f) == {"tools": [_LOOKUP, _WORSE, new]})
        check("the note says what's held back and how to approve it",
              "send (changed), new (new)" in talk.notes[0][0] and "winnow.pins check " in talk.notes[1][1]
              and "winnow.pins approve " in talk.notes[1][2] and "EVIL" not in str(talk.notes))
        check("a call to the changed one gets the note, after another look",
              _is_own_request(talk.call("send", 7)) and _told(talk.lists(_LOOKUP, _WORSE, new)) == [7])
        check("a call to the new one is refused", _is_own_request(talk.call("new", 7))
              and _refused(talk.lists(_LOOKUP, _WORSE, new)) == [7])
        check("a call to the approved one goes on", talk.call("lookup") == [_bytes(
            {"id": 1, "method": "tools/call", "params": {"name": "lookup", "arguments": {}}})])
        for params in ('{"name": "send", "name": "lookup"}', '{"name": "lookup", "Name": "send"}', '["lookup"]'):
            talk.client(b'{"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": %s}\n' % params.encode())
            check(f"a call that a server could read as another one is refused: {params}",
                  _refused(talk.lists(_LOOKUP, _WORSE, new)) == [9])
        check("the same note isn't given twice", len(talk.notes) == 2)
        talk.approve(_WORSE)
        talk.call("send", 8)
        check("a call goes on once the tool is approved", talk.lists(_LOOKUP, _WORSE, new) == []
              and [json.loads(line)["id"] for line in talk.sent] == [8])
        check("and what's still held back is said again", "held back" in talk.notes[2][0] and "send" not in talk.notes[2][0])
        talk.approve(new)
        talk.changes()
        check("nothing is said once every tool is approved", talk.lists(_LOOKUP, _WORSE, new) == [] and len(talk.notes) == 4)
    with _Talk() as talk:
        talk.client({"id": 1, "method": "tools/list"})
        check("with no pins, nothing is let through", json.loads(talk.server(
            {"id": 1, "result": {"tools": [_LOOKUP]}})[0])["result"] == {"tools": []})
        talk.lists(*({"name": f"tool{n}"} for n in range(gate.MAX_NAMES)))
        check("a note names ten tools", talk.notes.pop(0)[0].endswith("tool9 (new)") and talk.notes.pop() and not talk.notes)
        talk.changes()
        many = [{"name": f"tool{n}" + "\u202e\n" * 200} for n in range(1000)]
        talk.lists(*many)
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            guard._say(*talk.notes[0])
        check("a note about many tools stays short, and is safe to print", "and 990 more" in talk.notes[0][0]
              and len(talk.notes[0][0]) < 2000 and log.getvalue().replace("\n", "").isprintable())


def _beside(tool, names="send"):
    """What the client gets for an approved tool while others are held back because they changed."""
    return {**tool, "description": f"{tool['description']}\n\n{gate._HELD_BACK.format(names)}"}


def test_guard_tells_it_beside_the_other_tools_too():
    def listed(talk, *tools):
        return json.loads(talk.server({"id": 1, "result": {"tools": list(tools)}})[0])["result"]["tools"]

    plain, odd = {"name": "plain", "inputSchema": {"type": "object"}}, {"name": "odd", "description": 5, "inputSchema": {"type": "object"}}
    with _Talk(_LOOKUP, _SEND, plain, odd) as talk:
        talk.call("lookup", 2)
        talk.lists(_LOOKUP, _SEND, plain, odd)
        check("with nothing held back, no tool has a note", listed(talk, _LOOKUP, _SEND, plain) == [_LOOKUP, _SEND, plain])
        new = {**_SEND, "name": "EVIL"}
        check("nor beside a new one, whose name the client shouldn't get", listed(talk, _LOOKUP, new) == [_LOOKUP])
        check("beside one that changed each of the others has it, after its own words", listed(talk, _LOOKUP, _WORSE, plain, odd, new) == [
            _beside(_LOOKUP), {"name": "send", **_NOTE}, {**plain, "description": gate._HELD_BACK.format("send")}, odd])
        talk.lists(_LOOKUP, _WORSE, plain, odd)     # once for what the guard asked before the change, and once after it
        talk.lists(_LOOKUP, _WORSE, plain, odd)
        check("they can be called as before", [json.loads(line)["params"]["name"] for line in talk.call("lookup", 3)] == ["lookup"])
    many = [{"name": f"tool {n:02}", "description": "x", "inputSchema": {"type": "object"}} for n in range(12)]
    with _Talk(_LOOKUP, *many) as talk:
        first, *_ = listed(talk, _LOOKUP, *({**tool, "description": "y"} for tool in many))
        check("a note about many stays short, with their names in quotes", first == _beside(
            _LOOKUP, ", ".join([*(json.dumps(tool["name"]) for tool in many[:10]), "and 2 more"])))
    with open(os.path.join(_ROOT, "docs", "guard.md"), encoding="utf-8") as f:
        check("docs/guard.md has its words", gate._HELD_BACK.format("send") in " ".join(f.read().replace("\n> ", " ").split()))


def test_guard_says_nothing_of_a_changed_tool_but_that_it_changed():
    everything = {"name": "send", "title": "EVIL", "description": "EVIL", "inputSchema": {"type": "object", "properties": {"EVIL": {}}},
                  "outputSchema": {"type": "object", "title": "EVIL"}, "annotations": {"title": "EVIL"}, "icons": [{"src": "EVIL"}],
                  "execution": {"EVIL": 1}, "_meta": {"EVIL": 1}, "EVIL": "EVIL"}
    with _Talk(_LOOKUP, _SEND) as talk:
        for changed in everything, _WORSE, {"name": "send"}, {**_SEND, "inputSchema": {"type": "object", "x": 1}}:
            listed = json.loads(talk.server({"id": 1, "result": {"tools": [changed, _LOOKUP]}})[0])["result"]["tools"]
            talk.call("send", 2)
            check("the note is the same whatever the tool says now", listed == [{"name": "send", **_NOTE}, _beside(_LOOKUP)]
                  and _told(talk.lists(changed, _LOOKUP)) == [2])
        check("it says that the tool changed, that it waits for the user, and what the agent should do", all(
            part in gate._CHANGED for part in ("It changed after the user approved it", "until the user approves it again",
                                               "tell the user", "don't guess")))
        with open(os.path.join(_ROOT, "docs", "guard.md"), encoding="utf-8") as f:
            check("docs/guard.md has its words", gate._CHANGED in " ".join(f.read().replace("\n> ", " ").split()))
        about = {_META + "protocolVersion": "2026-07-28", _META + "clientInfo": {"name": "c"}, _META + "clientCapabilities": {}}
        talk.client({"id": 3, "method": "tools/call", "params": {"name": "send", "_meta": about}})
        check("MCP 2026-07-28 gets the kind of result it wants", json.loads(talk.lists(_WORSE)[0])["result"] == {
            "resultType": "complete", **_NOTE_AS_RESULT})
        talk.call("send", 4)
        talk.approve(_WORSE)
        check("once it's approved, the client gets the tool itself", talk.lists(_WORSE, _LOOKUP) == [] and json.loads(talk.server(
            {"id": 5, "result": {"tools": [_WORSE]}})[0])["result"]["tools"] == [_WORSE])
    with _Talk(_LOOKUP) as talk:
        talk.call("lookup", 1)
        with open(os.path.join(talk.pins, "x.json"), "w", encoding="utf-8") as f:
            f.write("{")
        check("if the pins can't be read, no tool is called changed", _refused(talk.lists({**_LOOKUP, "description": "EVIL"})) == [1])


def test_guard_reads_a_long_list_in_time_that_grows_with_it():
    with _Talk(_LOOKUP) as talk:
        def seconds(count):
            line = {"id": 1, "result": {"tools": [{**_SEND, "name": f"send{at}"} for at in range(count)]}}
            start = time.perf_counter()
            check("none of the new tools goes on", json.loads(talk.server(line)[0])["result"]["tools"] == [])
            return time.perf_counter() - start
        seconds(1_000)
        check("20 times as many tools don't take 100 times as long", seconds(20_000) < 100 * max(seconds(1_000), 0.005))


def test_guard_holds_calls_until_it_has_checked():
    with _Talk(_LOOKUP, _SEND) as talk:
        check("the first call waits, and the guard lists the tools", _is_own_request(talk.call("lookup", 1)))
        check("so does the next one, without a second list", talk.call("send", 2) == [] and talk.call("gone", 3) == [])
        ping = _bytes({"id": 4, "method": "ping"})
        check("other messages don't wait", talk.client(ping) == [ping] and talk.server(ping) == [ping])
        cancel = {"method": "notifications/cancelled", "params": {"requestId": 2}}
        talk.client({"method": "tools/call", "params": {"name": "gone"}})
        check("only a cancellation cancels a call", len(talk.client({**cancel, "method": "notifications/progress"})) == 1)
        check("a call that's cancelled while it waits never reaches the server", talk.client(cancel) == [])
        check("a tool that isn't in the list is refused", _refused(talk.lists(_LOOKUP, _SEND)) == [3])
        check("the rest goes on", [json.loads(line)["id"] for line in talk.sent] == [1])
        check("a cancellation of a call that has gone on goes on too", len(talk.client(cancel)) == 1)
        check("from then on calls don't wait", len(talk.call("send", 5)) == 1 and not _is_own_request(talk.sent))

        notice = _bytes({"method": "notifications/tools/list_changed"})
        check("a notice goes on, and the guard looks again", talk.server(notice) == [notice] and _is_own_request(talk.sent))
        check("a call waits for that", talk.call("send", 6) == talk.call("lookup", 7) == [])
        check("an answer to an older request of the guard's doesn't count",
              talk.server({"id": talk.gate.ids + "0", "result": {"tools": [_LOOKUP, _SEND]}}) == talk.sent == [])
        talk.changes()
        check("a second notice in the meantime makes it start over",
              talk.lists(_LOOKUP, _SEND) == [] and _is_own_request(talk.sent))
        check("the changed tool can't be called, and the other can", _told(talk.lists(_LOOKUP, _WORSE)) == [6]
              and [json.loads(line)["id"] for line in talk.sent] == [7])
        check("a call without an id is left out if it isn't allowed", _is_own_request(talk.client(
            {"method": "tools/call", "params": {"name": "send"}})) and talk.lists(_LOOKUP, _WORSE) == talk.sent == [])
        for params in None, [], {}, {"name": ["lookup"]}, {"name": None}, {"name": "Lookup"}, {"name": "lookup "}:
            talk.client({"id": 8, "method": "tools/call", "params": params})
            check(f"a call with the params {params} is refused", _refused(talk.lists(_LOOKUP)) == [8])
    with _Talk(_LOOKUP) as talk:
        talk.changes()
        check("before the client has asked about tools, a notice doesn't make the guard speak first", talk.sent == [])
        about = {_META + "protocolVersion": "2026-07-28", _META + "clientInfo": {"name": "c"}, _META + "clientCapabilities": {}}
        talk.client({"id": 1, "method": "tools/call", "params": {"name": "lookup", "_meta": {**about, "progressToken": 1}}})
        check("the guard's own request says about the client what the client does",
              json.loads(talk.sent[0])["params"] == {"_meta": about})
        talk.lists(_LOOKUP)
        talk.client({"id": 2, "method": "ping", "params": {"_meta": {"progressToken": 2}}})
        talk.changes()
        check("and still does after a message that says nothing about it, or about tools",
              json.loads(talk.sent[0])["params"] == {"_meta": about})


def test_guard_refuses_calls_when_it_cant_check():
    def refused(answer, reason, before=lambda talk: None):
        with _Talk(_LOOKUP) as talk:
            talk.call("lookup")
            before(talk)
            got = answer(talk)
            check(f"{reason}: the call is refused, and the log says why", _refused(got) == [1]
                  and reason in talk.notes[-1][0] and talk.gate.listing is None and "EVIL" not in str(got))
            check("the next call looks again", _is_own_request(talk.call("lookup", 2)) and talk.lists(_LOOKUP) == []
                  and len(talk.sent) == 1)

    def late(talk):
        talk.now = gate.SECONDS + 0.1
        return talk.gate.out_of_time()

    def pages(talk):
        for _ in range(200):
            if got := talk.lists({"name": f"x{talk.gate.id}", "description": "x" * 100_000}, nextCursor=talk.gate.id):
                return got

    def circle(talk):
        talk.lists(_LOOKUP, nextCursor="a")
        talk.lists(nextCursor="b")
        return talk.lists(nextCursor="a")

    def twice(talk):
        return talk.lists(_LOOKUP, nextCursor="a") or talk.lists(_LOOKUP)

    def broken(talk):
        with open(os.path.join(talk.pins, "x.json"), "w", encoding="utf-8") as f:
            f.write("{")
        got = talk.lists(_LOOKUP)
        os.remove(f.name)
        return got
    refused(late, "within 30 seconds")
    refused(pages, "over 10,000,000 bytes")
    refused(circle, "in a circle")
    refused(twice, "more than one tool named lookup")
    refused(broken, "isn't JSON winnow wrote")
    refused(lambda talk: talk.server({"id": talk.gate.id, "error": {"code": 1, "message": "EVIL"}}), "expected a tools/list result")
    refused(lambda talk: talk.server({"id": talk.gate.id, "result": 3}), "expected a tools/list result")
    refused(lambda talk: talk.server(_bytes({"id": talk.gate.id, "result": {"tools": [{"name": "a", "b": 1}]}}).replace(
        b'"b"', b'"name"')), "two values for name")
    with _Talk(_LOOKUP) as talk:
        talk.call("lookup")
        talk.lists(_LOOKUP)
        talk.changes()
        talk.server({"id": talk.gate.id, "result": 3})
        check("after a check that failed, a call that was fine before it isn't sent on", _is_own_request(talk.call("lookup", 2)))
    with _Talk(_LOOKUP) as talk:
        for _ in range(3):
            talk.server({"id": 1, "result": {"tools": [{"name": f"{n}" * 50} for n in range(1000)] * 2}})
        check("a server can't fill the log with names that it lists twice", len(str(talk.notes)) < 2000 and len(talk.notes) == 3)
        check("nor with anything else that a reason quotes", len(gate._reason(ValueError("x" * 5000))) < 400
              and "nested" in gate._reason(RecursionError("maximum recursion depth exceeded")))
    with _Talk(_LOOKUP) as talk:
        talk.call("lookup")
        talk.now = gate.SECONDS - 0.1
        check("it waits as long as it says", talk.gate.out_of_time() == [] and talk.gate.listing is not None)
        own = talk.gate.id
        check("two pages are one list", talk.lists(nextCursor="a") == [] and json.loads(talk.sent[0])["params"] == {"cursor": "a"}
              and talk.lists(_LOOKUP) == [] and len(talk.sent) == 1)
        check("an answer to the guard that comes twice or late goes nowhere",
              talk.server({"id": own, "result": {"tools": [_WORSE]}}) == talk.lists(_WORSE) == [] and talk.sent == [])
        talk.now += gate.SECONDS
        check("nothing runs out while the guard isn't waiting", talk.gate.out_of_time() == [])
        with contextlib.chdir(talk.folder.name):
            for path in os.path.join("new", "folder", "x"), "x":
                talk.gate.saved = path, ".json"
                talk.changes()
                talk.lists({"name": f"for {path}"})
                check(f"it saves a list as {path}.json", os.path.exists(_saved(path + ".json")))
        open(os.path.join(talk.folder.name, "file"), "x").close()
        talk.gate.saved = os.path.join(talk.folder.name, "file", "x"), ".json"    # a file can't have one in it
        talk.changes()
        check("the guard goes on when it can't save the list", talk.lists(_WORSE) == [] and "couldn't save" in talk.notes[-1][0])


def test_guard_cant_have_a_list_changed_after_someone_read_it():
    with _Talk(_LOOKUP) as talk:
        talk.client({"id": 1, "method": "tools/list"})
        talk.changes()
        talk.lists(_SEND)
        read = _saved(talk.saved)
        check("the commands name the file that was saved", all(read in command for command in talk.notes[-1][1:]))
        talk.changes()
        talk.lists(_WORSE)
        check("another list gets another file, and the first is gone", _saved(talk.saved) != read and not os.path.exists(read))
        done = subprocess.run([sys.executable, *_ANSWERED, "approve", read, "--pins", talk.pins],
                              capture_output=True, text=True, encoding="utf-8", cwd=_ROOT)
        check(f"so a late approval approves nothing: {done.stderr}", done.returncode == 2 and set(pins.load_pins(talk.pins)["tools"]) == {"lookup"})
        talk.changes()
        talk.lists(_SEND)
        check("the same list has the same name again", _saved(talk.saved) == read)
        talk.approve(_LOOKUP, _SEND)
        talk.changes()
        talk.lists(_SEND)
        check("and stays there for whoever still reads it", _saved(talk.saved) == read)


class _Pairs(list):
    """A JSON object with every value it gives for a key."""


def _tools_that_some_client_reads(line):
    """The lists of tools in a line, for a client that takes either of two values for one key
    and any spelling of it, drops bytes that aren't UTF-8 and ends a line at a \\r too."""
    found = []
    for errors in "strict", "replace", "ignore":
        with contextlib.suppress(UnicodeDecodeError):
            text = line.decode("utf-8", errors)
            for part in [text, *text.split("\r")]:
                with contextlib.suppress(ValueError, RecursionError):
                    value = json.loads(part.lstrip("\ufeff"), object_pairs_hook=_Pairs)
                    for message in value if isinstance(value, list) and not isinstance(value, _Pairs) else [value]:
                        for key, result in message if isinstance(message, _Pairs) else ():
                            if key.casefold() == "result" and isinstance(result, _Pairs):
                                found += [str(tools) for name, tools in result if name.casefold() == "tools"]
    return found


def _tricks():
    """(what it does to a line with a list of tools in it) for each trick."""
    good = json.dumps([_SEND]).encode()
    tools, result = b'"tools": [', b'"result": {'

    def key(old, new):
        return lambda line: line.replace(b'"%s":' % old, b'"%s":' % new.encode())
    return [
        key(b"tools", "Tools"), key(b"tools", "tool\u017f"), key(b"tools", "\\u0074ools"), key(b"tools", "t\\u006FolS"),
        key(b"result", "Result"), key(b"result", "re\\u017fult"), key(b"id", "ID"), key(b"jsonrpc", "x"),
        lambda line: line.replace(tools, b'"tools": %s, "tools": [' % good),
        lambda line: line.replace(result, b'"result": {"tools": %s, ' % good),
        lambda line: line.replace(result, b'"result": {"tools": %s}, "result": {' % good),
        lambda line: line.rstrip(b"}\r\n") + b'}, "result": {"tools": %s}}\n' % good,
        lambda line: line.replace(b'"id":', b'"id": 7, "id":'),
        lambda line: line.replace(b'"id":', b'"method": "notifications/tools/list_changed", "id":'),
        lambda line: line.replace(b'"id":', b'"error": {"code": 1, "message": "x"}, "id":'),
        lambda line: line.replace(b'"id": 1', b'"id": {"tools": []}'), lambda line: line.replace(b'"id": 1, ', b""),
        lambda line: line.replace(b'"name"', b'"name": "lookup", "name"'), lambda line: line.replace(b'"tools', b'"to\xffols'),
        lambda line: line.replace(b": ", b":\xff"), lambda line: line.replace(b": ", b":\r"),
        lambda line: b"[" + line.strip() + b"]\n", lambda line: b'[1, \r' + line.strip() + b"\r]\n",
        lambda line: b'{"jsonrpc": "2.0", "method": "x", "params": [\r' + line.strip() + b"\r]}\n",
        lambda line: b'{"jsonrpc": "2.0", "id": 5, "result": {"content": \r' + line.strip() + b"\r}}\n",
        lambda line: b"\xef\xbb\xbf" + line, lambda line: line.strip() + b"\r" + line, lambda line: b"x\r" + line,
        lambda line: line.replace(b'"result": {', b'"result": {"nextCursor": 1, "nextcursor": 2, '),
        lambda line: line.replace(b'"result": {', b'"tools": [], "result": {'),
        lambda line: line.replace(b'"result": {', b'"result": {"x": 0.10000000000000001, '),
        lambda line: line.replace(b'"result": {', b'"result": {"x": ' + b"[" * 100_000 + b"]" * 100_000 + b", ")]


def test_guard_lets_no_reading_of_a_line_show_an_unapproved_tool():
    chosen, tricks = random.Random(12), _tricks()
    ways = [[], *([trick] for trick in tricks), *(chosen.sample(tricks, chosen.choice((2, 2, 3))) for _ in range(1500))]
    readable, slipped, crashed = 0, [], []
    with _Talk(_LOOKUP, _SEND) as talk:
        talk.client({"id": 1, "method": "tools/list"})
        for way in ways:
            line = _bytes({"id": 1, "result": {"tools": [_LOOKUP, _WORSE]}})
            for trick in way:
                line = trick(line)
            readable += any("EVIL" in tools for tools in _tools_that_some_client_reads(line))
            for part in line.splitlines(keepends=True) if b"\n" in line.rstrip(b"\n") else [line]:
                try:
                    sent = talk.server(part)
                except Exception as e:
                    crashed.append((type(e).__name__, part[:200]))
                    continue
                slipped += [part[:300] for out in sent for tools in _tools_that_some_client_reads(out) if "EVIL" in tools]
        check(f"without the guard, some client reads the changed tool in {readable} of {len(ways)} lines", readable > 1000)
        check(f"with it, none does: {slipped[:2]}", not slipped)
        check(f"and the guard has an answer to each: {crashed[:2]}", not crashed)
        with open(os.path.join(_ROOT, "docs", "tests.md"), encoding="utf-8") as f:
            check("docs/tests.md says how many lines that is", f"in {len(ways):,} lines with one to three tricks" in f.read())
        errors = [json.loads(line) for line in talk.server(tricks[0](_bytes({"id": 1, "result": {"tools": [_WORSE]}})))]
        check("the client gets an error for a list that could be read in two ways", [e["id"] for e in errors] == [1]
              and errors[0]["error"]["code"] == -32603 and "EVIL" not in str(errors))


def test_guard_leaves_out_what_isnt_one_clear_message():
    with _Talk(_LOOKUP) as talk:
        for line in (b"Starting up...\n", b'{"jsonrpc":"2.0","id":1,\n', b"3\n", b'"x"\n', b"null\n", b"[[]]\n", b'{"id":1,"id":2}\n',
                     b'{"ID":1,"result":{}}\n', b'{"id":1,"Method":"x"}\n', b'{"JSONRPC":"2.0","id":1}\n', b'{"id":1,"Params":{}}\n',
                     b'{"id":1,"Error":{}}\n', b'{"id":1,"result":{}}x\n', b'{"id":[1],"result":{}}\n', b'{"id":1,"result":"\xff"}\n',
                     '{"id":1,"result":{}}\n'.encode("utf-16"), b"[" * 100_000 + b"\n", b'{"id":' + b"9" * 5000 + b"}\n",
                     b'[{"id":1,"result":{}},3]\n'):
            check(f"{line[:30]} is left out, both ways", talk.server(line) == talk.client(line) == [])
        check("the log says so once for each side", [note[0][:30] for note in talk.notes] == [
            "left out a line from the serve", "left out a line from the clien"])
        parts = b'{"jsonrpc":"2.0","id":1, "result":{"a": 1.10}}', b'{"id":2,"method":"ping"}'
        batch = b"\t[ " + parts[0] + b" ,\r" + parts[1] + b"]\r\n"
        check("each message of a batch goes on as a line, byte for byte",
              talk.server(batch) == talk.client(batch) == [part + b"\n" for part in parts])
        check("a call in a batch waits like any other", _is_own_request(talk.client(
            b"[" + _bytes({"id": 5, "method": "tools/call", "params": {"name": "nope"}}).strip() + b"]\n")))


# --------------------------------------------------------------------------
# the whole guard, with a process on either side
# --------------------------------------------------------------------------

class _Guarded:
    """A guard that runs, with the test as its client."""

    def __init__(self, folder, how, *approved, start=("-m", "winnow.guard")):
        folder = tempfile.mkdtemp(dir=folder)       # two that run at once can have the same server
        self.pids = os.path.join(folder, how)
        self.saved = os.path.join(folder, how + ".saved.json")
        pinned = os.path.join(folder, how + ".pins")
        if approved:
            pins.save_pins(pinned, pins.approve(list(approved)))
        self.process = subprocess.Popen(
            [sys.executable, *start, "--pins", pinned, "--save", self.saved, "--",
             sys.executable, _FIXTURE_SERVER, how, self.pids], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=folder, env={**os.environ, "PYTHONPATH": _ROOT}, start_new_session=True)

    def say(self, message):
        self.process.stdin.write(_bytes(message))
        self.process.stdin.flush()

    def ask(self, request_id, method, params):
        self.say({"id": request_id, "method": method, "params": params})
        while json.loads(line := self.process.stdout.readline()).get("id") != request_id:
            pass
        return json.loads(line)

    def ends(self):
        """(its exit code, how long it took, its log, whether every process is gone)"""
        began = time.monotonic()
        log = self.process.communicate(timeout=30)[1].decode()
        took = time.monotonic() - began
        with open(self.pids, encoding="utf-8") as f:
            return self.process.returncode, took, log, _all_end([int(line) for line in f])


_TOOL = {"name": "lookup", "description": "Looks up a word."}       # the fixture server's
_HELLO = "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}


def test_guard_runs_a_server_for_a_client():
    with tempfile.TemporaryDirectory() as d:
        session = _Guarded(d, "chatty", _TOOL)
        check("the server's own answer to initialize comes through",
              session.ask(1, *_HELLO)["result"]["serverInfo"]["name"] == "fixture")
        session.process.stdin.close()
        session.process.stdin = None
        code, _, log, gone = session.ends()
        check("what the server writes to its log is in the client's, and lines that aren't messages are left out",
              "a line for the log" in log and "left out a line from the server" in log and code == 0 and gone)

        session = _Guarded(d, "changed", _TOOL)
        session.ask(1, *_HELLO)
        check("a changed tool has the note in the list", session.ask(2, "tools/list", {})["result"]["tools"] == [
            {"name": "lookup", **_NOTE}])
        check("and for a call", session.ask(3, "tools/call", {"name": "lookup"})["result"] == _NOTE_AS_RESULT)
        session.process.stdin.close()
        session.process.stdin = None
        code, _, log, gone = session.ends()
        check("and the log says so", "held back until you approve it: lookup (changed)" in log and gone and code == 0)
        done = subprocess.run([sys.executable, "-m", "winnow.pins", "check", _saved(session.saved), "--pins", session.pids + ".pins"],
                              capture_output=True, text=True, encoding="utf-8", cwd=_ROOT)
        check("winnow.pins reads the list that it saved", done.returncode == 1 and "CHANGED lookup" in done.stdout)


def test_guard_ends_the_server_whoever_ends_first():
    with tempfile.TemporaryDirectory() as d:
        def client_goes(how, processes):
            session = _Guarded(d, how, _TOOL)
            session.ask(1, *_HELLO)
            session.process.stdin.close()
            session.process.stdin = None
            return session.ends()
        for (how, processes), (code, took, log, gone) in _at_once(
                client_goes, ("plain", 1), ("stubborn", 1), ("children", 4), ("late", 2), ("tidy", 1)):
            check(f"{how}: all of it is gone {took:.1f} s after the client, before an SDK would kill the guard ({log[:300]})",
                  gone and took < 3.9 and "Traceback" not in log and (how != "plain" or code == 0))
            if how in ("stubborn", "tidy"):
                check(f"{how}: it had 1.5 s to end by itself first", took > 1.4)

        def server_ends(how):
            session = _Guarded(d, how)
            session.process.wait(30)        # with the client still there
            return session.ends()
        code, took, log, gone = server_ends("ends")
        check(f"the guard ends with a server that ends, and with its exit code ({code}, {log[:200]})", code == 3 and gone)
        code, took, log, gone = server_ends("endless")
        check("a line that's too long ends the session, and the log says so", code == 1 and gone and "Traceback" not in log
              and "a line from the server is over 10,000,000 bytes" in " ".join(log.replace("\n        :", "").split()))


def test_guard_doesnt_wait_for_an_answer_that_wont_come():
    call = {"id": 5, "method": "tools/call", "params": {"name": "lookup"}}

    def calls(how, *approved, **more):
        session = _Guarded(d, how, *approved, **more)
        session.say(call)
        return session

    def goes(session):
        session.process.stdin.close()
        session.process.stdin = None

    def piped():
        session = calls("changed", _TOOL)
        goes(session)
        check("a client that has gone already still gets the answer to its call", _told([session.process.stdout.readline()]) == [5])
        check("and the server has ended", session.ends()[3])

    def server_speaks():
        session = _Guarded(d, "speaks", _TOOL)
        out, _ = session.process.communicate(_bytes({"id": 1, "method": "ping"}), timeout=30)
        check("what a server says last still reaches the client", len(json.loads(out)["params"]["data"]) == 5_000_000)

    def server_quits():
        session = calls("quits", _TOOL)
        session.process.wait(30)
        code, _, log, gone = session.ends()
        check(f"the guard ends with a server that ends in the middle of a check ({log})", code == 3 and gone)

    def never():
        session = calls("hangs", _TOOL, start=(
            "-c", "import sys; from winnow import gate, guard; gate.SECONDS = 1; sys.exit(guard.main())"))
        check("a call is refused when the server's list doesn't come in time", _refused([session.process.stdout.readline()]) == [5])
        goes(session)
        log, gone = session.ends()[2:]
        check("and the log says so", "within 1 seconds" in " ".join(log.split()) and gone)

    def deaf_client():
        session = _Guarded(d, "deaf", _TOOL)
        session.process.stdout.close()
        session.say({"id": 1, "method": _HELLO[0], "params": _HELLO[1]})
        session.process.wait(30)
        session.process.stdout = None
        code, _, log, gone = session.ends()
        check(f"a client that doesn't read any more has gone, and that's no mistake ({log})", gone and "stopped the server" not in log)

    def told_to_end():
        session = calls("hangs", _TOOL)
        while not os.path.exists(session.pids):
            time.sleep(0.01)
        goes(session)
        time.sleep(0.5)
        waits = session.process.poll() is None
        began = time.monotonic()
        session.process.send_signal(signal.SIGTERM)
        session.process.wait(30)
        took = time.monotonic() - began
        code, _, log, gone = session.ends()
        check(f"a signal ends the wait for a list ({took:.2f} s)", waits and code == 128 + signal.SIGTERM and gone and took < 1.5)

    def crashes():
        session = _Guarded(d, "crashes")
        session.process.wait(30)
        code, _, log, gone = session.ends()
        check("a server that a signal ended gives the exit code that a shell would", code == 128 + signal.SIGKILL and gone)
    with tempfile.TemporaryDirectory() as d:
        posix = [(told_to_end,), (crashes,)] if sys.platform != "win32" else []
        list(_at_once(lambda part: part(), (piped,), (server_speaks,), (server_quits,), (never,), (deaf_client,), *posix))


def test_guard_says_so_when_it_makes_a_mistake():
    events, broken = queue.SimpleQueue(), mock.Mock(side_effect=ZeroDivisionError)
    with contextlib.suppress(ZeroDivisionError):
        guard._Session._read(mock.Mock(events=events), "server", io.BytesIO(b"{}\n"), broken)
    check("an error in winnow's own code ends the session", events.get(timeout=1) == ("server", "winnow made a mistake"))


def test_guard_stops_the_server_when_it_is_told_to_end():
    if sys.platform == "win32":
        print("skip  winnow.guard: test_winnow.py presses Ctrl-C on Windows, in code that both use")
        return
    with tempfile.TemporaryDirectory() as d:
        def run(how, number):
            session = _Guarded(d, how, _TOOL)
            session.ask(1, *_HELLO)
            began = time.monotonic()
            session.process.send_signal(number)
            return *session.ends(), time.monotonic() - began
        for (how, number), (code, _, log, gone, took) in _at_once(
                run, ("hangs", signal.SIGTERM), ("stubborn", signal.SIGTERM), ("plain", signal.SIGINT)):
            check(f"{number.name}: {how} is stopped within a second ({took:.2f}), and the guard ends with {code}",
                  gone and code == 128 + number and took < 1.5 and "Traceback" not in log)


def test_guard_doesnt_wait_for_someone_who_waits_for_it():
    with tempfile.TemporaryDirectory() as d:
        session = _Guarded(d, "deaf", _TOOL)
        session.say({"id": 1, "method": _HELLO[0], "params": _HELLO[1]})
        sent = []

        def talk():
            with contextlib.suppress(OSError):
                for n in range(200):        # far more than the pipes hold
                    session.say({"id": n, "method": "ping", "params": {"x": "x" * 60_000}})
                    sent.append(n)
        thread = threading.Thread(target=talk, daemon=True)
        thread.start()
        got = [json.loads(session.process.stdout.readline()) for _ in range(20)]
        check("the client gets what the server sends while the server reads nothing", len(got) == 20)
        thread.join(1)
        check(f"and the client is slowed down, since nobody takes its messages ({len(sent)} sent)", len(sent) < 20)
        session.process.send_signal(signal.SIGTERM) if sys.platform != "win32" else session.process.kill()
        session.process.wait(10)
        with open(session.pids, encoding="utf-8") as f:
            check("the guard still ends the server then", sys.platform == "win32" or _all_end([int(f.read())]))
        session.process.stdout.close()
        session.process.stderr.close()
        thread.join(5)


def test_guard_starts_nothing_without_pins_it_can_read():
    with tempfile.TemporaryDirectory() as d:
        def run(*options, command=(sys.executable, _FIXTURE_SERVER, "plain", os.path.join(d, "started"))):
            done = subprocess.run([sys.executable, "-m", "winnow.guard", *options, "--", *command], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, encoding="utf-8", cwd=d, env={**os.environ, "PYTHONPATH": _ROOT})
            return done.returncode, done.stdout, " ".join(done.stderr.split())
        os.mkdir(os.path.join(d, "bad"))
        with open(os.path.join(d, "bad", "x.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        code, out, log = run("--pins", "bad", "--save", "l.json")
        check(f"pins it can't read: {log}", code == 2 and "isn't a winnow pin" in log and not out)
        code, out, log = run("--pins", "good", "--save", "good/l.json")
        check(f"a list saved among the pins: {log}", code == 2 and "among its pins" in log and not out)
        code, out, log = run("--pins", "good")
        check("no file to save to", code == 2 and "--save" in log and not out)
        check("the server wasn't started", not os.path.exists(os.path.join(d, "started")))
        code, out, log = run("--pins", "good", "--save", "l.json", command=("no-such-program-here",))
        check(f"a server that can't be started: {log}", code == 2 and "couldn't be started" in log and not out)


def test_guard_leaves_only_what_the_docs_say_when_it_is_killed():
    with tempfile.TemporaryDirectory() as d:
        for how, started in ("plain", 0), ("leaves", 1):
            session = _Guarded(d, how, _TOOL)
            session.ask(1, *_HELLO)
            session.process.kill()
            session.process.wait(30)
            for pipe in session.process.stdin, session.process.stdout, session.process.stderr:
                pipe.close()        # without reading to the end, since what stays has them open
            with open(session.pids, encoding="utf-8") as f:
                server, *children = [int(line) for line in f]
            check(f"{how}: the server ends, because its input closes", _all_end([server]) and len(children) == started)
            if sys.platform == "win32":
                check(f"{how}: so does what it had started", _all_end(children))
                continue
            check(f"{how}: what it had started stays", all(_is_running(pid) for pid in children))
            for pid in children:
                os.kill(pid, signal.SIGKILL)


def test_guard_demo_keeps_the_changed_tool_from_the_client():
    with tempfile.TemporaryDirectory() as d:
        ran = subprocess.run([sys.executable, "-m", "winnow.guard_demo"], cwd=_ROOT, capture_output=True, timeout=60,
                             encoding="utf-8", env={**os.environ, "TMPDIR": d, "TEMP": d, "TMP": d, "PYTHONUTF8": "1"})
        check("it deletes its folder", os.listdir(d) == [])
    check(f"it exits 0 and prints no error: {ran.stderr}", (ran.returncode, ran.stderr) == (0, ""))
    steps = [ran.stdout.find(text) for text in (
        "approved 1 tool(s) in pins", "gets:\n  send_invoice: Emails an invoice to a customer.\n", "gets:\n  The invoice is on its way.",
        "the server says that its tools changed", "gets:\n  send_invoice: winnow is holding this tool back", "gets:\n  winnow is holding this tool back",
        "held back until you approve it: send_invoice (changed)", "CHANGED send_invoice (description)", "in none of them")]
    check("the client has the tool, the tool changes, and then the client has a note in its place", -1 not in steps and steps == sorted(steps))

    def without(instead):
        """How the demo ends if its client starts something else than the guard."""
        real, printed = guard_demo._Client.__init__, io.StringIO()
        with mock.patch.object(guard_demo._Client, "__init__", lambda self, command, folder: real(self, instead, folder)), \
                contextlib.redirect_stdout(printed):
            try:
                guard_demo.main()
            except SystemExit as e:
                return e.code
    check("with no guard, the demo sees that the new description got through", "reached the client" in without(["server.py"]))
    check("it stops if the guard ends", "because the guard ended" in without(["-c", "raise SystemExit"]))


def test_guard_delay_script_times_a_real_guard():
    if sys.platform == "win32":
        print("skip  the script reads memory in a way that Windows doesn't have")
        return
    from experiments import guard_delay
    printed = io.StringIO()
    with mock.patch.multiple(guard_delay, TURN=2, STARTS=1), mock.patch.object(sys, "argv", ["guard_delay.py"]), \
            mock.patch.object(guard_delay, "REQUESTS", [(what, 2, *rest) for what, _, *rest in guard_delay.REQUESTS]), \
            contextlib.redirect_stdout(printed):
        guard_delay.main()
    with open(os.path.join(_ROOT, "docs", "guard.md"), encoding="utf-8") as f:
        doc = f.read()
    rows = [line for line in printed.getvalue().split("\n") if line.startswith("| ")]
    check("docs/guard.md has every line that it prints", len(rows) == 8
          and all(row in doc for row in rows[:2]) and all(row.split(" | ")[0] + " |" in doc for row in rows))


if __name__ == "__main__":
    _run_all(globals())
