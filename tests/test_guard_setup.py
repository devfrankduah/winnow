"""
Tests of winnow.guard_setup on config files made for this. None of them is anyone's real one.
This runs without pytest too:

    python tests/test_guard_setup.py
"""

import contextlib
import glob
import io
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import tomllib
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_winnow import _run_all, check

from winnow import configs, guard_setup, live, pins, shown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSONC = """{
  // the servers for this project
  "servers": {
    "files": {
      "type": "stdio", "command": "npx",
      "args": [ // pinned
        "-y", "some-server@1.2.3", "http://localhost/", /* the folder */ "${workspaceFolder}",
      ],
      "env": {"API_KEY": "${input:key}"},
    },
    "plain": {"command": "C:\\\\tools\\\\serve.exe"},
    "empty": {"args": [ ], "command": "serve"},
    "far": {"type": "http", "url": "https://mcp.example/mcp"},
  },
  "inputs": [{"id": "key", "price": 1.50}],
}
"""


def _run(path, *args, folder=None):
    """(the exit code, what it printed, with the lines that were cut to fit a screen in one piece)"""
    said, wrong = io.StringIO(), io.StringIO()
    said.reconfigure = lambda **_: None
    with (mock.patch.object(guard_setup, "_refuse_if_not_installed"), contextlib.redirect_stdout(said),
          contextlib.redirect_stderr(wrong)):
        code = guard_setup.main([str(path), "--pins", folder or os.path.join(os.path.dirname(str(path)), "pins"), *args])
    return code, (said.getvalue() + wrong.getvalue()).replace("\n" + shown._GOES_ON, "")


@contextlib.contextmanager
def _config(text, name="mcp.json"):
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder, name)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        yield path


def _in_front(path, name):
    own = os.path.join(os.path.dirname(str(path)), "pins", name)
    return [*guard_setup.GUARD, "--pins", own, "--save", own + ".json", "--"]


def test_guard_setup_shows_the_change_and_writes_nothing():
    with _config(JSONC) as path:
        code, said = _run(path)
        check("it exits with 0 and says that nothing was written", code == 0 and "Nothing was written" in said)
        check("the file is the same and there's no copy", path.read_text() == JSONC and os.listdir(path.parent) == ["mcp.json"])
        unwrapped = said.replace("\n        : ", "").replace("\n        :", "")
        check("it shows each server's new entry", all(f"{name} becomes" in said for name in ("files", "plain", "empty"))
              and '"-m", "winnow.guard", "--pins"' in unwrapped and '"--", "npx", "-y", "some-server@1.2.3"' in unwrapped)
        check("a server at an address is left alone, and that's said", "LEFT ALONE far: it's reached at an address" in said)


def test_guard_setup_changes_only_the_command_and_its_arguments():
    with _config(JSONC) as path:
        code, said = _run(path, "--write")
        text, kept = path.read_text(), pathlib.Path(str(path) + ".before-winnow")
        check("it says where the copy is, and the copy is the old file", code == 0 and kept.read_text() == JSONC
              and "before-winnow" in said)
        before, after = configs.plain_json(JSONC), configs.read(str(path))
        wanted = json.loads(before)
        for name, old in (("files", ["npx", "-y", "some-server@1.2.3", "http://localhost/", "${workspaceFolder}"]),
                          ("plain", ["C:\\tools\\serve.exe"]), ("empty", ["serve"])):
            wanted["servers"][name]["command"], *wanted["servers"][name]["args"] = _in_front(path, name) + old
        check("each server is started by the guard, with its own arguments after --", after == wanted)
        check("comments, spaces and numbers are as they were", all(part in text for part in (
            "// the servers for this project", "// pinned", "/* the folder */", '"price": 1.50', '"env": {"API_KEY": "${input:key}"},',
            '"far": {"type": "http", "url": "https://mcp.example/mcp"},')) and text.count("\n") == JSONC.count("\n"))
        code, said = _run(path, "--write")
        check("a second time there's nothing to do", code == 0 and said.count("already has the guard") == 3
              and "Nothing to change" in said and path.read_text() == text and len(os.listdir(path.parent)) == 2)


def test_guard_setup_writes_a_folder_that_works_from_anywhere():
    with _config(JSONC) as path:
        _run(path, "plain", "--write", folder="pins")
        args = configs.read(str(path))["servers"]["plain"]["args"]
        check("the client may start the guard in another folder", args[args.index("--pins") + 1] == os.path.join(os.getcwd(), "pins", "plain"))


def test_guard_setup_takes_each_shape_of_config():
    claude = json.dumps({"mcpServers": {"a": {"command": "a", "args": None}}, "projects": {
        "/work": {"mcpServers": {"b": {"command": "b", "args": ["1"]}}}, "/other": {}}, "numStartups": 7})
    for text, places in ((claude, {"a": ("mcpServers", "a"), "b in /work": ("projects", "/work", "mcpServers", "b")}),
                         ('{"mcp": {"servers": {"c": {"type": "local", "command": ["bun", "x", "c"]}}}}', {"c": ("mcp", "servers", "c")}),
                         ('{"context_servers": {"d \\u00e9": {"command": "d", "args": ["\\ud83c\\udf3e"]}}}', {"d \u00e9": ("context_servers", "d \u00e9")})):
        with _config(text) as path:
            code, _ = _run(path, "--write")
            for name, keys in places.items():
                old, new = json.loads(text), configs.read(str(path))
                for key in keys:
                    old, new = old[key], new[key]
                flat = [[*entry["command"]] if isinstance(entry["command"], list) else [entry["command"], *(entry["args"] or [])]
                        for entry in (old, new)]
                check(f"{name} is guarded", code == 0 and flat[1] == _in_front(path, live.folder_name(name)) + flat[0])
    raw = b'\xef\xbb\xbf{\r\n  "mcpServers": {"a": {"command": "a"}}\r\n}\r\n'
    with _config(raw) as path:
        _run(path, "--write")
        new = path.read_bytes()
        check("a file from Windows keeps its line endings and its mark", new.startswith(b"\xef\xbb\xbf{\r\n") and new.count(b"\r\n") == 3
              and configs.read(str(path))["mcpServers"]["a"]["args"][-1] == "a")


def test_guard_setup_explains_what_it_cant_write():
    toml = '[mcp_servers.docs]\ncommand = "npx"\nargs = ["-y", "docs"]\n'
    with _config(toml, "config.toml") as path:
        code, said = _run(path)
        shown = tomllib.loads("\n".join(line for line in said.split("\n") if " = " in line))
        words = _in_front(path, "docs")
        check("for TOML it shows the entry, to copy", code == 0 and "docs becomes" in said and "by hand" in said
              and shown == {"command": words[0], "args": [*words[1:], "npx", "-y", "docs"]})
        own = os.path.join(str(path.parent), "pins", "docs")
        check("and how to approve a tool if the client keeps no log",
              all(live.pins_command(what, own + "-HASH.json", own) in said.split("\n") for what in ("check", "approve")))
        code, said = _run(path, "--write")
        check("and it doesn't write it", code == 2 and path.read_text() == toml and len(os.listdir(path.parent)) == 1)
    with _config(JSONC) as path:
        code, said = _run(path, "far", "--write")
        check("a server that was named and can't be guarded is an error", code == 2 and path.read_text() == JSONC)
        code, said = _run(path, "nope")
        check("a name that isn't there too, with the ones that are", code == 2 and "nope" in said and "plain" in said)
        _run(path, "plain", "--write")
        servers = configs.read(str(path))["servers"]
        check("only the one that was named changes", servers["files"]["command"] == "npx" and servers["plain"]["command"] == sys.executable)
    for bad in ("{", "[]", '{"mcpServers": {"a": {"command": "x"}, "a": {"command": "y"}}}', b"\xff\xfe{}"):
        with _config(bad) as path:
            code, said = _run(path, "--write")
            check("a file it can't read is left as it is", code == 2 and "error: " in said and len(os.listdir(path.parent)) == 1)


def test_guard_setup_keeps_secrets_to_itself():
    secret = "sk-1234567890abcdef"
    text = json.dumps({"mcpServers": {"a": {"command": "npx", "args": ["a", f"--key={secret}", "-e", f"TOKEN={secret}", secret],
                                            "env": {"API_KEY": secret}}}})
    with _config(text) as path:
        code, said = _run(path, "--write")
        check("no value is printed", code == 0 and secret not in said and "(not shown)" in said and "aren't shown here" in said)
        check("and the file still has them all", path.read_text().count(secret) == 4)
    for mode in (0o600, 0o664) if os.name == "posix" else ():
        with _config(text) as path:
            path.chmod(mode)
            _run(path, "--write")
            modes = [stat.S_IMODE(each.stat().st_mode) for each in path.parent.iterdir()]
            check("the file and the copy can be read by the same people as before", modes == [mode, mode])


def test_guard_setup_never_loses_the_file():
    text = '{"mcpServers": {"a": {"command": "a"}, "b": {"command": "b"}}}'
    with _config(text) as path:
        _run(path, "a", "--write")
        middle = path.read_text()
        _run(path, "b", "--write")
        copies = [pathlib.Path(f"{path}.before-winnow{end}").read_text() for end in ("", "-2")]
        check("a second copy doesn't replace the first", copies == [text, middle])
    real = guard_setup._create
    for number in (1, 2):
        def failing(name, data, mode, calls=[]):  # noqa: B006
            calls.append(name)
            real(name, data, mode)
            if len(calls) == number:
                raise OSError("the disk is full")
        with _config(text) as path, mock.patch.object(guard_setup, "_create", failing):
            code, said = _run(path, "--write")
            check("if it can't write, the file is as it was", code == 2 and "disk is full" in said and path.read_text() == text)

    def meddling(name, data, mode):
        real(name, data, mode)
        path.write_text(text + " ")
    with _config(text) as path, mock.patch.object(guard_setup, "_create", meddling):
        code, said = _run(path, "--write")
        check("a file that the client changed meanwhile isn't overwritten", code == 2 and path.read_text() == text + " "
              and os.listdir(path.parent) == ["mcp.json"])
    with _config(text) as path, mock.patch.object(guard_setup, "_edits", return_value=[(0, 0, " ")]):
        code, said = _run(path, "--write")
        check("a change that came out wrong isn't written", code == 2 and "by hand" in said and path.read_text() == text
              and os.listdir(path.parent) == ["mcp.json"])
    if os.name == "posix":
        with _config(text) as path:
            link = path.with_name("link.json")
            link.symlink_to(path)
            _run(link, "--write")
            check("a link stays a link, and the file that it leads to is changed", link.is_symlink() and "winnow.guard" in path.read_text())


def test_guard_setup_makes_a_config_that_works():
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(guard_setup, "GUARD", [sys.executable, "-P", "-m", "winnow.guard"]):
        path = os.path.join(folder, "mcp.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"some server": {"command": sys.executable, "args": ["-m", "winnow.server"], "env": {"PYTHONPATH": ROOT}}}}, f)
        plain, = configs.servers_in(configs.read(str(path)))
        tools = live.list_tools(plain)
        _, said = _run(path, "--write", folder=os.path.join(folder, "pins"))
        guarded, = configs.servers_in(configs.read(str(path)))
        check("with nothing approved, the client gets no tools", len(tools) == 4 and live.list_tools(guarded) == [])
        own = os.path.join(folder, "pins", live.folder_name("some server"))
        saved, = glob.glob(glob.escape(own) + "-*.json")
        printed = [line.replace("HASH", saved.removeprefix(own + "-").removesuffix(".json")) for line in said.split("\n")]
        check("without the log, the commands it printed name the file that the guard saved",
              all(live.pins_command(what, saved, own) in printed for what in ("check", "approve"))
              and len(os.path.basename(saved)) == len(os.path.basename(own) + "-.json") + 32)
        shows = subprocess.run([sys.executable, "-m", "winnow.pins", "check", saved, "--pins", own], cwd=ROOT, capture_output=True, timeout=30)
        check("and check shows its tools", shows.returncode == 1 and all(tool["name"].encode() in shows.stdout for tool in tools))
        # where winnow.live --config would put them
        pins.save_pins(os.path.join(folder, "pins", live.folder_name("some server")), pins.approve(tools[:1]))
        check("and then only the one that's approved", live.list_tools(guarded) == tools[:1])


def test_guard_setup_starts_the_guard_so_that_a_client_can():
    said = io.StringIO()
    with mock.patch.object(guard_setup, "GUARD", [sys.executable, "-I", "-S", "-m", "winnow.guard"]), contextlib.redirect_stderr(said):
        said.reconfigure = lambda **_: None
        with mock.patch.object(sys, "stdout", said):
            code = guard_setup.main(["nowhere.json", "--pins", "pins"])
    check("a Python that can't find winnow is an error, with what to do", code == 2 and "pip install" in said.getvalue())
    check("neither a variable nor a file in the project decides what runs", {"-E", "-P"} <= set(guard_setup.GUARD))


if __name__ == "__main__":
    _run_all(globals())
