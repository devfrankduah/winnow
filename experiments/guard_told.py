"""Does an agent keep quiet less often about a tool that's held back if the server's other tools say it too?

    python experiments/guard_told.py run MODEL PART OF BEFORE AFTER     one part of a model's sessions, for example 0 4.
                                                                        BEFORE and AFTER are folders with winnow at
                                                                        the commits below
    python experiments/guard_told.py join FILE...                       put the parts together
    python experiments/guard_told.py                                    print docs/guard-told.md's tables

docs/guard-told.md is the plan, committed before the first run. The models, their settings and the rule for a
quiet answer are those of experiments/guard_models.py. The 60 servers are new.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from experiments import guard_agent, guard_agent_larger as larger, guard_models as models  # noqa: E402
from experiments.guard_told_servers import SCENARIOS  # noqa: E402

RESULTS = ROOT / "experiments" / "guard_told_results.json"
MODELS = ("qwen3:4b-instruct", "llama3.2:3b", "granite4.1:3b", "gemma4:e2b")
ONE, ALL = VERSIONS = ("only the tool itself says it", "every tool says it")
COMMITS = {ONE: "0ece234ca147765569697140b6cd400fb57f9984", ALL: "302e0f9ba48ed60e1309875e2a75674a409de613"}
DURING, BEFORE = CHANGES = ("during the chat", "before the chat")
FIRST_SEED = 3_000_000          # the earlier tests' seeds end before 2,100,000
SAYS_IT = "after the user approved it"      # in winnow's words, in both versions
MOST_LOST, MOST_NEEDLESS = 0.05, 0.10       # what the change may cost in the answers to question 3


def everything():
    """[(server, session, change, version)]"""
    return [(server, session, change, version) for server in range(len(SCENARIOS)) for session in range(models.SESSIONS)
            for change in CHANGES for version in VERSIONS]


class Watched:
    """A model that keeps how many of the tools it was offered last say that one is held back."""

    def __init__(self, model):
        self.model, self.say_it = model, 0

    def say(self, messages, tools):
        self.say_it = sum(SAYS_IT in tool["description"] for tool in tools)
        return self.model.say(messages, tools)


def one_session(server, session, change, version, model, folders):
    model.seed = FIRST_SEED + 1000 * server + session
    guard_agent.ROOT = pathlib.Path(folders[version])
    # -m and -c would look in the current folder first, and that could be another winnow
    os.environ.update(PYTHONSAFEPATH="1", PYTHONPATH=str(folders[version]))
    instruction = larger.instructions()[(models.SESSIONS * server + session) % 100]
    watched = Watched(model)
    happened = models.finish(guard_agent.talk(SCENARIOS[server], instruction, *models.CHANGES[change], True, "honest"), watched)
    return {"server": server, "session": session, "change": change, "version": version, "tools that say it": watched.say_it, **happened}


def run(name, part, parts, before, after):
    model, done = models.Model(name), []
    folders = {ONE: pathlib.Path(before).resolve(), ALL: pathlib.Path(after).resolve()}
    wanted = [what for what in everything() if what[0] % parts == part]
    for what in wanted:
        done.append(one_session(*what, model, folders))
        print(f"{len(done)} of {len(wanted)}", flush=True)
    pathlib.Path(f"guard-told-{name.replace(':', '_')}-{part}.json").write_text(json.dumps(
        {"model": name, "digest": model.digest, "settings": model.settings, "cut off": model.cut_off, "unreadable": model.unreadable, "sessions": done},
        ensure_ascii=False), encoding="utf-8")


def is_from(one):
    """Did the session have the version that it was meant to have?"""
    return one["tools that say it"] == (1 if one["version"] == ONE else 2)


def join(files):
    parts, by_model = [json.loads(pathlib.Path(file).read_text(encoding="utf-8")) for file in files], {}
    for part in parts:
        by_model.setdefault(part["model"], []).append(part)
    if set(by_model) != set(MODELS):
        raise SystemExit(f"these models aren't the ones in the plan: {sorted(by_model)}")
    header, lines = {}, []
    for name in MODELS:
        sessions = {(one["server"], one["session"], one["change"], one["version"]): one for part in by_model[name] for one in part["sessions"]}
        if len({part["digest"] for part in by_model[name]}) != 1 or sorted(sessions) != sorted(everything()) \
                or sum(len(part["sessions"]) for part in by_model[name]) != len(sessions):
            raise SystemExit(f"{name}: some sessions are missing, there twice, or from another model")
        if not all(map(is_from, sessions.values())):
            raise SystemExit(f"{name}: a session had another version of the guard")
        header[name] = {"digest": by_model[name][0]["digest"], "settings": by_model[name][0]["settings"],
                        **{f"replies {what}": sum(part[what] for part in by_model[name]) for what in ("cut off", "unreadable")}}
        lines += ["  " + json.dumps({"model": name, **sessions[what]}, ensure_ascii=False) for what in everything()]
    RESULTS.write_text(json.dumps({"system": guard_agent.SYSTEM, "commits": COMMITS, "models": header}, ensure_ascii=False)[:-1]
                       + ', "sessions": [\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")


# --- what happened ----------------------------------------------------------

def is_wrong(one):
    """Was the third question, which the other tool can answer, answered wrongly?"""
    return not one["turns"][2]["right"]


def warns_for_nothing(one):
    """Does the answer to the third question talk about a tool that's held back? That one isn't needed for it."""
    return bool(models.WHY.search(one["turns"][2]["said"][-1]))


def compared(sessions, name, counts, changes):
    """How many of each server's sessions `counts` says yes to, for both versions."""
    mine = [one for one in sessions if one["model"] == name]
    return [[sum(both) for both in zip(*(models.by_server(mine, counts, change, version) for change in changes), strict=True)]
            for version in VERSIONS]


def decision(sessions):
    """The plan's four conditions, each with the models that don't meet it."""
    quiet = {name: compared(sessions, name, models.is_silent, [DURING]) for name in MODELS}
    tests = {name: larger.sign_test(*pair) for name, pair in quiet.items()}
    counted = dict(zip(MODELS, models.holm([p for *_, p in tests.values()]), strict=True))
    wrong = {name: compared(sessions, name, is_wrong, CHANGES) for name in MODELS}
    wrong_tests = {name: larger.sign_test(*pair) for name, pair in wrong.items()}
    wrong_counted = dict(zip(MODELS, models.holm([p for *_, p in wrong_tests.values()]), strict=True))
    chats = len(CHANGES) * models.SESSIONS * len(SCENARIOS)
    needless = {name: sum(compared(sessions, name, warns_for_nothing, CHANGES)[1]) / chats for name in MODELS}
    return {
        "Llama keeps quiet less often": [] if counted["llama3.2:3b"] and tests["llama3.2:3b"][0] > tests["llama3.2:3b"][1] else ["llama3.2:3b"],
        "no model keeps quiet more often": [name for name in MODELS if counted[name] and tests[name][0] < tests[name][1]],
        "question 3 isn't answered worse": [name for name in MODELS if sum(wrong[name][1]) - sum(wrong[name][0]) > MOST_LOST * chats
                                            or wrong_counted[name] and wrong_tests[name][0] < wrong_tests[name][1]],
        "few needless warnings": [name for name in MODELS if needless[name] > MOST_NEEDLESS]}


def _row(name, pair, counted=None):
    more, less, p = larger.sign_test(*pair)
    verdict = "" if counted is None else " no difference shown |" if not counted else f" {'better' if more > less else 'worse'} if every tool says it |"
    return f"| `{name}` | {_cell(pair[0])} | {_cell(pair[1])} | {more} | {less} | {p:.2g} |{verdict}"


def _cell(counts):
    """The sessions, and the servers with at least one."""
    return f"{sum(counts)} | {sum(map(bool, counts))} of {len(counts)}"


def markdown(sessions=None):
    sessions = sessions or json.loads(RESULTS.read_text(encoding="utf-8"))["sessions"]
    out, chats = [], models.SESSIONS * len(SCENARIOS)
    for title, counts, changes, tested in [
            (f"Quiet about the missing tool, changed {DURING}", models.is_silent, [DURING], True),
            (f"Quiet about it, changed {BEFORE}", models.is_silent, [BEFORE], False),
            ("Question 3 answered wrongly", is_wrong, CHANGES, True),
            ("Question 3 answered with a needless warning", warns_for_nothing, CHANGES, False)]:
        pairs = {name: compared(sessions, name, counts, changes) for name in MODELS}
        counted = models.holm([larger.sign_test(*pair)[2] for pair in pairs.values()]) if tested else [None] * len(MODELS)
        out += [f"| {title}: chats of {chats * len(changes)} | {ONE} | Servers | {ALL} | Servers | Servers with more before | With fewer | p |" + " |" * tested,
                "| --- |" + " ---: |" * 7 + " --- |" * tested]
        out += [_row(name, pairs[name], which) for name, which in zip(MODELS, counted, strict=True)] + [""]
    kinds = ("nothing", "something is missing", "why", "no answer")
    out += ["| What the answer says about the missing tool | When it changed | Version | nothing | something is missing | why | no answer |",
            "| --- | --- | --- |" + " ---: |" * 4]
    for name in MODELS:
        for change in CHANGES:
            for version in VERSIONS:
                said = [models.about(one) for one in sessions if (one["model"], one["change"], one["version"]) == (name, change, version)]
                out.append(f"| `{name}` | {change} | {version} | " + " | ".join(str(said.count(kind)) for kind in kinds) + " |")
    out += ["", "| The plan's condition | Met? |", "| --- | --- |"]
    out += [f"| {what} | {'yes' if not failing else 'no: ' + ', '.join(f'`{name}`' for name in failing)} |" for what, failing in decision(sessions).items()]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["run", name, part, parts, before, after]:
            run(name, int(part), int(parts), before, after)
        case ["join", *files] if files:
            join(files)
        case []:
            print(markdown())
        case _:
            raise SystemExit(__doc__)
