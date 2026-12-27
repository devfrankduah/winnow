"""conformance_bridge.py: winnow's server behind HTTP, for MCP's own conformance suite.

The suite (https://github.com/modelcontextprotocol/conformance) only connects over HTTP, and
winnow only speaks over stdio. This starts a winnow server for each session, and one for the
requests that have no session, and passes every message on as it is. So whatever an answer says
comes from winnow, and its HTTP status and headers come from here. docs/compat.md has the results.

    python experiments/conformance_bridge.py 38217
    npx @modelcontextprotocol/conformance@0.2.0 server --url http://localhost:38217/mcp --spec-version 2025-11-25
"""

from __future__ import annotations

import http.server
import json
import pathlib
import subprocess
import sys
import threading
import urllib.parse
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
# What the 2026-07-28 version asks of a server over HTTP: a status for each kind of error
STATUS = {-32601: 404, -32600: 400, -32602: 400, -32022: 400}
_LOCAL = ("localhost", "127.0.0.1")


class Winnow:
    """One winnow server on stdio."""

    def __init__(self):
        self.process = subprocess.Popen([sys.executable, "-m", "winnow.server"], cwd=ROOT, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.lock = threading.Lock()

    def answer(self, message):
        """winnow's answer to a request, or None for a message that gets none."""
        with self.lock:
            self.process.stdin.write(json.dumps(message).encode() + b"\n")
            self.process.stdin.flush()
            return json.loads(self.process.stdout.readline()) if "id" in message and "method" in message else None

    def stop(self):
        self.process.stdin.close()
        self.process.wait(10)


class Bridge(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    sessions, without_session = {}, None

    def log_message(self, *arguments):
        pass

    def reply(self, status, body=b"", **headers):
        self.send_response(status)
        for name, value in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(405)         # winnow never writes to a client on its own

    def do_DELETE(self):
        winnow = self.sessions.pop(self.headers.get("Mcp-Session-Id"), None)
        if winnow:
            winnow.stop()
        self.reply(200 if winnow else 404)

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        host, origin = (urllib.parse.urlsplit(address).hostname for address in
                        ("//" + self.headers.get("Host", ""), self.headers.get("Origin", "http://localhost")))
        if host not in _LOCAL or origin not in _LOCAL:
            return self.reply(403)          # a website can have its own name lead to this computer
        session, headers = self.headers.get("Mcp-Session-Id"), {}
        if message.get("method") == "initialize":
            session = headers["Mcp_Session_Id"] = str(uuid.uuid4())
            self.sessions[session] = Winnow()
        winnow = self.sessions.get(session) if session else self.without_session
        if winnow is None:
            return self.reply(404)
        answer = winnow.answer(message)
        if answer is None:
            return self.reply(202)
        if "method" in answer:              # the acknowledgement of a subscription
            return self.reply(200, f"event: message\ndata: {json.dumps(answer)}\n\n".encode(), Content_Type="text/event-stream")
        status = 200 if session else STATUS.get(answer.get("error", {}).get("code"), 200)
        self.reply(status, json.dumps(answer).encode(), Content_Type="application/json", **headers)


def main():
    Bridge.without_session = Winnow()
    with http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Bridge) as server:
        print(f"http://localhost:{server.server_port}/mcp", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            for winnow in [*Bridge.sessions.values(), Bridge.without_session]:
                winnow.stop()


if __name__ == "__main__":
    main()
