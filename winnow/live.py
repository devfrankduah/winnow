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
client, isn't caught. guard.py is for that.

Starting a server runs its code, so each command is shown first and runs only after a
"yes", or with --yes. A server gets a few variables that programs need, such as PATH, and
the ones the config or --env names. A value it names isn't printed, except one under 8
characters that is part of a longer word or of the listing. The server has --timeout
seconds to answer, and then it's stopped along with every process it started.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import subprocess
import sys
import threading
import time

from . import __version__, configs, pins, processes, shown
from .files import MAX_FILE_BYTES
from .server import _META, PROTOCOL_VERSION, STATELESS_VERSIONS

SECONDS = 30
# What a server gets from winnow's own environment: what the official SDK gives it.
_INHERITED = (("APPDATA", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "PATH", "PATHEXT", "PROCESSOR_ARCHITECTURE",
               "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "USERNAME", "USERPROFILE") if sys.platform == "win32" else
              ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER"))
# A shorter value, like "true" or "3000", is in all sorts of texts by chance. In a command
# it's still left out where it stands alone.
MIN_SECRET_CHARS = 8
# A folder name that Windows keeps for a device, and one that ends like a hashed name.
_TAKEN_NAME = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)|.*-[0-9a-f]{16}")


def described(server: configs.Server) -> list[str]:
    """What would be run, as lines."""
    argv = without_values(server)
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


def without_values(server):
    """Its command without the values of variables. An argument like TOKEN=abc sets one too."""
    argv = [_masked(server.argv[0], server.env)]
    for argument in server.argv[1:]:
        setting = re.match(r"(?:-e|--?[\w-]+=)?[A-Za-z_]\w*=(?=.)", argument, re.DOTALL)
        kept = setting[0] if setting else argument
        argv.append(_masked(kept, server.env, alone=True)
                    + ("(not shown)" if setting else ""))
    return argv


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


def list_tools(server: configs.Server, seconds: float = SECONDS) -> list:
    """Start the server, ask for every page of its tools, and stop it. Raises ValueError
    if it can't be started, doesn't answer in time or lists something winnow refuses."""
    env = {name: os.environ[name] for name in _INHERITED if name in os.environ} | server.env
    lines, outgoing = queue.SimpleQueue(), queue.SimpleQueue()
    with processes.ending.held(lines):
        # its log is thrown away, since a server can write a variable's value there
        process = processes.start(server.argv, env, server.cwd)
        try:
            return _Conversation(process, lines, outgoing, server.env, seconds).tools()
        finally:
            processes.stop(process, outgoing)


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
                processes.write(fd, message)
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
        self.outgoing.put(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")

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
            if processes.ending.number:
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


def folder_name(name):
    """A folder for a server's pins. A name that isn't plain gets a hash, as a tool's pin
    does, so it can't lead out of the folder or share one with another name."""
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name) and not _TAKEN_NAME.fullmatch(name):
        return name
    return pins._file_name(name).removesuffix(".json")


def _say(line):
    print("\n".join(shown.wrapped(shown.visible(line))), flush=True)


def _confirm(server, who, yes):
    """Show what would be run, and go on only if someone says yes to it, or has with --yes."""
    _say(f"To check {who}, winnow runs:")
    command = described(server)
    print("\n".join(command), flush=True)
    if len(command) >= shown.SCREEN_LINES:
        _say(f"That's {len(command)} lines, more than a screen shows. Scroll up to read where it starts.")
    if not (yes or _agreed()):
        raise ValueError("you didn't say yes")


def _agreed():
    try:
        return input("Start it? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        print()
        return False


def refuse_among_pins(saved, folder):
    listing, pinned = os.path.realpath(saved), os.path.realpath(folder)
    if listing == pinned or listing.endswith(".json") and os.path.dirname(listing) == pinned:
        raise ValueError("--save would put its listing among its pins, where it would be read as one")


def pins_command(what, saved, folder):
    """The winnow.pins command that checks or approves a saved listing."""
    # a path that begins with a dash would be read as an option
    saved, folder = (os.path.join(".", path) if path.startswith("-") else path for path in (saved, folder))
    # -P: or a file such as a json.py in the folder where someone types this would run in place of Python's
    # own. In a clone that isn't installed, Python finds winnow only without it.
    clone = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    python = "python" if os.path.samefile(clone, os.curdir) else "python -P"
    return f"{python} -m winnow.pins {what} " + shown.visible(_joined([saved, "--pins", folder]))


def _check(server, opts) -> int:
    """Check one server and print what it found. 0: nothing new, 1: a tool needs
    approval, 2: it wasn't checked."""
    who = "the server" if server.name is None else pins._quoted(server.name)
    folder, saved = opts.pins, opts.save
    if server.name is not None:
        folder = os.path.join(folder, folder_name(server.name))
        saved = saved and os.path.join(saved, folder_name(server.name) + ".json")
    if server.off:
        _say(f"SKIPPED {who}: it's turned off in the config")
        return 0
    try:
        if server.problem:
            raise ValueError(server.problem)
        if saved:
            refuse_among_pins(saved, folder)
        _confirm(server, who, opts.yes)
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
        print("To approve what's shown above:\n  " + pins_command("approve", saved, folder), flush=True)
    else:
        _say("To approve it, run this again with --save, and winnow.pins approve on what that saves.")
    return 1


def _seconds(text):
    seconds = float(text)
    if not 0 < seconds <= 3600:
        raise ValueError
    return seconds


def _arguments(argv):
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
    return opts


def main(argv=None) -> int:
    opts = _arguments(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    processes.catch_endings()
    if opts.command:
        servers = [configs.Server(None, opts.command, {name: os.environ[name] for name in opts.env})]
    else:
        try:
            servers = configs.servers_in(configs.read(opts.config))
        except (OSError, ValueError, RecursionError) as e:
            print("\n".join(shown.wrapped("error: " + shown.visible(str(e)))), file=sys.stderr)
            return 2
    return max(_check(server, opts) for server in servers)


if __name__ == "__main__":
    sys.exit(main())
