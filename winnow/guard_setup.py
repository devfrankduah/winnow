"""
guard_setup.py: put winnow.guard in front of the servers in a client's config file.

    python -m winnow.guard_setup path/to/config.json --pins pins
    python -m winnow.guard_setup path/to/config.json --pins pins --write

The first shows how the entry of each server would change, and changes nothing. The second
keeps a copy of the file and then changes it. Only a server's command and args change. The
rest of the file stays as it is, comments and spaces too. Name one or more servers after the
file to leave the others alone.

It never starts a server. Each one gets a folder of its own inside --pins, the same one that
winnow.live --config uses.
"""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import json
import os
import secrets
import stat
import subprocess
import sys

from . import configs, pins, shown
from .live import folder_name, pins_command, without_values

# -E and -P: neither a variable that's meant for the server nor a file in the project that's
# open can decide which code the guard runs
GUARD = [sys.executable, "-E", "-P", "-m", "winnow.guard"]


def _say(line):
    print("\n".join(shown.wrapped(shown.visible(line))))


def _is_guarded(argv):
    return "winnow.guard" in argv or os.path.basename(argv[0]).startswith("winnow-guard")


def _in_front(server, folder):
    """What goes in front of the server's own command."""
    own = os.path.join(os.path.abspath(folder), folder_name(server.name))
    return [*GUARD, "--pins", own, "--save", own + ".json", "--"]


def _changed(entry, words):
    """The server's entry with the guard in front."""
    if isinstance(entry["command"], list):
        return {**entry, "command": words + entry["command"]}
    return {**entry, "command": words[0], "args": [*words[1:], entry["command"], *(entry.get("args") or [])]}


def _place(text, keys):
    """Where the value that these keys lead to starts and ends in some JSON."""
    at = len(text) - len(text.lstrip())
    for wanted in keys:
        at = next(start for key, start in pins._items(text, at) if key == wanted)
    return at, json.JSONDecoder().raw_decode(text, at)[1]


def _edits(text, keys, entry, words):
    """[(start, end, the new text)] that put the guard in front of one server."""
    plain = configs.plain_json(text)
    start, end = _place(plain, (*keys, "command"))
    if isinstance(entry["command"], list):
        return [(start + 1, start + 1, json.dumps(words, ensure_ascii=False)[1:-1] + ", ")]
    more = json.dumps(words[1:], ensure_ascii=False)[1:-1] + ", " + text[start:end]
    edits = [(start, end, json.dumps(words[0], ensure_ascii=False))]
    if "args" not in entry:
        return [(start, end, f'{edits[0][2]}, "args": [{more}]')]
    start, end = _place(plain, (*keys, "args"))
    if entry["args"]:
        return [*edits, (start + 1, start + 1, more + ", ")]
    return [*edits, (start, end, f"[{more}]")]


def _create(path, data, mode):
    """Write a new file that only those can read who could read the config."""
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(path, mode)


def _replace(path, old, new):
    """Put new in the file's place, and keep old beside it. Returns the copy's path."""
    path = os.path.realpath(path)           # a link to it stays a link
    mode = stat.S_IMODE(os.stat(path).st_mode)
    for number in itertools.count(1):
        kept = f"{path}.before-winnow" + (f"-{number}" if number > 1 else "")
        with contextlib.suppress(FileExistsError):
            _create(kept, old, mode)
            break
    temporary = os.path.join(os.path.dirname(path), f".winnow-{secrets.token_hex(8)}.tmp")
    try:
        _create(temporary, new, mode)
        with open(path, "rb") as f:
            if f.read() != old:
                raise ValueError("the file changed while winnow was reading it, so nothing was written. Close your client and try again")
        os.replace(temporary, path)
    except BaseException:
        for each in temporary, kept:
            with contextlib.suppress(OSError):
                os.unlink(each)
        raise
    return kept


def _choose(config, names):
    """(the servers to guard with their places, whether one that was named can't be)."""
    servers = configs.with_places(config)
    unknown = set(names) - {server.name for server, _ in servers}
    if unknown:
        raise ValueError(f"the config has no server called {', '.join(map(pins._quoted, sorted(unknown)))}. It has "
                         + ", ".join(pins._quoted(server.name) for server, _ in servers))
    chosen, refused = [], False
    for server, keys in servers:
        if names and server.name not in names:
            continue
        argv = server.argv or server.unfilled       # what the client fills in is still for the client to do
        guarded = bool(argv) and _is_guarded(argv)
        if argv and not guarded:
            chosen.append((dataclasses.replace(server, argv=argv), keys))
            continue
        problem = "it already has the guard" if guarded else server.problem or "it's turned off in the config"
        _say(f"LEFT ALONE {pins._quoted(server.name)}: {problem}")
        refused = refused or bool(names) and not guarded
    return chosen, refused


def _show(server, entry, words, toml):
    hidden = without_values(server)
    print(f"{shown.visible(pins._quoted(server.name))} becomes")
    new = _changed({**entry, "command": hidden, "args": []} if isinstance(entry["command"], list) else
                   {**entry, "command": hidden[0], "args": hidden[1:]}, words)
    for key in ("command", "args"):
        if new.get(key):
            value = json.dumps(new[key], ensure_ascii=False)
            if toml:                # to copy, so it isn't wrapped
                print(f"  {key} = {shown.visible(value)}")
            else:
                _say(f'  "{key}": {value}')
    if hidden != server.argv:
        _say("  The file has the values that aren't shown here, and they stay in it.")


def _say_how_to_approve(server, folder):
    _say("Restart your client. Tools that you haven't approved are held back, and the client's log for each server "
         "has the commands to read and approve them.")
    _say("Some clients don't keep that log. (Codex's app server doesn't, at its normal settings.) The guard also saves "
         f"each server's tools in {os.path.abspath(folder)}. For {pins._quoted(server.name)}, run these, with the 32 "
         "letters and digits from the file's name in place of HASH. If there are several files, take the newest.")
    own = os.path.join(os.path.abspath(folder), folder_name(server.name))
    for what in "check", "approve":     # to copy, so they aren't wrapped
        print(pins_command(what, own + "-HASH.json", own))


def _run(opts) -> int:
    with open(opts.config, "rb") as f:
        old = f.read()
    config, toml = configs.read(opts.config), configs.is_toml(opts.config)
    chosen, refused = _choose(config, opts.names)
    if not chosen:
        _say("Nothing to change.")
        return 2 if refused else 0
    mark = b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b""
    text, edits = old[len(mark):].decode("utf-8"), []
    for server, keys in chosen:
        *before, last = keys
        at = config
        for key in before:
            at = at[key]
        entry, words = at[last], _in_front(server, opts.pins)
        _show(server, entry, words, toml)
        if not toml:
            edits += _edits(text, keys, entry, words)
        at[last] = _changed(entry, words)
    if toml:
        _say("winnow doesn't write TOML, so change those entries by hand. Keep a copy of the file first.")
        _say_how_to_approve(chosen[0][0], opts.pins)
        return 2 if opts.write or refused else 0
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    if pins._parse(configs.plain_json(text)) != config:
        raise ValueError("winnow couldn't change this file without changing something else in it. Do it by hand")
    if not opts.write:
        _say("Nothing was written. Add --write to change the file. winnow keeps a copy of it first.")
        return 2 if refused else 0
    kept = _replace(opts.config, old, mark + text.encode("utf-8"))
    _say(f"Changed {opts.config}. The old one is in {kept}.")
    _say_how_to_approve(chosen[0][0], opts.pins)
    return 2 if refused else 0


def _refuse_if_not_installed():
    """The client starts the guard in another folder, where only an installed winnow is found."""
    tried = subprocess.run([*GUARD, "--help"], cwd=os.path.abspath(os.sep), capture_output=True, timeout=60)
    if tried.returncode:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        raise ValueError("a client couldn't start winnow with this Python, because it isn't installed there. "
                         f"Install it first: {sys.executable} -m pip install {root}")


def _arguments(argv):
    parser = shown.Arguments(
        prog="python -m winnow.guard_setup", allow_abbrev=False,
        description="Show how to put the guard in front of the servers in a client's config, or do it.")
    parser.add_argument("config", help="the client's config file")
    parser.add_argument("names", nargs="*", metavar="NAME", help="only these servers (default: all of them)")
    parser.add_argument("--pins", required=True, help="the folder for the pins, with one inside it for each server")
    parser.add_argument("--write", action="store_true", help="change the file, after making a copy of it")
    return parser.parse_intermixed_args(argv)      # Python 3.11 wants all the names in one place otherwise


def main(argv=None) -> int:
    opts = _arguments(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        _refuse_if_not_installed()
        return _run(opts)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as e:
        print("\n".join(shown.wrapped("error: " + shown.visible(str(e)))), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
