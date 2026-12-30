"""A long, busy session with winnow.guard in the middle, and then hundreds of short ones.

    python experiments/guard_soak.py run 120     two hours, then the short ones, and store what happened (needs Linux)
    python experiments/guard_soak.py             print the tables in docs/guard.md

One client keeps asking without a break: small calls, large ones, ten at once, lists, tools that
change and get approved or change back, cancelled calls, and lines that aren't messages. It checks
every answer. Once a second this notes the guard's memory, threads and open files.

Fixed before the first run: memory counts as flat if the median of the last quarter is at most
FLAT_MB above that of the second quarter. The first quarter doesn't count, because a program that
has just started is still growing.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import platform
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments.guard_compat import MARK, running  # noqa: E402
from winnow import gate, pins  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "guard_soak_results.json")
TOOLS, CHANGES, FLAT_MB, SHORT_ONES = 50, 7, 5, 50
# what the client does, and how often out of 1,000 times
WORK = {"a call with a 1 KB result": 700, "a call with a 100 KB result": 80, "a call with a 5 MB result": 1,
        "ten calls at once": 40, "the list of tools": 100, "a call that's cancelled": 30, "a line that isn't a message": 20,
        "a tool that changes": 20, "a method that isn't there": 9}
ENDINGS = ("the client closes the connection", "the client goes away during a call", "SIGTERM to the guard",
           "SIGINT to the guard", "the server ends by itself", "SIGKILL to the guard")


def tools(version):
    return [{"name": f"tool{n}", "description": "Looks up a record by its number. " * 10 + (f"Version {version}." if n == CHANGES else ""),
             "inputSchema": {"type": "object", "required": ["size"], "properties": {"size": {"type": "integer"}}}} for n in range(TOOLS)]


def serve():
    """The server. It starts a program of its own, as many do, which has to end with it."""
    subprocess.Popen(["sleep", "1000000"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    version = 0
    for line in sys.stdin:
        request = json.loads(line)
        method, answer = request["method"], {"result": {}}
        if method == "tools/call":
            answer = {"result": {"content": [{"type": "text", "text": "x" * request["params"]["arguments"]["size"]}]}}
        elif method == "tools/list":
            answer = {"result": {"tools": tools(version)}}
        elif method == "test/version":
            version = request["params"]["version"]
            print(json.dumps({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}), flush=True)
        elif method == "test/noise":
            print("Loading...", flush=True)
        elif method == "test/end":
            os._exit(3)
        elif method != "ping":
            answer = {"error": {"code": -32601, "message": "not here"}}
        if "id" in request:
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **answer}), flush=True)


class Client:
    def __init__(self, folder):
        self.pins, self.mark, self.last = os.path.join(folder, "pins"), f"{os.getpid()}-{time.monotonic_ns()}", 0
        self.version = self.newest = 0
        pins.save_pins(self.pins, pins.approve(tools(0)))
        self.process = subprocess.Popen(
            [sys.executable, "-m", "winnow.guard", "--pins", self.pins, "--save", self.pins + ".json", "--",
             sys.executable, os.path.abspath(__file__), "serve"], cwd=ROOT, env={**os.environ, MARK: self.mark},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def send(self, method, params=None, **more):
        self.last += 1
        message = {"jsonrpc": "2.0", "id": self.last, "method": method, "params": params or {}} | more
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()
        return self.last

    def answers(self, *ids):
        """The answer to each of these. An answer to another request can only be to a cancelled one."""
        found = {}
        while len(found) < len(ids):
            line = self.process.stdout.readline()
            if not line:
                raise SystemExit("the guard ended")
            message = json.loads(line)
            if message.get("id") in ids:
                found[message["id"]] = message
        return [found[each] for each in ids]

    def ask(self, method, params=None):
        return self.answers(self.send(method, params))[0]

    def call(self, name, size):
        return self.send("tools/call", {"name": name, "arguments": {"size": size}})

    def offered(self):
        return [tool["name"] for tool in self.ask("tools/list")["result"]["tools"] if tool["description"] != gate._CHANGED]

    def do(self, what, drawn):
        """Whether it went as it should."""
        name = f"tool{drawn.randrange(TOOLS)}"
        if what.startswith("a call with"):
            size = {"1 KB": 1_000, "100 KB": 100_000, "5 MB": 5_000_000}[what.removeprefix("a call with a ").removesuffix(" result")]
            answer, = self.answers(self.call(name, size))
            return answer["result"]["content"][0]["text"] == "x" * size
        if what == "ten calls at once":
            sizes = [drawn.randrange(5_000) for _ in range(10)]
            answers = self.answers(*[self.call(name, size) for size in sizes])
            return [len(answer["result"]["content"][0]["text"]) for answer in answers] == sizes
        if what == "the list of tools":
            return len(self.offered()) == TOOLS
        if what == "a call that's cancelled":
            cancelled = self.call(name, 1_000)
            self.send("notifications/cancelled", {"requestId": cancelled}, id=None)
            return self.ask("ping")["result"] == {}
        if what == "a line that isn't a message":
            self.process.stdin.write(b"Loading...\n")
            return self.ask("test/noise")["result"] == {}
        if what == "a method that isn't there":
            return self.ask("test/nothing")["error"]["code"] == -32601
        # A tool changes, so it's held back. Then somebody approves it, or it changes back.
        self.newest += 1
        self.ask("test/version", {"version": self.newest})
        gone = f"tool{CHANGES}" not in self.offered()
        noted = self.answers(self.call(f"tool{CHANGES}", 10))[0]["result"]["content"][0]["text"] == gate._CHANGED
        if drawn.random() < 0.5:
            self.version = self.newest
            pins.save_pins(self.pins, pins.approve(tools(self.version)))
        else:
            self.ask("test/version", {"version": self.version})
        return gone and noted and len(self.offered()) == TOOLS

    def left(self, seconds=5):
        """How many of its processes are still there after this long."""
        deadline = time.monotonic() + seconds
        while (still := running(self.mark)) and time.monotonic() < deadline:
            time.sleep(0.05)
        for pid in still:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        return len(still)


def use_of(pid):
    """(memory in MB, threads, open files). Linux only."""
    with open(f"/proc/{pid}/status", encoding="utf-8") as f:
        about = dict(line.split(":", 1) for line in f)
    return int(about["VmRSS"].split()[0]) / 1000, int(about["Threads"]), len(os.listdir(f"/proc/{pid}/fd"))


def middle_of(samples, quarter):
    """The median of one quarter of the samples, counted from 0."""
    size = len(samples) // 4
    return statistics.median(samples[quarter * size:(quarter + 1) * size])


def is_flat(memory):
    return middle_of(memory, 3) - middle_of(memory, 1) <= FLAT_MB


def long_one(minutes, folder, seed=1):
    drawn, client = random.Random(seed), Client(folder)
    done, wrong, samples = collections.Counter(), collections.Counter(), []
    start = shown = time.monotonic()
    while (now := time.monotonic()) < start + 60 * minutes:
        if now >= start + len(samples):
            samples.append(use_of(client.process.pid))
            if now >= shown + 300:
                shown = now
                print(f"{(now - start) / 60:.0f} minutes, {sum(done.values()):,} done, {samples[-1]}", flush=True)
        what, = drawn.choices(list(WORK), WORK.values())
        done[what] += 1
        wrong[what] += not client.do(what, drawn)
    client.process.stdin.close()
    client.process.wait(10)
    memory, threads, files = zip(*samples)
    return {"minutes": minutes, "done": dict(done), "wrong": sum(wrong.values()), "requests": client.last,
            "memory": [round(middle_of(memory, quarter), 1) for quarter in range(4)], "most memory": round(max(memory), 1),
            "threads": [min(threads), max(threads)], "files": [min(files), max(files)], "flat": is_flat(memory),
            "left running": client.left()}


def short_one(ending, folder):
    """The processes that are left after a session that ends in this way."""
    client = Client(folder)
    client.answers(client.call("tool1", 1_000))
    guard = client.process
    if ending == "the client goes away during a call":
        client.call("tool1", 5_000_000)
        guard.stdout.close()
    elif ending == "the server ends by itself":
        client.send("test/end")
    elif ending.endswith("to the guard"):
        guard.send_signal(getattr(signal, ending.split()[0]))
    if ending.startswith("the client"):
        guard.stdin.close()
    guard.wait(15)
    return client.left()


def table(results):
    one = results["long"]
    rows = ["| Quarter of the session | " + " | ".join(("First", "Second", "Third", "Last")) + " |", "| --- | ---: | ---: | ---: | ---: |",
            "| The guard's memory, median | " + " | ".join(f"{each:.1f} MB" for each in one["memory"]) + " |", "",
            "| How a short session ended | Sessions | With something left running |", "| --- | ---: | ---: |"]
    return "\n".join(rows + [f"| {ending} | {SHORT_ONES} | {left} |" for ending, left in results["short"].items()])


def main(argv):
    if argv == ["serve"]:
        return serve()
    if argv[:1] != ["run"]:
        with open(RESULTS, encoding="utf-8") as f:
            print(table(json.load(f)))
        return None
    with tempfile.TemporaryDirectory() as folder:
        long = long_one(float(argv[1]), folder)
        print(json.dumps(long), flush=True)
        short = {ending: sum(bool(short_one(ending, folder)) for _ in range(SHORT_ONES)) for ending in ENDINGS}
        print(json.dumps(short), flush=True)
    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump({"date": time.strftime("%Y-%m-%d", time.gmtime()), "python": platform.python_version(),
                   "system": platform.platform(), "long": long, "short": short}, f, indent=1)
        f.write("\n")
    # Nobody can clean up after a SIGKILL, so what that leaves is only reported.
    if long["wrong"] or not long["flat"] or long["left running"] or any(short[ending] for ending in ENDINGS[:-1]):
        raise SystemExit("not everything went as it should")


if __name__ == "__main__":
    main(sys.argv[1:])
