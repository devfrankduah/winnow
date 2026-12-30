"""
configs.py: the servers in an MCP client's config file.

Each client writes its list of servers under a key of its own, in JSON or TOML. docs/compat.md
has the ones that winnow reads. Nothing here starts a server.
"""

from __future__ import annotations

import dataclasses
import os
import re
import tomllib

from . import pins


@dataclasses.dataclass
class Server:
    name: str | None                # its name in the config, or None for a command
    argv: list[str] = dataclasses.field(default_factory=list)
    env: dict[str, str] = dataclasses.field(default_factory=dict)
    cwd: str | None = None
    problem: str = ""               # why it can't be started
    off: bool = False
    unfilled: list[str] = dataclasses.field(default_factory=list)       # its command, if only its client can fill in the rest


# Where a client's config lists its servers, and the setting that turns one off there. Claude's apps,
# Cursor, Gemini CLI, Cline and most others have the first one. docs/compat.md has the rest.
_LISTS = {"mcpServers": ("disabled", True), "servers": None, "context_servers": ("enabled", False),
          "mcp.servers": ("disabled", True), "mcp_servers": ("enabled", False)}
_FILLED_IN = re.compile(r"\$\{|\{env:|\{file:")
_VARIABLE = re.compile(r"\$[A-Za-z_]\w*|%\w+%")         # Gemini CLI fills this in. In a longer value it could be a password's
_UNUSABLE = "its command, args, env or cwd isn't one that winnow can use"
_COMMENTS = re.compile(r'''("(?:[^"\\]|\\.)*"?) | //[^\n]* | /\*.*?\*/ | (/\*.*)''', re.DOTALL | re.VERBOSE)
_LAST_COMMAS = re.compile(r'''("(?:[^"\\]|\\.)*"?) | , (?= \s* [}\]])''', re.DOTALL | re.VERBOSE)


def read(path):
    """What's in a config file: TOML, or JSON with comments and a comma after the last item, as
    most clients allow."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    return tomllib.loads(text) if is_toml(path) else pins._parse(plain_json(text))


def is_toml(path):
    return path.lower().endswith(".toml")


def plain_json(text):
    """The text with blanks in place of comments and last commas, so everything else stays where it was."""
    text = _COMMENTS.sub(lambda m: m[0] if m[1] or m[2] else re.sub(r"[^\n]", " ", m[0]), text)
    return _LAST_COMMAS.sub(lambda m: m[1] or " ", text)


def servers_in(config) -> list[Server]:
    """The servers in a client's config."""
    return [server for server, _ in with_places(config)]


def with_places(config):
    """[(server, the keys that lead to its entry)]. Claude Code keeps the servers for a single project
    in the same file as the others, so they're here too."""
    config = config if isinstance(config, dict) else {}
    lists = {**config, "mcp.servers": config["mcp"].get("servers") if isinstance(config.get("mcp"), dict) else None}
    found = [key for key in _LISTS if isinstance(lists.get(key), dict)]
    if len(found) > 1:
        raise ValueError(f"the config has {' and '.join(found)}, and winnow can't tell which one your client reads")
    servers = [(_server(name, entry, _LISTS[key]), (*key.split("."), name)) for key in found for name, entry in lists[key].items()]
    projects = config.get("projects")
    for folder, project in projects.items() if isinstance(projects, dict) else ():
        listed = project.get("mcpServers") if isinstance(project, dict) else None
        if isinstance(listed, dict):
            found.append(folder)
            servers += [(_server(f"{name} in {folder}", entry, _LISTS["mcpServers"], folder),
                         ("projects", folder, "mcpServers", name)) for name, entry in listed.items()]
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
    for needs, what in ((entry.get("sandboxEnabled"), "runs in the client's sandbox (sandboxEnabled)"),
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
    if entry.get("envFile"):
        return Server(name, env=env, unfilled=[*command, *args],
                      problem="it gets variables from a file (envFile), and winnow can't do that")
    if any(map(_FILLED_IN.search, texts)) or any(map(_VARIABLE.fullmatch, env.values())):
        return Server(name, env=env, unfilled=[*command, *args],
                      problem="it has a ${...}, {env:...} or $NAME in it that a client fills in, and winnow doesn't")
    env = {key: os.environ[key] for key in passed_on if key in os.environ} | env
    return Server(name, [*command, *args], env, cwd or folder)
