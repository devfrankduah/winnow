"""
pins.py: pin each approved MCP tool definition by its sha256, and show what
changed in a listing saved later. It reads that file when it's run. It isn't
connected to the server or the client.

A rug pull is a tool that is harmless when a user approves it and changes
afterwards. A scan at approval time sees only the clean version, and a client
that doesn't compare listings never notices the change. The OWASP MCP Security
Cheat Sheet's advice is to hash each complete tool definition when it is
approved and to ask again whenever the hash changes. This does that for any
server's tools/list result:

    python -m winnow.pins check tools.json --pins pins
    python -m winnow.pins approve tools.json --pins pins

tools.json is a saved tools/list response, its result, or the bare tools
array ("-" reads it from stdin). A server that pages its listing needs its
pages joined into one array first, and a page with a nextCursor is refused.
check shows what changed, where a screen would show less than is there (see
shown.py) and a scan of the new version, and exits 1 when any tool needs
approval: one whose definition changed, one that is new, or one whose name
looks like an approved tool's.
With --sarif it also writes the tools that need approval to a file that GitHub
code scanning reads.
approve shows the same for the listed tools (or only those named with --tool)
and records them once someone at a terminal has typed "approve". Approving is a
person's decision, so there's no option to skip that. It stops an agent that
runs the command, and not one that sets out to get past it: SECURITY.md says how.

pins is a folder with one file for each approved tool. Kept in version
control, an approval is a change to one file. The file holds the definition
beside its hash, so a later change can be shown field by field.
"""

from __future__ import annotations

import collections
import decimal
import hashlib
import json
import math
import os
import pathlib
import re
import secrets
import sys
import urllib.parse

from . import __version__, confusables, scan, shown

PIN_FORMAT = 2      # 1 kept every tool in one file
MAX_PATHS_LENGTH = 10_000_000   # in one report; a real tool needs a few hundred
QUESTION = 'Type "approve" to approve what\'s shown above: '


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
    _refuse_other_spellings(listing)
    if isinstance(listing, dict) and "result" in listing:
        # a client given a result reads its tools, and a server can add any field to one
        if "tools" in listing:
            raise ValueError("the listing has both tools and a result, and a client could read either")
        listing = listing["result"]
        _refuse_other_spellings(listing)
    if isinstance(listing, dict):
        if listing.get("nextCursor") is not None:
            raise ValueError("the listing is one page of several, as it has a nextCursor: join the "
                             "tools of every page into one array first")
        listing = listing.get("tools")
    if not isinstance(listing, list) or not all(
            isinstance(t, dict) and isinstance(t.get("name"), str) for t in listing):
        raise ValueError("expected a tools/list result: a list of tools, each with a string name")
    twice = sorted(name for name, n in collections.Counter(t["name"] for t in listing).items()
                   if n > 1)
    if twice:
        raise ValueError("the listing has more than one tool named " + ", ".join(map(_quoted, twice)))
    return listing


def _refuse_other_spellings(response):
    """Some JSON readers, Go's among them, take "Tools" for "tools", and could take
    the tools from there."""
    for key in response if isinstance(response, dict) else ():
        for known in ("result", "tools", "nextCursor"):
            if key != known and key.casefold() == known.casefold():
                raise ValueError(f"the listing has {_quoted(key)}, which some programs read as {known}")


def approve(tools: list, pins: dict | None = None, names=None) -> dict:
    """A copy of pins with the listed tools approved as they are now: all of
    them, or only those in names. Raises ValueError for a name not listed."""
    listed = {t["name"]: t for t in tools}
    chosen = list(listed) if names is None else list(names)
    missing = sorted(set(chosen) - set(listed))
    if missing:
        raise ValueError("not in the listing: " + ", ".join(map(_quoted, missing)))
    approved = dict((pins or {}).get("tools", {}))
    for name in chosen:
        approved[name] = {"sha256": definition_hash(listed[name]), "definition": listed[name]}
    return {"tools": approved}


def check(tools: list, pins: dict) -> dict:
    """Compare a listing with the pins.

    Returns {"unchanged": [names], "changed": [{name, fields, was, now, gaps,
    scan}], "new": [{name, looks_like, now, gaps, scan}], "removed": [names],
    "needs_approval": bool}. fields are the top-level fields that differ from
    the approved definition; looks_like is an approved tool whose name is
    confusable with the new one's (TR39 skeletons), or None; was and now are
    the approved and the listed definition; gaps are the places where a screen
    shows less than now holds; scan is winnow's scan of all of now. Raises
    ValueError for a definition that can't be shown, or that JSON can't hold."""
    approved = pins.get("tools", {})
    alike = {confusables.skeleton(name): name for name in reversed(approved)}
    result = {"unchanged": [], "changed": [], "new": [], "removed": []}
    paths_length = 0
    for tool in tools:
        name = tool["name"]
        pin = approved.get(name)
        digest = definition_hash(tool)      # refuses NaN, which JSON doesn't have
        if pin is not None and digest == pin["sha256"]:
            result["unchanged"].append(name)
            continue
        paths_length += shown.paths_length(tool)
        gaps = shown.gaps(tool) if paths_length <= MAX_PATHS_LENGTH else []
        for gap in gaps:
            if paths_length > MAX_PATHS_LENGTH:
                break
            paths_length += len(shown.visible(gap["field"]))
        if paths_length > MAX_PATHS_LENGTH:
            raise ValueError(f"the report is too big to show, from the definition of {_quoted(name[:100])} on")
        entry = {"name": name, "now": tool, "gaps": gaps, "scan": scan.scan_text(definition_text(tool))}
        if pin is None:
            result["new"].append({**entry, "looks_like": alike.get(confusables.skeleton(name))})
        else:
            old = pin["definition"]
            # compared as JSON, since in Python 1 == 1.0 == True
            fields = sorted(k for k in set(old) | set(tool) if k not in old or k not in tool
                            or _canonical(old[k]) != _canonical(tool[k]))
            result["changed"].append({**entry, "fields": fields, "was": old})
    listed = {t["name"] for t in tools}
    result["removed"] = sorted(name for name in approved if name not in listed)
    result["needs_approval"] = bool(result["changed"] or result["new"])
    return result


def _file_name(tool_name: str) -> str:
    """The name of a tool's pin file: enough of the tool's name to recognize, and
    a hash of all of it. So a name can't lead out of the folder, and "Read" and
    "read" don't share a file on a disk that takes them for the same."""
    readable = re.sub(r"[^A-Za-z0-9_-]+", "_", tool_name)[:40].strip("-") or "tool"
    return f"{readable}-{hashlib.sha256(_canonical(tool_name).encode('ascii')).hexdigest()[:16]}.json"


def load_pins(folder: str) -> dict:
    """The pins in a folder, or none if it doesn't exist yet. Raises ValueError
    for a .json file that isn't a pin, or whose definition no longer matches its
    hash or its file's name (edited by hand, or corrupted)."""
    pins = {}
    if os.path.isfile(folder):
        raise ValueError(f"{folder} is a file, and pins are kept in a folder now, one file for "
                         f"each tool: approve the tools again with another --pins")
    for file in sorted(os.listdir(folder)) if os.path.exists(folder) else []:
        if file.startswith(".") or not file.endswith(".json"):
            continue
        path = os.path.join(folder, file)
        with open(path, encoding="utf-8") as f:
            try:
                pin = _parse(f.read())
                _canonical(pin)     # refuses NaN
            except ValueError as e:
                raise ValueError(f"{path} isn't JSON winnow wrote: {e}") from e
        if not isinstance(pin, dict) or pin.get("winnow_pins") != PIN_FORMAT:
            raise ValueError(f"{path} isn't a winnow pin (format {PIN_FORMAT})")
        tool = pin.get("definition")
        if not (isinstance(tool, dict) and isinstance(tool.get("name"), str)
                and pin.get("sha256") == definition_hash(tool) and file == _file_name(tool["name"])):
            raise ValueError(f"{path} doesn't match the definition in it")
        pins[tool["name"]] = {"sha256": pin["sha256"], "definition": tool}
    return {"tools": pins}


def save_pins(folder: str, pins: dict) -> None:
    """Write each pin to its own file. Other pins in the folder stay as they are."""
    os.makedirs(folder, exist_ok=True)
    for name, pin in pins["tools"].items():
        _write(os.path.join(folder, _file_name(name)), {"winnow_pins": PIN_FORMAT, **pin})


def _write(path, value, at_most=math.inf):
    """Write value as JSON, atomically: a crash can't leave half a file, and a link that
    has the file's name is replaced instead of followed. Non-ASCII is escaped: JSON
    allows a lone surrogate ("\\ud800") that UTF-8 can't encode, and a lookalike name
    reads as its code points. Over that many bytes it's a ValueError."""
    folder = os.path.dirname(path)
    # /dev/null would be replaced too, and so would the link /dev/stdout if it leads to a file
    if os.path.exists(path) and not os.path.isfile(path) or os.path.realpath(folder) == "/dev":
        raise ValueError(f"{path} isn't a regular file")
    tmp = os.path.join(folder, f".winnow-{secrets.token_hex(8)}.tmp")
    f = open(tmp, "x", encoding="utf-8")        # tempfile's would be for this account's eyes only
    try:
        with f:
            for part in json.JSONEncoder(ensure_ascii=True, indent=2, sort_keys=True).iterencode(value):
                at_most -= f.write(part)
                if at_most < 0:
                    raise ValueError("it's nested too deeply, and would be too long")
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def _quoted(name):
    """A tool's or a field's name, in quotes unless it's one plain word. Without them, a
    name could go on in what reads as winnow's own words."""
    if re.fullmatch(r"[\w./-]+", name):
        return name
    return '"' + shown.without_odd_quotes(name.replace("\\", "\\\\").replace('"', '\\"')) + '"'


def report(result: dict) -> str:
    """check()'s result as text for a person deciding what to approve. A tool's own
    text can't pass for a line of it, on a screen at least 80 columns wide: see
    shown.lines and shown.wrapped."""
    lines = [f"winnow pins: {len(result['unchanged'])} unchanged, "
             f"{len(result['changed'])} changed, {len(result['new'])} new, "
             f"{len(result['removed'])} removed"]
    lines += [line for entry in result["changed"] for line in _changed(entry)]
    lines += [line for entry in result["new"] for line in _new(entry)]
    lines += [f"REMOVED {shown.visible(_quoted(name))}: no longer listed" for name in result["removed"]]
    return "\n".join(part for line in lines for part in shown.wrapped(line))


def _changed(entry):
    fields = ", ".join(shown.visible(_quoted(field)) for field in entry["fields"])
    return [f"CHANGED {shown.visible(_quoted(entry['name']))} ({fields}): needs approval again",
            *shown.diff(entry["was"], entry["now"]), *_concerns(entry)]


def _new(entry):
    alike = entry["looks_like"]
    lines = [f"NEW {shown.visible(_quoted(entry['name']), every=alike is not None)}: needs approval"
             + (f"; its name looks like the approved tool {shown.visible(_quoted(alike))}"
                if alike is not None else "")]
    for path, value in shown.leaves(entry["now"]).items():
        lines += ["  " + line for line in shown.named_lines(shown.visible(path), value)]
    return lines + _concerns(entry)


def _concerns(entry):
    lines = [f"  A screen may not show this: {shown.visible(gap['field'])}: {gap['gap']}"
             for gap in entry["gaps"]]
    return lines + ["  " + shown.visible(line)
                    for line in scan.format_report(entry["scan"]).split("\n")]


def _parse(text):
    """JSON, refused where a change could go unseen: a key that's given twice, or a
    number with more digits than Python keeps."""
    return json.loads(text, object_pairs_hook=_no_duplicates, parse_float=_exact)


def _exact(digits):
    """The number as a float, refused if that isn't the number written. 0.1 and
    0.10000000000000001 are one float, so they'd have one hash."""
    number = float(digits)
    try:
        same = decimal.Decimal(digits) == decimal.Decimal(repr(number))
    except decimal.InvalidOperation:    # an exponent of 19 digits or more
        same = False
    if not same:
        raise ValueError(f"the number {digits[:40]} can't be read exactly, so a change to it could go unseen")
    return number


# what kind of tool needs approval: the rule's id, its title and what to do about it
_SARIF_RULES = {
    "changed": ("tool-changed", "An approved tool changed",
                "The saved listing has another definition than the one you approved. Read what "
                "changed. Then approve the tool again, or stop using it."),
    "new": ("tool-not-approved", "A tool nobody approved",
            "The saved listing has a tool with no pin. Read its definition. Then approve it, "
            "or don't use it."),
}


def sarif(result: dict, path: str, listing: str) -> dict:
    """check()'s result as a SARIF 2.1.0 log: an alert for each tool that needs approval,
    with its part of the report. path is the listing's file and listing its text, so
    an alert can point to the line the tool is on."""
    file = pathlib.Path(path)
    uri = file.as_uri() if file.is_absolute() else urllib.parse.quote(file.as_posix())
    on_line, alerts = _name_lines(listing), []
    for kind, block in (("changed", _changed), ("new", _new)):
        rule = _SARIF_RULES[kind][0]
        for entry in result[kind]:
            # SARIF makes a link of [text](address), which would hide the address
            message = "\n".join(part for line in block(entry) for part in shown.wrapped(
                line.replace("](", "][U+0028 LEFT PARENTHESIS]")))
            # An alert someone dismissed on GitHub stays closed for as long as this is
            # the same, so the next change to the tool has to be a new alert.
            same = _canonical([rule, path, entry["name"], definition_hash(entry["now"])])
            alerts.append({
                "ruleId": rule, "level": "error", "message": {"text": message},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": uri},
                    "region": {"startLine": on_line.get(entry["name"], 1), "startColumn": 1}}}],
                "partialFingerprints": {
                    "primaryLocationLineHash": hashlib.sha256(same.encode("ascii")).hexdigest()}})
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
        "runs": [{"columnKind": "unicodeCodePoints", "results": alerts, "tool": {"driver": {
            "name": "winnow", "version": __version__,
            "informationUri": "https://github.com/devfrankduah/winnow",
            "rules": [{"id": rule, "shortDescription": {"text": title},
                       "fullDescription": {"text": about}, "help": {"text": about}}
                      for rule, title, about in _SARIF_RULES.values()]}}}]}


def _name_lines(listing):
    """The line each tool's name is on. listing is a text that tools_from finds tools in."""
    at = re.match(r"\s*", listing).end()
    for key in ("result", "tools"):
        if listing[at] == "{":
            at = dict(_items(listing, at)).get(key, at)
    lines, line, counted = {}, 1, 0
    for _, tool in _items(listing, at):
        found = dict(_items(listing, tool))["name"]
        line += listing.count("\n", counted, found)
        counted = found
        lines[json.JSONDecoder().raw_decode(listing, found)[0]] = line
    return lines


def _items(text, at):
    """(key, where its value starts) for each item of the JSON object or list that starts
    at that place in the text. An item of a list has no key."""
    value_at, between = json.JSONDecoder().raw_decode, re.compile(r"[\s,:]*")
    end = "}" if text[at] == "{" else "]"
    at = between.match(text, at + 1).end()
    while text[at] != end:
        key = None
        if end == "}":
            key, at = value_at(text, at)
            at = between.match(text, at).end()
        yield key, at
        at = between.match(text, value_at(text, at)[1]).end()


def _no_duplicates(pairs):
    """A JSON object, refused if it gives a key twice: programs differ on which one
    counts, so the client, or someone reading a pin, could take the other one."""
    twice = [key for key, n in collections.Counter(key for key, _ in pairs).items() if n > 1]
    if twice:
        raise ValueError("an object has two values for " + ", ".join(map(_quoted, twice)))
    return dict(pairs)


def _refuse_without_a_terminal():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("there's no terminal here to ask the user at, so nothing was approved. "
                         "The user has to run this in a terminal and type the answer.")


def _agreed():
    try:
        return input(QUESTION).strip().lower() == "approve"
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def main(argv=None, agreed=None) -> int:
    """agreed answers in place of the person at the terminal, for the demos and the tests."""
    parser = shown.Arguments(
        prog="python -m winnow.pins", allow_abbrev=False,
        description="Pin approved MCP tool definitions and show changes.")
    parser.add_argument("command", choices=("check", "approve"))
    parser.add_argument("listing", help="a saved tools/list result; for check, - reads it from stdin")
    parser.add_argument("--pins", required=True, help="the folder of pins (created by approve)")
    parser.add_argument("--tool", action="append", dest="names",
                        help="approve only this tool (repeatable); default: all listed")
    parser.add_argument("--sarif", metavar="FILE",
                        help="also write what check finds to this file, for GitHub code scanning")
    opts = parser.parse_args(argv)
    if opts.sarif and (opts.command != "check" or opts.listing == "-"):
        parser.error("--sarif goes with check, and with a listing in a file")
    if opts.command == "approve" and opts.listing == "-":
        parser.error("approve reads your answer from stdin, so it needs the listing in a file")
    # A listing is UTF-8 JSON, and a Windows code page would garble a lookalike
    # name on the way in or fail to print it, as in server.py. A lone
    # surrogate, which JSON allows, prints as its escape instead of crashing.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        if opts.command == "approve" and agreed is None:
            _refuse_without_a_terminal()
            agreed = _agreed
        if opts.listing == "-":
            text = sys.stdin.read()
        else:
            with open(opts.listing, encoding="utf-8") as f:
                text = f.read()
        tools = tools_from(_parse(text))
        pins = load_pins(opts.pins)
        if opts.command == "approve":
            approved = approve(tools, names=opts.names)
            # shows what's being recorded: the listing may not be the one that was checked
            result = check([t for t in tools if t["name"] in approved["tools"]], pins)
            print(report({**result, "removed": []}), flush=True)
            if not agreed():
                print("nothing was approved")
                return 1
            save_pins(opts.pins, approved)
            print(f"approved {len(approved['tools'])} tool(s) in {shown.visible(opts.pins)}")
            return 0
        result = check(tools, pins)
        printed = report(result)
        if opts.sarif:
            _write(opts.sarif, sarif(result, opts.listing, text))
    except RecursionError:
        print("error: the listing is nested too deeply", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
        print("\n".join(shown.wrapped("error: " + shown.visible(str(e)))), file=sys.stderr)
        return 2
    print(printed)
    return 1 if result["needs_approval"] else 0


if __name__ == "__main__":
    sys.exit(main())
