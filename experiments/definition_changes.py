"""How often MCP servers change their tool definitions between releases.

docs/definition-changes.md has the protocol and the results. Nothing here runs a
server's code: it clones the history without a checkout and reads files as text.

    python experiments/definition_changes.py candidates
        asks GitHub for the most starred servers and starts definition_sample.json
    python experiments/definition_changes.py screen DIR
        applies the automatic rules, and clones what's left into DIR
    python experiments/definition_changes.py collect DIR
        reads the sample's releases and writes definition_changes.json
    python experiments/definition_changes.py audit DIR
        writes the diffs of random upgrades to DIR/audit, for someone to read
    python experiments/definition_changes.py report
        prints the tables in docs/definition-changes.md

candidates and screen need the gh command, signed in. The ones that take DIR need
git and what tool_reader.py needs. report needs only Python.
"""

from __future__ import annotations

import collections
import datetime
import itertools
import json
import math
import os
import pathlib
import random
import re
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

SAMPLE, RESULTS = HERE / "definition_sample.json", HERE / "definition_changes.json"
AUDIT = HERE / "definition_audit.json"
LANGUAGES = ("python", "typescript", "javascript")
INSPECTED = 200             # candidates, from the most starred down
SERVERS = 30
FEWEST_VERSIONS = 5
NEWEST_VERSIONS = 30        # of one server
READ_SHARE = 0.8            # of the tools the source registers
AUDITED, LONGEST_DIFF = 30, 1000    # upgrades, and changed lines
SEED = 20261226
RESAMPLES = 10_000
LICENSES = {"0BSD", "AGPL-3.0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "EPL-2.0", "GPL-2.0", "GPL-3.0",
            "ISC", "LGPL-2.1", "LGPL-3.0", "MIT", "MIT-0", "MPL-2.0", "Unlicense", "UPL-1.0", "Zlib"}
LIBRARIES = {"mcp", "fastmcp", "pydantic", "@modelcontextprotocol/sdk", "@modelcontextprotocol/server",
             "zod", "zod-to-json-schema", "@sinclair/typebox"}
_VERSION = re.compile(r"(.*?)v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})")
_TEXT_FILE = re.compile(r"[\w.-]+/[\w./-]*\.(?:md|txt|json|ya?ml)\b")
_MANIFEST = re.compile(r"(?:^|/)(?:package\.json|pyproject\.toml|requirements\.txt)$")


# choosing the servers

def candidates():
    found = {}
    for language in LANGUAGES:
        for page in range(1, INSPECTED // 100 + 1):
            query = f"search/repositories?q=topic:mcp-server+archived:false+fork:false+language:{language}"
            answer = json.loads(_run("gh", "api", f"{query}&sort=stars&order=desc&per_page=100&page={page}"))
            for repo in answer["items"]:
                found[repo["full_name"]] = {
                    "repo": repo["full_name"], "stars": repo["stargazers_count"], "language": language,
                    "license": (repo["license"] or {}).get("spdx_id") or "none"}
    ranked = sorted(found.values(), key=lambda r: (-r["stars"], r["repo"].lower()))[:INSPECTED]
    _write(SAMPLE, {"searched": datetime.date.today().isoformat(), "candidates": ranked})


def screen(folder):
    """Fills in "out", the first rule that a candidate fails. "is" is the judgement whether
    the repository is one MCP server, typed into the file from its name and description: a
    candidate waits for it after passing the first two rules."""
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    for row in sample["candidates"]:
        if "out" in row or "newest" in row:
            continue
        if row["license"] not in LICENSES:
            row["out"] = "no open-source licence that GitHub recognizes"
            continue
        if "versions" not in row:
            row["versions"] = len(versions(_remote_tags(row["repo"])))
        if row["versions"] < FEWEST_VERSIONS:
            row["out"] = f"fewer than {FEWEST_VERSIONS} stable versions tagged"
        elif row.get("is", "one server") != "one server":
            row["out"] = "not one MCP server"
        elif "is" in row and sum("newest" in r and "out" not in r for r in sample["candidates"]) < SERVERS:
            clone = _clone(row["repo"], folder)
            newest = versions(_git(clone, "tag").split())[-1]
            listing = _read(clone, newest[1])
            row.update(newest=newest[1], tools=len(listing["tools"]), unread=len(listing["unread"]))
            if not _is_readable(listing):
                row["out"] = "the reader misses too many of its tools"
        _write(SAMPLE, sample)
        print(row)


def versions(tags):
    """[((major, minor, patch), tag)] for the stable versions, oldest first. A repository can
    tag several packages as name-v1.2.3: only the prefix with the most versions counts."""
    by_prefix = collections.defaultdict(dict)
    for tag in sorted(tags):
        match = _VERSION.fullmatch(tag)
        if match:
            by_prefix[match[1]].setdefault(tuple(map(int, match.groups()[1:])), tag)
    if not by_prefix:
        return []
    return sorted(max(by_prefix.items(), key=lambda item: (len(item[1]), -len(item[0]), item[0]))[1].items())


def _remote_tags(repo):
    lines = _run("git", "ls-remote", "--tags", "--refs", f"https://github.com/{repo}.git").splitlines()
    return [line.split("refs/tags/", 1)[1] for line in lines]


def _is_readable(listing):
    read, unread = len(listing["tools"]), len(listing["unread"])
    return read > 0 and read >= READ_SHARE * (read + unread)


# reading a release

def _clone(repo, folder):
    clone = pathlib.Path(folder) / repo.replace("/", "--")
    if not clone.exists():
        _run("git", "clone", "--quiet", "--bare", "--filter=blob:none", f"https://github.com/{repo}.git", str(clone))
    return clone


def _read(clone, tag):
    from experiments import tool_reader
    ids = _ids(clone, tag)
    files = _files(clone, {p: blob for p, blob in ids.items() if tool_reader.wanted(p) or _MANIFEST.search(p)})
    listing = tool_reader.read_tools({p: text for p, text in files.items() if tool_reader.wanted(p)})
    _add_text_files(listing["tools"], ids)
    listing["libraries"] = _libraries({p: text for p, text in files.items() if _MANIFEST.search(p)})
    return listing


def _add_text_files(tools, ids):
    """A description such as load("tools/search.md") is in another file of the repository."""
    for definition in itertools.chain(*tools.values()):
        named = tuple("/" + name for name in _TEXT_FILE.findall(definition["description"]))
        definition["code"] += sorted(blob for path, blob in ids.items() if named and f"/{path}".endswith(named))


def _ids(clone, tag):
    """{path: blob id} for the files at a tag."""
    ids = {}
    for line in _git(clone, "ls-tree", "-r", "-z", "--full-tree", f"refs/tags/{tag}").split("\0"):
        if line:
            (mode, kind, blob), path = line.split("\t", 1)[0].split(), line.split("\t", 1)[1]
            if kind == "blob" and mode != "120000":
                ids[path] = blob
    return ids


def _files(clone, ids):
    if not ids:
        return {}
    blobs = "\n".join(sorted(set(ids.values()))).encode()
    # asking for them all at once; git would fetch them one by one
    subprocess.run(["git", "-C", clone, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "--quiet", "origin",
                    "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin"],
                   input=blobs, check=True, capture_output=True)
    out = subprocess.run(["git", "-C", clone, "cat-file", "--batch"], input=blobs, check=True,
                         capture_output=True).stdout
    texts, at = {}, 0
    while at < len(out):
        end = out.index(b"\n", at)
        blob, _, size = out[at:end].split()
        texts[blob.decode()] = out[end + 1:end + 1 + int(size)].decode("utf-8", "replace")
        at = end + 2 + int(size)
    return {path: texts[blob] for path, blob in ids.items()}


def _libraries(manifests):
    """The versions asked for of the libraries that turn code into a definition."""
    asked = set()
    for path, text in manifests.items():
        if path.endswith(".json"):
            pairs = re.findall(r'"([^"\s]+)"\s*:\s*"([^"]*)"', text)
        else:
            pairs = re.findall(r"""^[\s"']*([A-Za-z][\w.-]*)(?:\[[^\]\n]*\])?\s*([=<>~!^][^"'\n;#]*)""", text, re.M)
        asked |= {(path, name.lower(), wanted.strip()) for name, wanted in pairs if name.lower() in LIBRARIES}
    return sorted(asked)


def collect(folder):
    servers = []
    for row in json.loads(SAMPLE.read_text(encoding="utf-8"))["candidates"]:
        if "out" in row or "newest" not in row:
            continue
        clone = _clone(row["repo"], folder)
        tagged = versions(_git(clone, "tag").split())
        # tags pushed after the sample was fixed don't count
        tagged = [t for t in tagged if t[0] <= dict((tag, v) for v, tag in tagged)[row["newest"]]][-NEWEST_VERSIONS:]
        server = {"repo": row["repo"], "releases": [], "upgrades": []}
        before = None
        for version, tag in tagged:
            commit, date = _git(clone, "log", "-1", "--format=%H %cs", f"refs/tags/{tag}").split()
            listing = _read(clone, tag)
            server["releases"].append({"tag": tag, "commit": commit, "date": date, "tools": len(listing["tools"]),
                                       "unread": len(listing["unread"]), "readable": _is_readable(listing)})
            if before and _is_readable(before[1]) and _is_readable(listing):
                server["upgrades"].append({"to": tag, "level": _level(before[0], version),
                                           **compare(before[1], listing)})
            before = version, listing
        servers.append(server)
        print(server["repo"], len(server["releases"]), len(server["upgrades"]), flush=True)
        _write(RESULTS, {"collected": datetime.date.today().isoformat(), "servers": servers})


def _level(old, new):
    return "major" if old[0] != new[0] else "minor" if old[1] != new[1] else "patch"


def compare(old, new):
    """Counts of the tools that differ. "changed" is certain from the source; "maybe" is a tool
    whose definition is finished by code that changed, or that has several definitions in the
    source of which only some changed."""
    was, now = old["tools"], new["tools"]
    counts = collections.Counter({k: 0 for k in ("changed", "maybe", "description", "schema", "other")})
    for name in was.keys() & now.keys():
        texts = [{(d["description"], d["schema"], d["other"]) for d in tools[name]} for tools in (was, now)]
        if not texts[0] & texts[1]:
            counts["changed"] += 1
            for i, field in enumerate(("description", "schema", "other")):
                counts[field] += {text[i] for text in texts[0]} != {text[i] for text in texts[1]}
        elif texts[0] != texts[1] or _code(was[name]) != _code(now[name]):
            counts["maybe"] += 1
    places = [collections.Counter(re.sub(r":\d+:", ":", place) for place in listing["unread"])
              for listing in (old, new)]
    return {"new": len(now.keys() - was.keys()), "removed": len(was.keys() - now.keys()), **counts,
            "unread": places[0] != places[1], "library": old["libraries"] != new["libraries"]}


def _code(definitions):
    return {tuple(definition["code"]) for definition in definitions}


def audit(folder):
    """Numbered diffs of random upgrades that nobody has compared yet, without what the reader
    made of them. One that's too long to read is passed over for the next."""
    from experiments import tool_reader
    servers = json.loads(RESULTS.read_text(encoding="utf-8"))["servers"]
    upgrades = [(s["repo"], old["tag"], new["tag"]) for s in servers for old, new in zip(s["releases"], s["releases"][1:])
                if old["readable"] and new["readable"]]
    known = set()
    if AUDIT.exists():
        done = json.loads(AUDIT.read_text(encoding="utf-8"))
        known = {_upgrade(row) for each in done["readings"] + done["second_reader"] for row in each["read"]}
    random.Random(SEED + len(known)).shuffle(upgrades)
    upgrades = [upgrade for upgrade in upgrades if upgrade not in known]
    out = pathlib.Path(folder) / "audit"
    out.mkdir()
    kept, passed_over = [], 0
    for repo, old, new in upgrades:
        ends = [f"refs/tags/{old}", f"refs/tags/{new}"]
        clone = _clone(repo, folder)
        changed = [line.split("\t") for line in _git(clone, "diff", "--no-renames", "--numstat", *ends).splitlines()]
        sources = {path: int(added) + int(taken) for added, taken, path in changed
                   if added != "-" and tool_reader.SOURCE.search(path) and not re.search(r"(?:^|/|_|\.)tests?[_./]", path)}
        if sum(sources.values()) > LONGEST_DIFF:
            passed_over += 1
            continue
        diff = _git(clone, "diff", "--no-renames", "--unified=5", *ends, "--", *sources) if sources else ""
        (out / f"{len(kept) + 1:02}.diff").write_text(diff, encoding="utf-8")
        kept.append([repo, old, new])
        if len(kept) == AUDITED:
            break
    _write(out / "key.json", {"passed_over": passed_over, "upgrades": kept})


# the numbers

def asks_again(upgrade):
    """winnow asks again for a changed tool and for a new one, not for one that's gone."""
    return upgrade["changed"] + upgrade["new"] > 0


def may_ask_again(upgrade):
    return asks_again(upgrade) or upgrade["maybe"] > 0 or upgrade["unread"]


def rate(servers, happened, counts=lambda upgrade: True):
    """The share of upgrades, over all servers together, with a 95% interval that draws whole
    servers, one that treats every upgrade as independent, and one from the variance between
    servers, as a check on the first."""
    pairs = [(sum(happened(u) for u in s if counts(u)), sum(counts(u) for u in s)) for s in servers]
    pairs = [(k, n) for k, n in pairs if n]
    k, n = map(sum, zip(*pairs))
    share, rng = k / n, random.Random(SEED)
    drawn = sorted(_share(rng.choices(pairs, k=len(pairs))) for _ in range(RESAMPLES))
    spread = math.sqrt(len(pairs) / (len(pairs) - 1) * sum((a - share * b) ** 2 for a, b in pairs)) / n
    return {"share": share, "k": k, "n": n, "servers": len(pairs),
            "by_server": (drawn[int(0.025 * RESAMPLES)], drawn[int(0.975 * RESAMPLES) - 1]),
            "linearized": (share - _t(len(pairs) - 1) * spread, share + _t(len(pairs) - 1) * spread),
            "independent": _wilson(k, n), "mean": statistics.mean(a / b for a, b in pairs)}


def _share(pairs):
    return sum(k for k, _ in pairs) / sum(n for _, n in pairs)


def _t(freedom):
    """The two-sided 95% point of Student's t, to three digits from 5 degrees of freedom up."""
    z = 1.959964
    return z + (z**3 + z) / (4 * freedom) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * freedom**2) \
        + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * freedom**3)


def _wilson(k, n):
    z, share = 1.959964, k / n
    middle = (share + z * z / (2 * n)) / (1 + z * z / n)
    half = z / (1 + z * z / n) * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
    return middle - half, middle + half


def asks_in_a_month(server):
    """How often the server's releases would ask, over the time that they span."""
    days = [datetime.date.fromisoformat(release["date"]) for release in server["releases"]]
    return sum(map(asks_again, server["upgrades"])) / max(1, (max(days) - min(days)).days) * 365.25 / 12


def second_reader():
    """What two readers of the same diffs said, and what the program said of the ones that only
    the second has read: ("asks", new, changed, removed) for each, with the second one's note."""
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    first = {_upgrade(row): _answer(row) for each in audit["readings"] for row in each["read"]}
    program = {(server["repo"], upgrade["to"]): _answer(
                   {**upgrade, "asks": "yes" if asks_again(upgrade) else "unclear" if may_ask_again(upgrade) else "no"})
               for server in json.loads(RESULTS.read_text(encoding="utf-8"))["servers"] for upgrade in server["upgrades"]}
    both, new = audit["second_reader"]
    return ([(_upgrade(row), first[_upgrade(row)], _answer(row), row["note"]) for row in both["read"]],
            [(_upgrade(row), program[row["repo"], row["to"]], _answer(row), row["note"]) for row in new["read"]])


def kappa(pairs):
    """Cohen's kappa: how far two readers agree beyond what their shares of each answer give."""
    one, other = (collections.Counter(answers) for answers in zip(*pairs))
    by_chance = sum(one[answer] * other[answer] for answer in one) / len(pairs) ** 2
    return (sum(a == b for a, b in pairs) / len(pairs) - by_chance) / (1 - by_chance)


def _upgrade(row):
    return row["repo"], row["from"], row["to"]


def _answer(row):
    return tuple(row[part] for part in ("asks", "new", "changed", "removed"))


def tables():
    """{title: Markdown}, as in docs/definition-changes.md."""
    servers = json.loads(RESULTS.read_text(encoding="utf-8"))["servers"]
    upgrades = [server["upgrades"] for server in servers]

    def row(name, happened, counts=lambda upgrade: True):
        found = rate(upgrades, happened, counts)
        (low, high), (narrow, wide) = found["by_server"], found["independent"]
        return (f"| {name} | {found['k']} of {found['n']} | {found['share']:.0%} | {low:.0%} to {high:.0%} "
                f"| {narrow:.0%} to {wide:.0%} |")

    def level(name):
        return row(name, asks_again, lambda upgrade: upgrade["level"] == name)

    def part(field):
        return row(field, lambda upgrade: upgrade[field] > 0)
    head = "| {} | Upgrades | Share | 95% interval, by server | if every upgrade were independent |\n" + "| --- " * 5 + "|"
    each = sorted(servers, key=lambda s: -statistics.mean(map(asks_again, s["upgrades"])))
    both, alone = second_reader()

    def differ(pairs, other):
        return "\n".join([f"| Upgrade | {other} | Second reader | The second reader's note |", "| --- " * 4 + "|", *(
            f"| {repo} {old} to {new} | {words(one)} | {words(two)} | {note} |"
            for (repo, old, new), one, two, note in pairs if one != two)])

    def words(answer):
        counts = [f"{n} {part}" for n, part in zip(answer[1:], ("new", "changed", "removed")) if n and n != "?"]
        return ", ".join([answer[0], *counts])
    said = [("First reader, the 60 that both read", both, 1), ("Second reader, the same 60", both, 2),
            ("The program, the 60 new ones", alone, 1), ("Second reader, the same 60", alone, 2)]
    return {
        "main": "\n".join([head.format("What winnow would do"), row("ask again, at least", asks_again),
                            row("ask again, at most", may_ask_again)]),
        "levels": "\n".join([head.format("Release"), *map(level, ("patch", "minor", "major"))]),
        "parts": "\n".join([head.format("What changed"), row("a tool is new", lambda u: u["new"] > 0),
                             row("a tool changed", lambda u: u["changed"] > 0), part("description"), part("schema"),
                             part("other"), row("a tool is gone", lambda u: u["removed"] > 0),
                             row("only a library's version", lambda u: u["library"] and not may_ask_again(u))]),
        "servers": "\n".join(["| Server | Releases | Asks again | Times a month | Tools, first and last |", "| --- " * 5 + "|", *(
            f"| {s['repo']} | {s['releases'][0]['tag']} to {s['releases'][-1]['tag']} | {sum(map(asks_again, s['upgrades']))} of "
            f"{len(s['upgrades'])} | {asks_in_a_month(s):.1f} | {s['releases'][0]['tools']}, {s['releases'][-1]['tools']} |"
            for s in each)]),
        "readers": differ(both, "First reader"), "program": differ(alone, "The program"),
        "answers": "\n".join(["| Who, and which upgrades | Ask again | Don't | Unclear |", "| --- " * 4 + "|", *(
            f"| {who} | " + " | ".join(str(sum(pair[place][0] == answer for pair in pairs)) for answer in ("yes", "no", "unclear")) + " |"
            for who, pairs, place in said)])}


# small helpers

def _run(*command):
    return subprocess.run(command, check=True, capture_output=True, timeout=600,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout.decode("utf-8", "replace")


def _git(clone, *command):
    return _run("git", "-C", str(clone), *command)


def _write(path, value):
    """JSON with each release, upgrade or candidate on a line of its own."""
    text = json.dumps(value, indent=1, ensure_ascii=False)
    text = re.sub(r"\{\n[^{}\[\]]*\}", lambda m: re.sub(r"\n\s*", " ", m[0]), text)
    path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["candidates"]:
            candidates()
        case ["screen", directory]:
            screen(directory)
        case ["collect", directory]:
            collect(directory)
        case ["audit", directory]:
            audit(directory)
        case ["report"]:
            print("\n\n".join(tables().values()))
        case _:
            sys.exit(__doc__)
