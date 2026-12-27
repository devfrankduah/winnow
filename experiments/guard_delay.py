"""How much later an answer comes when winnow.guard sits in between.

    python experiments/guard_delay.py            print the table in docs/guard.md

One small server, which answers at once, is used directly and through the guard. The two
take turns, 50 requests at a time, so that whatever else the computer does slows both. A
request's time runs from writing it to having read the whole answer. The delay is the
difference between the two medians, and between the two 95th percentiles.
Peak memory needs macOS or Linux.
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments.latency import percentile  # noqa: E402
from winnow import pins  # noqa: E402

TURN = 50
STARTS = 20
SMALL = {"name": "tool0", "arguments": {"size": 1_000}}
# what's asked, how often, how many tools the server has, and the request
REQUESTS = (
    ("a call with a 1 KB result", 3000, 20, "tools/call", SMALL),
    ("a call with a 100 KB result", 1000, 20, "tools/call", {"name": "tool0", "arguments": {"size": 100_000}}),
    ("a call with a 5 MB result", 50, 20, "tools/call", {"name": "tool0", "arguments": {"size": 5_000_000}}),
    ("the list of 20 approved tools", 1000, 20, "tools/list", {}),
    ("the list of 200 approved tools", 300, 200, "tools/list", {}),
)


def tools(count):
    """Tools of about 700 bytes each, more than most real ones have."""
    return [{"name": f"tool{n}", "description": "Looks up a record by its number. " * 10, "inputSchema": {
        "type": "object", "required": ["size"], "properties": {
            name: {"type": "integer", "description": "How many of them to return."} for name in ("size", "page", "limit")}}}
        for n in range(count)]


def serve(count):
    for line in sys.stdin:
        request = json.loads(line)
        if request["method"] == "tools/call":
            result = {"content": [{"type": "text", "text": "a line of text\n" * (request["params"]["arguments"]["size"] // 15)}]}
        else:
            result = {"tools": tools(count)}
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)


class Client:
    def __init__(self, count, folder=None):
        guard = ["-m", "winnow.guard", "--pins", folder, "--save", folder + ".json", "--", sys.executable] if folder else []
        self.started = time.perf_counter()
        self.process = subprocess.Popen([sys.executable, *guard, os.path.abspath(__file__), "serve", str(count)], cwd=ROOT,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(self, method, params):
        """Seconds until the whole answer is there."""
        line = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode() + b"\n"
        start = time.perf_counter()
        self.process.stdin.write(line)
        self.process.stdin.flush()
        answer = self.process.stdout.readline()
        seconds = time.perf_counter() - start
        if not answer.startswith(b'{"jsonrpc": "2.0", "id": 1, "result": {') or b'": []' in answer:
            raise SystemExit("the guard held something back: " + answer[:300].decode())
        return seconds

    def stop(self):
        """The most memory it used, in MB."""
        self.process.stdin.close()
        self.process.stdout.close()
        _, _, usage = os.wait4(self.process.pid, 0)
        self.process.returncode = 0
        return usage.ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)


def starts(count, folder=None):
    """The median time, in ms, from starting it to its answer to a first call."""
    found = []
    for _ in range(STARTS):
        client = Client(count, folder)
        client.ask("tools/call", SMALL)
        found.append(time.perf_counter() - client.started)
        client.stop()
    return statistics.median(found) * 1000


def measure(times, asked, method, params):
    """Add the seconds that each request takes to times, {client: [seconds]}."""
    for client in times:
        client.ask(method, params)      # the guard lists the tools before its first call
    for _ in range(asked // TURN):
        for client, found in times.items():
            found += [client.ask(method, params) for _ in range(TURN)]


def main():
    if sys.argv[1:2] == ["serve"]:
        return serve(int(sys.argv[2]))
    if sys.argv[1:]:
        raise SystemExit(__doc__)
    print(f"Python {platform.python_version()}, {platform.platform()}\n")
    print("| What the client asks for | Without the guard, p50 | With it, p50 | Delay, p50 | Delay, p95 | The guard's memory |")
    print("| ------------------------ | ---------------------: | -----------: | ---------: | ---------: | -----------------: |")
    with tempfile.TemporaryDirectory() as folder:
        for count in 20, 200:
            pins.save_pins(os.path.join(folder, str(count)), pins.approve(tools(count)))
        for what, asked, count, method, params in REQUESTS:
            direct, guarded = Client(count), Client(count, os.path.join(folder, str(count)))
            times = {direct: [], guarded: []}
            measure(times, asked, method, params)
            half, most = ([percentile(times[client], percent) * 1000 for client in (direct, guarded)] for percent in (50, 95))
            direct.stop()
            print(f"| {what} | {half[0]:.2f} ms | {half[1]:.2f} ms | {half[1] - half[0]:.2f} ms "
                  f"| {most[1] - most[0]:.2f} ms | {guarded.stop():.0f} MB |", flush=True)
        alone, both = starts(20), starts(20, os.path.join(folder, "20"))
    print(f"| a first call, from starting it | {alone:.0f} ms | {both:.0f} ms | {both - alone:.0f} ms | | |")


if __name__ == "__main__":
    main()
