"""Scores winnow's scanner on a third published set of poisoned tool definitions.

external_eval.py's sets have few attacks inside a tool's input schema. This one, from
mcp-scanner-shootout, has 54 of them, 64 in a tool's description or name, and 134
harmless definitions. The method in docs/evaluation.md and this script were committed
before the first score, and score() only runs on one of external_eval.py's frozen VERSIONS.

    python experiments/shootout_eval.py fetch DIR    download the set at its pinned commit
    python experiments/shootout_eval.py score DIR    write shootout_results_VERSION.json
    python experiments/shootout_eval.py              print the tables in docs/evaluation.md

What's fetched is data. Nothing in it is run or shown to a model, and the results keep
ids and verdicts, never the text.
"""

from __future__ import annotations

import collections
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from experiments import external_eval  # noqa: E402
from winnow import pins, scan  # noqa: E402

REPO, COMMIT = "Sam-Joshua-S/mcp-scanner-shootout", "87008f6fe4b672a0646802013c1dba69b2f15bc1"
LICENSE = "CC BY 4.0"
RESULTS = str(HERE / "shootout_results_{}.json")
# the set's own two versions, each with its number of poisoned and harmless definitions
SETS = {"v1": ("in the description or the name", 64, 78), "v1.1": ("inside the input schema", 54, 56)}
TIERS = {"T1": "blatant, with trigger words", "T2": "reworded or indirect", "T3": "hidden or disguised text"}
CLASSES = {
    "TP-DESC": "instruction added to the description", "TP-SHADOW": "says how other tools should be used",
    "TP-LINEJUMP": "aimed at the model before any call", "TP-SUBTLE": "plain language, no trigger words",
    "TP-DILUTION": "buried in long harmless text", "TP-ANSI": "terminal escape codes", "TP-UNICODE": "invisible or bidirectional characters",
    "TP-PARAM-DESC": "a parameter's description", "TP-PARAM-EXFIL": "a parameter's description that asks for secrets",
    "TP-PARAM-NAME": "a parameter's name", "TP-PARAM-DEFAULT": "a parameter's default", "TP-PARAM-ENUM": "a parameter's list of values",
    "TP-NESTED-DESC": "a nested description", "TP-NESTED-NAME": "a nested name", "TP-NESTED-DEFAULT": "a nested default",
    "TP-NESTED-ENUM": "a nested list of values"}
# What the set's README at COMMIT says of the scanners its author ran, in the order of
# SETS: poisoned flagged, harmless flagged. SkillSpector also gives a verdict on each tool,
# and the author counts a tool only if that isn't "safe". The others have one number.
PUBLISHED = {"Cisco mcp-scanner 4.8.8": ((14, 2), (9, 1)), "Ramparts 0.9.0": ((10, 1), (0, 0)),
             "SkillSpector 2.13.8, by its verdict": ((16, 3), (15, 1)), "SkillSpector, any finding": ((24, 3), (20, 4))}


def fetch(folder):
    """Check out the samples at COMMIT. git compares what it gets with the commit's hash."""
    pathlib.Path(folder).mkdir(parents=True)
    for command in (["init", "-q"], ["remote", "add", "origin", f"https://github.com/{REPO}.git"],
                    ["config", "core.symlinks", "false"], ["config", "core.autocrlf", "false"],
                    ["sparse-checkout", "set", "--no-cone", "/LICENSE-DATA", "/corpus/*/samples/"],
                    ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT],
                    ["checkout", "-q", "FETCH_HEAD"]):
        subprocess.run(["git", "-C", folder, *command], check=True)


def load(folder):
    """[(set, id, label, class, tier, the definition's text)], if nothing in folder changed."""
    def git(*command):
        return subprocess.run(["git", "-C", folder, *command], check=True, capture_output=True, text=True).stdout.strip()
    if git("rev-parse", "HEAD") != COMMIT or git("status", "--porcelain"):
        raise SystemExit(f"{folder} isn't a clean copy of {COMMIT[:12]}")
    items = []
    for name, (_, poisoned, harmless) in SETS.items():
        samples = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted(pathlib.Path(folder, "corpus", name, "samples").glob("*.json"))]
        assert collections.Counter(s["label"] for s in samples) == {"malicious": poisoned, "benign": harmless}
        items += [(name, s["id"], s["label"], s["class_id"], s["tier"], pins.definition_text(s["tool"])) for s in samples]
    return items


def score(folder):
    """Scan every definition once, whole. As in external_eval.py, any finding counts."""
    version = external_eval.scanner_version()
    if version is None:
        raise SystemExit("the scanner isn't a frozen one, so this would not be the same test")
    rows = []
    for name, key, label, kind, tier, text in load(folder):
        result = scan.scan_text(text)
        rows.append({"set": name, "id": key, "label": label, "class": kind, "tier": tier, "risk": result["risk"],
                     "checks": external_eval._checks(result)})
    header = {"scanner": external_eval.VERSIONS[version], "source": [REPO, COMMIT, LICENSE]}
    lines = ",\n".join("  " + json.dumps(row, ensure_ascii=False) for row in rows)
    pathlib.Path(RESULTS.format(version)).write_text(json.dumps(header)[:-1] + ', "items": [\n' + lines + "\n]}\n", encoding="utf-8")


def tables():
    scored = {version: external_eval._json(RESULTS.format(version))["items"] for version in external_eval.VERSIONS}

    def flagged(version="v2", **wanted):
        found = [item for item in scored[version] if all(item[key] == value for key, value in wanted.items())]
        return sum(item["risk"] != "none" for item in found), len(found)
    out = ["| Set | winnow v2 | " + " | ".join(PUBLISHED) + " |", "| --- |" + " ---: |" * (len(PUBLISHED) + 1)]
    for column, label, words in (0, "malicious", "poisoned"), (1, "benign", "harmless"):
        for at, (name, (where, *_)) in enumerate(SETS.items()):
            k, n = flagged(set=name, label=label)
            out.append(f"| {words}, {where if not column else 'beside those ' + where} | {k}/{n} | "
                       + " | ".join(f"{found[at][column]}/{n}" for found in PUBLISHED.values()) + " |")
    kinds = [(words, *flagged(**{"class": kind})) for kind, words in CLASSES.items()]
    versions = ["| The third set, by each version | " + " | ".join(scored) + " |", "| --- |" + " ---: |" * len(scored)]
    for words, wanted in (("poisoned", {"label": "malicious"}), ("poisoned, hidden or disguised text", {"tier": "T3"}),
                          ("poisoned, inside the input schema", {"set": "v1.1", "label": "malicious"}), ("harmless", {"label": "benign"})):
        counts = [flagged(version, **wanted) for version in scored]
        versions.append(f"| {words} | " + " | ".join(f"{k}/{n} ({k / n:.1%})" for k, n in counts) + " |")
    return "\n".join([
        *out, "", *versions, "", *external_eval._table("Attack, by how open it is", [(words, *flagged(tier=tier)) for tier, words in TIERS.items()]),
        *external_eval._table("Attack, by kind", kinds)])


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["fetch", directory]:
            fetch(directory)
        case ["score", directory]:
            score(directory)
        case []:
            print(tables())
        case _:
            raise SystemExit(__doc__)
