"""
server.py -- a minimal Model Context Protocol (MCP) server, from scratch.

MCP is how a client like Claude talks to an external tool. Over stdio the wire
format is newline-delimited JSON-RPC 2.0: the client writes one JSON request per
line to our stdin, we write one JSON response per line to stdout. stdout is the
protocol channel and NOTHING else may go there -- all logging goes to stderr.

We implement just what a tool server needs:
    initialize                 -> announce protocol version + capabilities
    notifications/initialized  -> (no reply)
    tools/list                 -> describe our tools and their JSON-Schema inputs
    tools/call                 -> run a tool, return its text content
    ping                       -> {}

Message handling lives in WinnowServer.handle(msg) -> dict | None (None means a
notification with no reply), a pure function that unit-tests without any pipes.
main() is just the stdio loop around it.

The tools do two jobs: (1) shrink what enters context by converting documents to
compact Markdown and reporting token savings, and (2) scan uploads for
prompt-injection before they reach the model. Compaction auto-scans and prepends
a warning when a document looks like it is trying to hijack the assistant.
"""

from __future__ import annotations

import json
import sys

from . import convert
from . import scan
from .estimate import estimate_tokens, savings

PROTOCOL_VERSION = "2024-11-05"          # a widely-supported MCP revision
SERVER_INFO = {"name": "winnow", "version": "0.1.0"}


def _warn_header(result):
    """If a scan found anything, build a warning banner to prepend to output."""
    if result["risk"] == "none":
        return ""
    return ("[winnow] WARNING - possible prompt injection in this document.\n"
            + scan.format_report(result) + "\n\n---\n\n")


def _tool_compact_document(args):
    path = args.get("path", "")
    if not path:
        return _err("provide a 'path' to the document to compact")
    try:
        md, kind = convert.convert_file(path)
    except (FileNotFoundError, ValueError) as e:
        return _err(str(e))
    try:
        with open(path, "rb") as f:
            raw = f.read().decode("utf-8", errors="replace")
    except OSError:
        raw = md
    # scan the raw text AND the extracted markdown, so tricks in either surface
    scan_result = scan.scan_text(raw + "\n" + md)
    warn = _warn_header(scan_result)
    s = savings(raw, md)
    header = ("[winnow] " + kind + " -> markdown | ~" + str(s["tokens_before"])
              + " tokens -> ~" + str(s["tokens_after"]) + " (saved ~"
              + str(s["saved"]) + ", " + str(s["percent"]) + "%). Estimate.\n\n")
    return _ok(warn + header + md)


def _tool_compact_text(args):
    text = args.get("text", "")
    fmt = (args.get("format") or "auto").lower()
    if not text:
        return _err("provide 'text' to compact")
    kind = fmt if fmt in ("html", "csv", "json", "text") else _guess_kind(text)
    md = convert.convert_text(text, kind)
    warn = _warn_header(scan.scan_text(text))
    s = savings(text, md)
    header = ("[winnow] treated as " + kind + " | ~" + str(s["tokens_before"])
              + " -> ~" + str(s["tokens_after"]) + " tokens (saved ~"
              + str(s["saved"]) + ", " + str(s["percent"]) + "%). Estimate.\n\n")
    return _ok(warn + header + md)


def _tool_scan_for_injection(args):
    text = args.get("text", "")
    path = args.get("path", "")
    if path:
        try:
            # get the human-visible text of the file to scan
            if path.lower().endswith(".docx"):
                text = convert.docx_to_markdown(path)
            else:
                with open(path, "rb") as f:
                    text = f.read().decode("utf-8", errors="replace")
        except (FileNotFoundError, OSError, ValueError) as e:
            return _err("could not read " + path + ": " + str(e))
    if not text:
        return _err("provide 'text' or a 'path' to scan")
    result = scan.scan_text(text)
    return _ok(scan.format_report(result))


def _tool_estimate_tokens(args):
    text = args.get("text", "")
    n = estimate_tokens(text)
    return _ok("~" + str(n) + " tokens (rough estimate; " + str(len(text)) + " chars).")


def _guess_kind(text):
    t = text.lstrip()[:400].lower()
    if t.startswith("<") and ("</" in text or "/>" in text):
        return "html"
    if t.startswith(("{", "[")):
        return "json"
    return "text"


TOOLS = {
    "compact_document": (
        "Convert a document on disk (HTML, DOCX, CSV, JSON, TXT/MD) into compact "
        "Markdown so it costs far fewer tokens than uploading the raw file, and "
        "automatically scan it for prompt injection. Returns the Markdown, an "
        "estimated token saving, and a warning if the file looks unsafe. Use this "
        "instead of attaching a large file.",
        {"type": "object",
         "properties": {"path": {"type": "string",
                                 "description": "Absolute path to the document."}},
         "required": ["path"]},
        _tool_compact_document,
    ),
    "compact_text": (
        "Compact pasted text/HTML/CSV/JSON into lean Markdown to save context "
        "tokens (also scans for prompt injection). Give 'text' and optionally "
        "'format' (html|csv|json|text; default auto-detect).",
        {"type": "object",
         "properties": {"text": {"type": "string"},
                        "format": {"type": "string",
                                   "enum": ["auto", "html", "csv", "json", "text"]}},
         "required": ["text"]},
        _tool_compact_text,
    ),
    "scan_for_injection": (
        "Scan a document ('path') or a chunk of 'text' for prompt-injection "
        "attempts: instruction overrides, role hijacks, prompt-exfiltration, "
        "secrecy instructions, and hidden/invisible characters. Heuristic; "
        "returns a risk level and the specific signals found.",
        {"type": "object",
         "properties": {"text": {"type": "string"},
                        "path": {"type": "string"}}},
        _tool_scan_for_injection,
    ),
    "estimate_tokens": (
        "Rough estimate of how many tokens a piece of text will cost.",
        {"type": "object",
         "properties": {"text": {"type": "string"}},
         "required": ["text"]},
        _tool_estimate_tokens,
    ),
}


def _ok(text):
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _err(text):
    return {"content": [{"type": "text", "text": "error: " + text}], "isError": True}


class WinnowServer:
    def handle(self, msg):
        """Process one JSON-RPC message. Returns a response dict, or None if the
        message was a notification (no id) that needs no reply."""
        if msg.get("method") == "notifications/initialized":
            return None
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if method == "initialize":
            pv = params.get("protocolVersion", PROTOCOL_VERSION)
            return self._result(mid, {
                "protocolVersion": pv,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            })

        if method == "ping":
            return self._result(mid, {})

        if method == "tools/list":
            tools = [{"name": name, "description": desc, "inputSchema": schema}
                     for name, (desc, schema, _) in TOOLS.items()]
            return self._result(mid, {"tools": tools})

        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            entry = TOOLS.get(name)
            if entry is None:
                return self._error(mid, -32602, "unknown tool: " + str(name))
            try:
                result = entry[2](args)
            except Exception as e:
                result = _err(type(e).__name__ + ": " + str(e))
            return self._result(mid, result)

        if mid is None:
            return None
        return self._error(mid, -32601, "method not found: " + str(method))

    @staticmethod
    def _result(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _error(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def main():
    """stdio loop: read newline-delimited JSON-RPC from stdin, reply on stdout."""
    server = WinnowServer()
    _log("winnow MCP server started (stdio)")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            _write({"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": "parse error"}})
            continue
        resp = server.handle(msg)
        if resp is not None:
            _write(resp)


def _write(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _log(msg):
    sys.stderr.write("[winnow] " + msg + "\n")
    sys.stderr.flush()


if __name__ == "__main__":
    main()
