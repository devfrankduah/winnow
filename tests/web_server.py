"""
An MCP server over HTTPS on this computer, and a client that reaches it through winnow's guard.
For tests/test_remote.py.

The server is strict about what MCP asks of a client over HTTP: a wrong or missing header is an
error, as the specification wants. It speaks MCP 2026-07-28, or 2025-11-25 with a session. A test
can put its own function in place of any answer.
"""

import base64
import contextlib
import glob
import http.server
import json
import os
import queue
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

from winnow import pins

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_META = "io.modelcontextprotocol/"
NEW, OLD = "2026-07-28", "2025-11-25"


def certificate(folder, name="localhost"):
    """A certificate that's valid for that name, and its key."""
    cert, key = (os.path.join(folder, f"{name}.{ending}") for ending in ("pem", "key"))
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={name}",
                    "-addext", f"subjectAltName=DNS:{name}", "-keyout", key, "-out", cert], check=True, capture_output=True)
    return cert, key


def decoded(value):
    """A header's value as it was before the client wrote it in base64."""
    if value is not None and value.startswith("=?base64?") and value.endswith("?="):
        return base64.b64decode(value[9:-2]).decode()
    return value


class WebServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, cert, tools=(), version=NEW, stream=False, key=None):
        # the address that a client tries first. On Windows it takes two seconds to find out that nobody listens
        self.address_family, _, _, _, where = socket.getaddrinfo("localhost", 0, type=socket.SOCK_STREAM)[0]
        super().__init__(where, _Handler)
        self.tools, self.version, self.stream, self.key = list(tools), version, stream, key
        self.seen = []              # (the HTTP method, the headers, the message or None)
        self.instead = None         # a function of the handler and the message. If it returns True, it has answered
        self.connecting = lambda: None      # called when someone connects, before the secure connection is made
        self.sessions, self.news, self.streams = set(), {}, 0
        self.slow = threading.Event()       # a call to the tool "slow" waits for it
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*cert)
        self.socket = context.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()

    def handle_error(self, request, client_address):
        pass                        # a client that goes away in the middle is part of the tests

    @property
    def url(self):
        return f"https://localhost:{self.server_address[1]}/mcp"

    def methods(self):
        return [message.get("method") for _, _, message in list(self.seen) if message]

    def say_that_the_tools_changed(self):
        """Returns how many heard it."""
        listening = list(self.news.values())
        for each in listening:
            each.put({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
        return len(listening)

    def drop_the_streams(self):
        for each in list(self.news.values()):
            each.put(None)


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.server.connecting()

    def log_message(self, *_):
        pass

    def answer(self, status, message=None, kind="application/json", **headers):
        body = b"" if message is None else message if isinstance(message, bytes) else json.dumps(message).encode()
        self.send_response(status)
        if message is not None:
            self.send_header("Content-Type", kind)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def begin_stream(self, **headers):
        self.send_response(200)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def raw(self, data):
        """Write that and end the connection, whatever it is."""
        self.wfile.write(data)
        self.close_connection = True

    def event(self, message):
        self.wfile.write(b"event: message\r\ndata: " + json.dumps(message).encode() + b"\r\n\r\n")
        self.wfile.flush()

    def _error(self, status, text, request_id=None, code=-32600):
        self.answer(status, {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": text}})

    def _news(self):
        """Stay open, and say when the tools change."""
        mine = self.server.news[threading.get_ident()] = queue.Queue()
        self.server.streams += 1
        try:
            while (message := mine.get()) is not None:
                self.event(message)
        finally:
            del self.server.news[threading.get_ident()]

    def _refused(self, message):
        """Whether something in the headers is wrong. MCP wants a server to be this strict."""
        server, headers = self.server, self.headers
        if server.key is not None and headers.get_all("Authorization") != [f"Bearer {server.key}"]:
            self.answer(401, b"", WWW_Authenticate="Bearer")
            return True
        if headers.get("Accept") != ("text/event-stream" if self.command == "GET" else "application/json, text/event-stream"):
            self._error(406, "Accept")
            return True
        if server.version == NEW:
            params = message.get("params") or {}
            about = params.get("_meta") or {}
            wanted = {"MCP-Protocol-Version": about.get(_META + "protocolVersion", "none"), "Mcp-Method": message.get("method")}
            if message.get("method") in ("tools/call", "prompts/get"):
                wanted["Mcp-Name"] = params.get("name")
            if message.get("method") == "tools/call":
                tool = next((tool for tool in server.tools if tool["name"] == params.get("name")), {})
                for name, schema in (tool.get("inputSchema") or {}).get("properties", {}).items():
                    if "x-mcp-header" in schema:
                        value = (params.get("arguments") or {}).get(name)
                        wanted["Mcp-Param-" + schema["x-mcp-header"]] = value if isinstance(value, str | None) else json.dumps(value)
            for name, value in wanted.items():
                if decoded(headers.get(name)) != value:
                    self._error(400, f"{name} isn't {value}", message.get("id"), -32020)
                    return True
        elif message.get("method") != "initialize":
            if headers.get("Mcp-Session-Id") not in server.sessions:
                self._error(404 if headers.get("Mcp-Session-Id") else 400, "no session")
                return True
            if headers.get("MCP-Protocol-Version") != server.version:
                self._error(400, "no version")
                return True
        return False

    def do_GET(self):
        self.server.seen.append(("GET", self.headers, None))
        if self.server.instead and self.server.instead(self, None) or self._refused({}):
            return
        if self.server.version == NEW:
            self.answer(405)
            return
        self.begin_stream()
        self._news()

    def do_DELETE(self):
        self.server.seen.append(("DELETE", self.headers, None))
        self.server.sessions.discard(self.headers.get("Mcp-Session-Id"))
        self.answer(200)

    def do_POST(self):
        server = self.server
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server.seen.append(("POST", self.headers, message))
        if server.instead and server.instead(self, message) or self._refused(message):
            return
        method, params = message.get("method"), message.get("params") or {}
        if "id" not in message or method is None:
            self.answer(202)
            return
        more = {}
        if method == "initialize":
            if server.version == NEW:
                self._error(400, "only 2026-07-28", message["id"])
                return
            session = f"session-{len(server.sessions)}"
            server.sessions.add(session)
            more["Mcp_Session_Id"] = session
            result = {"protocolVersion": server.version, "capabilities": {"tools": {"listChanged": True}},
                      "serverInfo": {"name": "web", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": server.tools}
        elif method == "tools/call":
            if params.get("name") == "slow":
                server.slow.wait(60)
            result = {"content": [{"type": "text", "text": f"{params.get('name')} was called"}]}
        elif method == "subscriptions/listen":
            self.begin_stream()
            self.event({"jsonrpc": "2.0", "method": "notifications/subscriptions/acknowledged"})
            self._news()
            return
        else:
            self._error(404, "no such method", message["id"], -32601)
            return
        answer = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if server.stream:
            self.begin_stream(**more)
            self.wfile.write(b": hello\n\n")
            self.event({"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": method}})
            self.event(answer)
        else:
            self.answer(200, json.dumps(answer, indent=2).encode(), **more)


class Client:
    """An MCP client that starts the guard as any client would, and keeps what it gets. patch is code
    that runs in the guard first, to make its limits smaller. Without reads, it never takes what it's sent."""

    def __init__(self, url, cert, approved=(), key=None, version=NEW, patch=None, reads=True, **env):
        self.folder = tempfile.TemporaryDirectory()
        self.pins = os.path.join(self.folder.name, "pins")
        self.version, self.lines, self.log, self.count = version, [], [], 0
        if approved:
            self.approve(*approved)
        token = ["--token-env", "WEB_KEY"] if key is not None else []
        start = ["-m", "winnow.guard"] if patch is None else [
            "-c", f"import runpy, sys; from winnow import gate, remote; {patch}; runpy.run_module('winnow.guard', run_name='__main__')"]
        self.process = subprocess.Popen(
            [sys.executable, *start, "--pins", self.pins, "--save", os.path.join(self.folder.name, "saved.json"),
             "--url", url, *token], cwd=_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**os.environ, "SSL_CERT_FILE": cert[0], **({"WEB_KEY": key} if key is not None else {}), **env})
        self.changed = threading.Condition()
        for source, kept in [(self.process.stdout, self.lines)] * reads + [(self.process.stderr, self.log)]:
            threading.Thread(target=self._read, args=(source, kept), daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for each in self.process.stdin, self.process.stdout, self.process.stderr:
            with contextlib.suppress(OSError):
                each.close()
        self.folder.cleanup()

    def _read(self, source, kept):
        with contextlib.suppress(OSError, ValueError):
            for line in source:
                with self.changed:
                    kept.append(line)
                    self.changed.notify_all()

    def approve(self, *tools):
        pins.save_pins(self.pins, pins.approve(list(tools)))

    def send(self, message):
        if self.version == NEW and "method" in message:
            message = {**message, "params": {**message.get("params", {}), "_meta": {
                _META + "protocolVersion": NEW, _META + "clientInfo": {"name": "test", "version": "1"}, _META + "clientCapabilities": {}}}}
        self.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")

    def write(self, data):
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def start(self, method, **params):
        """Send a request and return its id."""
        self.count += 1
        self.send({"id": self.count, "method": method, "params": params})
        return self.count

    def answers(self):
        return [message for message in map(json.loads, list(self.lines)) if "method" not in message]

    def until(self, found, seconds=15):
        """What found() gives, once that's something."""
        end = time.monotonic() + seconds
        with self.changed:
            while not (result := found()):
                if time.monotonic() > end:
                    return None
                self.changed.wait(0.05)
            return result

    def answer(self, request_id, seconds=15):
        return self.until(lambda: next((a for a in self.answers() if a.get("id") == request_id), None), seconds)

    def ask(self, method, seconds=15, **params):
        return self.answer(self.start(method, **params), seconds)

    def call(self, name, seconds=15, **arguments):
        return self.ask("tools/call", seconds, name=name, arguments=arguments)

    def says(self):
        """The guard's log, as one line."""
        return " ".join(re.sub(r"\n +: +", " ", b"".join(self.log).decode().replace("\r", "")).split())

    def saved(self):
        """What's in each list that the guard saved."""
        found = []
        for path in glob.glob(os.path.join(glob.escape(self.folder.name), "saved*.json")):
            with open(path, encoding="utf-8") as f:
                found.append(f.read())
        return found

    def shake_hands(self):
        answer = self.ask("initialize", protocolVersion=self.version, capabilities={}, clientInfo={"name": "test", "version": "1"})
        self.send({"method": "notifications/initialized"})
        return answer

    def leave(self, seconds=10):
        """Go away, as a client does, and return how the guard ended and how long it took."""
        began = time.monotonic()
        self.process.stdin.close()
        return self.process.wait(seconds), time.monotonic() - began
