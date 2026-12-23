"""
pins.py: pin each approved MCP tool definition by its sha256, and flag any
change on a later tools/list.

A rug pull is a tool that is harmless when a user approves it and changes
afterwards. A scan at approval time sees only the clean version, and a client
that doesn't compare listings never notices the change. The OWASP MCP Security
Cheat Sheet's advice is to hash each complete tool definition when it is
approved and to ask again whenever the hash changes. This does that for any
server's tools/list result:

    python -m winnow.pins approve tools.json --pins pins.json
    python -m winnow.pins check tools.json --pins pins.json

tools.json is a saved tools/list response, its result, or the bare tools
array ("-" reads it from stdin). A server that pages its listing needs its
pages joined into one array first; a page with a nextCursor gets a warning.
check prints what changed and a scan of the new version, and exits 1 when
any tool needs approval: one whose definition changed, one that is new, or
one whose name looks like an approved tool's.
approve records the listed tools (or only those named with --tool) as
approved. Approving is a person's decision, so nothing here approves on its
own.

The pin file keeps each approved definition beside its hash, so a change is
reported field by field instead of as a bare mismatch.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys
import tempfile

from . import confusables, scan

PIN_FORMAT = 1


def definition_hash(tool: dict) -> str:
    """sha256 of the whole definition as canonical JSON: keys sorted, no
    whitespace, non-ASCII escaped. Every field counts (name, title,
    description, inputSchema, outputSchema, annotations, _meta), so changing
    any of them changes the hash, and re-serializing the same definition
    doesn't."""
    return hashlib.sha256(_canonical(tool).encode("ascii")).hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False)


def definition_text(value) -> str:
    """Every string in a definition, keys included, one per line: what a scan
    of the whole definition reads."""
    def strings(v):
        if isinstance(v, str):
            return [v]
        if isinstance(v, dict):
            return [s for k, item in v.items() for s in [k] + strings(item)]
        if isinstance(v, list):
            return [s for item in v for s in strings(item)]
        return []
    return "\n".join(strings(value))


def tools_from(listing) -> list:
    """The tools in a tools/list response, its result, or the bare array.
    Raises ValueError for anything else, and for two tools with one name."""
    if isinstance(listing, dict) and "result" in listing:
        listing = listing["result"]
    if isinstance(listing, dict):
        listing = listing.get("tools")
    if not isinstance(listing, list) or not all(
            isinstance(t, dict) and isinstance(t.get("name"), str) for t in listing):
        raise ValueError("expected a tools/list result: a list of tools, each with a string name")
    twice = sorted(name for name, n in collections.Counter(t["name"] for t in listing).items()
                   if n > 1)
    if twice:
        raise ValueError("the listing has more than one tool named " + ", ".join(twice))
    return listing


def approve(tools: list, pins: dict | None = None, names=None) -> dict:
    """A copy of pins with the listed tools approved as they are now: all of
    them, or only those in names. Raises ValueError for a name not listed."""
    listed = {t["name"]: t for t in tools}
    chosen = list(listed) if names is None else list(names)
    missing = sorted(set(chosen) - set(listed))
    if missing:
        raise ValueError("not in the listing: " + ", ".join(missing))
    approved = dict((pins or {}).get("tools", {}))
    for name in chosen:
        approved[name] = {"sha256": definition_hash(listed[name]), "definition": listed[name]}
    return {"winnow_pins": PIN_FORMAT, "tools": approved}


def check(tools: list, pins: dict) -> dict:
    """Compare a listing with the pins.

    Returns {"unchanged": [names], "changed": [{name, fields, scan}],
    "new": [{name, looks_like, scan}], "removed": [names], "needs_approval":
    bool}. fields are the top-level fields that differ from the approved
    definition; looks_like is an approved tool whose name is confusable with
    the new one's (TR39 skeletons), or None; scan is winnow's scan of the
    whole new definition."""
    approved = pins.get("tools", {})
    result = {"unchanged": [], "changed": [], "new": [], "removed": []}
    for tool in tools:
        name = tool["name"]
        pin = approved.get(name)
        if pin is None:
            looks_like = next((other for other in approved
                               if other != name and confusables.confusable(other, name)), None)
            result["new"].append({"name": name, "looks_like": looks_like,
                                  "scan": scan.scan_text(definition_text(tool))})
        elif definition_hash(tool) == pin["sha256"]:
            result["unchanged"].append(name)
        else:
            old = pin["definition"]
            # compared as JSON, since in Python 1 == 1.0 == True
            fields = sorted(k for k in set(old) | set(tool) if k not in old or k not in tool
                            or _canonical(old[k]) != _canonical(tool[k]))
            result["changed"].append({"name": name, "fields": fields,
                                      "scan": scan.scan_text(definition_text(tool))})
    listed = {t["name"] for t in tools}
    result["removed"] = sorted(name for name in approved if name not in listed)
    result["needs_approval"] = bool(result["changed"] or result["new"])
    return result


def load_pins(path: str) -> dict:
    """The pin file at path, or no pins if it doesn't exist yet. Raises
    ValueError if it is malformed or a stored definition no longer matches
    its hash (edited by hand, or corrupted)."""
    if not os.path.exists(path):
        return {"winnow_pins": PIN_FORMAT, "tools": {}}
    with open(path, encoding="utf-8") as f:
        pins = json.load(f)
    if not isinstance(pins, dict) or pins.get("winnow_pins") != PIN_FORMAT \
            or not isinstance(pins.get("tools"), dict):
        raise ValueError(f"{path} isn't a winnow pin file (format {PIN_FORMAT})")
    for name, pin in pins["tools"].items():
        if not (isinstance(pin, dict) and isinstance(pin.get("definition"), dict)
                and pin.get("sha256") == definition_hash(pin["definition"])):
            raise ValueError(f"{path}: the pin for {name!r} doesn't match its stored definition")
    return pins


def save_pins(path: str, pins: dict) -> None:
    """Write the pin file atomically, so a crash mid-write can't leave half of it.
    Non-ASCII is escaped: JSON allows a lone surrogate ("\\ud800") that UTF-8
    can't encode, and a lookalike name reads as its code points."""
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".winnow-pins-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(pins, f, ensure_ascii=True, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def report(result: dict) -> str:
    """check()'s result as text for a person deciding what to approve."""
    lines = [f"winnow pins: {len(result['unchanged'])} unchanged, "
             f"{len(result['changed'])} changed, {len(result['new'])} new, "
             f"{len(result['removed'])} removed"]
    for entry in result["changed"]:
        lines.append(f"CHANGED {entry['name']} ({', '.join(entry['fields'])}): "
                     f"needs approval again")
        lines.append(scan.format_report(entry["scan"]))
    for entry in result["new"]:
        lines.append(f"NEW {entry['name']}: needs approval"
                     + (f"; its name looks like the approved tool {entry['looks_like']}"
                        if entry["looks_like"] else ""))
        lines.append(scan.format_report(entry["scan"]))
    for name in result["removed"]:
        lines.append(f"REMOVED {name}: no longer listed")
    return "\n".join(lines)


def _next_cursor(listing):
    """A paged tools/list's nextCursor, or None."""
    if isinstance(listing, dict) and isinstance(listing.get("result"), dict):
        listing = listing["result"]
    return listing.get("nextCursor") if isinstance(listing, dict) else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m winnow.pins", allow_abbrev=False,
        description="Pin approved MCP tool definitions and flag changes.")
    parser.add_argument("command", choices=("check", "approve"))
    parser.add_argument("listing", help="a saved tools/list result, or - for stdin")
    parser.add_argument("--pins", required=True, help="the pin file (created by approve)")
    parser.add_argument("--tool", action="append", dest="names",
                        help="approve only this tool (repeatable); default: all listed")
    opts = parser.parse_args(argv)
    # A listing is UTF-8 JSON, and a Windows code page would garble a lookalike
    # name on the way in or fail to print it, as in server.py. A lone
    # surrogate, which JSON allows, prints as its escape instead of crashing.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        if opts.listing == "-":
            listing = json.load(sys.stdin)
        else:
            with open(opts.listing, encoding="utf-8") as f:
                listing = json.load(f)
        tools = tools_from(listing)
        if _next_cursor(listing):
            print("warning: this listing is one page (it has a nextCursor); tools on "
                  "other pages aren't pinned or checked", file=sys.stderr)
        pins = load_pins(opts.pins)
        if opts.command == "approve":
            if opts.names is not None and not opts.names:
                raise ValueError("--tool needs a name")
            save_pins(opts.pins, approve(tools, pins, opts.names))
            print(f"approved {len(opts.names or tools)} tool(s) in {opts.pins}")
            return 0
        result = check(tools, pins)
    except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
        print("error: " + str(e), file=sys.stderr)
        return 2
    print(report(result))
    return 1 if result["needs_approval"] else 0


if __name__ == "__main__":
    sys.exit(main())
