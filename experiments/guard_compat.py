"""Whether well-known MCP servers answer the same with winnow.guard in front of them.

    python experiments/guard_compat.py run            use every server, and store the counts (needs Linux)
    python experiments/guard_compat.py run time git   only these, and print the counts
    python experiments/guard_compat.py                print the table in docs/guard-compat.md

Each server gets the same requests three times by itself and three times behind the guard, with
its tools approved. Behind the guard, everything that goes to the server and comes from it is
written down, and has to be byte for byte what the client sent and got. Each answer is also
compared with the ones from the runs without the guard. Those can differ without the guard having
anything to do with it: some have the time in them, and some come from the internet. Then the guard
runs once more with one tool that isn't approved, and once with nothing written down, to see what
is left running.

This downloads and runs other people's programs. .github/workflows/guard-compat.yml does it on
a machine of GitHub's that is thrown away afterwards, and I wouldn't do it on my own.
"""

from __future__ import annotations

import collections
import contextlib
import functools
import glob
import http.server
import json
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import typing

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from winnow import gate, pins  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "guard_compat_results.json")
# The same for every run, because servers put paths in their answers
HOME = os.environ.get("WINNOW_COMPAT_HOME", "/tmp/winnow-compat")
WORK, PORT = HOME + "/work", 8765
SITE = f"http://127.0.0.1:{PORT}/page.html"
RUNS, SECONDS, AT_ONCE = 3, 90, 20
MARK = "WINNOW_COMPAT_RUN"          # in the environment of everything that a run starts
_META = "io.modelcontextprotocol/"
_CLIENT = {"name": "winnow-compat", "version": "1"}
_ABILITIES = {"roots": {"listChanged": True}, "sampling": {}, "elicitation": {"form": {}}}
STYLES = ("2025-11-25", "2026-07-28")       # with a handshake, and the version that has none
NOT_THERE = "a tool that isn't there"
_OWN_ID = re.compile(r"winnow-[0-9a-f]{32}-\d+")     # of a request that the guard makes itself


class Server:
    """A server to try. Every tool is called with no arguments, unless `all_tools` is off
    or it's in `skip`, and then come the calls in `calls`. The call in `at_once`, or else the
    last one, is then made many times at once. `hold` is the tool to hold back later, or else
    the first one."""

    def __init__(self, argv, calls=(), source="", skip=(), all_tools=True, env=None, at_once=None, hold=None):
        self.argv, self.calls, self.source = argv, calls, source
        self.skip, self.all_tools, self.env, self.at_once, self.hold = skip, all_tools, env or {}, at_once, hold


def _npx(package, *args, **more):
    return Server(["npx", "-y", package, *args], source="npm", **more)


def _uvx(package, *args, **more):
    return Server(["uvx", package, *args], source="PyPI", **more)


_ENTITY = {"name": "winnow", "entityType": "tool", "observations": ["It separates grain from chaff."]}
SERVERS = {
    "everything": _npx("@modelcontextprotocol/server-everything@2.5.1", calls=[
        ("echo", {"message": "h\u00e9llo \u65e5\u672c \U0001f33e \u2028 \\ \" \r\n end"}), ("get-sum", {"a": 2, "b": 0.5}),
        ("trigger-long-running-operation", {"duration": 1, "steps": 4}), ("get-resource-links", {"count": 3}),
        ("get-annotated-message", {"messageType": "error", "includeImage": True}),
        ("get-structured-content", {"location": "New York"}),
        ("trigger-sampling-request", {"prompt": "Say hello", "maxTokens": 10})],
        skip=("toggle-simulated-logging", "toggle-subscriber-updates")),    # they send at random times
    "filesystem": _npx("@modelcontextprotocol/server-filesystem@2.6.0", WORK, calls=[
        ("read_text_file", {"path": WORK + "/notes.txt"}), ("read_text_file", {"path": WORK + "/long.txt"}),
        ("read_text_file", {"path": "/etc/passwd"}), ("list_directory", {"path": WORK}),
        ("directory_tree", {"path": WORK + "/site"}), ("write_file", {"path": WORK + "/new.txt", "content": "one\r\ntwo\u2028"}),
        ("edit_file", {"path": WORK + "/new.txt", "edits": [{"oldText": "one", "newText": "three"}], "dryRun": True}),
        ("search_files", {"path": WORK, "pattern": "*.txt"}), ("get_file_info", {"path": WORK + "/notes.txt"}),
        ("read_media_file", {"path": WORK + "/dot.png"})]),
    # What the other tools say depends on whether create_entities was called, so that one can't be held back.
    "memory": _npx("@modelcontextprotocol/server-memory@2.2.4", hold="read_graph",
                   env={"MEMORY_FILE_PATH": WORK + "/memory.jsonl"}, calls=[
        ("create_entities", {"entities": [_ENTITY, {**_ENTITY, "name": "\u7b95"}]}),
        ("create_relations", {"relations": [{"from": "winnow", "to": "\u7b95", "relationType": "means"}]}),
        ("add_observations", {"observations": [{"entityName": "winnow", "contents": ["It's old."]}]}),
        ("search_nodes", {"query": "grain"}), ("open_nodes", {"names": ["\u7b95"]}), ("read_graph", {}),
        ("delete_entities", {"entityNames": ["winnow"]})]),
    "sequential-thinking": _npx("@modelcontextprotocol/server-sequential-thinking@2.2.2", calls=[
        ("sequentialthinking", {"thought": f"Step {n}", "thoughtNumber": n, "totalThoughts": 3, "nextThoughtNeeded": n < 3})
        for n in (1, 2, 3)]),
    "fetch": _uvx("mcp-server-fetch==2026.12.25", calls=[
        ("fetch", {"url": SITE}), ("fetch", {"url": SITE, "raw": True, "max_length": 100}),
        ("fetch", {"url": SITE + ".missing"})]),
    "git": _uvx("mcp-server-git==2026.12.25", "--repository", WORK + "/repo", calls=[
        ("git_status", {"repo_path": WORK + "/repo"}), ("git_log", {"repo_path": WORK + "/repo", "max_count": 5}),
        ("git_show", {"repo_path": WORK + "/repo", "revision": "HEAD"}),
        ("git_diff_unstaged", {"repo_path": WORK + "/repo"}), ("git_branch", {"repo_path": WORK + "/repo", "branch_type": "local"}),
        ("git_status", {"repo_path": "/etc"})]),
    "time": _uvx("mcp-server-time==2026.12.25", "--local-timezone", "UTC", calls=[
        ("get_current_time", {"timezone": "Asia/Tokyo"}), ("get_current_time", {"timezone": "Nowhere/Else"}),
        ("convert_time", {"source_timezone": "UTC", "time": "12:30", "target_timezone": "Africa/Accra"})]),
    "markitdown": _uvx("markitdown-mcp==0.0.1a9", calls=[
        ("convert_to_markdown", {"uri": f"file://{WORK}/site/page.html"}),
        ("convert_to_markdown", {"uri": f"file://{WORK}/table.csv"}), ("convert_to_markdown", {"uri": "file:///nowhere"})]),
    # It asks for the client's folders again at the first call after browser_close, even a call to a tool that
    # isn't there. The guard refuses that one. So the last calls are ones that leave the browser open.
    "playwright": _npx("@playwright/mcp@0.0.88", "--headless", "--isolated", all_tools=False, hold="browser_snapshot",
                       at_once=("browser_evaluate", {"function": "() => 1 + 1"}), calls=[
        ("browser_navigate", {"url": SITE}), ("browser_snapshot", {}),
        ("browser_evaluate", {"function": "() => document.title"}), ("browser_take_screenshot", {}),
        ("browser_click", {}), ("browser_close", {})]),
    "chrome-devtools": _npx("chrome-devtools-mcp@1.17.0", "--headless", "--isolated", "--no-usage-statistics",
                            all_tools=False, calls=[
        ("new_page", {"url": SITE}), ("list_pages", {}), ("take_snapshot", {}),
        ("evaluate_script", {"function": "() => document.title"}), ("take_screenshot", {}), ("click", {})]),
    "eslint": _npx("@eslint/mcp@0.3.17", calls=[
        ("lint-files", {"filePaths": [WORK + "/code.js"]}), ("lint-files", {"filePaths": [WORK + "/nowhere.js"]})]),
    # It asks a public service, which has a limit, so the many calls at once are ones that it refuses itself.
    "context7": _npx("@upstash/context7-mcp@4.9.21", at_once=("resolve-library-id", {}), calls=[
        ("resolve-library-id", {"query": "How do I sort an array?", "libraryName": "numpy"})]),
    "github": Server([HOME + "/bin/github-mcp-server", "stdio"], source="GitHub release v2.4.2", all_tools=False, hold="get_me",
                     env={"GITHUB_PERSONAL_ACCESS_TOKEN": "not-a-token"}, calls=[
        ("get_me", {}), ("get_file_contents", {}), ("search_repositories", {})]),
}
# winnow's own server, to try this script on a computer where nobody else's should run
OURS = Server([sys.executable, "-m", "winnow.server", "--root", WORK], source="this repository", env={"PYTHONPATH": ROOT}, calls=[
    ("estimate_tokens", {"text": "one two"}), ("compact_document", {"path": WORK + "/site/page.html"}),
    ("compact_document", {"path": "/etc/passwd"})])


def set_up():
    """The files that the servers work on, the same each time."""
    shutil.rmtree(WORK, ignore_errors=True)
    for folder in ("site", "repo"):
        os.makedirs(os.path.join(WORK, folder))
    files = {
        "notes.txt": "A note.\nh\u00e9llo \u65e5\u672c \U0001f33e\r\n\tand a tab\n", "long.txt": "a line of text\n" * 100_000,
        "table.csv": "name,grain\nwinnow,\"rice, millet\"\n", "code.js": "const unused = 1;\nif (x = 2) {}\n",
        "eslint.config.js": "module.exports = [{rules: {'no-unused-vars': 'error', 'no-cond-assign': 'error'}}];\n",
        "site/robots.txt": "User-agent: *\nAllow: /\n",
        "site/page.html": "<!doctype html><title>Grain</title><h1>Grain</h1><p>Rice &amp; millet, h\u00e9llo.</p><button>Go</button>",
        "repo/file.txt": "one\ntwo\n",
    }
    for name, text in files.items():
        with open(os.path.join(WORK, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    with open(WORK + "/dot.png", "wb") as f:
        f.write(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63"
                              "fccff0bf1e00058402806438f1b10000000049454e44ae426082"))
    day = "2026-01-01T00:00:00+00:00"
    env = {"PATH": os.environ["PATH"], "HOME": HOME, "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day}
    for args in (["init", "-q", "-b", "main"], ["add", "."],
                 ["-c", "user.name=Someone", "-c", "user.email=someone@example.com", "commit", "-q", "-m", "A first commit"]):
        subprocess.run(["git", *args], cwd=WORK + "/repo", env=env, check=True)
    with open(WORK + "/repo/file.txt", "a", encoding="utf-8") as f:
        f.write("three\n")


def _answer_for(message):
    """The client's side of what a server can ask for."""
    return {"ping": {}, "roots/list": {"roots": [{"uri": f"file://{WORK}", "name": "work"}]},
            "sampling/createMessage": {"role": "assistant", "model": "none", "content": {"type": "text", "text": "Hello."}},
            "elicitation/create": {"action": "decline"}}.get(message["method"])


class Session:
    """One client's use of a server, with every line that the server sent."""

    def __init__(self, argv, env, style):
        self.style, self.lines, self.sent, self.last = style, [], [], 0
        self.mark = f"{os.getpid()}-{time.monotonic_ns()}"
        kept = {name: os.environ[name] for name in ("PATH", "LANG", "PLAYWRIGHT_BROWSERS_PATH", "CHROME_PATH") if name in os.environ}
        self.log = open(HOME + "/server.log", "ab")
        self.process = subprocess.Popen(argv, cwd=WORK, env={**kept, "HOME": HOME, MARK: self.mark, **env},
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log)
        self.incoming = queue.SimpleQueue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.incoming.put(line)
        self.incoming.put(None)

    def send(self, message):
        self.sent.append(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
        self.process.stdin.write(self.sent[-1])
        self.process.stdin.flush()

    def ask(self, method, params=None, wait=True, progress=False):
        """The server's answer, as a message, or the id to wait for."""
        self.last += 1
        params = dict(params or {})
        about = {"progressToken": f"p{self.last}"} if progress else {}
        if self.style == STYLES[1]:
            about |= {_META + "protocolVersion": self.style, _META + "clientInfo": _CLIENT,
                      _META + "clientCapabilities": _ABILITIES}
        if about:
            params["_meta"] = about
        self.send({"id": self.last, "method": method, "params": params})
        return self.wait({self.last})[self.last] if wait else self.last

    def wait(self, ids, seconds=SECONDS):
        """{id: answer} once each of these has one. Everything that comes is kept."""
        deadline, found = time.monotonic() + seconds, {}
        while set(ids) - set(found):
            try:
                line = self.incoming.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                raise SystemExit(f"no answer within {seconds} seconds to {sorted(set(ids) - set(found))}") from None
            if line is None:
                raise SystemExit("the server ended early")
            self.lines.append(line)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "method" in message:
                if "id" in message:
                    result = _answer_for(message)
                    self.send({"id": message["id"], **({"result": result} if result is not None else
                                                       {"error": {"code": -32601, "message": "not here"}})})
            else:
                found[message.get("id")] = message
        return found

    def stop(self):
        """How the server ended, and the programs of this run that are still there 2 seconds later."""
        self.process.stdin.close()
        try:
            self.process.wait(10)
            ending = "by itself"
        except subprocess.TimeoutExpired:
            self.process.terminate()        # as an SDK's client does
            try:
                self.process.wait(10)
                ending = "when told to"
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
                ending = "when killed"
        self.log.close()
        time.sleep(2)
        while (line := self.incoming.get()) is not None:
            self.lines.append(line)
        left = running(self.mark)
        for pid in left:
            subprocess.run(["kill", "-9", str(pid)], check=False, capture_output=True)
        return ending, len(left)


def running(mark):
    """The processes that have a run's mark in their environment. Linux only."""
    found = []
    for path in glob.glob("/proc/[0-9]*/environ"):
        try:
            with open(path, "rb") as f:
                if f"{MARK}={mark}".encode() in f.read().split(b"\0"):
                    found.append(int(path.split("/")[2]))
        except OSError:
            continue
    return found


class Run(typing.NamedTuple):
    messages: dict      # {what it is: the line that the server sent}
    tools: list
    ending: str
    left: int           # the programs that it left running
    unknown: list       # the tools in `calls` that it doesn't have
    sent: list          # every line from the client
    got: list           # every line to the client


def use(server, argv, style, names=None):
    """Everything that a client could want from a server, in the same order each time. It calls the
    tools in `names`, or else the ones that are listed. Returns None if it doesn't speak this version."""
    set_up()
    session = Session(argv, server.env, style)
    asked = {}          # {id: what it was}

    def ask(what, method, params=None, **more):
        answer = session.ask(method, params, **more)
        asked[session.last] = what
        return answer.get("result", {}) if isinstance(answer, dict) else answer
    if style == STYLES[0]:
        ask("initialize", "initialize", {"protocolVersion": style, "capabilities": _ABILITIES, "clientInfo": _CLIENT})
        session.send({"method": "notifications/initialized"})
    else:
        ask("server/discover", "server/discover")
    tools, cursor = [], None
    while True:
        page = ask(f"tools/list from {cursor}", "tools/list", {"cursor": cursor} if cursor else {})
        if style == STYLES[1] and "tools" not in page:
            session.stop()
            return None
        tools += page["tools"]
        cursor = page.get("nextCursor")
        if not cursor:
            break
    names = names or [tool["name"] for tool in tools]
    if style == STYLES[0]:
        ask("ping", "ping")
    prompts = ask("prompts/list", "prompts/list").get("prompts", [])
    resources = ask("resources/list", "resources/list").get("resources", [])
    ask("resources/templates/list", "resources/templates/list")
    for prompt in prompts[:3]:
        ask(f"prompts/get {prompt['name']}", "prompts/get", {
            "name": prompt["name"], "arguments": {a["name"]: "1" for a in prompt.get("arguments", [])}})
    for resource in resources[:3]:
        ask(f"resources/read {resource['uri']}", "resources/read", {"uri": resource["uri"]})
    calls = [(name, {}) for name in names if server.all_tools and name not in server.skip] + list(server.calls)
    for number, (name, arguments) in enumerate(calls):
        ask(f"tools/call {number} {name}", "tools/call", {"name": name, "arguments": arguments}, progress=True)
    name, arguments = server.at_once or calls[-1]
    many = {ask(f"at once {n} {name}", "tools/call", {"name": name, "arguments": arguments}, wait=False): n for n in range(AT_ONCE)}
    session.wait(many)
    ask("a method that isn't there", "winnow/nothing")
    ask(NOT_THERE, "tools/call", {"name": "winnow-nothing", "arguments": {}})
    ending, left = session.stop()
    return Run(sorted_out(session.lines, asked), tools, ending, left, [name for name, _ in server.calls if name not in names],
               session.sent, session.lines)


def sorted_out(lines, asked):
    """{what a line is: the line}: the answer to a request, or the third message of a kind."""
    found, seen = {}, collections.Counter()
    for line in lines:
        try:
            message = json.loads(line)
        except ValueError:
            message = {"method": "a line that isn't JSON"}
        if "method" in message:
            what = message["method"]
            about = message.get("params")
            if isinstance(about, dict) and "progressToken" in about:
                what += f" {about['progressToken']}"
        else:
            what = asked.get(message.get("id"), f"an answer to {message.get('id')!r}")
        seen[what] += 1
        found[what if seen[what] == 1 else f"{what}, number {seen[what]}"] = line
    return found


def compare(plain, guarded):
    """{verdict: [what it was]} for each message in the runs with the guard. `plain` and `guarded` are
    lists of runs, each as sorted_out gives it."""
    verdicts = collections.defaultdict(list)
    for run in guarded:
        for what in sorted(set(run).union(*plain)):
            versions, line = {each.get(what) for each in plain}, run.get(what)
            if line and _refused(line):
                verdict = "refused by the guard" if what == NOT_THERE else "refused, though it's approved"
            elif what == NOT_THERE:
                verdict = "not refused"
            elif len(versions) > 1:
                verdict = "varies without the guard too"
            else:
                verdict = "the same" if line in versions else "differed in a run with the guard"
            verdicts[verdict].append(what)
    return dict(verdicts)


def _read(line):
    try:
        message = json.loads(line)
    except ValueError:
        return {}
    return message if isinstance(message, dict) else {}


def _refused(line):
    return (_read(line).get("error") or {}).get("message") == gate._NOT_APPROVED


def changed(run, path, held=None):
    """What the guard did to the lines of one session, from what the client sent and got and from
    what was written down on the other side. The calls that it refused aren't in it, and neither are
    its own lists. `held` is a tool that isn't approved: a list without it is as good as the list with it."""
    behind = []
    for end, method in (".to", "tools/list"), (".from", None):
        with open(path + end, "rb") as f:
            behind.append([line for line in f if not (
                _OWN_ID.fullmatch(str(_read(line).get("id"))) and _read(line).get("method") == method)])
    refused = collections.Counter(_read(line)["id"] for line in run.got if _refused(line))

    def without_it(line):
        message = _read(line)
        if held is None or "tools" not in message.get("result", {}):
            return line
        message["result"]["tools"] = [tool for tool in message["result"]["tools"] if tool["name"] != held]
        return json.dumps(message, sort_keys=True).encode()
    sent = [line for line in run.sent if _read(line).get("method") != "tools/call" or _read(line)["id"] not in refused]
    to_server, to_client, got = behind[0], *(
        list(map(without_it, lines)) for lines in (behind[1], [line for line in run.got if not _refused(line)]))
    found = [f"refused twice or more: {each}" for each, times in refused.items() if times > 1]
    for before, after in (sent, to_server), (to_client, got):
        lost, new = collections.Counter(before) - collections.Counter(after), collections.Counter(after) - collections.Counter(before)
        found += [f"lost: {line[:300]!r}" for line in lost.elements()] + [f"new: {line[:300]!r}" for line in new.elements()]
    # A call can wait for the guard while something else from the client goes on. Nothing overtakes on the way back.
    if not found and to_client != got:
        found.append("the server's messages came in another order")
    return found


def write_down(path, argv):
    """Start a server and write down every line that goes to it and comes from it."""
    server = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def copy(source, target, end):
        with open(path + end, "wb") as log:
            for line in source:
                log.write(line)
                log.flush()
                target.write(line)
                target.flush()
        target.close()
    threading.Thread(target=copy, args=(sys.stdin.buffer, server.stdin, ".to"), daemon=True).start()
    copy(server.stdout, sys.stdout.buffer, ".from")
    os._exit(server.wait())


def guard(server, folder, path=None):
    """The guard in front of a server, and with a path, something behind it that writes down what passes."""
    behind = [sys.executable, os.path.abspath(__file__), "write-down", path] if path else []
    return [sys.executable, "-m", "winnow.guard", "--pins", folder, "--save", folder + ".json", "--", *behind, *server.argv]


def _where_they_part(one, other):
    """The same few bytes of two lines, from just before their first difference."""
    at = next((at for at, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))
    return [line[max(0, at - 60):at + 200] for line in (one, other)]


def try_out(name, server, style):
    """One row of the table, or None if the server doesn't speak this version."""
    direct = [use(server, server.argv, style) for _ in range(RUNS)]
    if None in direct:
        return None
    if direct[0].unknown:
        raise SystemExit(f"{name} has no tool called {', '.join(direct[0].unknown)}")
    plain, folder, path = [run.messages for run in direct], f"{HOME}/pins/{name}", f"{HOME}/written-down"
    shutil.rmtree(folder, ignore_errors=True)
    pins.save_pins(folder, pins.approve(direct[0].tools))
    server.env = {**server.env, "PYTHONPATH": ROOT}
    behind, changes = [], []
    for _ in range(RUNS):
        behind.append(use(server, guard(server, folder, path), style))
        changes += changed(behind[-1], path)
    behind.append(use(server, guard(server, folder), style))        # nothing but the guard, for what is left
    verdicts = compare(plain, [run.messages for run in behind[:RUNS]])
    for change in changes:
        print(f"  changed: {change}")
    for what in sorted(set(verdicts.get("differed in a run with the guard", []))):
        for run in behind[:RUNS]:
            before, after = _where_they_part(plain[0].get(what, b""), run.messages.get(what, b""))
            if before != after:
                print(f"  differed: {what}\n    without: {before!r}\n    with: {after!r}")
    return {
        "server": name, "source": server.source, "command": " ".join(server.argv).replace(HOME, "..."), "style": style,
        "tools": len(direct[0].tools), "through the guard": sum(len(run.sent) + len(run.got) for run in behind[:RUNS]),
        "changed": len(changes), "verdicts": {verdict: len(found) for verdict, found in sorted(verdicts.items())},
        "differed": sorted(set(verdicts.get("differed in a run with the guard", []))),
        "ended": [sorted({run.ending for run in runs}) for runs in (direct, behind)],
        "left running": [sum(run.left for run in runs) for runs in (direct, behind)],
        "one held back": held_back(server, folder, style, direct[0].tools, path),
    }


def held_back(server, folder, style, tools, path):
    """With one tool not approved: whether it's gone, its calls are refused and nothing else changed."""
    name = server.hold or tools[0]["name"]
    os.unlink(os.path.join(folder, pins._file_name(name)))
    run = use(server, guard(server, folder, path), style, [tool["name"] for tool in tools])
    calls = [line for what, line in run.messages.items() if what.startswith(("tools/call ", "at once ")) and what.endswith(" " + name)]
    changes = changed(run, path, name) + [
        f"refused, though it's approved: {what}" for what, line in run.messages.items()
        if _refused(line) and line not in calls and what != NOT_THERE]
    for change in changes:
        print(f"  changed, with {name} held back: {change}")
    return {"tool": name, "calls refused": f"{sum(map(_refused, calls))} of {len(calls)}",
            "gone": run.tools == [tool for tool in tools if tool["name"] != name], "changed": len(changes), "left running": run.left}


def as_it_should(row):
    held = row["one held back"]
    refused, _, calls = held["calls refused"].partition(" of ")
    return not row["changed"] and not {"not refused", "refused, though it's approved"} & row["verdicts"].keys() and (
        not row["left running"][1] and held["gone"] and refused == calls != "0" and not held["changed"] and not held["left running"])


def table(results):
    rows = ["| Server | Tools | Messages through the guard | Changed by the guard | Compared with the runs without it | The same |",
            "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name in dict.fromkeys(row["server"] for row in results["rows"]):
        of_it = [row for row in results["rows"] if row["server"] == name]
        words, source = of_it[0]["command"].split(" "), of_it[0]["source"]
        # after npx -y, or uvx, or else a program and the release that it's from
        package = words[2] if source == "npm" else words[1] if source == "PyPI" else f"{os.path.basename(words[0])} {source.split(' ')[-1]}"
        compared = sum(found for row in of_it for verdict, found in row["verdicts"].items() if "refused" not in verdict)
        tools = " or ".join(dict.fromkeys(str(row["tools"]) for row in of_it))      # it can have more in one style
        rows.append(f"| `{package}` | {tools} | {sum(row['through the guard'] for row in of_it):,} "
                    f"| {sum(row['changed'] for row in of_it)} | {compared} | {sum(row['verdicts'].get('the same', 0) for row in of_it)} |")
    return "\n".join(rows)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@contextlib.contextmanager
def site():
    """The page that some of the servers are asked to open."""
    os.makedirs(WORK + "/site", exist_ok=True)
    with http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(_Quiet, directory=WORK + "/site")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield
        server.shutdown()


def main(argv):
    if argv[:1] == ["write-down"]:
        write_down(argv[1], argv[2:])
    if argv[:1] != ["run"]:
        with open(RESULTS, encoding="utf-8") as f:
            print(table(json.load(f)))
        return
    names, rows = argv[1:] or list(SERVERS), []
    with site():
        for name in names:
            for style in STYLES:
                row = try_out(name, OURS if name == "ours" else SERVERS[name], style)
                print(f"{name}, {style}: " + (json.dumps({key: row[key] for key in ("through the guard", "changed", "verdicts", "ended", "left running", "one held back")})
                                              if row else "it doesn't speak this version"), flush=True)
                rows += [row] if row else []
    results = {"date": time.strftime("%Y-%m-%d", time.gmtime()), "python": platform.python_version(),
               "system": platform.platform(), "runs": RUNS, "rows": rows}
    if names == list(SERVERS):
        with open(RESULTS, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
            f.write("\n")
    if not all(map(as_it_should, rows)):
        raise SystemExit("the guard changed something")


if __name__ == "__main__":
    main(sys.argv[1:])
