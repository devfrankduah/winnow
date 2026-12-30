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
