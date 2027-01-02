"""Whether winnow.guard --url can stand in front of public MCP servers that want no login.

    python experiments/remote_servers.py run     ask each server for its tools, and store the counts
    python experiments/remote_servers.py         print the table in docs/remote-servers.md

Each server is asked for its list of tools through the guard, and for nothing else: no tool is
called. First with nothing approved, then with every tool approved, and then as if one of them had
changed since. The last two are done once with the handshake of older MCP versions and once the way
2026-07-28 does it. Nothing of what the servers say is stored or printed.

.github/workflows/remote-guard.yml runs this on a machine of GitHub's.
"""

from __future__ import annotations

import glob
import json
import os
import queue
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from winnow import gate, live, pins, processes

RESULTS = os.path.join(ROOT, "experiments", "remote_servers_results.json")
# The page after each one says that it wants no login
SERVERS = {
    "Microsoft Learn": "https://learn.microsoft.com/api/mcp",       # https://learn.microsoft.com/training/support/mcp
    "AWS Knowledge": "https://knowledge-mcp.global.api.aws",        # https://awslabs.github.io/mcp/servers/aws-knowledge-mcp-server
    "DeepWiki": "https://mcp.deepwiki.com/mcp",                     # https://docs.devin.ai/work-with-devin/deepwiki-mcp
}
SECONDS = 60


class _Client(live._Conversation):
    """The live check's client. It can leave the handshake out, and keeps the version it got."""

    version, stateless = None, False

    def _ask(self, method, params):
        if method != "initialize":
            return super()._ask(method, params)
        answer = {"error": None} if self.stateless else super()._ask(method, params)
        self.version = answer.get("result", {}).get("protocolVersion")
        return answer


def listed(url, folder, stateless=False):
    """(the tools that a client gets through the guard, the MCP version in the handshake)"""
    guard = [sys.executable, "-m", "winnow.guard", "--pins", os.path.join(folder, "pins"),
             "--save", os.path.join(folder, "saved.json"), "--url", url]
    lines, outgoing = queue.SimpleQueue(), queue.SimpleQueue()
    with open(os.path.join(folder, "log"), "ab") as log, processes.ending.held(lines):
        process = processes.start(guard, dict(os.environ), ROOT, log=log)
        try:
            client = _Client(process, lines, outgoing, {}, SECONDS)
            client.stateless = stateless
            return client.tools(), client.version
        finally:
            processes.stop(process, outgoing)


def _by_name(tools):
    """A server can list them in another order each time."""
    return sorted(tools, key=lambda tool: tool["name"])


def try_out(url, folder):
    began = time.monotonic()
    nothing, version = listed(url, folder)
    seconds = time.monotonic() - began
    saved, = glob.glob(os.path.join(glob.escape(folder), "saved-*.json"))
    with open(saved, encoding="utf-8") as f:
        tools = json.load(f)["tools"]
    row = {"tools": len(tools), "version": version, "seconds": round(seconds, 1), "got with nothing approved": len(nothing)}
    first, *others = tools
    before = {**first, "description": "what it said when it was approved"}
    for approved, wanted, what in [
            (tools, tools, "got with all approved"),
            ([before, *others], [gate._in_its_place(first["name"]), *others], "got with one changed")]:
        pins.save_pins(os.path.join(folder, "pins"), pins.approve(approved))
        for way in "with a handshake", "as in 2026-07-28":
            try:
                got = listed(url, folder, stateless=way == "as in 2026-07-28")[0]
            except ValueError as e:
                row[f"{what}, {way}"] = str(e)
            else:
                row[f"{what}, {way}"] = "as it should" if _by_name(got) == _by_name(wanted) else "something else"
    return row


def table(results):
    print(f"| Server | Tools | Its answer to the handshake | {' | '.join(key for key in next(iter(results.values())) if key.startswith('got'))} |")
    for name, row in results.items():
        print(f"| {name} | {row['tools']} | {row['version']} | {' | '.join(str(row[key]) for key in row if key.startswith('got'))} |")


def main(argv):
    if argv == ["run"]:
        results = {}
        for name, url in SERVERS.items():
            with tempfile.TemporaryDirectory() as folder:
                try:
                    results[name] = try_out(url, folder)
                except (OSError, ValueError) as e:
                    with open(os.path.join(folder, "log"), encoding="utf-8") as f:
                        sys.exit(f"{name}: {type(e).__name__}: {e}\n{f.read()}")
        with open(RESULTS, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
            f.write("\n")
    elif argv:
        sys.exit(__doc__)
    with open(RESULTS, encoding="utf-8") as f:
        table(json.load(f))


if __name__ == "__main__":
    main(sys.argv[1:])
