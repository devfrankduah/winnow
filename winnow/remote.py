"""
remote.py: the guard's way to a server at a web address, in place of a process.

guard.py hands over each line that gate.py lets through, and gets the server's messages back
as lines, so the gate decides about them as it does for any other server. Each line is a POST
of its own, with a connection of its own, and none is ever sent twice. docs/remote-servers.md
says what goes to the server and what's refused.

Only guard.py --url loads this. Nothing else in winnow opens a connection.
"""

from __future__ import annotations

import base64
import contextlib
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.parse

from . import __version__
from .gate import MAX_LINE_BYTES, SECONDS, _messages
from .server import _META

ANSWER_SECONDS = 600        # for an answer, or the next sign of life in a stream
ATTEMPT_SECONDS = 10        # for one of the server's addresses, if it has several
LAST_WAIT_SECONDS = 60      # before a stream that ended is opened again
MAX_REDIRECTS = 3
_CHUNK = 65_536
_IN_A_HEADER = re.compile(r"[\x21-\x7e]{1,8000}")       # an address, a session's name and a version
_KEY = re.compile(r"[!#-&(-\[\]-~]{1,8000}")           # no quotes or backslash, so it's found wherever it's written
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_NAMED_BY = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}
_NOT_SCHEMAS = ("const", "default", "enum", "examples")
_MISSING = object()


class NoAnswer(Exception):
    """Why a request has no answer that winnow can use, in words for the log."""


class _NotAllowed(Exception):
    """A call isn't allowed any more, and the server hasn't got it yet."""


class Address:
    """An https address, taken apart. Only its server is ever shown: some have a key in the rest."""

    def __init__(self, url):
        if not _IN_A_HEADER.fullmatch(url):
            raise ValueError("the address has a character that doesn't belong in one, or it's too long")
        try:
            parts = urllib.parse.urlsplit(url)
            self.host, self.port = parts.hostname, 443 if parts.port is None else parts.port
        except ValueError as e:         # which can have a part of it in its text
            raise ValueError("the address isn't one that winnow can read") from e
        if parts.scheme != "https":
            raise ValueError("the address has to start with https://")
        if "@" in parts.netloc:
            raise ValueError("the address has a name or a password in it. Put a key in a variable, and name that with --token-env")
        if not self.host:
            raise ValueError("the address has no server in it")
        self.path = urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))
        host = f"[{self.host}]" if ":" in self.host else self.host
        self.server = f"https://{host}" + (f":{self.port}" if self.port != 443 else "")

    def redirected(self, path, location):
        """The path that a redirect leads to. Raises NoAnswer if it's on another server."""
        try:
            there = Address(urllib.parse.urljoin(self.server + path, location or ""))
        except ValueError:
            there = None
        if there is None or there.server != self.server:
            raise NoAnswer("it sent winnow on to another address, and winnow only goes to the one in your config")
        return there.path


def token(name):
    """The key in the variable of that name. What's wrong is said without repeating the name, which
    could be the key itself, put there by mistake."""
    value = os.environ.get(name)
    if value is None:
        raise ValueError("--token-env takes the name of a variable, and there's no variable with the name it was given")
    value = value.strip()               # a line break after a key isn't part of it
    if not _KEY.fullmatch(value):
        raise ValueError("the variable that --token-env names is empty, or has a character that doesn't belong in a key, "
                         "such as a space or a quotation mark")
    return value


def _encoded(text):
    """A header's value, written as MCP 2026-07-28 wants it if it isn't plain."""
    if re.fullmatch(r"(?:[\x21-\x7e](?:[\x20-\x7e\t]*[\x21-\x7e])?)?", text) and not (
            text.startswith("=?base64?") and text.endswith("?=")):
        return text
    return f"=?base64?{base64.b64encode(text.encode()).decode()}?="


def _marked(schema, value, reachable=True):
    """(the header's name, the argument) for each parameter that a tool's inputSchema marks with
    x-mcp-header. Raises ValueError for a mark that MCP doesn't allow."""
    if isinstance(schema, list):
        for each in schema:
            yield from _marked(each, _MISSING, False)
    if not isinstance(schema, dict):
        return
    if "x-mcp-header" in schema:
        name, kind = schema["x-mcp-header"], schema.get("type")
        if not reachable or not isinstance(name, str) or not _HEADER_NAME.fullmatch(name) or kind not in (
                "integer", "string", "boolean"):
            raise ValueError
        yield name, value
    for key, inside in schema.items():
        if key == "properties" and isinstance(inside, dict):
            for name, each in inside.items():
                yield from _marked(each, value.get(name, _MISSING) if isinstance(value, dict) else _MISSING, reachable)
        elif key not in _NOT_SCHEMAS:
            yield from _marked(inside, _MISSING, False)


def _parameter_headers(tool, arguments):
    found = {}
    try:
        for name, value in _marked(tool.get("inputSchema"), arguments):
            if name.casefold() in found:
                raise ValueError
            found[name.casefold()] = f"Mcp-Param-{name}", value
    except (ValueError, RecursionError) as e:
        raise NoAnswer("winnow didn't send it, because the tool's definition marks a parameter with x-mcp-header in a way that "
                       "MCP doesn't allow") from e
    headers = {}
    for name, value in found.values():
        if isinstance(value, bool):
            headers[name] = str(value).lower()
        elif isinstance(value, int) or isinstance(value, float) and value.is_integer():
            headers[name] = str(int(value))
        elif isinstance(value, str):
            headers[name] = _encoded(value)
    return headers


def _is_answer(message, request_id):
    """Whether it's the answer to that request. In Python, True is 1."""
    found = message.get("id")
    return "method" not in message and found == request_id and isinstance(found, bool) == isinstance(request_id, bool)


def _line(data):
    """One message on a line of its own. In JSON, a line break can only be between its parts.
    _messages does the same for a carriage return."""
    return data.replace(b"\n", b" ") + b"\n"


class _Events:
    """Takes an event stream's bytes as they come, and gives the data of each event that's a message."""

    def __init__(self):
        self.parts, self.data, self.size, self.kind = [], [], 0, b""        # parts: of a line that isn't over
        self.begun = self.after_return = False

    def take(self, chunk):
        if self.after_return and chunk.startswith(b"\n"):       # the second half of a line's end
            chunk = chunk[1:]
            self.after_return = False
        if not chunk:
            return
        self.after_return = chunk.endswith(b"\r")
        first, *more = re.split(rb"\r\n|\n|\r", chunk)        # only what's new, or a long line would take for ever
        self._add(first)
        for part in more:
            yield from self._end_line(b"".join(self.parts))
            self.parts = []
            self._add(part)

    def _add(self, part):
        self.parts.append(part)
        self.size += len(part)
        if self.size > MAX_LINE_BYTES:
            raise NoAnswer(f"a message in its stream is over {MAX_LINE_BYTES:,} bytes")

    def _end_line(self, line):
        if not self.begun:
            line, self.begun = line.removeprefix(b"\xef\xbb\xbf"), True
        if line:
            name, _, value = line.partition(b":")
            value = value.removeprefix(b" ")
            if name == b"event":
                self.kind = value
            elif name == b"data":
                self.data.append(value)
            else:
                self.size -= len(line)      # a comment, which a server may send for hours
            return
        data, kind = b"\n".join(self.data), self.kind
        self.data, self.size, self.kind = [], 0, b""
        if data.strip() and kind in (b"", b"message"):
            yield data


class _Exchange:
    """One request over HTTP and its answer, on a connection of its own. Another thread can end it."""

    def __init__(self, seconds, in_all=False):
        self.seconds, self.in_all = seconds, in_all     # whether a sign of life starts the time again
        self.deadline = time.monotonic() + SECONDS
        self.socket, self.reason = None, None
        self.lock = threading.Lock()

    def end(self, reason):
        """Close the connection. What was read by then doesn't count any more."""
        with self.lock:
            self.reason = self.reason or reason
            if self.socket is not None:
                with contextlib.suppress(OSError):
                    # not SSLSocket's own, which would go on to read what's still there as plain text
                    socket.socket.shutdown(self.socket, socket.SHUT_RDWR)

    def _use(self, found):
        with self.lock:
            self.socket = found
        self.check()

    def check(self):
        if self.reason is not None:
            raise NoAnswer(self.reason)

    def connect(self, address, context):
        """A connection that the certificate was checked for."""
        if not self.in_all:
            self.deadline = time.monotonic() + SECONDS
        plain = self._reach(address)
        try:
            secure = context.wrap_socket(plain, server_hostname=address.host, do_handshake_on_connect=False)
        except BaseException:
            plain.close()
            raise
        connection = http.client.HTTPSConnection(address.host, address.port, context=context)
        connection.sock = secure
        try:
            self._use(secure)
            secure.do_handshake()
            self.check()
            secure.settimeout(self.seconds)
            self.sign_of_life()
        except BaseException:
            connection.close()
            raise
        return connection

    def _reach(self, address):
        problem = TimeoutError()
        for family, kind, protocol, _, where in socket.getaddrinfo(address.host, address.port, type=socket.SOCK_STREAM):
            left = self.deadline - time.monotonic()
            self.check()
            if left <= 0:
                break
            plain = socket.socket(family, kind, protocol)
            try:
                plain.settimeout(min(left, ATTEMPT_SECONDS))
                plain.connect(where)
                plain.settimeout(max(self.deadline - time.monotonic(), 0.1))
                return plain
            except OSError as e:
                problem = e
                plain.close()
        raise problem

    def chunks(self, response):
        while chunk := response.read1(_CHUNK):
            self.check()
            yield chunk
        self.check()
        if response.length:         # Python says nothing if there's less than the server announced
            raise NoAnswer("the connection broke before the answer was there")

    def sign_of_life(self):
        if not self.in_all:
            self.deadline = time.monotonic() + self.seconds


class Server:
    """A server at a web address. send takes the lines for it, in order, from one thread. What comes
    back goes out from several threads at once: from_server gets a line that the gate hasn't seen,
    to_client gets lines that the gate made, and gone is told why the server can't be used any more."""

    def __init__(self, address, key, gate, from_server, to_client, gone, say):
        self.address, self.key, self.gate, self.say = address, key, gate, say
        self.from_server, self.to_client, self.gone = from_server, to_client, gone
        self.context = ssl.create_default_context()     # checks certificates and names
        self.context.set_alpn_protocols(["http/1.1"])
        if self.context.keylog_filename:                # SSLKEYLOGFILE: the key could be read with what's in there
            self.context.keylog_filename = None
        self.running = {}               # {its exchange: the request}, until the answer is there
        self.under_way = {}             # the same, until the answer is with the client
        self.lock = threading.Lock()
        self.session = self.version = self.listener = self.last_problem = None
        self.ended = threading.Event()

    # What goes to the server

    def send(self, line):
        """Send a line from the gate. Returns once the server has taken it, or for a request, whose
        answer can take long, at once."""
        try:
            self._send(line)
        except Exception as e:
            self._mistake(e)

    def _mistake(self, error):
        """End, rather than go on without a part that should be there. The error's text could have
        anything in it, so only its kind is said."""
        self.gone(f"winnow made a mistake ({type(error).__name__})")

    def _send(self, line):
        message = json.loads(line)
        if "method" in message and "id" in message:
            own = self._is_own(message["id"])
            exchange = _Exchange(SECONDS if own else ANSWER_SECONDS, in_all=own)
            with self.lock:
                self.running[exchange] = self.under_way[exchange] = message
            threading.Thread(target=self._request, args=(exchange, message, line), daemon=True).start()
        elif message.get("method") != "notifications/cancelled" or not self._cancel(message):
            self._notify(message, line)

    def _is_own(self, request_id):
        """Whether it's the id of a request that the guard made."""
        return isinstance(request_id, str) and request_id.startswith(self.gate.ids)

    def _cancel(self, message):
        """Close the connection of a request that the client cancelled. Returns whether that's all there
        is to do, since MCP 2026-07-28 has no message for it over HTTP."""
        params = message.get("params")
        about = {"id": params.get("requestId") if isinstance(params, dict) else None}
        with self.lock:
            found = [exchange for exchange, request in self.running.items() if _is_answer(about, request.get("id", _MISSING))]
        for exchange in found:
            self._forget(exchange)
            exchange.end("your client cancelled it")
        return self.version is None

    def _forget(self, exchange):
        """Whether it was still waiting for its answer. Only the one who's told so may give one."""
        with self.lock:
            return self.running.pop(exchange, None) is not None

    def _notify(self, message, line):
        """Send a message that needs no answer. The next one waits until the server has taken it, or
        an older server could get a request before it knows that the client is ready."""
        exchange = _Exchange(SECONDS, in_all=True)
        with self.lock:
            self.running[exchange] = {}
        try:
            with self._open(exchange, "POST", message, line) as response:
                if not 200 <= response.status < 300:
                    raise NoAnswer(_meaning(response.status))
        except _NotAllowed:             # a call with no id
            self.gate.from_client(line)
        except (OSError, ValueError, http.client.HTTPException, NoAnswer) as e:
            if not self.ended.is_set():
                self.gate.doubt()
                self._say_problem("didn't take a message", exchange, e)
        finally:
            self._forget(exchange)
        if message.get("method") == "notifications/initialized" and self.version and self.listener is None:
            self.listener = threading.Thread(target=self._listen, daemon=True)
            self.listener.start()

    def _request(self, exchange, message, line):
        try:
            self._ask(exchange, message, line)
        finally:
            with self.lock:
                del self.under_way[exchange]

    def _ask(self, exchange, message, line):
        problem = NoAnswer("the connection ended before the answer was there")
        try:
            if self._answer(exchange, message, line):
                return
        except _NotAllowed:
            if self._forget(exchange):
                self.gate.from_client(line)     # as if it came now, so it waits until the tools are checked
            return
        except (OSError, ValueError, http.client.HTTPException, NoAnswer) as e:
            problem = e
        except Exception as e:
            self._mistake(e)
        waiting = self._forget(exchange)
        if waiting or message["method"] == "subscriptions/listen":
            self.gate.doubt()           # before the log, which can make this wait
        if waiting and not self.ended.is_set():
            reason = self._say_problem(f"gave no answer to {message['method']}", exchange, problem)
            self.to_client(self.gate.unanswered(message["id"], reason))

    def _answer(self, exchange, message, line):
        """Pass on what the server sends for a request. Returns whether its answer was there."""
        with self._open(exchange, "POST", message, line) as response:
            kind = response.headers.get_content_type()
            if response.status == 200 and kind == "text/event-stream":
                if message["method"] == "subscriptions/listen":
                    self.gate.doubt()       # for what changed before this was open
                for data in self._events(exchange, response):
                    try:
                        if self._pass_on(exchange, message, data, response):
                            return True
                    except (ValueError, RecursionError):
                        self.from_server(_line(data))       # the gate says what's wrong with it
                return False
            if kind != "application/json":
                raise NoAnswer(_meaning(response.status) if response.status != 200 else
                               "its answer is neither JSON nor a stream of events")
            body, size = [], 0
            for chunk in exchange.chunks(response):
                body.append(chunk)
                size += len(chunk)
                if size > MAX_LINE_BYTES:
                    raise NoAnswer(f"its answer is over {MAX_LINE_BYTES:,} bytes")
            if response.status >= 400:
                self.gate.doubt()
            try:
                if self._pass_on(exchange, message, b"".join(body), response):
                    return True
            except (ValueError, RecursionError) as e:
                if response.status < 400:
                    raise NoAnswer("its answer isn't one clear JSON-RPC message") from e
            raise NoAnswer(_meaning(response.status) if response.status >= 400 else "what it sent doesn't answer this request")

    def _pass_on(self, exchange, request, data, response):
        """Pass on each message in some data from a request's own connection. Returns whether one is its
        answer, which goes last, so that news of a change counts before the client can go on. An answer
        to another request isn't passed on: that one has a connection of its own."""
        answer = None
        for line, message in _messages(_line(data)):
            if "method" in message:
                self._pass_on_news(line, message)
            elif answer is None and _is_answer(message, request["id"]) and (
                    isinstance(message.get("error"), dict) or "result" in message and response.status < 400):
                answer = line, message.get("result")
        if answer is None:
            return False
        line, result = answer
        if request["method"] == "initialize" and isinstance(result, dict):
            self._begin(result, response)
        if request["method"] == "subscriptions/listen":     # no more news of a change
            self.gate.doubt()
        if self._forget(exchange):      # or it was cancelled
            self.from_server(line)
        return True

    def _pass_on_news(self, line, message):
        """Pass on a message that isn't an answer. With the id of the guard's own request it would be
        one to the gate, wherever it came from."""
        if not self._is_own(message.get("id")):
            self.from_server(line)

    def _begin(self, result, response):
        """An older server's session starts with its answer to initialize."""
        version, session = result.get("protocolVersion"), response.headers.get("Mcp-Session-Id")
        for text in version, session:
            if text is not None and not (isinstance(text, str) and _IN_A_HEADER.fullmatch(text)):
                raise NoAnswer("the session's name or the version in its answer has characters that don't belong in a header")
        self.version, self.session = version, session

    # News from a server of an older version

    def _listen(self):
        """Keep the stream open on which an older server says that its tools changed."""
        wait = 1
        while not self.ended.is_set():
            exchange = _Exchange(ANSWER_SECONDS)
            with self.lock:
                self.running[exchange] = {}
            try:
                with self._open(exchange, "GET") as response:
                    if 400 <= response.status < 500 and response.status not in (408, 429):
                        return              # it has none
                    if response.status == 200 and response.headers.get_content_type() == "text/event-stream":
                        self.gate.doubt()   # for what changed before this was open
                        for data in self._events(exchange, response):
                            wait = 1
                            with contextlib.suppress(ValueError, RecursionError):
                                for line, message in _messages(_line(data)):
                                    if "method" in message:
                                        self._pass_on_news(line, message)
            except (OSError, ValueError, http.client.HTTPException, NoAnswer):
                pass                        # a stream can end at any time
            except Exception as e:
                self._mistake(e)
                return
            finally:
                self._forget(exchange)
            self.gate.doubt()
            self.ended.wait(wait)
            wait = min(2 * wait, LAST_WAIT_SECONDS)

    # HTTP

    def _headers(self, message, tool):
        headers = {"Accept": "application/json, text/event-stream", "User-Agent": f"winnow/{__version__}", "Connection": "close"}
        if self.key is not None:
            headers["Authorization"] = f"Bearer {self.key}"
        version, method = _version_in(message), message.get("method")
        if version is None or not isinstance(method, str):
            if self.version and method != "initialize":
                headers["MCP-Protocol-Version"] = self.version
                if self.session:
                    headers["Mcp-Session-Id"] = self.session
            return headers
        if not _IN_A_HEADER.fullmatch(version):
            raise NoAnswer("winnow didn't send it, because the version in it doesn't belong in a header")
        params = message["params"]
        headers |= {"MCP-Protocol-Version": version, "Mcp-Method": _encoded(method)}
        name = params.get(_NAMED_BY.get(method))
        if isinstance(name, str):
            headers["Mcp-Name"] = _encoded(name)
            if tool is not None:
                headers |= _parameter_headers(tool, params.get("arguments"))
        return headers

    @contextlib.contextmanager
    def _open(self, exchange, method, message=None, line=None):
        """The server's answer to one request over HTTP, after any redirects on the same server."""
        message, path, tool = message or {}, self.address.path, None
        more = {"Accept": "text/event-stream"}
        if line is not None:
            line, more = line.strip(), {"Content-Type": "application/json"}
        for redirects in range(MAX_REDIRECTS + 1):
            connection = exchange.connect(self.address, self.context)
            try:
                if message.get("method") == "tools/call":       # its tool can have changed by now
                    tool = self.gate.still_allowed(message)
                    if tool is None and redirects:      # the server has had it once
                        raise NoAnswer("its tools may have changed before a redirect was done, so winnow didn't follow it")
                    if tool is None:
                        raise _NotAllowed
                headers = self._headers(message, tool) | more
                connection.request(method, path, line, headers)
                with connection.getresponse() as response:
                    exchange.check()
                    if response.status not in (301, 302, 307, 308):
                        if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
                            raise NoAnswer("its answer is compressed, and winnow asked for one that isn't")
                        if response.status == 404 and method == "POST" and "Mcp-Session-Id" in headers:
                            self.gone("the server ended the session")
                            raise NoAnswer("the server ended the session")
                        yield response
                        return
                    path = self.address.redirected(path, response.headers.get("Location"))
            finally:
                exchange.end(None)
                connection.close()
        raise NoAnswer(f"it sent winnow on to another path more than {MAX_REDIRECTS} times")

    def _events(self, exchange, response):
        events = _Events()
        for chunk in exchange.chunks(response):
            exchange.sign_of_life()
            yield from events.take(chunk)

    # The rest

    def _say_problem(self, what, exchange, problem):
        """Put a problem in the log, unless it's the last one again. Returns the reason."""
        reason = exchange.reason or _reason(problem)
        if (what, reason) != self.last_problem:
            self.last_problem = what, reason
            self.say(f"{self.address.server} {what}: {reason}")
        return reason

    def out_of_time(self):
        """End what has taken too long. guard.py calls this about once a second."""
        with self.lock:
            over = [exchange for exchange in self.running if time.monotonic() > exchange.deadline]
        for exchange in over:
            exchange.end(f"it took longer than {exchange.seconds} seconds")

    def finish(self, more_to_send, seconds, goodbye_seconds):
        """Give the requests under way that long to be answered, and then end everything."""
        def busy():
            return more_to_send() or any(request["method"] != "subscriptions/listen" for request in list(self.under_way.values()))

        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and (busy() or busy()):       # twice, since a call can go from one to the other
            time.sleep(0.02)
        self.ended.set()
        with self.lock:
            left = list(self.running)
        for exchange in left:
            exchange.end("winnow is ending")
        if self.session:                # an older server keeps one until it's told
            goodbye = threading.Thread(target=self._say_goodbye, daemon=True)
            goodbye.start()
            goodbye.join(goodbye_seconds)

    def _say_goodbye(self):
        with contextlib.suppress(OSError, ValueError, http.client.HTTPException, NoAnswer), self._open(
                _Exchange(SECONDS, in_all=True), "DELETE"):
            pass


def _version_in(message):
    """The version in a message's own _meta, which MCP has since 2026-07-28, or None."""
    params = message.get("params")
    about = params.get("_meta") if isinstance(params, dict) else None
    version = about.get(_META + "protocolVersion") if isinstance(about, dict) else None
    return version if isinstance(version, str) else None


def _meaning(status):
    if status in (401, 403):
        return (f"it wants a login, or another key (HTTP {status}). winnow can send a fixed key, with --token-env. "
                "It can't do a login page yet")
    if status in (404, 405):
        return f"it has no MCP server at this address (HTTP {status}), or only one of the kind from 2024, which winnow doesn't know"
    return f"it answered with HTTP {status}"


def _reason(problem):
    """What went wrong, without the server's own words. Python puts those in some of its errors."""
    if isinstance(problem, NoAnswer):
        return str(problem)
    if isinstance(problem, ssl.SSLCertVerificationError):
        return f"its certificate can't be trusted: {problem.verify_message}"
    if isinstance(problem, TimeoutError):
        return "it took too long"
    if isinstance(problem, socket.gaierror):
        return "there's no server of that name, or no connection to the internet"
    if isinstance(problem, http.client.RemoteDisconnected | ConnectionResetError | ssl.SSLEOFError | http.client.IncompleteRead):
        return "the connection broke before the answer was there"
    if isinstance(problem, ssl.SSLError):
        return "no secure connection could be made"
    if isinstance(problem, OSError):
        return f"no connection could be made: {problem.strerror or type(problem).__name__}"
    return "its answer isn't HTTP that winnow can read"
