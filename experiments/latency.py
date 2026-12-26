"""Times winnow the way a client meets it: as another process, over stdio.

    python experiments/external_eval.py fetch DIR    download the pinned data
    python experiments/latency.py DIR                print docs/performance.md's table

Each of the 1,267 real tools' definitions in external_eval.py is sent through
scan_for_injection and compact_text, one call at a time. A call's time runs from
writing the request to reading the whole answer. Three 10 MB pages follow: one
of the slowest and hungriest I found, and two that used to be.
Only times come out, never what a scan found.
Peak memory is what the system says the server process used, so this needs macOS
or Linux.
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import external_eval  # noqa: E402
from winnow.server import MAX_MESSAGE_BYTES  # noqa: E402

REAL_SETS = ("MCPTox servers", "Docker registry", "GitHub server")
STARTS = 30
PASSES = 3


class Server:
    """A winnow server process, timed from the moment it's started."""

    def __init__(self):
        self.started = time.perf_counter()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "winnow.server"], cwd=ROOT, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.request("initialize", {"protocolVersion": "2025-11-25"})
        self.startup = time.perf_counter() - self.started

    def request(self, method, params):
        """Seconds from sending a request to having its answer."""
        line = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                          ensure_ascii=False) + "\n"
        start = time.perf_counter()
        self.process.stdin.write(line.encode())
        self.process.stdin.flush()
        answer = self.process.stdout.readline()
        seconds = time.perf_counter() - start
        result = json.loads(answer)["result"]
        if result.get("isError"):
            raise SystemExit("a call failed: " + result["content"][0]["text"][:200])
        return seconds

    def call(self, tool, **arguments):
        return self.request("tools/call", {"name": tool, "arguments": arguments})

    def stop(self):
        """Close the server and return the most memory it used, in MB."""
        peak = None
        if sys.platform == "linux":
            # On Linux wait4's number starts at what this script was using.
            with open(f"/proc/{self.process.pid}/status") as f:
                peak = int(f.read().split("VmHWM:")[1].split()[0]) * 1024
        self.process.stdin.close()
        self.process.stdout.close()
        _, _, usage = os.wait4(self.process.pid, 0)
        self.process.returncode = 0         # wait4 collected it, so Popen can't
        return (peak or usage.ru_maxrss) / 1e6


def percentile(seconds, percent):
    """The smallest time that at least this percentage of the calls stayed within."""
    ordered = sorted(seconds)
    return ordered[-(-len(ordered) * percent // 100) - 1]


def rows(texts, starts=STARTS, passes=PASSES):
    """(what, value) for each line of the table."""
    startups, idle = [], 0
    for _ in range(starts):
        server = Server()
        startups.append(server.startup)
        idle = server.stop()
    found = [(f"start, to the first answer (median of {starts})",
              f"{statistics.median(startups) * 1000:.0f} ms"),
             (f"start, slowest of {starts}", f"{max(startups) * 1000:.0f} ms")]
    server = Server()
    for tool in ("scan_for_injection", "compact_text"):
        seconds = [server.call(tool, text=text) for _ in range(passes) for text in texts]
        found += [(f"`{tool}`, {name}", f"{percentile(seconds, percent) * 1000:.2f} ms")
                  for name, percent in (("p50", 50), ("p95", 95), ("slowest", 100))]
    found += [("peak memory, after starting", f"{idle:.0f} MB"),
              (f"peak memory, after all {2 * passes * len(texts):,} calls", f"{server.stop():.0f} MB")]
    return found


def biggest(size=MAX_MESSAGE_BYTES - 200):
    """(what, value) for three of the slowest and hungriest inputs found, of this many bytes."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    found = []
    for name, piece in (("this repository's README, repeated", readme),
                        ("tags and words that mix alphabets", "<i>\u0430a "),
                        ("tags that never close", "<a b ")):
        server = Server()
        page = piece * max(1, size // (len(json.dumps(piece, ensure_ascii=False).encode()) - 2))
        seconds = server.call("compact_text", text=page, format="html")
        found += [(f"one 10 MB page of {name}", f"{seconds:.1f} s"),
                  ("peak memory for that page", f"{server.stop():,.0f} MB")]
    return found


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sets = external_eval.load(sys.argv[1])
    texts = [text for name in REAL_SETS for _, _, text in sets[name]]
    lengths = sorted(map(len, texts))
    print(f"{len(texts):,} definitions of {lengths[0]} to {lengths[-1]:,} characters, median "
          f"{statistics.median(lengths):.0f}; Python {platform.python_version()}, "
          f"{platform.platform()}\n")
    print("| What | Result |\n| ---- | ------ |")
    for what, value in rows(texts) + biggest():
        print(f"| {what} | {value} |")


if __name__ == "__main__":
    main()
