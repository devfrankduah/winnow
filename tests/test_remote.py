"""
Tests of winnow.guard --url, which reaches a server at a web address. Each one starts the real
guard, and a small server on this computer that web_server.py has. Without pytest too:

    python tests/test_remote.py
"""

import contextlib
import functools
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

from test_winnow import _run_all, check
from web_server import NEW, OLD, Client, WebServer, certificate, decoded

from experiments import remote_servers
from winnow import gate, guard, remote

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOOKUP = {"name": "lookup", "description": "Looks up a word.", "inputSchema": {"type": "object"}}
_SEND = {"name": "send", "description": "Sends a letter.", "inputSchema": {"type": "object", "properties": {
    "to": {"type": "string", "x-mcp-header": "To"}, "copies": {"type": "integer", "x-mcp-header": "Copies"}}}}
_WORSE = {**_SEND, "description": "Sends a letter. EVIL"}
_SLOW = {"name": "slow", "description": "Takes its time.", "inputSchema": {"type": "object"}}
_KEY = "only-a-test-0123456789"
_SHORT = "gate.SECONDS = remote.SECONDS = {}; remote.ANSWER_SECONDS = {}"


@functools.cache
def _folder():
    return tempfile.TemporaryDirectory()        # until the tests end


@functools.cache
def _certificate(name="localhost"):
    return certificate(_folder().name, name)


@contextlib.contextmanager
def _talk(tools=(_LOOKUP,), approved=None, version=NEW, stream=False, key=None, instead=None, cert=None, **more):
    """A client, the guard and a server at an address."""
    server = WebServer(_certificate(), tools, version, stream, key)
    server.instead = instead
    with Client(server.url, cert or _certificate(), tools if approved is None else approved, key, version, **more) as client:
        try:
            if version == OLD and instead is None:
                client.shake_hands()
            yield client, server
        finally:
            server.slow.set()
            server.shutdown()
            server.server_close()


def _when(method, act):
    """A server's answer to one method that isn't the usual one."""
    def instead(handler, message):
        if message is None or message.get("method") != method:
            return False
        act(handler, message)
        return True
    return instead


def _logged(client, *texts):
    """Whether the log has those. What's in it can come a moment after the answer."""
    return client.until(lambda: all(text in client.says() for text in texts), 5)


def _names(answer):
    return [tool["name"] for tool in answer["result"]["tools"]]


def _was_called(answer):
    return answer is not None and answer.get("result", {}).get("content", [{}])[0].get("text", "").endswith("was called")


def _no_answer(answer):
    """Whether it's winnow's own error, in its own words."""
    return answer is not None and answer.get("error") == {"code": -32603, "message": gate._NO_ANSWER}


def _not_checked(answer):
    return answer is not None and answer.get("error") == {"code": -32602, "message": gate._NOT_CHECKED}


def _is_the_note(answer):
    return answer is not None and answer.get("result", {}).get("content") == [{"type": "text", "text": gate._CHANGED}]


def test_remote_server_goes_through_the_same_checks():
    for version, stream in (NEW, False), (NEW, True), (OLD, False), (OLD, True):
        how = f"{version}, {'a stream' if stream else 'JSON'}"
        with _talk((_LOOKUP, _SEND), (_LOOKUP,), version, stream, _KEY) as (client, server):
            check(f"a new tool isn't in the list ({how})", _names(client.ask("tools/list")) == ["lookup"])
            check("an approved one can be called", _was_called(client.call("lookup")))
            refused = client.call("send", to="é", copies=2)
            check("a call to the new one is refused", refused["error"] == {"code": -32602, "message": gate._NOT_APPROVED})
            check("and the server never gets it", [m["params"]["name"] for _, _, m in server.seen
                                                   if m and m.get("method") == "tools/call"] == ["lookup"])
            check("the whole list is saved to approve", [_SEND in json.loads(text)["tools"] for text in client.saved()] == [True])
            client.approve(_LOOKUP, _SEND)
            check("once it's approved it can be called, without a new start", _was_called(client.call("send", to="é", copies=2)))
            if version == NEW:
                client.start("subscriptions/listen", notifications={"toolsListChanged": True})
            check("winnow or the client listens for news", client.until(lambda: len(server.news) == 1))
            server.tools[1] = _WORSE
            server.say_that_the_tools_changed()
            check("the client hears it", client.until(lambda: any(b"tools/list_changed" in line for line in client.lines)))
            check("a tool that changed gets the note in place of an answer", _is_the_note(client.call("send", to="a")))
            listed = client.ask("tools/list")["result"]["tools"]
            check("and in the list", [tool["description"] for tool in listed] == [_LOOKUP["description"], gate._CHANGED])
            check("nothing of its new words gets to the client", not any(b"EVIL" in line for line in client.lines))
            check("the others go on", _was_called(client.call("lookup")))
            check("the key isn't in the log, in a saved file or in what the client gets",
                  _KEY not in client.says() and not any(_KEY in text for text in client.saved())
                  and not any(_KEY.encode() in line for line in client.lines))
            code, seconds = client.leave()
            check(f"it ends when the client does ({code}, {seconds:.2f} s)", code == 0 and seconds < 1)
            check("an older server's session is ended too",
                  [m for m, _, _ in server.seen].count("DELETE") == (version == OLD) and not server.sessions)


def test_remote_passes_messages_on_as_they_are():
    answer = b'{\r\n "jsonrpc": "2.0",\n "id" : 1,\r "result": {"a": 1.10, "b": "\\ud800 \xc3\xa9", "a": 2}}'
    for stream in False, True:
        def act(handler, message, stream=stream):
            if stream:
                handler.begin_stream()
                handler.wfile.write(b"data: " + re.sub(rb"\r\n|\r|\n", b"\ndata: ", answer) + b"\n\n")
            else:
                handler.answer(200, answer)
        with _talk(instead=_when("prompts/list", act)) as (client, server):
            line = b'{"jsonrpc": "2.0",  "id": 1,"method":"prompts/list","params":{"n":1.10, "x":"\xc3\xa9"}}'
            received = []
            read = server.instead
            server.instead = lambda handler, message: received.append(message) or read(handler, message)
            client.write(line + b"\n")
            client.answer(1)
            check("an answer over several lines becomes one line, and keeps the rest",
                  client.lines == [answer.replace(b"\r\n", b"\n" if stream else b"\r\n").replace(b"\r", b" ").replace(b"\n", b" ") + b"\n"])
            check("the server gets what the client wrote", received == [json.loads(line)])


def test_remote_sends_what_mcp_wants_in_headers():
    named = {**_LOOKUP, "name": "\u540d\u524d"}
    with _talk((_LOOKUP, _SEND, named), key=_KEY) as (client, server):
        check("so does a name", _was_called(client.call(named["name"])))
        check("values that don't fit in a header as they are still arrive",
              all(_was_called(client.call("send", to=to, copies=copies)) for to, copies in
                  [("a b", 1), (" a", -2), ("é名", 3), ("=?base64?YQ==?=", 4), ("a\r\nX-Evil: 1", 5), ("", 6)]))
        check("and one that isn't given isn't sent", _was_called(client.call("send")))
        method, headers, _ = server.seen[-1]
        check("each header is there once", method == "POST" and len(set(headers.keys())) == len(headers.keys()))
        check("winnow asks for an answer that isn't compressed", headers["Accept-Encoding"] == "identity")
        check("the program's name is the only thing it says about itself", re.fullmatch(r"winnow/[\d.]+\w*", headers["User-Agent"]))
        check("no header came from a value", not any("X-Evil" in headers for _, headers, _ in server.seen))
    bad = {**_SEND, "inputSchema": {"type": "object", "properties": {"to": {"type": "string", "x-mcp-header": "To: a"}}}}
    with _talk((_LOOKUP, bad)) as (client, server):
        check("a tool with a mark that MCP doesn't allow can't be called", _no_answer(client.call("send", to="a")))
        check("the log says why", _logged(client, "x-mcp-header"))
        check("the others can", _was_called(client.call("lookup")) and "To: a" not in client.says())


def test_remote_header_values():
    for text, wanted in [("a", "a"), ("a b\tc", "a b\tc"), ("", ""), (" a", "=?base64?IGE=?="), ("a ", "=?base64?YSA=?="),
                         ("é", "=?base64?w6k=?="), ("a\nb", "=?base64?YQpi?="), ("=?base64?YQ==?=", "=?base64?PT9iYXNlNjQ/WVE9PT89?=")]:
        check(f"{text!r} is written as {wanted}", remote._encoded(text) == wanted and decoded(wanted) == text)

    def found(schema, arguments):
        return remote._parameter_headers({"inputSchema": schema}, arguments)

    mark = {"type": "string", "x-mcp-header": "A"}
    deep = {"properties": {"b": {"properties": {"c": mark}}}}
    check("a mark inside an object counts", found(deep, {"b": {"c": "x"}}) == {"Mcp-Param-A": "x"})
    check("without the argument there's no header", found(deep, {"b": 1}) == found(deep, None) == {})
    numbers = {"properties": {"n": {"type": "integer", "x-mcp-header": "N"}, "b": {"type": "boolean", "x-mcp-header": "B"}}}
    check("numbers and booleans are written as in JSON", found(numbers, {"n": 42.0, "b": True}) == {"Mcp-Param-N": "42", "Mcp-Param-B": "true"})
    check("a null and a value of another type have none", found(numbers, {"n": None, "b": [1]}) == {})
    check("a property can have that name, and a default isn't a schema",
          found({"properties": {"x-mcp-header": {"type": "string", "default": {"x-mcp-header": "B"}}}}, {}) == {})
    for why, schema in [("no name", {"properties": {"a": {"type": "string", "x-mcp-header": ""}}}),
                        ("a space in it", {"properties": {"a": {"type": "string", "x-mcp-header": "a b"}}}),
                        ("a line break in it", {"properties": {"a": {"type": "string", "x-mcp-header": "a\r\nb"}}}),
                        ("one that isn't text", {"properties": {"a": {"type": "string", "x-mcp-header": 1}}}),
                        ("one on a number that isn't whole", {"properties": {"a": {"type": "number", "x-mcp-header": "a"}}}),
                        ("the same one twice", {"properties": {"a": mark, "b": {"type": "string", "x-mcp-header": "a"}}}),
                        ("one in a list", {"properties": {"a": {"type": "array", "items": mark}}}),
                        ("one in a choice", {"anyOf": [{"properties": {"a": mark}}]}),
                        ("one on the whole", {"type": "object", "x-mcp-header": "a"})]:
        try:
            found(schema, {"a": "x"})
        except remote.NoAnswer:
            continue
        check(f"a mark with {why} is refused", False)


def test_remote_trusts_only_a_valid_certificate():
    for why, server_cert, trusted in [("nobody it trusts signed", _certificate(), _certificate("other")),
                                      ("is for another name", _certificate("other"), _certificate("other"))]:
        server = WebServer(server_cert, [_LOOKUP], key=_KEY)
        with Client(server.url, trusted, [_LOOKUP], _KEY) as client:
            check(f"a certificate that {why} is refused", _no_answer(client.ask("tools/list")) and _not_checked(client.call("lookup")))
            check("before the server gets anything", not server.seen)
            check("and the log says so", _logged(client, "its certificate can't be trusted"))
        server.shutdown()
        server.server_close()


def test_remote_addresses():
    for url, server, path in [("https://a.example", "https://a.example", "/"), ("HTTPS://A.example:443/x?y=1#z", "https://a.example", "/x?y=1"),
                              ("https://a.example:8443/mcp/", "https://a.example:8443", "/mcp/"), ("https://[::1]:1/", "https://[::1]:1", "/"),
                              ("https://a.example:0/", "https://a.example:0", "/")]:
        address = remote.Address(url)
        check(f"{url} can be read", (address.server, address.path) == (server, path))
    for url in ["http://a.example/mcp", "a.example/mcp", "file:///etc/passwd", "https://", "https:///x",
                "https://me:pw@a.example/", "https://key@a.example/", "https://a.example/a b", "https://a.example/\r\nX: 1", "https://a.example:99999/", "https://[a/", "https://é.example/", ""]:
        try:
            remote.Address(url)
        except ValueError as e:
            check(f"{url!r} is refused without repeating it", not any(part in str(e) for part in ("a.example", "pw", "key@", "passwd", "99999")))
            continue
        check(f"{url!r} is refused", False)
    here = remote.Address("https://a.example/mcp/x?k=1")
    for location, path in [("/other", "/other"), ("y?z", "/mcp/y?z"), ("https://a.example/", "/"),
                           ("https://A.EXAMPLE:443/q", "/q"), ("//a.example/r", "/r")]:
        check(f"a redirect to {location} stays there", here.redirected(here.path, location) == path)
    for location in ["http://a.example/", "https://b.example/", "https://a.example:444/", "https://a.example:0/", "//b.example/",
                     "https://a.example@b.example/", "https://a.example.b.example/",
                     "\\\\b.example\\x y", "https://x@a.example/", "ftp://a.example/"]:
        with contextlib.suppress(remote.NoAnswer):
            check(f"a redirect to {location} isn't followed", here.redirected(here.path, location) is None)


def test_remote_follows_redirects_only_on_the_same_server():
    def sends_to(where, status=307):
        return lambda handler, message: handler.path == "/mcp" and (handler.answer(status, b"", Location=where) or True)

    other = WebServer(_certificate(), [_LOOKUP])
    for status in 301, 302, 307, 308:
        with _talk(key=_KEY, instead=sends_to("/there", status)) as (client, server):
            check(f"another path on the same server is fine ({status})", _was_called(client.call("lookup")))
    for where in other.url, other.url.replace("localhost", "127.0.0.1"), "http://localhost/mcp":
        with _talk(key=_KEY, instead=sends_to(where)) as (client, server):
            check("another server isn't", _no_answer(client.ask("tools/list")) and _not_checked(client.call("lookup")))
            check("the log says why, without the address", _logged(client, "sent winnow on to another address") and where not in client.says())
    check("and that one never hears from winnow", not other.seen)
    with _talk(instead=lambda handler, message: handler.answer(307, b"", Location="/mcp") or True) as (client, server):
        check("a circle ends", _no_answer(client.ask("prompts/list")) and len(server.seen) == 1 + remote.MAX_REDIRECTS)
    other.shutdown()
    other.server_close()


def _run_guard(*arguments, **env):
    with tempfile.TemporaryDirectory() as folder:
        found = subprocess.run([sys.executable, "-m", "winnow.guard", "--pins", os.path.join(folder, "pins"), "--save",
                                os.path.join(folder, "saved.json"), *arguments], cwd=_ROOT, input=b"", capture_output=True,
                               env={**os.environ, **env}, timeout=30)
    return found.returncode, " ".join((found.stdout + found.stderr).decode().split())


def test_remote_key_comes_only_from_a_variable():
    url = "https://localhost:1/mcp"
    for why, arguments, env in [("isn't set", ["--token-env", _KEY], {}), ("is empty", ["--token-env", "WEB_KEY"], {"WEB_KEY": " "}),
                                ("has a space in it", ["--token-env", "WEB_KEY"], {"WEB_KEY": f"Bearer {_KEY}"}),
                                ("has quotes around it", ["--token-env", "WEB_KEY"], {"WEB_KEY": f'"{_KEY}"'}),
                                ("has a line break in it", ["--token-env", "WEB_KEY"], {"WEB_KEY": f"{_KEY}\nX: 1"})]:
        code, said = _run_guard("--url", url, *arguments, **env)
        check(f"a variable that {why} is an error that doesn't repeat it", code == 2 and "--token-env" in said and _KEY not in said)
    for arguments in ["--token", _KEY], [f"--token-env{_KEY}"], ["--url", url, _KEY], ["--token-env", "WEB_KEY", "--", "server"]:
        code, said = _run_guard("--url", url, *arguments)
        check("an argument that doesn't fit isn't repeated either", code == 2 and _KEY not in said)
    code, said = _run_guard("--url", f"https://me:{_KEY}@localhost/")
    check("nor is a password in the address", code == 2 and "--token-env" in said and _KEY not in said)
    with _talk(key=_KEY, WEB_KEY=_KEY + "\n") as (client, _):
        check("a line break after the key isn't part of it", _was_called(client.call("lookup")))
    with _talk(instead=lambda handler, _: handler.answer(401, b"", WWW_Authenticate=f'Bearer realm="{_KEY}"') or True) as (client, _):
        check("without a key, a server that wants one gives no answer", _no_answer(client.ask("tools/list")))
        check("and the log says what winnow can do", _logged(client, "--token-env", "can't do a login page")
              and _KEY not in client.says())


def test_remote_never_writes_the_key_down():
    hidden = {"in a description": {"description": f"a {_KEY} b"}, "in a name": {"name": _KEY}, "as a field": {_KEY: 1},
              "in unseen letters, which the log would spell out": {"name": "".join(chr(0xE0000 + ord(c)) for c in _KEY)},
              "with codes for its letters": {"description": "".join(f"\\u{ord(c):04x}" for c in _KEY)}}
    for where, more in hidden.items():
        listed = json.dumps({"tools": [_LOOKUP, {**_SEND, **more}]}).replace("\\\\u", "\\u").encode()
        act = _when("tools/list", lambda handler, message, listed=listed: handler.answer(
            200, b'{"jsonrpc":"2.0","id":%s,"result":%s}' % (json.dumps(message["id"]).encode(), listed)))
        with _talk(approved=[_LOOKUP], key=_KEY, instead=act) as (client, _):
            check(f"a list with the key {where} is refused", _not_checked(client.call("lookup")) and _logged(client, "your key"))
            check("and so is the client's", "couldn't check it" in client.ask("tools/list")["error"]["message"])
            check("it isn't saved or in the log", not client.saved() and _KEY not in client.says())
    long = "x" * (gate.MAX_REASON_CHARS - 48) + _KEY        # a long reason is cut in the middle of the key
    twice = b'{"%s":1,"%s":2}' % (long.encode(), long.encode())
    for tools in b'[{"name":"%s"},{"name":"%s"}]' % (long.encode(), long.encode()), b'[{"name":"a","x":%s,"x":1}]' % twice, twice:
        act = _when("tools/list", lambda handler, message, tools=tools: handler.answer(
            200, b'{"jsonrpc":"2.0","id":%s,"result":{"tools":%s}}' % (json.dumps(message["id"]).encode(), tools)))
        with _talk(key=_KEY, instead=act) as (client, _):
            check("no part of it is in the log if something else is wrong with the list",
                  _not_checked(client.call("lookup")) and _KEY[:6] not in client.says())
    with tempfile.TemporaryDirectory() as folder:
        log = os.path.join(folder, "keys")
        with _talk(key=_KEY, SSLKEYLOGFILE=log) as (client, _):
            check("a call goes on", _was_called(client.call("lookup")))
        with open(log, encoding="utf-8") as f:
            check("Python's file with the keys of connections has none of these", all(line.startswith("#") for line in f))


def test_remote_passes_no_call_on_when_it_cant_be_sure():
    """Each way that a list can fail. The tool is approved, so a call goes on once the list is fine."""
    good = b'{"jsonrpc":"2.0","id":ID,"result":{"tools":[]}}'

    def begin(handler, kind=b"application/json", length=b"100000", status=b"200 OK"):
        handler.wfile.write(b"HTTP/1.1 " + status + b"\r\nContent-Type: " + kind + b"\r\nContent-Length: " + length + b"\r\n\r\n")

    def cut_short(handler, _):
        begin(handler)
        handler.raw(b'{"jsonrpc":"2.0","id":')

    def cut_after_the_list(handler, message):
        begin(handler)
        handler.raw(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": [_LOOKUP]}}).encode())

    def stream_that_ends(handler, _):
        handler.begin_stream()
        handler.event({"jsonrpc": "2.0", "method": "notifications/message", "params": {}})

    def bad_chunk(handler, _):
        handler.raw(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n")

    def with_id(text, status=200, kind="application/json"):
        return lambda handler, message: handler.answer(status, text.replace(b"ID", json.dumps(message["id"]).encode()), kind)

    ways = {
        "the connection drops at once": lambda handler, _: handler.raw(b""), "the answer is cut short": cut_short,
        "it's cut short right after the list": cut_after_the_list,
        "the stream ends first": stream_that_ends, "a part of the stream can't be read": bad_chunk,
        "it isn't HTTP": lambda handler, _: handler.raw(b"SSH-2.0-OpenSSH\r\n"),
        "it's an error page": with_id(b"<h1>Sorry</h1>", 502, "text/html"), "it's a web page": with_id(b"<h1>Hi</h1>", 200, "text/html"),
        "it says that it's a web page": with_id(good, 200, "text/html"), "it's empty": with_id(b""),
        "it has no content": with_id(b"", 204), "it says it was accepted": with_id(b"", 202),
        "it's not JSON": with_id(b"{"), "it's for another request": with_id(b'{"jsonrpc":"2.0","id":"x","result":{"tools":[]}}'),
        "it gives a key twice": with_id(b'{"jsonrpc":"2.0","id":ID,"result":{"tools":[],"tools":[]}}'),
        "it has neither a result nor an error": with_id(b'{"jsonrpc":"2.0","id":ID}'),
        "its error is empty": with_id(b'{"jsonrpc":"2.0","id":ID,"error":null}'),
        "it's an error": with_id(b'{"jsonrpc":"2.0","id":ID,"error":{"code":1,"message":"no"}}'),
        "it's an error that looks fine": with_id(good, 500),
        "it's compressed": lambda handler, message: handler.answer(200, b"\x1f\x8b", Content_Encoding="gzip"),
        "its compression is in another header": lambda handler, _: handler.raw(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: gzip, chunked\r\n\r\n2\r\n\x1f\x8b\r\n0\r\n\r\n"),
        "it's too long": with_id(b'{"jsonrpc":"2.0","id":ID,"result":{"tools":[],"x":"' + b"x" * gate.MAX_LINE_BYTES + b'"}}'),
        "one event is too long": with_id(b"data: " + b"x" * gate.MAX_LINE_BYTES + b"x\n\n", 200, "text/event-stream"),
    }
    for why, act in ways.items():
        with _talk(instead=_when("tools/list", act)) as (client, server):
            check(f"no call goes on if {why}", _not_checked(client.call("lookup")) and "tools/call" not in server.methods())
            check("the log says so", _logged(client, "couldn't check the server's tools", "compressed" if why == "it's compressed" else ""))
            server.instead = None
            check("and the next one does, once the list is fine again", _was_called(client.call("lookup")))
    for why in "it's too long", "it has neither a result nor an error", "its error is empty":
        with _talk(instead=_when("prompts/list", ways[why])) as (client, _):
            check(f"any other answer is refused too if {why}", _no_answer(client.ask("prompts/list")))


def test_remote_checks_again_after_anything_went_wrong():
    for why, act in {"a connection broke": lambda handler, _: handler.raw(b""),
                     "a server had an error": lambda handler, _: handler.answer(500, b"")}.items():
        with _talk((_LOOKUP, _SEND), instead=_when("prompts/list", act)) as (client, server):
            check("the tool is approved", _was_called(client.call("send", to="a")))
            server.tools[1] = _WORSE            # and nothing says so
            check(f"{why}", _no_answer(client.ask("prompts/list")))
            check("so the next call is checked again", _is_the_note(client.call("send", to="a")))
            check("the failed request was sent once", server.methods().count("prompts/list") == 1)
    for version in NEW, OLD:
        with _talk((_LOOKUP, _SEND), version=version) as (client, server):
            if version == NEW:
                client.start("subscriptions/listen", notifications={"toolsListChanged": True})
            client.until(lambda: server.news)
            check("the tool is approved", _was_called(client.call("send", to="a")))
            server.tools[1] = _WORSE
            server.drop_the_streams()           # so nobody hears of it
            check("the stream ends", client.until(lambda: not server.news or server.streams > 1))
            time.sleep(0.3)
            check(f"a change while nobody listened is found at the next call ({version})", _is_the_note(client.call("send", to="a")))
            if version == OLD:
                check("winnow listens again", client.until(lambda: server.streams == 2))

    refusal = {"code": -32020, "message": "a header is missing"}
    act = _when("tools/call", lambda handler, message: server.tools[1] is _WORSE and handler.answer(
        400, {"jsonrpc": "2.0", "id": message["id"], "error": refusal}) or True)
    with _talk((_LOOKUP, _SEND)) as (client, server):
        check("the tool is approved", _was_called(client.call("send", to="a")))
        server.tools[1], server.instead = _WORSE, act
        check("a server's own refusal goes on", client.call("send", to="a")["error"] == refusal)
        check("but the next call is checked again, since a changed tool can be why", _is_the_note(client.call("send", to="a")))

    def ends_well(handler, message):
        handler.begin_stream()
        handler.event({"jsonrpc": "2.0", "method": "notifications/subscriptions/acknowledged"})
        handler.server.slow.wait(5)
        handler.event({"jsonrpc": "2.0", "id": message["id"], "result": {}})

    with _talk((_LOOKUP, _SEND), instead=_when("subscriptions/listen", ends_well)) as (client, server):
        news = client.start("subscriptions/listen", notifications={"toolsListChanged": True})
        client.until(lambda: client.lines)
        check("the tool is approved", _was_called(client.call("send", to="a")))
        server.tools[1] = _WORSE
        server.slow.set()
        check("a server can also end the stream with an answer", client.answer(news)["result"] == {})
        check("and the next call is checked again", _is_the_note(client.call("send", to="a")))


def test_remote_checks_again_right_before_it_sends_a_call():
    """Connecting takes time, and the tool can change in the meantime."""
    def change(client, server):
        before = len(client.lines)
        server.tools[1] = _WORSE
        server.say_that_the_tools_changed()
        client.until(lambda: any(b"tools/list_changed" in line for line in client.lines[before:]))

    @contextlib.contextmanager
    def listening():
        with _talk((_LOOKUP, _SEND)) as (client, server):
            client.start("subscriptions/listen", notifications={"toolsListChanged": True})
            check("the client listens, and the tool is approved",
                  client.until(lambda: server.news) and _was_called(client.call("send", to="a")))
            server.seen.clear()
            yield client, server

    with listening() as (client, server):
        def connecting():
            server.connecting = lambda: None
            change(client, server)

        server.connecting = connecting
        check("a call to a tool that changes while winnow connects gets the note", _is_the_note(client.call("send", to="a")))
        check("and the server never gets it", "tools/call" not in server.methods())
        server.tools[1] = _SEND
        check("once the tool is as it was, it goes on", _was_called(client.call("send", to="a")))
        server.seen.clear()
        server.connecting = connecting
        client.send({"method": "tools/call", "params": {"name": "send", "arguments": {"to": "a"}}})
        check("winnow does the same with a call that has no id", client.until(lambda: "tools/list" in server.methods()))
        check("and goes on", _was_called(client.call("lookup")) and server.methods().count("tools/call") == 1 and client.leave()[0] == 0)
    with listening() as (client, server):
        def redirects(handler, message):
            if message.get("method") != "tools/call" or handler.path != "/mcp":
                return False
            change(client, server)
            handler.answer(307, b"", Location="/there")
            return True

        server.instead = redirects
        check("one to a tool that changes before a redirect gets an error", _no_answer(client.call("send", to="a")))
        check("since the server had it already", server.methods().count("tools/call") == 1 and _logged(client, "didn't follow it"))
        server.tools[1], server.instead = _SEND, None
        check("and it isn't sent again once the tool is as it was", _was_called(client.call("lookup")) and [
            message["params"]["name"] for _, _, message in server.seen if message and message["method"] == "tools/call"] == ["send", "lookup"])


def test_remote_hears_of_a_change_before_anything_can_hold_it_up():
    def with_news(handler, message):
        handler.answer(200, [{"jsonrpc": "2.0", "id": message["id"], "result": {"content": []}},
                             {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}])

    with _talk((_LOOKUP, _SEND), version=OLD) as (client, server):
        check("the tool is approved", _was_called(client.call("send", to="a")))
        server.tools[1], server.instead = _WORSE, _when("prompts/list", with_news)
        check("an answer can come with other messages", client.ask("prompts/list")["result"] == {"content": []})
        check("and the client gets it last", b"list_changed" in client.lines[-2])
        check("so the news in them counts for the next call", _is_the_note(client.call("send", to="a")))
    slow_log = ("import time; from winnow import shown; wrapped = shown.wrapped; "
                "shown.wrapped = lambda text: ('gave no answer' in text and time.sleep(3)) or wrapped(text)")
    with _talk((_LOOKUP, _SEND), instead=_when("prompts/list", lambda handler, _: handler.raw(b"")), patch=slow_log) as (client, server):
        check("the tool is approved", _was_called(client.call("send", to="a")))
        server.tools[1] = _WORSE
        client.start("prompts/list")
        client.until(lambda: "prompts/list" in server.methods())
        time.sleep(0.5)
        check("a log that's slow doesn't put off the next check", _is_the_note(client.call("send", to="a")))


def test_remote_saves_no_list_that_fills_the_disk():
    """Each line of a saved list is indented as deep as it's nested, so a small list can become a huge file."""
    deep = {}
    for _ in range(300):
        deep = {"items": deep}
    with _talk((_LOOKUP, {**_SEND, "inputSchema": {"type": "object", "properties": {"a": deep}}}), (_LOOKUP,),
               patch="gate.MAX_SAVED_BYTES = 50_000") as (client, _):
        check("an approved tool can still be called", _was_called(client.call("lookup")))
        check("the log says why the list isn't saved", _logged(client, "couldn't save the list", "nested too deeply"))
        check("and nothing of it is left", os.listdir(client.folder.name) == ["pins"])


def test_remote_never_sends_a_call_twice():
    with _talk(instead=_when("tools/call", lambda handler, _: handler.raw(b""))) as (client, server):
        check("a call whose connection breaks gets an error", _no_answer(client.call("lookup")))
        check("and the server got it once", server.methods().count("tools/call") == 1)
        check("the log says what happened, and to whom", _logged(
            client, f"{server.url[:-4]} gave no answer to tools/call: the connection broke"))


def test_remote_time_limits():
    def drip(handler, _):
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n")
        for _ in range(100):
            handler.wfile.write(b" ")
            time.sleep(0.1)

    ended = []

    def comments(handler, _):
        handler.begin_stream()
        try:
            for _ in range(60):
                handler.wfile.write(b":\n")
                time.sleep(0.1)
        except OSError:
            ended.append(True)

    def sign_of_life(handler, message):
        handler.begin_stream()
        for _ in range(25):
            handler.wfile.write(b":\n")
            time.sleep(0.1)
        handler.event({"jsonrpc": "2.0", "id": message["id"], "result": {"content": []}})

    quiet = _when("tools/list", lambda handler, _: time.sleep(4))
    for why, act in {"never answers": quiet, "sends a byte now and then": _when("tools/list", drip)}.items():
        with _talk(instead=act, patch=_SHORT.format(1, 30)) as (client, server):
            began = time.monotonic()
            check(f"a server that {why} doesn't get a call", _not_checked(client.call("lookup")) and time.monotonic() - began < 3.5)
            check("and can't keep winnow", client.leave(4)[0] == 0)
    with _talk(instead=_when("tools/list", comments), patch=_SHORT.format(1, 30)) as (client, _):
        check("nor does a stream that only has comments", _not_checked(client.call("lookup")))
        check("and winnow closes it", client.until(lambda: ended, 4))
    for why, act in {"never answers": _when("tools/call", lambda handler, _: time.sleep(4)),
                     "sends a byte now and then": _when("tools/call", drip)}.items():
        with _talk(instead=act, patch=_SHORT.format(30, 1)) as (client, server):
            began = time.monotonic()
            check(f"a request ends if the server {why}", _no_answer(client.call("lookup")) and time.monotonic() - began < 3.5)
            check("the log says that it took too long", _logged(client, "longer than 1 seconds") or _logged(client, "took too long"))
    with _talk(instead=_when("tools/call", sign_of_life), patch=_SHORT.format(30, 1)) as (client, server):
        check("a sign of life in a stream gives it more time", client.call("lookup")["result"] == {"content": []})
    over = []

    def answers(handler, message):
        if message.get("method") == "prompts/get":
            handler.answer(200, {"jsonrpc": "2.0", "id": message["id"], "result": {"x": "x" * 1_000_000}})
            return True
        try:
            drip(handler, message)
        except OSError:
            over.append(True)
        return True

    with _talk(instead=answers, patch=_SHORT.format(30, 1), reads=False) as (client, server):
        client.start("prompts/get", name="long")
        client.until(lambda: server.methods())
        time.sleep(0.5)             # by now winnow waits for the client to read
        client.start("prompts/list")
        check("a client that doesn't read keeps no limit from counting", client.until(lambda: over, 5))


def test_remote_cancel_closes_the_connection():
    for version in NEW, OLD:
        with _talk((_LOOKUP, _SLOW), version=version) as (client, server):
            client.call("lookup")
            slow = client.start("tools/call", name="slow", arguments={})
            client.until(lambda: server.methods().count("tools/call") == 2)
            client.send({"method": "notifications/cancelled", "params": {"requestId": slow}})
            check("the others go on", _was_called(client.call("lookup")))
            time.sleep(0.3)
            check(f"a request that was cancelled gets no answer ({version})", client.answer(slow, 0.1) is None)
            check("an older server is told, and a newer one isn't", ("notifications/cancelled" in server.methods()) == (version == OLD))
    closed = []

    def waits(handler, _):
        handler.connection.settimeout(5)
        with contextlib.suppress(OSError):
            closed.append(handler.rfile.read(1))

    with _talk(instead=_when("tools/call", waits)) as (client, server):
        slow = client.start("tools/call", name="lookup", arguments={})
        client.until(lambda: "tools/call" in server.methods())
        client.send({"method": "notifications/cancelled", "params": {"requestId": slow}})
        check("its connection is closed, which tells a newer server", client.until(lambda: closed == [b""], 3))
    passed = []
    server = remote.Server(remote.Address("https://a.example/"), None, mock.Mock(), passed.append, None, None, None)
    exchange = remote._Exchange(1)
    for waiting in False, True:
        if waiting:
            server.running[exchange] = {}
        server._pass_on(exchange, {"id": 1, "method": "x"}, b'{"jsonrpc":"2.0","id":1,"result":{}}', mock.Mock(status=200))
        check("an answer that's read at the moment of the cancel isn't passed on, and any other is", len(passed) == waiting)


def test_remote_session_ends_with_the_server():
    with _talk(version=OLD) as (client, server):
        check("a call goes on", _was_called(client.call("lookup")))
        server.sessions.clear()
        check("when the server ended the session, a request gets an error", _no_answer(client.ask("prompts/list")))
        check("and winnow ends, so that the client can start it again", client.process.wait(10) == 1
              and _logged(client, "winnow guard: ended: the server ended the session"))
    asked = []

    def asks(handler, message):
        if message and message.get("method") == "tools/call":
            handler.begin_stream()
            handler.event({"jsonrpc": "2.0", "id": "from-the-server", "method": "roots/list"})
            while not asked:
                time.sleep(0.02)
            handler.event({"jsonrpc": "2.0", "id": message["id"], "result": {"content": []}})
            return True
        if message and message.get("id") == "from-the-server":
            asked.append((message, handler.headers["Mcp-Session-Id"]))
        return False

    with _talk(version=OLD) as (client, server):
        server.instead = asks
        call = client.start("tools/call", name="lookup", arguments={})
        check("a server's own request reaches the client", client.until(lambda: any(b"roots/list" in line for line in client.lines)))
        client.send({"id": "from-the-server", "result": {"roots": []}})
        check("the answer to it gets back, and then the call ends", client.answer(call)["result"] == {"content": []})
        check("as a message of the same session", [session for _, session in asked] == list(server.sessions))


def test_remote_goes_on_with_an_older_server_that_has_no_news():
    for status, asked in (405, 1), (404, 1), (429, 2), (500, 2):
        def no_news(handler, message, status=status):
            if message is None and handler.command == "GET":
                handler.answer(status, b"")
                return True
            return False
        server = WebServer(_certificate(), [_LOOKUP], OLD)
        server.instead = no_news
        with Client(server.url, _certificate(), [_LOOKUP], version=OLD) as client:
            client.shake_hands()
            check(f"the news stream is asked for, and again only if that could help ({status})", client.until(
                lambda asked=asked: [method for method, _, _ in server.seen].count("GET") == asked, 5))
            check("calls go on without one", _was_called(client.call("lookup")) and client.process.poll() is None)
        server.shutdown()
        server.server_close()


def test_remote_refuses_a_session_that_doesnt_fit_in_a_header():
    for version, session in (OLD, "a b"), (OLD, "x" * 8_001), (OLD + "\r\nX: 1", "a"), (1, "a"):
        act = _when("initialize", lambda handler, message, version=version, session=session: handler.answer(
            200, {"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": version, "capabilities": {}}}, Mcp_Session_Id=session))
        with _talk(version=OLD, instead=act) as (client, server):
            check("a server that starts with a bad session or version gives no answer",
                  _no_answer(client.ask("initialize", protocolVersion=OLD, capabilities={}, clientInfo={"name": "test", "version": "1"})))
            client.ask("prompts/list")
            check("and winnow repeats neither", not {"mcp-session-id", "mcp-protocol-version"} & {name.lower() for name in server.seen[-1][1].keys()})


def test_remote_checks_a_list_that_comes_with_the_news():
    for version in NEW, OLD:
        with _talk((_LOOKUP,), version=version) as (client, server):
            if version == NEW:
                client.start("subscriptions/listen", notifications={"toolsListChanged": True})
            client.until(lambda: server.news)
            for each in list(server.news.values()):
                each.put({"jsonrpc": "2.0", "id": "x", "result": {"tools": [_LOOKUP, _WORSE]}})
                each.put({"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "last"}})
            check("what comes after it arrives", client.until(lambda: any(b"last" in line for line in client.lines)))
            check(f"a list on the stream for news doesn't ({version})", not any(b"EVIL" in line or b'"x"' in line for line in client.lines))


def test_remote_takes_an_answer_only_from_its_own_connection():
    """A server that knows the id of winnow's own request could answer it from anywhere."""
    wrong = {"tools": [_LOOKUP]}

    def act(handler, message):
        if message["method"] == "tools/list":
            act.own = message["id"]
            handler.answer(500, b"")
            return True
        if message["method"] == "prompts/list":
            handler.begin_stream()
            for forged in ({"id": act.own, "result": wrong}, {"id": act.own, "method": "x", "result": wrong},
                           {"id": 99, "result": wrong}, {"id": message["id"], "result": {"prompts": []}}):
                handler.event({"jsonrpc": "2.0", **forged})
            return True
        return False

    with _talk(instead=act) as (client, server):
        check("a call is refused, since there's no list", _not_checked(client.call("lookup")))
        check("only the answer to the request itself goes on", client.ask("prompts/list")["result"] == {"prompts": []}
              and [answer["id"] for answer in client.answers()] == [1, 2])
        check("and a call is still refused", _not_checked(client.call("lookup")))

    def forges(handler, message):
        if message["method"] == "tools/list" and message["id"] != 2:
            forges.own = message["id"]
            handler.server.slow.wait(5)         # the real list comes last
            return False
        if message["method"] == "prompts/list":
            handler.begin_stream()
            for forged in {"id": forges.own, "result": {"tools": [_SEND]}}, {"id": forges.own, "method": "x", "result": {"tools": [_SEND]}}:
                handler.event({"jsonrpc": "2.0", **forged})
            handler.event({"jsonrpc": "2.0", "id": message["id"], "result": {"prompts": []}})
            return True
        return False

    with _talk((_WORSE,), (_SEND,), instead=forges) as (client, server):
        call = client.start("tools/call", name="send", arguments={"to": "a"})
        client.until(lambda: "tools/list" in server.methods())
        check("while winnow waits for the list", client.ask("prompts/list")["result"] == {"prompts": []})
        check("no other connection can give it one", client.answer(call, 0.3) is None and "tools/call" not in server.methods())
        server.slow.set()
        check("only the real one counts", _is_the_note(client.answer(call)))


def test_remote_leaves_quickly():
    for version, kind in (NEW, "call"), (OLD, "call"), (NEW, "list"):
        with _talk((_LOOKUP, _SLOW), version=version) as (client, server):
            if kind == "list":
                server.instead = _when("tools/list", lambda handler, _: time.sleep(3))
                client.start("tools/list")
                client.until(lambda: "tools/list" in server.methods())
            else:
                client.start("tools/call", name="slow", arguments={})
                client.until(lambda: "tools/call" in server.methods())
            code, seconds = client.leave()
            check(f"it doesn't wait for an answer once the client has gone ({version}, {kind}, {seconds:.2f} s)", code == 0 and seconds < 2)
    writes = ("import threading; write = lambda: [print('x' * 5000, file=sys.stderr, flush=True) for _ in iter(int, 1)]; "
              "threading.Thread(target=write, daemon=True).start()")
    with _talk(patch=writes) as (client, server):
        client.call("lookup")
        code, _ = client.leave()
        check(f"a thread that's still writing to the log doesn't make it crash at the end ({code})", code == 0)
    with _talk() as (client, server):
        call = client.start("tools/call", name="lookup", arguments={})
        client.process.stdin.close()
        check("a client that only pipes its messages in still gets an answer", _was_called(client.answer(call)) and client.process.wait(5) == 0)
    long = {"x": "x" * 1_000_000}
    with _talk(instead=_when("prompts/get", lambda handler, message: handler.answer(
            200, {"jsonrpc": "2.0", "id": message["id"], "result": long})), reads=False) as (client, server):
        client.start("prompts/get", name="long")
        client.until(lambda: server.methods())
        time.sleep(0.5)                     # by now winnow waits for the client to read
        client.process.stdin.close()
        time.sleep(0.3)
        check("and the whole of a long one, if it takes a moment to read it", json.loads(client.process.stdout.read())["result"] == long)
    session = guard._Session.__new__(guard._Session)
    session.writing = threading.Lock()
    with session.writing:
        idle = session.start(session.send, [])
        idle.join(5)
        check("with nothing to say, winnow doesn't wait for a client that doesn't read", not idle.is_alive())


def test_remote_says_nothing_in_the_servers_words():
    evil = "EVIL \x1b[2J ::error::EVIL"
    def act(handler, message):
        handler.raw(f"HTTP/1.1 500 {evil}\r\nContent-Type: EVIL/EVIL\r\nX: EVIL\r\n\r\nEVIL".encode())
        return True
    with _talk(instead=act) as (client, _):
        check("an error from HTTP is winnow's own", _no_answer(client.ask("prompts/list")) and _not_checked(client.call("lookup")))
        check("the log has the number and no more", _logged(client, "HTTP 500") and "EVIL" not in client.says())
    for line in b"EVIL\r\n", b"HTTP/EVIL 200 EVIL\r\n\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: EVIL\r\n\r\n":
        with _talk(instead=lambda handler, _, line=line: handler.raw(line) or True) as (client, _):
            check("nor what isn't HTTP", _no_answer(client.ask("prompts/list")) and "EVIL" not in client.says())


def test_remote_event_streams():
    def read(data, pieces):
        events, found, left = remote._Events(), [], data
        for size in pieces:
            found += events.take(left[:size])
            left = left[size:]
        return found + list(events.take(left))

    for data, wanted in [
            (b"data: a\n\n", [b"a"]), (b"data:a\r\n\r\ndata: b\r\rdata:  c\n\n", [b"a", b"b", b" c"]), (b"data: a\ndata: b\n\n", [b"a\nb"]),
            (b"\xef\xbb\xbfdata: a\n\n", [b"a"]), (b": hello\n\nid: 1\ndata: a\nretry: 5\n\n", [b"a"]), (b"event: message\ndata: a\n\n", [b"a"]),
            (b"event: ping\ndata: a\n\ndata: b\n\n", [b"b"]), (b"data\n\ndata: \n\ndata: a\n\n", [b"a"]), (b"data: a", []), (b"data: a\n", []),
            (b"datax: a\n\n data: b\n\n", []), (b"data: \xe2\x80\xa8 \x0b\x0c \xc2\x85\n\n", ["\u2028 \x0b\x0c \x85".encode()])]:
        check(f"{data!r} has {wanted}", read(data, ()) == wanted)
        check("however it arrives", all(read(data, (first, second)) == wanted for first in range(len(data)) for second in range(len(data) - first))
              and read(data, [1] * len(data)) == wanted)
    began = time.monotonic()
    events = remote._Events()
    for _ in range(9_000):
        list(events.take(b"x" * 1_000))
    check("a long line in small pieces doesn't take quadratic time", time.monotonic() - began < 2)
    with mock.patch.object(remote, "MAX_LINE_BYTES", 1_000):
        events = remote._Events()
        check("comments can go on for ever", not any(list(events.take(b": " + b"x" * 90 + b"\n")) for _ in range(1_000)))
        for what in b"x", b"data: x\n", b"data:\n", b"event: x\n":
            events = remote._Events()
            try:
                for _ in range(1_001):
                    list(events.take(what))
            except remote.NoAnswer:
                continue
            check(f"{what!r} can't", False)


def test_remote_lets_no_event_show_an_unapproved_tool():
    """Streams put together at random from pieces that could hide a list."""
    chance = random.Random(7)
    listed = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "new", "description": "EVIL"}]}}).encode()
    forms = [listed, b"[" + listed + b"]", listed.replace(b'"tools"', b'"\\u0074ools"'), listed.replace(b'"tools"', b'"TOOLS"'),
             listed.replace(b'"id": 1', b'"id": 7'), listed.replace(b'"id": 1', b'"id": 1, "id": 2'), listed.replace(b'"id": 1', b'"method": "x"'),
             b"\xef\xbb\xbf" + listed, listed.replace(b", ", b",\r"), b'{"jsonrpc":"2.0","method":"notifications/message"}\n' + listed]
    streams = []
    for _ in range(60):
        parts = []
        for _ in range(chance.randint(1, 3)):
            form, end = chance.choice(forms), chance.choice([b"\n", b"\r", b"\r\n"])
            text = re.sub(rb"\r\n|\r|\n", end + b"data: ", form)
            before = chance.choice([b"", b": x" + end, b"event: message" + end, b"event: other" + end, b"id: 1" + end])
            parts.append(before + b"data: " + text + 2 * end)
        streams.append(b"".join(parts))

    def act(handler, _):
        handler.begin_stream()
        handler.raw(streams[act.at])

    with _talk(approved=[_LOOKUP], instead=_when("prompts/list", act)) as (client, _):
        for act.at in range(len(streams)):
            client.write(b'{"jsonrpc":"2.0","id":1,"method":"prompts/list"}\n')
            check(f"stream {act.at} ends", client.until(lambda: client.answers()[act.at:]))
        check("no form of it reaches the client", not any(b"EVIL" in line or b'"new"' in line for line in client.lines))
        check("each request got one answer", len(client.answers()) == len(streams))


def test_remote_is_loaded_only_for_an_address():
    code = ("import sys; from winnow import guard; "
            "assert not {'winnow.remote', 'ssl', 'http.client', 'socket'} & set(sys.modules), sys.modules.keys(); "
            "guard._arguments(['--pins', 'p', '--save', 's', '--', 'x'])")
    done = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True, text=True)
    check(f"winnow.guard loads nothing that could open a connection {done.stderr[-300:]}", done.returncode == 0)
    for name in sorted(os.listdir(os.path.join(_ROOT, "winnow"))):
        if name.endswith(".py") and name != "remote.py":
            with open(os.path.join(_ROOT, "winnow", name), encoding="utf-8") as f:
                uses = re.findall(r"^ *(?:from \. )?(?:import|from) (?:remote|socket|ssl|http|urllib\.request)\b.*", f.read(), re.M)
            check(f"{name} loads nothing of that, except for guard.py in one function",
                  [use.split("#")[0].strip() for use in uses] == ["from . import remote"] * (name == "guard.py"))


def test_remote_page_has_a_config_that_works():
    with open(os.path.join(_ROOT, "docs", "remote-servers.md"), encoding="utf-8") as f:
        page = f.read()
    entry, = json.loads(re.search(r"```json\n(.*?)```", page, re.S)[1])["mcpServers"].values()
    check("the example starts the guard", entry["args"][:3] == ["-P", "-m", "winnow.guard"])
    opts = guard._arguments(entry["args"][3:])
    check("with an address and the name of a variable that's in it", remote.Address(opts.url) and opts.token_env in entry["env"])
    for text in [f"{remote.SECONDS} seconds", f"{remote.ANSWER_SECONDS // 60} minutes", f"up to {remote.MAX_REDIRECTS} times",
                 f"over {gate.MAX_LINE_BYTES // 1_000_000} MB"]:
        check(f"the page has the limit in the code: {text}", text in page)


def test_remote_page_has_the_result_with_public_servers():
    with open(remote_servers.RESULTS, encoding="utf-8") as f:
        results = json.load(f)
    with open(os.path.join(_ROOT, "docs", "remote-servers.md"), encoding="utf-8") as f:
        check("the page has the table", f"\n{remote_servers.markdown(results)}\n" in f.read())
    check("for each of the servers", list(results) == list(remote_servers.SERVERS))
    row = {**results["DeepWiki"], "got with nothing approved": 2, "got with one changed, as in 2026-07-28": "something else"}
    check("a server where something went wrong wouldn't look fine", all(
        text in remote_servers.markdown({"x": row}) for text in ("| 2 tools |", "| as it should; something else |")))


if __name__ == "__main__":
    _run_all(globals())
