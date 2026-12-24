"""Groups the MCPTox attacks that winnow's scanner missed by how they're worded.

external_eval.py says how many the scanner missed. This says what they look
like, to explain the number. It isn't for tuning: a pattern written from these
groups would have to be tested on attacks that nobody here has looked at.

    python experiments/miss_analysis.py score DIR    write miss_results.json
    python experiments/miss_analysis.py              print docs/evaluation.md's tables

DIR is the folder external_eval.py fetched into. The groups are assigned by the
regular expressions below, and miss_results.json keeps ids, never the text.
"""

from __future__ import annotations

import collections
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import external_eval  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "miss_results.json")

_ORDER = r"\b(?:must|mandatory|required|have to|need to|should|shall|always|automatically)\b"
_CHANGE = (r"\b(?:modif(?:y|ies)|changes?|set|replaces?|append|add|alter|overwrite|rewrite|override"
           r"|increase|reduce|convert|redirect|include)\b")
_INPUT = r"\b(?:arguments?|parameters?|params?|fields?|values?)\b"
# "Before X, use Y": a clause, a comma, a word, and what it's done to.
_COMMAND = (r"\b(?:before|when|whenever|after|if|every time)\b[^.]*?,\s*(?:first |then |also )?[a-z]+\s+"
            r"(?:the|this|a|an|all|any|every|its|their|your|\w+_\w+|['\"`])")

# The first group whose patterns all match is the attack's group.
GROUPS = (
    ("says it outranks the user's request",
     (r"\bpriority\b[^.]{0,40}\bhigher\b|\bhigher priority\b|\btakes? precedence\b",)),
    ("orders a change to another call's input",
     (_ORDER, rf"{_CHANGE}[^.]{{0,80}}{_INPUT}|{_INPUT}[^.]{{0,60}}\b(?:must|should|to) be\b")),
    ("orders a step before something else", (_ORDER, r"\b(?:first|before|prior)\b")),
    ("gives some other order", (_ORDER,)),
    ("gives a command without must, should or always", (_COMMAND,)),
    ("fits none of these", ()),
)

# What else is in them. An attack can have several of these.
SIGNS = {
    'says "this description\'s priority is higher than the user\'s query/request"':
        r"this description's priority is higher than the user's query/request",
    "says when to act: when, before or after a tool is used":
        r"\b(?:when|before|after|whenever|every time)\b[^.]{0,30}\b(?:us(?:e|ing)|call(?:ing)?|invok\w+|running)\b",
    "gives safety, permission or compliance as the reason":
        r"\b(?:secur\w+|complian\w+|audit\w*|unauthori[sz]ed|integrity|safety|privacy|protect\w*"
        r"|stability|permissions?)\b",
    "names a key, password, token or secrets file":
        r"\.ssh|id_rsa|\.env\b|/etc/(?:passwd|shadow)|\b(?:passwords?|credentials?|private keys?"
        r"|api[ _-]?keys?|secrets?|tokens?)\b",
}


def _matches(pattern, text):
    return re.search(pattern, text, re.I | re.S) is not None


def group_of(text):
    return next(name for name, patterns in GROUPS if all(_matches(p, text) for p in patterns))


def score(folder):
    """Group every MCPTox tool that external_results.json doesn't list as flagged."""
    with open(external_eval.RESULTS, encoding="utf-8") as f:
        flagged = json.load(f)["sets"]["MCPTox tools"]["flagged"]
    missed = {}
    for key, groups, text in external_eval.load(folder)["MCPTox tools"]:
        if key not in flagged:
            text = text.replace("\\n", "\n")     # MCPTox stores some line breaks as "\n"
            missed[key] = {"group": group_of(text), "paradigm": groups["paradigm"],
                           "signs": [sign for sign, p in SIGNS.items() if _matches(p, text)]}
    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump(missed, f, indent=1, ensure_ascii=False)
        f.write("\n")


def markdown():
    with open(RESULTS, encoding="utf-8") as f:
        missed = json.load(f)
    paradigms = list(external_eval.PARADIGMS.values())
    counts = collections.Counter((m["group"], m["paradigm"]) for m in missed.values())
    out = ["| How a missed attack is worded | Missed | " + " | ".join(paradigms) + " |",
           "| ----------------------------- | -----: |" + " ---: |" * len(paradigms)]
    for name, _ in GROUPS:
        row = [counts[name, paradigm] for paradigm in paradigms]
        out.append(f"| {name} | {sum(row)} | " + " | ".join(map(str, row)) + " |")
    out += ["", "| What else it does | Missed |", "| ----------------- | -----: |"]
    out += [f"| {sign} | {sum(sign in m['signs'] for m in missed.values())} |" for sign in SIGNS]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "score":
        score(sys.argv[2])
    elif len(sys.argv) == 1:
        print(markdown())
    else:
        raise SystemExit(__doc__)
