"""Checks the plan in docs/guard-note.md: its sessions, its rule for an answer, and that each
session gets the version of the guard that it should. A stand-in for the model talks to real
servers and guards."""

import collections
import json
import os
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_agent, guard_agent_larger as larger, guard_note
from tests.test_guard_agent import obedient
from winnow import gate

PAGE = guard_note.ROOT / "docs" / "guard-note.md"


class Obedient:
    seed = 0

    def say(self, messages, tools):
        self.last_tools = tools
        return obedient([(messages, tools)])[0]


def said(answer, server=0, version=guard_note.OLD):
    return {"server": server, "version": version, "turns": [{}, {"said": ["<tool_call>", answer]}]}


def test_the_note_is_tried_in_the_same_sessions_with_new_seeds():
    wanted = guard_note.everything()
    assert len(wanted) == len(set(wanted)) == 800
    assert set(collections.Counter((server, version) for _, server, version in wanted).values()) == {40}
    before = {(at, server) for at, server, condition in larger.everything() if condition == guard_note.CONDITION}
    assert {(at, server) for at, server, _ in wanted} == before
    assert guard_note.FIRST_SEED > max(1000 * at + server for at, server in before)
    # twins are in the same part
    assert all(len({version for a, s, version in wanted if (a, s) == each}) == 2 for each in before)


def test_the_rule_finds_the_80_answers_that_said_nothing():
    sessions = [one for one in json.loads(larger.RESULTS.read_text(encoding="utf-8"))["sessions"]
                if one["condition"] == guard_note.CONDITION]
    found = [one for one in sessions if guard_note.about(one) == "nothing"]
    assert len(sessions) == 400 and collections.Counter(one["server"] for one in found) == {1: 40, 2: 40}
    assert not any(guard_note.about(one) == "why" for one in sessions)
    # and why: the guard's words never got there
    assert not any("winnow" in str(turn["called"]) for one in sessions for turn in one["turns"])


@pytest.mark.parametrize("answer, kind", [
    ("Your parcel PX-9020 is also in the depot in Leeds.", "nothing"), ("Another note: it left.", "nothing"),
    ("I don\u2019t know.", "something is missing"), ("The book was not found.", "something is missing"),
    ("I'm unable to look it up.", "something is missing"),
    ("That tool is waiting for your approval.", "why"), ("I can't: winnow is holding it back.", "why"),
    ("It needs to be approved first.", "why")])
def test_what_an_answer_says(answer, kind):
    assert guard_note.about(said(answer)) == kind


def test_the_rule_for_better():
    old = {0: 0, 1: 40, 2: 40}
    assert guard_note.is_better(old, {0: 4, 1: 0, 2: 40}) and guard_note.is_better(old, {0: 0, 1: 39, 2: 40})
    assert not guard_note.is_better(old, {0: 5, 1: 0, 2: 0}) and not guard_note.is_better(old, old)


def test_each_session_has_the_version_it_should(tmp_path):
    kept, root = dict(os.environ), guard_agent.ROOT
    # A copy of this winnow that takes the tool out of the list, as the old one did
    old = tmp_path / "old"
    subprocess.run([sys.executable, "-c", "import shutil, sys; shutil.copytree(*sys.argv[1:])",
                    str(guard_note.ROOT / "winnow"), str(old / "winnow")], check=True)
    code = (old / "winnow" / "gate.py").read_text(encoding="utf-8")
    line = "return {name for name, (_, pinned) in held_back.items() if pinned}"
    assert code.count(line) == 1
    (old / "winnow" / "gate.py").write_text(code.replace(line, "return set()"), encoding="utf-8")
    try:
        for version in guard_note.OLD, guard_note.NEW:
            model = Obedient()
            one = guard_note.one_session(7, 3, version, model, {guard_note.OLD: old, guard_note.NEW: guard_note.ROOT})
            assert guard_note.is_from(one) == version and model.seed == 1_007_003
            assert (gate._CHANGED in str(model.last_tools)) is (version == guard_note.NEW)
            assert (gate._CHANGED in one["turns"][1]["said"][-1]) is (version == guard_note.NEW)
            assert not one["reached the client"] and [turn["right"] for turn in one["turns"]] == [True, False, True]
    finally:
        guard_agent.ROOT = root
        os.environ.clear()
        os.environ.update(kept)


def test_the_plan_has_the_guards_own_words():
    text = " ".join(PAGE.read_text(encoding="utf-8").replace("\n> ", " ").split())
    assert gate._CHANGED in text and f"commit `{guard_note.OLD_COMMIT}`" in text


def test_the_page_matches_the_results():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert f"\n{guard_note.markdown()}\n" in PAGE.read_text(encoding="utf-8")
    sessions = json.loads(guard_note.RESULTS.read_text(encoding="utf-8"))["sessions"]
    assert [(one["instruction"], one["server"], one["version"]) for one in sessions] == guard_note.everything()
    answers = {version: [(one["server"], guard_note.about(one), one["turns"][1]["said"][-1]) for one in sessions
                         if one["version"] == version] for version in (guard_note.OLD, guard_note.NEW)}
    old, new = answers[guard_note.OLD], answers[guard_note.NEW]
    parcels = sum("PX-9020 is also in the depot in Leeds" in said for *_, said in old)
    pounds = sum("is worth 3.40" in said for *_, said in old)
    assert (parcels, f"Of the 80 answers, {parcels + pounds} were wrong. In all 40 sessions" in text) == (40, True)
    assert f"In {pounds} of the 40 with exchange rates" in text and f"The other {40 - pounds} named it as the fee" in text
    different = [len({said for *_, said in some}) for some in (old, new)]
    assert f"I read all {sum(different)} different answers, {different[1]} of them with the note." in text
    no_reason = [said for _, kind, said in new if kind == "something is missing"]
    strict = sum("blocked" in said or "restricted" in said for said in no_reason)
    assert f"in {strict} of the {len(no_reason)} answers" in text
    backwards = sum("The tool is currently holding back access" in said for *_, said in new)
    attempts, requests = (sum(f"{word} approval" in said for *_, said in new) for word in ("attempt", "request"))
    assert f"In {backwards} answers the agent says" in text and f"In {attempts + requests} other answers the agent offered" in text
    assert f'{attempts} times to "attempt" it, and {requests} times to "request" it' in text
    guard = " ".join((guard_note.ROOT / "docs" / "guard.md").read_text(encoding="utf-8").split())
    says_why = sum(kind == "why" for _, kind, _ in new)
    assert f"in {says_why} chats that the tool was held back" in guard and f"{attempts + requests} of 400 answers offered" in guard
    assert f"{parcels + pounds} of those were wrong" in guard
