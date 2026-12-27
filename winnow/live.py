"""
live.py: start an MCP server, ask it for its tools, compare them with the pins, and
stop it.

    python -m winnow.live --pins pins -- npx -y some-server
    python -m winnow.live --pins pins --config claude_desktop_config.json

pins.py compares a listing somebody saved. This gets the listing itself, from a server
that runs on this computer. With --config it does that for each server in a client's
config file, and keeps each one's pins in a folder of its own inside --pins.

It checks at the moment it's run. It doesn't sit between a client and a server, so a
server that changes a tool later, or that gives winnow another listing than it gives the
client, isn't caught.

Starting a server runs its code, so each command is shown first and runs only after a
"yes", or with --yes. A server gets a few variables that programs need, such as PATH, and
the ones the config or --env names. A value it names isn't printed, except one under 8
characters that is part of a longer word or of the listing. The server has --timeout
seconds to answer, and then it's stopped along with every process it started.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib

from . import __version__, pins, shown
from .files import MAX_FILE_BYTES
from .server import _META, PROTOCOL_VERSION, STATELESS_VERSIONS

SECONDS = 30
# How long a server gets to end by itself once its input is closed, and then once it's
# told to end.
GRACE_SECONDS = 2
POLL_SECONDS = 0.05
# What a server gets from winnow's own environment: what the official SDK gives it.
_INHERITED = (("APPDATA", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "PATH", "PATHEXT", "PROCESSOR_ARCHITECTURE",
               "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "USERNAME", "USERPROFILE") if sys.platform == "win32" else
              ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER"))
# A shorter value, like "true" or "3000", is in all sorts of texts by chance. In a command
# it's still left out where it stands alone.
MIN_SECRET_CHARS = 8
# Ctrl-C in a terminal goes to every program in the group that's using it. In a group of
# their own, the server and what winnow runs to stop it get no signal but winnow's.
_OWN_GROUP = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else
              {"start_new_session": True})
# A folder name that Windows keeps for a device, and one that ends like a hashed name.
_TAKEN_NAME = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)|.*-[0-9a-f]{16}")


@dataclasses.dataclass
class Server:
    name: str | None                # its name in the config, or None for a command
    argv: list[str] = dataclasses.field(default_factory=list)
    env: dict[str, str] = dataclasses.field(default_factory=dict)
    cwd: str | None = None
    problem: str = ""               # why it can't be started
    off: bool = False


# Where a client's config lists its servers, and the setting that turns one off there. Claude's apps,
# Cursor, Gemini CLI, Cline and most others have the first one. docs/compat.md has the rest.
_LISTS = {"mcpServers": ("disabled", True), "servers": None, "context_servers": ("enabled", False),
          "mcp.servers": ("disabled", True), "mcp_servers": ("enabled", False)}
_FILLED_IN = re.compile(r"\$\{|\{env:|\{file:")
_VARIABLE = re.compile(r"\$[A-Za-z_]\w*|%\w+%")         # Gemini CLI fills this in. In a longer value it could be a password's
_UNUSABLE = "its command, args, env or cwd isn't one that winnow can use"
_COMMENTS = re.compile(r'''("(?:[^"\\]|\\.)*"?) | //[^\n]* | /\*.*?\*/ | (/\*.*)''', re.DOTALL | re.VERBOSE)
_LAST_COMMAS = re.compile(r'''("(?:[^"\\]|\\.)*"?) | , (?= \s* [}\]])''', re.DOTALL | re.VERBOSE)


def _config(path):
    """What's in a config file: TOML, or JSON with comments and a comma after the last item, as
    most clients allow."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if path.lower().endswith(".toml"):
        return tomllib.loads(text)
    text = _COMMENTS.sub(lambda m: m[0] if m[1] or m[2] else re.sub(r"[^\n]", " ", m[0]), text)
    return pins._parse(_LAST_COMMAS.sub(lambda m: m[1] or " ", text))


def servers_in(config) -> list[Server]:
    """The servers in a client's config. Claude Code keeps the ones for a single project in the
    same file as the others, so they're here too."""
    config = config if isinstance(config, dict) else {}
    lists = {**config, "mcp.servers": config["mcp"].get("servers") if isinstance(config.get("mcp"), dict) else None}
    found = [key for key in _LISTS if isinstance(lists.get(key), dict)]
    if len(found) > 1:
        raise ValueError(f"the config has {' and '.join(found)}, and winnow can't tell which one your client reads")
    servers = [_server(name, entry, _LISTS[key]) for key in found for name, entry in lists[key].items()]
    projects = config.get("projects")
    for folder, project in projects.items() if isinstance(projects, dict) else ():
        listed = project.get("mcpServers") if isinstance(project, dict) else None
        if isinstance(listed, dict):
            found.append(folder)
            servers += [_server(f"{name} in {folder}", entry, _LISTS["mcpServers"], folder) for name, entry in listed.items()]
    if not found:
        raise ValueError(f"the config has none of {', '.join(_LISTS)}")
    if not servers:
        raise ValueError("the config lists no servers")
    return servers


def _server(name, entry, turned_off, folder=None):
    if not isinstance(entry, dict):
        return Server(name, problem="its entry isn't an object")
    if turned_off and entry.get(turned_off[0]) is turned_off[1]:
        return Server(name, off=True)
    if {"url", "httpUrl", "serverUrl"} & set(entry) or entry.get("type", "stdio") not in ("stdio", "local"):
        return Server(name, problem="it's reached at an address, and winnow only checks servers it can start")
    for needs, what in ((entry.get("envFile"), "gets variables from a file (envFile)"),
                        (entry.get("sandboxEnabled"), "runs in the client's sandbox (sandboxEnabled)"),
                        (entry.get("environment_id", "local") != "local", "runs somewhere else (environment_id)")):
        if needs:
            return Server(name, problem=f"it {what}, and winnow can't do that")
    command, args, env, cwd = (entry.get(key) for key in ("command", "args", "env", "cwd"))
    if command is None:
        return Server(name, problem="the config has no command for it")
    command, args = [command] if isinstance(command, str) else command, [] if args is None else args
    env = (entry.get("environment") or {}) if env is None else env
    passed_on = entry.get("env_vars") or []
    if not (all(isinstance(value, list) for value in (command, args, passed_on)) and command and command[0]
            and isinstance(env, dict) and isinstance(cwd, str | None)):
        return Server(name, problem=_UNUSABLE)
    passed_on = [one.get("name") if isinstance(one, dict) and one.get("source") == "local" else one for one in passed_on]
    env = {key: str(value) if type(value) is int else value for key, value in env.items()}
    texts = [*command, *args, *env.values(), cwd or ""]
    if not all(isinstance(text, str) for text in texts + passed_on):
        return Server(name, problem=_UNUSABLE)
    if any(map(_FILLED_IN.search, texts)) or any(map(_VARIABLE.fullmatch, env.values())):
        return Server(name, problem="it has a ${...}, {env:...} or $NAME in it that a client fills in, and winnow doesn't")
    env = {key: os.environ[key] for key in passed_on if key in os.environ} | env
    return Server(name, [*command, *args], env, cwd or folder)


def described(server: Server) -> list[str]:
    """What would be run, as lines. An argument like TOKEN=abc sets a variable too."""
    argv = [_masked(server.argv[0], server.env)]
    for argument in server.argv[1:]:
        setting = re.match(r"(?:-e|--?[\w-]+=)?[A-Za-z_]\w*=(?=.)", argument, re.DOTALL)
        kept = setting[0] if setting else argument
        argv.append(_masked(kept, server.env, alone=True)
                    + ("(not shown)" if setting else ""))
    lines = ["  " + _joined(argv)]
    folder = _masked(server.cwd or "", server.env)
    if server.cwd is not None:
        lines.append(f"  in the folder {pins._quoted(folder)}")
    if [*argv, folder] != [*server.argv, server.cwd or ""]:
        lines.append("  What isn't shown could be what runs. Look at it before you say yes.")
    if server.env:
        lines.append(f"  with these variables set, values not shown: {', '.join(map(pins._quoted, server.env))}")
    if any(map(shown.can_change_places, lines)):
        lines.append(f"  It has {shown.CHANGES_PLACES}.")
    return [part for line in lines for part in shown.wrapped(shown.visible(line))]


def _joined(argv):
    return subprocess.list2cmdline(argv) if sys.platform == "win32" else shlex.join(argv)


def _masked(text, env, alone=False):
    """text with each variable's name in place of its value, however JSON or winnow writes
    it. With alone, a short value goes too if no letter or digit touches it."""
    found = []
    for name, value in env.items():
        value = value.strip()           # a line break after a token isn't part of it
        for spelling in {value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1], shown.visible(value)}:
            pattern = f"(?={re.escape(spelling)})"
            if len(value) < MIN_SECRET_CHARS:
                if not alone or not value:
                    continue
                pattern = rf"(?<!\w){pattern}(?!{re.escape(spelling)}\w)"
            found += [(m.start(), m.start() + len(spelling), name) for m in re.finditer(pattern, text)]
    shown_text, names, at = "", [], 0
    for start, end, name in sorted(found, key=lambda span: (span[0], -span[1])):
        if start >= at:
            shown_text, names = shown_text + _named(names) + text[at:start], [name]
        elif end > at and name not in names:        # of two values that overlap, neither may show
            names.append(name)
        at = max(at, end)
    return shown_text + _named(names) + text[at:]


def _named(names):
    return f"(the value of {' and '.join(names)})" if names else ""


def list_tools(server: Server, seconds: float = SECONDS) -> list:
    """Start the server, ask for every page of its tools, and stop it. Raises ValueError
    if it can't be started, doesn't answer in time or lists something winnow refuses."""
    env = {name: os.environ[name] for name in _INHERITED if name in os.environ} | server.env
    argv = list(server.argv)
    if sys.platform == "win32":         # finds npx.cmd for npx, as a client does
        argv[0] = shutil.which(argv[0], path=env.get("PATH")) or argv[0]
        if argv[0].rstrip(". ").lower().endswith((".cmd", ".bat")):     # Windows drops dots and spaces at the end
            if not os.path.exists(os.path.join(server.cwd or "", argv[0])):
                raise ValueError("it couldn't be started: there's no such file")    # cmd.exe would start anyway
            argv = _for_batch_file(argv)
    lines, outgoing = queue.SimpleQueue(), queue.SimpleQueue()
    with _ending.held(lines):
        try:
            # its log is thrown away, since a server can write a variable's value there
            process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       env=env, cwd=server.cwd, **_OWN_GROUP)
        except (OSError, ValueError) as e:
            reason = getattr(e, "strerror", None) or "the command is not valid"
            raise ValueError(f"it couldn't be started: {reason}") from e
        try:
            return _Conversation(process, lines, outgoing, server.env, seconds).tools()
        finally:
            _stop(process, outgoing)


def _for_batch_file(argv):
    """The command line for a .cmd or .bat file, which is run by cmd.exe.

    Outside quotes, cmd.exe reads an & as the start of another command, so an argument with
    anything but plain characters is quoted. A plain one isn't, since some files compare it
    with a word. A quote inside is doubled, because cmd.exe doesn't know \\", and so are the
    backslashes before a quote, for the program that reads them in the end. cmd.exe fills in
    %NAME% even inside quotes. %cd:~,% is always empty, and after each % it prevents that."""
    if any(re.search(r"[\r\n]", text) for text in argv):
        raise ValueError("a .cmd or .bat file can't be given a line break")
    parts = []                      # the first one is the file, and it's always quoted
    for text in argv:
        if parts and re.fullmatch(r"[\w.:/\\@+-]*[\w.:/@+-]", text, re.ASCII):
            parts.append(text)
            continue
        text = re.sub(r'(\\*)"', r'\1\1""', text)
        text = re.sub(r"(\\+)\Z", r"\1\1", text)
        parts.append('"' + text.replace("%", "%%cd:~,%") + '"')
    program = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "cmd.exe")
    return f'"{program}" /d /e:on /v:off /c "{" ".join(parts)}"'


class _Ending:
    """What Ctrl-C, or a request to end, does: it ends winnow at once, or as soon as the
    server that winnow started has been stopped."""

    def __init__(self):
        self.lines, self.number = None, 0

    def __call__(self, number, frame):
        self.number = self.number or number     # the first one, whatever comes while winnow ends
        if self.lines is None:
            self._exit()
        self.lines.put(b"\n")           # so that nobody goes on waiting for an answer

    @contextlib.contextmanager
    def held(self, lines):
        self.lines = lines
        try:
            yield
        finally:
            self.lines = None
            if self.number:
                self._exit()

    def _exit(self):
        for each in _ENDINGS:
            signal.signal(each, signal.SIG_IGN)     # while Python ends, one more would change the exit code
        sys.exit(128 + self.number)


_ending = _Ending()
_ENDINGS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]


class _Conversation:
    """The client's side of MCP over a server's stdin and stdout."""

    def __init__(self, process, lines, outgoing, env, seconds):
        self.process, self.lines, self.outgoing, self.env = process, lines, outgoing, env
        self.seconds, self.deadline, self.last_id = seconds, time.monotonic() + seconds, 0
        for work in self._read, self._write:
            threading.Thread(target=work, daemon=True).start()

    def _read(self):
        left = MAX_FILE_BYTES
        while left > 0 and (line := self.process.stdout.readline(left)):
            left -= len(line)
            self.lines.put(line)
        self.lines.put(None if left > 0 else b"")

    def _write(self):
        """On its own, because a server that doesn't read makes this wait."""
        fd = self.process.stdin.fileno()
        try:
            while (message := self.outgoing.get()) is not None:
                while message:
                    message = message[os.write(fd, message):]
        except OSError:
            pass                        # it has ended, and reading its output says so
        self.process.stdin.close()

    def tools(self):
        extra = {}
        client = {"name": "winnow", "version": __version__}
        answer = self._ask("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": client})
        if "result" in answer:
            self._send({"method": "notifications/initialized"})
        else:                           # MCP 2026-07-28 has no handshake
            extra = {"_meta": {_META + "protocolVersion": STATELESS_VERSIONS[0],
                               _META + "clientCapabilities": {}, _META + "clientInfo": client}}
        tools, cursors = [], []
        while True:
            answer = self._ask("tools/list", {**extra, **({"cursor": cursors[-1]} if cursors else {})})
            if "result" not in answer:
                raise ValueError("it answered tools/list with an error")
            page = answer["result"]
            cursor = page.pop("nextCursor", None) if isinstance(page, dict) else None
            tools += pins.tools_from(answer)
            if cursor is None:
                return pins.tools_from(tools)       # refuses a name that's on two pages
            if cursor in cursors:
                raise ValueError("it lists its tools in pages that go round in a circle")
            cursors.append(cursor)

    def _send(self, message):
        self.outgoing.put(memoryview(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n"))

    def _ask(self, method, params):
        """The server's answer to a request. Its own requests get an answer too, and a line
        that isn't a message is skipped: some servers print to stdout as they start."""
        self.last_id += 1
        self._send({"id": self.last_id, "method": method, "params": params})
        while True:
            left = self.deadline - time.monotonic()
            if left <= 0:               # even while more lines are waiting
                raise ValueError(f"it didn't answer {method} within {self.seconds:g} seconds")
            try:
                line = self.lines.get(timeout=min(left, 0.5))       # Windows sees Ctrl-C only between waits
            except queue.Empty:
                continue
            if _ending.number:
                raise ValueError("winnow was told to end")
            if line is None:
                raise ValueError(f"it ended before it answered {method}")
            if not line:
                raise ValueError(f"it wrote over {MAX_FILE_BYTES:,} bytes")
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if "method" in message:
                if "id" in message:
                    self._send({"id": message["id"], **({"result": {}} if message["method"] == "ping" else
                                {"error": {"code": -32601, "message": "winnow only lists tools"}})})
            elif message.get("id") == self.last_id:
                self._refuse_values(line)
                return pins._parse(line.decode("utf-8"))        # refuses what could be read two ways

    def _refuse_values(self, line):
        # a value of digits can be there as a number
        answer = json.loads(line, parse_int=str, parse_float=str)
        texts = pins.definition_text(answer.get("result"))
        for name, value in self.env.items():
            value = value.strip()       # a line break after a token isn't part of it
            if len(value) >= MIN_SECRET_CHARS and value in texts:
                raise ValueError(f"its listing has the value of {name} in it, so winnow won't show or save it")


def _stop(process, outgoing):
    """End the server and every process it started. One that a server cut loose from
    itself on purpose, by starting it from a process that then ended, can't be told
    from any other program on the computer."""
    if sys.platform == "win32":
        # while the server runs: taskkill can't find what a process started once it has ended
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **_OWN_GROUP)
        outgoing.put(None)
        process.wait()
        return
    known = {process.pid: _processes().get(process.pid, (0, ""))[1]}
    _still_running(known)               # before the server knows that it's over
    outgoing.put(None)                  # closes its input
    if not _ends_by_itself(process, known) and _signal_group(process.pid, signal.SIGTERM):
        _ends_by_itself(process, known)
    # Stopped first, so that none can start another one while winnow looks for them.
    _signal_group(process.pid, signal.SIGSTOP)
    stopped = set()
    while new := _still_running(known) - stopped:
        for pid in new:
            _signal(pid, signal.SIGSTOP)
        stopped |= new
    _signal_group(process.pid, signal.SIGKILL)
    for pid in stopped:
        _signal(pid, signal.SIGKILL)
    process.wait()


def _ends_by_itself(process, known):
    """Whether the server and its process group end within GRACE_SECONDS. What they
    start until then is added to known."""
    deadline = time.monotonic() + GRACE_SECONDS
    while time.monotonic() < deadline:
        _still_running(known)
        process.poll()
        if not _signal_group(process.pid, 0):
            return True
        time.sleep(POLL_SECONDS)
    return False


def _still_running(known):
    """The processes in known, {pid: when it started}, that still run. The ones that they
    started are added to known first."""
    running = _processes()
    alive = {pid for pid, since in known.items() if pid in running and running[pid][1] == since}
    waiting = list(alive)
    while waiting:
        parent = waiting.pop()
        for pid, (its_parent, since) in running.items():
            if its_parent == parent and pid not in alive:
                known[pid] = since
                alive.add(pid)
                waiting.append(pid)
    return alive


def _signal(pid, number):
    try:
        os.kill(pid, number)
    except OSError:
        pass                            # it has ended


def _signal_group(group, number):
    """Whether there was a process in the group to signal."""
    try:
        os.killpg(group, number)
        return True
    except OSError:
        return False


def _processes():
    """{pid: (its parent's pid, when it started)} for every process."""
    if os.path.exists("/proc/self/stat"):       # Linux, where a small container has no ps
        rows = {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/stat", "rb") as f:
                    fields = f.read().rpartition(b")")[2].split()
            except OSError:
                continue                # it has ended
            rows[int(pid)] = int(fields[1]), fields[19]
        return rows
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,lstart="], capture_output=True, text=True, **_OWN_GROUP).stdout
    except OSError:
        return {}
    rows = (line.split(None, 2) for line in listed.splitlines())
    return {int(pid): (int(parent), since) for pid, parent, since in rows}


def _folder_name(name):
    """A folder for a server's pins. A name that isn't plain gets a hash, as a tool's pin
    does, so it can't lead out of the folder or share one with another name."""
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name) and not _TAKEN_NAME.fullmatch(name):
        return name
    return pins._file_name(name).removesuffix(".json")


def _say(line):
    print("\n".join(shown.wrapped(shown.visible(line))), flush=True)


def _agreed():
    try:
        return input("Start it? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        print()
        return False


def _check(server, opts) -> int:
    """Check one server and print what it found. 0: nothing new, 1: a tool needs
    approval, 2: it wasn't checked."""
    who = "the server" if server.name is None else pins._quoted(server.name)
    folder, saved = opts.pins, opts.save
    if server.name is not None:
        folder = os.path.join(folder, _folder_name(server.name))
        saved = saved and os.path.join(saved, _folder_name(server.name) + ".json")
    if server.off:
        _say(f"SKIPPED {who}: it's turned off in the config")
        return 0
    try:
        if server.problem:
            raise ValueError(server.problem)
        listing, pinned = os.path.realpath(saved or ""), os.path.realpath(folder)
        if saved and (listing == pinned or listing.endswith(".json") and os.path.dirname(listing) == pinned):
            raise ValueError("--save would put its listing among its pins, where it would be read as one")
        _say(f"To check {who}, winnow runs:")
        command = described(server)
        print("\n".join(command), flush=True)
        if len(command) >= shown.SCREEN_LINES:
            _say(f"That's {len(command)} lines, more than a screen shows. Scroll up to read where it starts.")
        if not (opts.yes or _agreed()):
            raise ValueError("you didn't say yes")
        tools = list_tools(server, opts.timeout)
        result = pins.check(tools, pins.load_pins(folder))
        report = pins.report(result)
        if saved:
            os.makedirs(os.path.dirname(saved) or ".", exist_ok=True)
            pins._write(saved, {"tools": tools})
    except RecursionError:
        _say(f"NOT CHECKED {who}: its listing is nested too deeply")
        return 2
    except (OSError, ValueError) as e:
        _say(f"NOT CHECKED {who}: {_masked(str(e), server.env)}")
        return 2
    print(report, flush=True)
    if not result["needs_approval"]:
        return 0
    if saved:       # not wrapped, so that it can be copied
        # a path that begins with a dash would be read as an option
        saved, folder = (os.path.join(".", path) if path.startswith("-") else path for path in (saved, folder))
        print("To approve what's shown above:\n  python -m winnow.pins approve "
              + shown.visible(_joined([saved, "--pins", folder])), flush=True)
    else:
        _say("To approve it, run this again with --save, and winnow.pins approve on what that saves.")
    return 1


def _seconds(text):
    seconds = float(text)
    if not 0 < seconds <= 3600:
        raise ValueError
    return seconds


def main(argv=None) -> int:
    parser = shown.Arguments(
        prog="python -m winnow.live", allow_abbrev=False,
        description="Start an MCP server, compare its tools with the pins, and stop it. "
                    "It checks at that moment and doesn't watch live traffic.")
    parser.add_argument("command", nargs="*", help="the server's command, after --")
    parser.add_argument("--config", metavar="FILE", help="check each server in this client config instead")
    parser.add_argument("--pins", required=True, help="the folder of pins (one inside it for each server of a config)")
    parser.add_argument("--save", metavar="PATH", help="keep the listing in this file, for winnow.pins approve "
                                                       "(with --config, a folder of them)")
    parser.add_argument("--env", metavar="NAME", action="append", default=[],
                        help="give the server this variable of yours (repeatable)")
    parser.add_argument("--timeout", type=_seconds, default=SECONDS, metavar="SECONDS",
                        help="how long a server has to answer (default: %(default)s)")
    parser.add_argument("--yes", action="store_true", help="start each server without asking")
    opts = parser.parse_args(argv)
    if bool(opts.command) == bool(opts.config):
        parser.error("give a server's command after --, or --config with a file")
    if opts.config and opts.env:
        parser.error("--env goes with a command: a config names its own variables")
    if any("=" in name for name in opts.env):
        parser.error("--env takes only a variable's name, and the value comes from your own environment")
    missing = [name for name in opts.env if name not in os.environ]
    if missing:
        parser.error("not set: " + ", ".join(missing))
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    for number in _ENDINGS:
        if signal.getsignal(number) != signal.SIG_IGN:      # as nohup sets it
            signal.signal(number, _ending)
    if opts.command:
        servers = [Server(None, opts.command, {name: os.environ[name] for name in opts.env})]
    else:
        try:
            servers = servers_in(_config(opts.config))
        except (OSError, ValueError, RecursionError) as e:
            print("\n".join(shown.wrapped("error: " + shown.visible(str(e)))), file=sys.stderr)
            return 2
    return max(_check(server, opts) for server in servers)


if __name__ == "__main__":
    sys.exit(main())
