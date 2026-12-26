"""What changed in the upgrades where winnow asks again: only wording, or more than that.

This is exploratory. The protocol in docs/definition-changes.md doesn't have it, and it was
added after the results were known. It uses the study's releases and reader as they are.

    python experiments/definition_parts.py collect DIR
        reads the releases whose schemas changed, and writes definition_parts.json. DIR is
        where definition_changes.py keeps its clones, and this needs what that needs
    python experiments/definition_parts.py report
        prints the table in docs/definition-changes.md
"""

from __future__ import annotations

import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from experiments import definition_changes as study

PARTS = HERE / "definition_parts.json"
# Where a schema, as tool_reader writes it, has a text about a parameter. Behind the first
# kind, only a string is one: a parameter can be called description too. "<" starts a class,
# with its docstring.
_BEFORE_TEXT = re.compile(r'(?:\bdescription: |"description": |<)\Z')
_AROUND_TEXT = re.compile(r"(?:\bdescription=|\.describe, arguments\()\Z")


def collect(folder):
    """How many of an upgrade's tools have other parameters than before. The study counts a
    changed schema, and that can be a parameter's description."""
    found = {}
    for server in json.loads(study.RESULTS.read_text(encoding="utf-8"))["servers"]:
        clone, read = study._clone(server["repo"], folder), {}
        for old, upgrade in _upgrades(server):
            if not upgrade["schema"]:
                continue
            ends = old, upgrade["to"]
            read = {tag: read.get(tag) or study._read(clone, tag) for tag in ends}
            counts = study.compare(*(read[tag] for tag in ends))
            if counts.items() - upgrade.items():
                raise ValueError(f"{server['repo']} {upgrade['to']} isn't what the study read")
            found.setdefault(server["repo"], {})[upgrade["to"]] = parameters_changed(*(read[tag]["tools"] for tag in ends))
        print(server["repo"], flush=True)
    PARTS.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")


def _upgrades(server):
    """(the tag before, the upgrade) for each upgrade that the study counts."""
    steps = [(old["tag"], new["tag"]) for old, new in zip(server["releases"], server["releases"][1:])
             if old["readable"] and new["readable"]]
    return [(old, upgrade) for (old, _), upgrade in zip(steps, server["upgrades"], strict=True)]


def without_wording(schema):
    kept, depth = "", None          # depth: how many brackets are open inside a text that's left out
    for piece in re.findall(r'"(?:[^"\\]|\\.)*"|[^"]', schema):
        if depth is not None:
            if depth or piece not in (",", ")"):
                depth += (piece in "([{<") - (piece in ")]}>")
                continue
            depth = None
        kept += '""' if piece[0] == '"' and _BEFORE_TEXT.search(kept[-20:]) else piece
        if _AROUND_TEXT.search(kept[-30:]):
            depth = 0
    return kept


def parameters_changed(was, now):
    changed = 0
    for name in was.keys() & now.keys():
        whole = [{(d["description"], d["schema"], d["other"]) for d in tools[name]} for tools in (was, now)]
        bare = [{without_wording(d["schema"]) for d in tools[name]} for tools in (was, now)]
        changed += not whole[0] & whole[1] and bare[0] != bare[1]
    return changed


KINDS = ("a tool is gone", "a tool is new", "a tool's parameters", "a title, an annotation or the output", "only wording")
# Upgrades that the reader takes for new wording only, although more has changed. They were
# found by searching the source of all of those for tools and parameters by name.
MISREAD = {
    ("brightdata/brightdata-mcp", "v3.0.0"): KINDS[0],              # 48 rows of a table that a loop makes tools from
    ("svnscha/mcp-windbg", "v0.15.0"): KINDS[2],                    # symbols_path, behind model_json_schema()
    ("svnscha/mcp-windbg", "v1.7.0"): KINDS[2],                     # include_environment, the same way
    ("blazickjp/arxiv-mcp-server", "v0.7.2"): KINDS[2],             # return_full_text, in a dict that a helper returns
    ("taylorwilsdon/google_workspace_mcp", "v2.0.1"): KINDS[2],     # cell, in a tool that a function makes and names
}


def kind(upgrade, parameters):
    """The first of KINDS that fits an upgrade that asks. Any of them can have new wording too."""
    fits = upgrade["removed"], upgrade["new"], parameters, upgrade["other"], True
    return next(name for name, there in zip(KINDS, fits) if there)


def table():
    """Markdown, as in docs/definition-changes.md."""
    parts = json.loads(PARTS.read_text(encoding="utf-8"))
    servers = [[{**upgrade, "kind": MISREAD.get((server["repo"], upgrade["to"]))
                 or kind(upgrade, parts.get(server["repo"], {}).get(upgrade["to"], 0))}
                for upgrade in server["upgrades"] if study.asks_again(upgrade)]
               for server in json.loads(study.RESULTS.read_text(encoding="utf-8"))["servers"]]
    rows = ["| What changed | Upgrades that ask | Share | 95% interval, by server |", "| --- " * 4 + "|"]
    for name in KINDS:
        found = study.rate(servers, lambda upgrade: upgrade["kind"] == name)
        low, high = found["by_server"]
        rows.append(f"| {name} | {found['k']} of {found['n']} | {found['share']:.0%} | {low:.0%} to {high:.0%} |")
    return "\n".join(rows)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["collect", directory]:
            collect(directory)
        case ["report"]:
            print(table())
        case _:
            sys.exit(__doc__)
