"""Why did 12 replies differ only when the guard was there? Playwright and context7 again, many
times, with four things between the client and the server in turn.

    python experiments/guard_timing.py run            use both servers, and store what differed (needs Linux)
    python experiments/guard_timing.py run ours       winnow's own server, to try this script
    python experiments/guard_timing.py                print the tables in docs/guard-compat.md

A relay only copies lines, so it can't change what a reply says. If the replies differ with a relay
as they do with the guard, the guard's checking isn't the reason. The four take turns, and each
round starts with another one, because a server on the internet can answer differently as time goes by.

Like experiments/guard_compat.py, whose client and steps it uses, it downloads and runs other
people's programs, so it's for a machine that is thrown away afterwards.
"""

from __future__ import annotations

import collections
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import guard_compat as compat  # noqa: E402
from winnow import pins  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "guard_timing_results.json")
PAUSE = 0.002           # seconds
BETWEEN = ("nothing", "the guard", "a relay", f"a relay that waits {PAUSE * 1000:.0f} ms for each line")
ROUNDS = {("playwright", compat.STYLES[0]): 40, ("playwright", compat.STYLES[1]): 40,
          ("context7", compat.STYLES[0]): 8}        # the only style in which its replies differed, and it's a public service
TABS, CONSOLE = "### Open tabs", "- Console: 1 errors"
_TIMES = re.compile(r"console-[0-9TZ:-]+\.log")


def relay(seconds, argv):
    """Start a server and copy every line, after a wait if there is one."""
    server = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def copy(source, target):
        for line in source:
            if seconds:
                time.sleep(seconds)
            target.write(line)
            target.flush()
        target.close()
    threading.Thread(target=copy, args=(sys.stdin.buffer, server.stdin), daemon=True).start()
    copy(server.stdout, sys.stdout.buffer)
    os._exit(server.wait())


def commands(server, folder):
    """{what is in between: the command that starts it all}"""
    copying = [sys.executable, os.path.abspath(__file__), "relay"]
    return dict(zip(BETWEEN, (server.argv, compat.guard(server, folder), [*copying, "0", *server.argv],
                              [*copying, str(PAUSE), *server.argv]), strict=True))


def seen(name, messages):
    """What a session had of the things that differed, in words."""
    text = {what: line.decode("utf-8", "replace") for what, line in messages.items()}
    if name == "context7":
        found = text.get("tools/call 2 resolve-library-id", "")
        return {"libraries found": found.count("Context7-compatible library ID:"), "has rust-numpy": "/pyo3/rust-numpy" in found,
                "says how to get higher limits": "elicitation/create" in text}
    return {"calls with the list of tabs": [n for n in range(compat.AT_ONCE) if TABS in text.get(f"at once {n} browser_evaluate", "")],
            "calls with the console's error": [what for what, line in text.items() if CONSOLE in line]}


def try_out(name, server, style, rounds):
    folder = f"{compat.HOME}/pins/{name}"
    shutil.rmtree(folder, ignore_errors=True)
    first = compat.use(server, server.argv, style)
    pins.save_pins(folder, pins.approve(first.tools))
    server.env = {**server.env, "PYTHONPATH": ROOT}
    sessions, replies = [], collections.defaultdict(dict)
    for turn in range(rounds):
        start = turn % len(BETWEEN)
        for between in BETWEEN[start:] + BETWEEN[:start]:
            run = compat.use(server, commands(server, folder)[between], style)
            for what, line in run.messages.items():
                replies[between].setdefault(what, set()).add(_TIMES.sub("console.log", line.decode("utf-8", "replace")))
            sessions.append({"server": name, "style": style, "round": turn, "between": between, **seen(name, run.messages)})
            print(json.dumps(sessions[-1]), flush=True)
    # Replies that never came in any of the sessions with nothing in between
    plain = replies[BETWEEN[0]]
    new = {between: sorted({what for what, lines in replies[between].items() if lines - plain.get(what, set())}) for between in BETWEEN[1:]}
    print(f"{name}, {style}: not seen with nothing in between: {json.dumps(new)}", flush=True)
    return sessions, {"server": name, "style": style, "rounds": rounds, "new": new}


# --- what happened ----------------------------------------------------------

def place(one):
    """Which of the 20 calls had the list of tabs."""
    calls = one["calls with the list of tabs"]
    return ("1st", "2nd", "3rd")[calls[0]] if len(calls) == 1 and calls[0] < 3 else "another, several or none"


def p_value(one, other, draws=20_000):
    """The chance that two groups of sessions differ at least this much if what's in between makes no
    difference: the places are dealt out again at random, and the largest gap in any place is compared."""
    def gap(first, second):
        a, b = collections.Counter(first), collections.Counter(second)
        return max(abs(a[key] / len(first) - b[key] / len(second)) for key in a | b)
    drawn, both, found = random.Random(20261230), [*one, *other], gap(one, other)
    as_far = 0
    for _ in range(draws):
        drawn.shuffle(both)
        as_far += gap(both[:len(one)], both[len(one):]) >= found - 1e-12
    return (as_far + 1) / (draws + 1)


def markdown(results=None):
    if results is None:
        with open(RESULTS, encoding="utf-8") as f:
            results = json.load(f)
    by = collections.defaultdict(list)
    for one in results["sessions"]:
        by[one["server"], one["style"], one["between"]].append(one)
    places = ("1st", "2nd", "3rd", "another, several or none")
    out = ["| Playwright, in between | Style | " + " | ".join(places) + " | p, against nothing |", "| --- | --- |" + " ---: |" * 5]
    for style in compat.STYLES:
        for between in BETWEEN:
            found, plain = ([place(one) for one in by["playwright", style, what]] for what in (between, BETWEEN[0]))
            p = "" if between == BETWEEN[0] else f"{p_value(plain, found):.2g}"
            out.append(f"| {between} | {style} | " + " | ".join(str(found.count(each)) for each in places) + f" | {p} |")
    out += ["", "| Sessions in which | " + " | ".join(BETWEEN) + " |", "| --- |" + " ---: |" * len(BETWEEN)]

    def row(label, some, has):
        out.append(f"| {label} | " + " | ".join(f"{sum(map(has, some(b)))} of {len(some(b))}" for b in BETWEEN) + " |")
    for style in compat.STYLES:
        row(f"Playwright's `document.title` call has the console's error, {style}", lambda b, s=style: by["playwright", s, b],
            lambda one: "tools/call 2 browser_evaluate" in one["calls with the console's error"])
    context = lambda b: by["context7", compat.STYLES[0], b]     # noqa: E731
    row("context7 finds rust-numpy too", context, lambda one: one["has rust-numpy"])
    row("context7 says how to get higher limits", context, lambda one: one["says how to get higher limits"])
    return "\n".join(out) + "\n"


def main(argv):
    if argv[:1] == ["relay"]:
        relay(float(argv[1]), argv[2:])
    if argv[:1] != ["run"]:
        print(markdown())
        return
    sessions, summaries = [], []
    wanted = {("ours", style): 2 for style in compat.STYLES} if argv[1:] == ["ours"] else ROUNDS
    with compat.site():
        for (name, style), rounds in wanted.items():
            server = compat.OURS if name == "ours" else compat.SERVERS[name]
            some, summary = try_out(name, server, style, rounds)
            sessions += some
            summaries.append(summary)
    if wanted is ROUNDS:
        with open(RESULTS, "w", encoding="utf-8") as f:
            f.write(json.dumps({"date": time.strftime("%Y-%m-%d", time.gmtime()), "summaries": summaries})[:-1] + ', "sessions": [\n'
                    + ",\n".join("  " + json.dumps(one) for one in sessions) + "\n]}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
