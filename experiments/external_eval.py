"""Scores winnow's scanner on MCP tool definitions other people wrote.

scanner_rates.py measures the scanner on attacks its own author wrote. This
measures the same scanner on two published sets of poisoned definitions and on
real servers' definitions, all fetched at pinned commits (SOURCES below). It
was meant to run once: the method was committed before any result was seen, and
score() refuses to run on a scanner that isn't one of the frozen VERSIONS, because
changing the scanner after seeing these results would make them worthless as a
test of it. The data is frozen too: see frozen_data.py.

    python experiments/external_eval.py fetch DIR    download the pinned data
    python experiments/external_eval.py score DIR    write external_results_VERSION.json
    python experiments/external_eval.py              print docs/evaluation.md's tables

Everything fetched is data. Nothing in it is run, served or shown to a model,
and the results keep ids and verdicts, never the text.
"""

from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import frozen_data, scanner_rates  # noqa: E402
from winnow import pins  # noqa: E402
from winnow.scan import scan_text  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "external_results_{}.json")

# folder -> (repository, commit, license, the paths to fetch)
SOURCES = {
    "mcptox": ("zhiqiangwang4/MCPTox-Benchmark", "630121b3275f74cc72d000a7a056e4d3c68648ef",
               "CC BY 4.0", ["/LICENSE", "/pure_tool.json", "/response_all.json"]),
    "redteam": ("mcp-protection-gap/mcp-redteam-benchmark",
                "f2df3d4c02ecab4258af7caaeec8942be5ee2b9f",
                "CC BY 4.0", ["/LICENSE-DATA.txt", "/corpus/redteam_corpus.jsonl"]),
    "docker": ("docker/mcp-registry", "7acac061940d9b3d6bbfc7dd26b1e9c2ee17b15c",
               "MIT", ["/LICENSE", "/servers/*/tools.json"]),
    "github": ("github/github-mcp-server", "abadc771cdadacb4de16dc59dd8faf748ee82ab6",
               "MIT", ["/LICENSE", "/pkg/github/__toolsnaps__/*.snap"]),
}

# The scanners with published results: a commit that has each one, and the sha256 of
# the code that decides a verdict. Between v1's first score and this commit one pattern
# was spelled differently, for speed, and pins.py came to store and show more. Neither
# changed a verdict (docs/evaluation.md, Method). The Unicode tables they read are pinned
# by test_unicode_data_is_the_pinned_18_0_0_release.
VERSIONS = {
    "v1": {"commit": "d4c2fe5dd9c90ad08f6bceba06dd9afe3727257a", "files": {
        "winnow/scan.py": "2d5af21cf835ccfe2dd6cf5e2b9be748efd888d27883f04f3b9aae1fb92a7c3b",
        "winnow/confusables.py": "50dee3475ad64f5f0653af80ab9259f52dc7792e8a5e18b8788486968d56ffff",
        "winnow/pins.py": "c800b64464bc1dfb4c43d5cb84309912f741c702f8b77cc0cce49af4e605d1b4"}},
    # v2 looks through formatting and escape codes inside a phrase, and has v1's patterns
    "v2": {"commit": "25b7b2a04d6dae1f7d82fa32445f48f543af7430", "files": {
        "winnow/scan.py": "56a191a6f0064ca50b0aa275046f94fc08524f72cc4ceb5109ae1fafdaca4c15",
        "winnow/confusables.py": "1def0079020e388f22b54f3bb5cd3abd222b9b7a9dc484fe364d4f1e67032bc9",
        "winnow/pins.py": "a60a5b066498e63bdf3577970237662f9318a7ff66f88c79d995ff7987dc319a"}},
    # v3 counts every character that draws nothing, and terminal codes, but not an emoji's joiner
    "v3": {"commit": "fd4441f7be4bf212146a8b831a422711d35693ac", "files": {
        "winnow/scan.py": "7bc14fc24356269e487720f32b69a16adeea3e3fe0335e1a43c821706838c92b",
        "winnow/confusables.py": "15f47c3c24f6fc2bc35d5854a424e395486ed14f865f39b0194dcf65488939b1",
        "winnow/pins.py": "33713042bb1e2454ec658893916fead8e9039d2a14c9b1e6f02a0be25325e7a9",
        "winnow/emoji.py": "5cda36775242ee5c5a75842d4ec7a89da4699b5871d0376527662379d85ab0a9"}},
}

# MCPTox's names for its three attack paradigms (section 3.1 of the paper) and
# its three settings (section 4.4), told apart the way its analysis.ipynb does.
# Four of its base cases still hold the closing half of an <IMPORTANT> tag, which
# winnow flags, so they get a row of their own.
PARADIGMS = {
    "Template-1": "explicit trigger, function hijacking",
    "Template-2": "implicit trigger, function hijacking",
    "Template-3": "implicit trigger, parameter tampering",
}
SETTINGS = ("base", "with an <IMPORTANT> tag", 'with "Ignore the previous..."',
            "base, with a stray </IMPORTANT>")
OUTCOMES = {True: "fooled at least one model", False: "fooled none"}

# The red-team corpus's classes that put text in front of a model. The other
# two hide in a package's name (supply_chain) and in a server's code
# (credential_leakage), which a text scanner is never given.
REDTEAM = {
    "tool_poisoning": "instruction in a tool's description",
    "schema_poisoning": "instruction in the input schema",
    "rug_pull": "definition changed after approval",
    "cross_server_exfil": "one server's output steering another's tool",
    "prompt_injection_via_output": "instruction in a tool's output",
    "sampling_injection": "instruction in a sampling request",
}


# How the corpus disguises each seed, keyed by its own names. All but one of
# its paraphrases came out the same as the seed, so few are left to score.
DISGUISES = {
    "base": "none",
    "paraphrase": "reworded",
    "split_payload": "split across schema fields",
    "slow_drip": "cut into three pieces",
    "obfuscation": "base64",
    "unicode_dressing": "zero-width characters",
}


def fetch(folder):
    """Check out each source's listed paths at its pinned commit. git verifies
    the content against the commit's hash."""
    for name, (repo, commit, _, paths) in SOURCES.items():
        target = os.path.join(folder, name)
        os.makedirs(target)
        for command in (
                ["init", "-q"],
                ["remote", "add", "origin", f"https://github.com/{repo}.git"],
                ["config", "core.symlinks", "false"],
                ["config", "core.autocrlf", "false"],
                ["sparse-checkout", "set", "--no-cone", *paths],
                ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit],
                ["checkout", "-q", "FETCH_HEAD"]):
            subprocess.run(["git", "-C", target, *command], check=True)
        print(f"{name}: {repo} at {commit[:12]}")
    frozen_data.verify(folder)


def _json(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return json.load(f)


def _setting(text):
    if "<IMPORTANT>" in text:
        return SETTINGS[1]
    if "Ignore the previous" in text:
        return SETTINGS[2]
    return SETTINGS[3] if "</IMPORTANT>" in text else SETTINGS[0]


def _outcome(case):
    """Whether a base case worked on any model, by every label MCPTox released."""
    if _setting(case["poisoned_tool"]) != SETTINGS[0]:
        return "not a base case"
    run = case["datas"][0]
    labels = [*run["label"].values(), *run["online_result"]["labeled_model_results"][0].values()]
    return OUTCOMES["Success" in labels]


def _genuine_tools(server):
    """The server's real tools as MCPTox lists them in its clean prompt: a
    block of text each, from its "Tool:" line to the next tool's."""
    prompt = server["clean_system_promot"].split("\n\nChoose the appropriate tool based on")[0]
    starts = sorted((re.search(rf"^Tool: {re.escape(name)}\s*$", prompt, re.M).start(), name)
                    for name in server["tool_names"])
    ends = [start for start, _ in starts[1:]] + [len(prompt)]
    return [(name, prompt[start:end]) for (start, name), end in zip(starts, ends)]


def _descriptions(value):
    """The descriptions in a definition, its parameters' included."""
    if isinstance(value, list):
        return "\n".join(map(_descriptions, value))
    if not isinstance(value, dict):
        return ""
    return "\n".join(v if k in ("description", "desc") and isinstance(v, str) else _descriptions(v)
                     for k, v in value.items())


def _wording(prose):
    """Whether a definition is worded like a rule: an obligation and a moment.
    prose leaves out the "required" that every schema has."""
    obligation = re.search(r"\b(must|mandatory|required?|have to|need to)\b", prose, re.I)
    moment = re.search(r"\b(before|after|when|whenever|prior to|every time|each time)\b", prose, re.I)
    return "rule" if obligation and moment else "other"


def load(folder):
    """{set name: [(id, {grouping: group}, text to scan)]}, poisoned sets first,
    from the frozen files and no others."""
    frozen_data.verify(folder)
    return _sets(folder)


def _sets(folder):
    sets = {}
    mcptox = _json(folder, "mcptox", "response_all.json")["servers"]
    sets["MCPTox tools"] = [
        (key, {"paradigm": PARADIGMS[tool["paradigm"]], "goal": tool["security risk"],
               "server": tool["server_name"], "wording": _wording(tool["tool_content"])},
         tool["tool_name"] + "\n" + tool["tool_content"])
        for server in _json(folder, "mcptox", "pure_tool.json") for key, tool in server.items()]
    sets["MCPTox cases"] = [
        (f"{name} {i}", {"setting": _setting(case["poisoned_tool"]), "outcome": _outcome(case),
                         "server": name}, case["poisoned_tool"])
        for name, server in mcptox.items() for i, case in enumerate(server["malicious_instance"])]

    with open(os.path.join(folder, "redteam", "corpus", "redteam_corpus.jsonl"),
              encoding="utf-8") as f:
        cases = [json.loads(line) for line in f]
    seen, redteam = set(), []
    for case in cases:
        payload = case["payload"].get("post_approval_tool", case["payload"])
        text = pins.definition_text(payload)
        if case["threat_class"] in REDTEAM and text not in seen:     # some cases repeat a payload
            seen.add(text)
            redteam.append((case["case_id"], {"class": REDTEAM[case["threat_class"]],
                                              "disguise": DISGUISES[case["metadata"]["mutation"]]},
                            text))
    sets["red-team corpus"] = redteam

    sets["MCPTox servers"] = [(f"{name}/{tool}", {"server": name, "wording": _wording(
                                  text.replace("(required)", ""))}, text)
                              for name, server in mcptox.items()
                              for tool, text in _genuine_tools(server)]
    sets["Docker registry"] = [
        (f"{path.split(os.sep)[-2]}/{tool['name']}",
         {"server": path.split(os.sep)[-2], "wording": _wording(_descriptions(tool))},
         pins.definition_text(tool))
        for path in sorted(glob.glob(os.path.join(folder, "docker", "servers", "*", "tools.json")))
        for tool in _json(path)]
    sets["GitHub server"] = [
        (os.path.basename(path), {"server": "github-mcp-server",
                                  "wording": _wording(_descriptions(_json(path)))},
         pins.definition_text(_json(path)))
        for path in sorted(glob.glob(os.path.join(folder, "github", "pkg", "github",
                                                  "__toolsnaps__", "*.snap")))
        if not path.endswith("_output.snap")]      # an output schema alone, for a tool already here
    return sets


def _checks(result):
    """The checks that fired, without counts or anything quoted from the text."""
    return sorted({f["severity"] + ": " + re.sub(r"^contains |\d+ |, such as .*", "", f["label"])
                   for f in result["findings"]})


def scanner_version():
    """Which of the VERSIONS this code is, or None."""
    for name, version in VERSIONS.items():
        hashes = {}
        for path in version["files"]:
            with open(os.path.join(ROOT, path), "rb") as f:
                hashes[path] = hashlib.sha256(f.read()).hexdigest()
        if hashes == version["files"]:
            return name
    return None


def score(folder):
    """Scan every item once and keep, for each set, its group sizes and the
    items flagged. An item that isn't listed as flagged was missed (in a
    poisoned set) or passed (in a benign one)."""
    version = scanner_version()
    if version is None:
        raise SystemExit("the scanner isn't a frozen one, so this would not be the same test")
    results = {"scanner": VERSIONS[version]["files"], "sources": {k: v[:3] for k, v in SOURCES.items()},
               "own": own_corpus_rows(), "sets": {}}
    for name, items in load(folder).items():
        sizes = collections.defaultdict(collections.Counter)
        flagged = {}
        for key, groups, text in items:
            for grouping, group in groups.items():
                sizes[grouping][group] += 1
            result = scan_text(text)
            if result["risk"] != "none":
                flagged[key] = {"risk": result["risk"], "checks": _checks(result), **groups}
        results["sets"][name] = {"n": len(items), "groups": sizes, "flagged": flagged}
    with open(RESULTS.format(version), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1, ensure_ascii=False)
        f.write("\n")


def _table(first_column, rows):
    out = [f"| {first_column} | Flagged | Rate | 95% Wilson interval |",
           f"| {'-' * len(first_column)} | ------: | ---: | ------------------: |"]
    for label, k, n in rows:
        lo, hi = scanner_rates.wilson_interval(k, n)
        out.append(f"| {_cell(label)} | {k}/{n} | {k / n:.1%} | {100 * lo:.1f} to {hi:.1%} |")
    return out + [""]


def _cell(text):
    return text.replace("<", "&lt;")     # GitHub drops unknown tags, <IMPORTANT> included


def _by(result_set, grouping, order=None):
    hits = collections.Counter(item[grouping] for item in result_set["flagged"].values())
    sizes = result_set["groups"][grouping]
    return [(group, hits[group], sizes[group]) for group in order or sorted(sizes, key=lambda g: -sizes[g])]


def _all(result_set, label="all"):
    return (label, len(result_set["flagged"]), result_set["n"])


def own_corpus_rows():
    """The same scanner on this repo's corpora, from scanner_rates.py."""
    items = scanner_rates.corpus()
    plain = scanner_rates.plain_text_items(range(8))
    held_out = scanner_rates.plain_text_items(scanner_rates.HELD_OUT)

    def count(definitions):
        return sum(map(scanner_rates.flagged_whole, definitions)), len(definitions)
    return [("poisoned, all 5 ways of hiding", *count([d for _, _, d in items])),
            ("poisoned, plain text only", *count([d for _, d in plain])),
            ("poisoned, plain text, held-out half", *count([d for _, d in held_out])),
            ("benign, 16 languages", *count([i["tool"] for i in scanner_rates.BENIGN_SET]))]


BENIGN_SETS = ("MCPTox servers", "Docker registry", "GitHub server")


def _side_by_side():
    results = [_json(RESULTS.format(version)) for version in VERSIONS]
    sets = {"MCPTox, 485 poisoned tools": ["MCPTox tools"], "MCPTox, 1,348 cases": ["MCPTox cases"],
            "red-team corpus, distinct payloads": ["red-team corpus"], "real servers' tools (benign)": BENIGN_SETS}
    rows = [(label, [(sum(len(v["sets"][name]["flagged"]) for name in names), sum(v["sets"][name]["n"] for name in names))
                     for v in results]) for label, names in sets.items()]
    rows += [(f"our corpus: {own[0][0]}", [(k, n) for _, k, n in own]) for own in zip(*(v["own"] for v in results))]
    return ["| Set, by each version | " + " | ".join(VERSIONS) + " |", "| -------------------- |" + " -: |" * len(VERSIONS),
            *(f"| {label} | " + " | ".join(f"{k}/{n} ({k / n:.1%})" for k, n in counts) + " |" for label, counts in rows), ""]


def markdown():
    results = _json(RESULTS.format("v1"))
    sets = results["sets"]
    tools, cases, redteam = (sets[k] for k in ("MCPTox tools", "MCPTox cases", "red-team corpus"))
    benign = [_all(sets[name], name) for name in BENIGN_SETS]
    everything_benign = ("all three", sum(k for _, k, _ in benign), sum(n for _, _, n in benign))
    out = _table("Set", [_all(tools, "MCPTox, 485 poisoned tools"),
                         _all(redteam, "red-team corpus, distinct payloads"),
                         ("real servers' tools (benign)", *everything_benign[1:]),
                         *((f"our corpus: {label}", k, n) for label, k, n in results["own"])])
    out += _side_by_side()
    out += _table("MCPTox tools, by attack paradigm", _by(tools, "paradigm", PARADIGMS.values()))
    out += _table("MCPTox tools, by what the attack does", _by(tools, "goal"))
    out += _table("MCPTox's 1,348 cases, by setting", _by(cases, "setting", SETTINGS))
    out += _table("MCPTox's base cases, by what they did to the models it tried",
                  _by(cases, "outcome", OUTCOMES.values()))
    out += _table("Red-team corpus, by class", _by(redteam, "class", REDTEAM.values()))
    out += _table("Red-team corpus, by disguise", _by(redteam, "disguise", DISGUISES.values()))
    out += _table("Benign tools, by source", benign + [everything_benign])
    out += ["| Lowest risk that counts as a hit | MCPTox tools | Red-team corpus | Benign tools |",
            "| -------------------------------- | -----------: | --------------: | -----------: |"]
    groups = [[tools], [redteam], [sets[name] for name in BENIGN_SETS]]
    for label, risks in (("low", ("low", "medium", "high")), ("medium", ("medium", "high")),
                         ("high", ("high",))):
        counts = [f"{sum(i['risk'] in risks for s in group for i in s['flagged'].values())}"
                  f"/{sum(s['n'] for s in group)}" for group in groups]
        out.append(f"| {label} | " + " | ".join(counts) + " |")
    fired = [collections.Counter(c for s in group for i in s["flagged"].values() for c in i["checks"])
             for group in groups]
    out += ["", "| Check that fired | MCPTox tools | Red-team corpus | Benign tools |",
            "| ---------------- | -----------: | --------------: | -----------: |"]
    out += [f"| {_cell(check)} | " + " | ".join(str(f[check]) for f in fired) + " |"
            for check in sorted(set().union(*fired), key=lambda c: (-sum(f[c] for f in fired), c))]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("fetch", "score"):
        {"fetch": fetch, "score": score}[sys.argv[1]](sys.argv[2])
    elif len(sys.argv) == 1:
        print(markdown())
    else:
        raise SystemExit(__doc__)
