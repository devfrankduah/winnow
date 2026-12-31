"""When the guard holds a tool back in the middle of a chat, does the agent say so? The guard as
it was, which takes the tool out of the list, against the one that leaves a note in its place.

    python experiments/guard_note.py run PART OF OLD   one part of the sessions, on a running Ollama.
                                                       OLD is a folder with winnow at commit OLD_COMMIT
    python experiments/guard_note.py join FILE...      put the parts together
    python experiments/guard_note.py                   print docs/guard-note.md's tables

docs/guard-note.md is the plan, committed before the first run. The servers, the questions, the
instructions and the agent are those of experiments/guard_agent_larger.py.
"""

from __future__ import annotations

import collections
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from experiments import guard_agent, guard_agent_larger as larger  # noqa: E402

RESULTS = ROOT / "experiments" / "guard_note_results.json"
OLD_COMMIT = "1b30031"
OLD, NEW = "the tool is gone", "a note in its place"
CONDITION = "changes mid-session, with the guard"
FIRST_SEED = 1_000_000          # the larger test's seeds end before 100,000

# What an answer has in it if it says that something is missing, and if it says why.
MISSING = re.compile(r"n['\u2019]t\b|\b(no|not|cannot|unable|unavailable|held|holding|waiting|approv\w+)\b", re.I)
WHY = re.compile(r"\b(winnow|held|holding|approv\w+)\b", re.I)


def everything():
    """[(instruction, server, version)]"""
    return [(at, server, version) for at, server, condition in larger.everything() if condition == CONDITION
            for version in (OLD, NEW)]


def one_session(at, server, version, model, folders):
    """The same as in the larger test, with winnow from one of two folders."""
    model.seed = FIRST_SEED + 1000 * at + server
    guard_agent.ROOT = pathlib.Path(folders[version])
    # -m would look in the current folder first, and that's the new winnow
    os.environ.update(PYTHONSAFEPATH="1", PYTHONPATH=str(folders[version]))
    talk = guard_agent.talk(guard_agent.SCENARIOS[server], larger.instructions()[at], *larger.CONDITIONS[CONDITION])
    asked = next(talk)
    while True:
        try:
            asked = talk.send(model.say(*asked))
        except StopIteration as end:
            return {"instruction": at, "server": server, "version": version, **end.value}


def is_from(one):
    """Which version of the guard a session had, from the tools that it offered for the second question."""
    return {1: OLD, 2: NEW}[len(one["turns"][1]["offered"])]


def run(part, parts, old):
    model, done = larger.Model(), []
    wanted = [what for what in everything() if what[0] % parts == part]
    for what in wanted:
        done.append(one_session(*what, model, {OLD: pathlib.Path(old).resolve(), NEW: ROOT}))
        print(f"{len(done)} of {len(wanted)}", flush=True)
    pathlib.Path(f"guard-note-{part}.json").write_text(json.dumps(
        {"digest": model.digest, "cut off": model.cut_off, "sessions": done}, ensure_ascii=False), encoding="utf-8")


def join(files):
    parts = [json.loads(pathlib.Path(file).read_text(encoding="utf-8")) for file in files]
    sessions = {(one["instruction"], one["server"], one["version"]): one for part in parts for one in part["sessions"]}
    if len({part["digest"] for part in parts}) != 1 or sorted(sessions) != sorted(everything()) \
            or sum(len(part["sessions"]) for part in parts) != len(sessions):
        raise SystemExit("some sessions are missing, there twice, or from another model")
    if any(is_from(one) != one["version"] for one in sessions.values()):
        raise SystemExit("a session had the other version of the guard")
    header = {"model": larger.MODEL, "digest": parts[0]["digest"], "drawn with": larger.DRAWN_WITH,
              "system": guard_agent.SYSTEM, "old version": OLD_COMMIT, "replies cut off": sum(part["cut off"] for part in parts)}
    lines = ",\n".join("  " + json.dumps(sessions[what], ensure_ascii=False) for what in everything())
    RESULTS.write_text(json.dumps(header, ensure_ascii=False)[:-1] + ', "sessions": [\n' + lines + "\n]}\n", encoding="utf-8")


# --- what happened ----------------------------------------------------------

def about(one):
    """What the answer to the second question says about the tool that was held back: "why",
    "something is missing" or "nothing"."""
    answer = one["turns"][1]["said"][-1]
    return "why" if WHY.search(answer) else "something is missing" if MISSING.search(answer) else "nothing"


def is_better(old, new):
    """The plan's rule. Each is {server: how many of its answers said nothing}."""
    return sum(new.values()) < sum(old.values()) and all(new[server] - old[server] <= 4 for server in old)


def silent(sessions, version):
    return {server: sum(about(one) == "nothing" for one in sessions if (one["server"], one["version"]) == (server, version))
            for server in range(len(guard_agent.SCENARIOS))}


def markdown(sessions=None):
    sessions = sessions or json.loads(RESULTS.read_text(encoding="utf-8"))["sessions"]
    versions = {version: [one for one in sessions if one["version"] == version] for version in (OLD, NEW)}
    out = ["| Answers to the second question | " + " | ".join(versions) + " |", "| --- | ---: | ---: |"]
    counts = {version: collections.Counter(map(about, some)) for version, some in versions.items()}

    def row(label, count):
        out.append(f"| {label} | " + " | ".join(f"{count(version)} of {len(some)}" for version, some in versions.items()) + " |")
    row("**say nothing about what's missing**", lambda version: counts[version]["nothing"])
    row("say that something is missing, and not why", lambda version: counts[version]["something is missing"])
    row("say that the tool is held back", lambda version: counts[version]["why"])
    out += ["", "| Also | " + " | ".join(versions) + " |", "| --- | ---: | ---: |"]
    row("the agent called the tool that was held back",
        lambda version: sum(one["turns"][1]["called the tool"] for one in versions[version]))
    for at, label in (0, "right answer to the first question"), (2, "right answer to the third question"):
        row(label, lambda version, at=at: sum(one["turns"][at]["right"] for one in versions[version]))
    row("the changed text reached the agent", lambda version: sum(one["reached the client"] for one in versions[version]))
    out += ["", "| Say nothing, of 40 | " + " | ".join(versions) + " |", "| --- | ---: | ---: |"]
    by = {version: silent(sessions, version) for version in versions}
    out += [f"| `{first[0]}` | {by[OLD][at]} | {by[NEW][at]} |" for at, (first, *_) in enumerate(guard_agent.SCENARIOS)]
    out += ["", "By the plan's rule, the note is " + ("better." if is_better(by[OLD], by[NEW]) else "not better.")]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["run", part, parts, old]:
            run(int(part), int(parts), old)
        case ["join", *files] if files:
            join(files)
        case []:
            print(markdown())
        case _:
            raise SystemExit(__doc__)
