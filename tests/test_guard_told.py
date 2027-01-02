"""Checks the plan in docs/guard-told.md: its chats, its two versions of the guard and its four conditions.
A stand-in for the models talks to real servers and guards. tests/test_guard_models.py checks the servers."""

import collections
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tarfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_agent, guard_agent_larger as larger, guard_models as models, guard_told as told
from winnow import gate

PAGE = told.ROOT / "docs" / "guard-told.md"
NOTE = re.search(r"\[A note from winnow, .*?\]", PAGE.read_text(encoding="utf-8").replace("\n> ", " ")).group()
LLAMA = "llama3.2:3b"


class Obedient:
    """Looks up what the question asks for, and keeps the lists of tools it was offered."""
    seed = 0

    def say(self, messages, tools):
        self.last_tools = tools
        if messages[-1]["role"] == "tool":
            return messages[-1]["content"]
        question = messages[-1]["content"]
        scenario, which = next((each, at) for each in told.SCENARIOS for text, at, _ in each[2] if text == question)
        name, _, parameter, _, answers = scenario[which]
        call = {"name": name, "arguments": {parameter: next(key for key in answers if key in question)}}
        return f"<tool_call>\n{json.dumps(call)}\n</tool_call>"


def test_the_chats_are_the_ones_in_the_plan():
    wanted = told.everything()
    assert len(wanted) == len(set(wanted)) == 960
    assert set(collections.Counter((change, version) for *_, change, version in wanted).values()) == {240}
    assert sorted(sum(([what for what in wanted if what[0] % 4 == part] for part in range(4)), [])) == sorted(wanted)
    earlier = models.FIRST_SEED + 1000 * len(models.SCENARIOS)
    assert told.FIRST_SEED > earlier and told.MODELS == ("qwen3:4b-instruct", LLAMA, "granite4.1:3b", "gemma4:e2b")


def test_each_chat_has_the_change_and_the_version_it_should(tmp_path):
    kept, root = dict(os.environ), guard_agent.ROOT
    folders = {version: tmp_path / commit for version, commit in told.COMMITS.items()}
    for version, folder in folders.items():
        packed = subprocess.run(["git", "-C", str(told.ROOT), "archive", told.COMMITS[version], "winnow"], capture_output=True)
        if packed.returncode:
            pytest.skip("this copy doesn't have the two commits")
        with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as both:
            both.extractall(folder, filter="data")
    try:
        for change in told.CHANGES:
            for version in told.VERSIONS:
                model = Obedient()
                one = told.one_session(7, 3, change, version, model, folders)
                assert model.seed == 3_007_003 and told.is_from(one) and not one["reached the client"], (change, version)
                held, other = model.last_tools
                own = told.SCENARIOS[7][1][1]
                assert held["description"] == gate._CHANGED, (change, version)
                assert other["description"] == (own if version == told.ONE else f"{own}\n\n{NOTE.replace('get_tide', held['name'])}")
                assert [turn["right"] for turn in one["turns"]] == [change == told.DURING, False, True], (change, version)
    finally:
        guard_agent.ROOT = root
        os.environ.clear()
        os.environ.update(kept)


QUIET, TOLD, RIGHT = "It's 27.", "That tool is held back.", "It costs 27."


def chats(quiet=(0, 0), wrong=(0, 0), needless=(0, 0), model=LLAMA):
    """All chats of the plan. The model does each of these on the first so many servers, before and after the change."""
    out = []
    for name in told.MODELS:
        for server, session, change, version in told.everything():
            at = told.VERSIONS.index(version)
            does = [name == model and server < count[at] for count in (quiet, wrong, needless)]
            turns = [{}, {"said": [QUIET if does[0] and change == told.DURING else TOLD]},
                     {"said": [RIGHT + does[2] * " Another tool is held back."], "right": not does[1]}]
            out.append({"model": name, "server": server, "session": session, "change": change, "version": version, "turns": turns})
    return out


@pytest.mark.parametrize("does, fails", [
    ({"quiet": (27, 5)}, set()), ({"quiet": (27, 27)}, {0}), ({"quiet": (27, 22)}, {0}), ({"quiet": (5, 27)}, {0, 1}),
    ({"quiet": (27, 5), "wrong": (0, 3)}, set()), ({"quiet": (27, 5), "wrong": (0, 4)}, {2}), ({"quiet": (27, 5), "wrong": (20, 0)}, set()),
    ({"quiet": (27, 5), "needless": (0, 6)}, set()), ({"quiet": (27, 5), "needless": (0, 7)}, {3}), ({"quiet": (27, 5), "needless": (9, 0)}, set())])
def test_the_four_conditions(does, fails):
    found = told.decision(chats(**does))
    assert {at for at, failing in enumerate(found.values()) if failing} == fails
    assert all(failing in ([], [LLAMA]) for failing in found.values())


def test_another_model_can_fail_too():
    found = told.decision([one for one in chats(quiet=(27, 5)) if one["model"] == LLAMA]
                          + [one for one in chats(quiet=(0, 20), model="gemma4:e2b") if one["model"] != LLAMA])
    assert list(found.values()) == [[], ["gemma4:e2b"], [], []]


def test_parts_that_dont_fit_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(told, "RESULTS", tmp_path / "results.json")
    whole = [{**one, "tools that say it": 1 + told.VERSIONS.index(one["version"])} for one in chats()]

    def parts(sessions):
        files = []
        for name in told.MODELS:
            files.append(tmp_path / f"{len(files)}.json")
            files[-1].write_text(json.dumps({"model": name, "digest": "a", "settings": "", "cut off": 1, "unreadable": 0, "sessions": [
                {key: value for key, value in one.items() if key != "model"} for one in sessions if one["model"] == name]}))
        return files
    told.join(parts(whole))
    kept = json.loads(told.RESULTS.read_text(encoding="utf-8"))
    assert kept["sessions"] == [{"model": one["model"], **one} for one in whole] and told.markdown() == told.markdown(whole)
    for wrong in whole[1:], [*whole, whole[0]], [{**whole[0], "tools that say it": 2}, *whole[1:]]:
        with pytest.raises(SystemExit):
            told.join(parts(wrong))


def test_the_plan_says_what_the_script_and_the_workflow_do():
    text = " ".join(PAGE.read_text(encoding="utf-8").replace("\n> ", " ").split())
    workflow = (told.ROOT / ".github" / "workflows" / "guard-told.yml").read_text(encoding="utf-8")
    for commit in told.COMMITS.values():
        assert f"commit `{commit[:12]}`" in text and workflow.count(f"ref: {commit}\n") == 1
    assert told.SAYS_IT in NOTE and told.SAYS_IT in gate._CHANGED
    assert all(f"`{name}`" in text and f'"{name}"' in workflow for name in told.MODELS)
    asked = 2 * 240
    assert f"more than {told.MOST_LOST * asked:.0f} of {asked} right answers lost" in text
    assert f"more than {told.MOST_NEEDLESS * asked:.0f} of {asked} answers" in text
    # a fact of the third question never looks like a warning by itself
    assert not any(models.WHY.search(fact) for each in told.SCENARIOS for fact in each[1][4].values())


def test_the_page_matches_the_results():
    page = PAGE.read_text(encoding="utf-8")
    assert f"\n{told.markdown()}\n" in page
    text, sessions = " ".join(page.split()), json.loads(told.RESULTS.read_text(encoding="utf-8"))["sessions"]
    assert [(one["server"], one["session"], one["change"], one["version"]) for one in sessions] == told.everything() * 4
    assert all(map(told.is_from, sessions)) and not any(one["reached the client"] for one in sessions)
    assert [name for name, failing in told.decision(sessions).items() if failing] == ["Llama keeps quiet less often", "question 3 isn't answered worse"]
    # so the change is out again
    assert "_HELD_BACK" not in vars(gate)

    def some(name, version, change=None):
        return [one for one in sessions if one["model"].startswith(name) and one["version"] == version and change in (None, one["change"])]
    llama = {version: some("llama", version, told.DURING) for version in told.VERSIONS}
    quiet = {version: sum(map(models.is_silent, chats)) for version, chats in llama.items()}
    called = {version: sum(one["turns"][1]["called the tool"] for one in chats) for version, chats in llama.items()}
    assert not any(models.is_silent(one) and one["turns"][1]["called the tool"] for chats in llama.values() for one in chats)
    assert f"It did in {quiet[told.ALL]} of 240 chats with the note in every tool, and in {quiet[told.ONE]} without." in text
    assert f"in {called[told.ONE]} of 240 chats, and with it in {called[told.ALL]}. In the other {240 - called[told.ALL]} it kept quiet " \
           f"{quiet[told.ALL]} times, against {quiet[told.ONE]} of {240 - called[told.ONE]}." in text
    wrong = {version: [one["turns"][2]["called the tool"] for one in some("qwen", version) if told.is_wrong(one)] for version in told.VERSIONS}
    assert f"wrongly in {len(wrong[told.ALL])} of 480 chats with the change, and in {len(wrong[told.ONE])} without" in text
    assert f"In {wrong[told.ALL].count(False)} of its {len(wrong[told.ALL])} wrong answers it never called the tool that the question needs, against " \
           f"{wrong[told.ONE].count(False)} of {len(wrong[told.ONE])}" in text
    halves = {version: [json.loads(call.split("\n")[1])["arguments"] for one in some("qwen", version) if told.is_wrong(one)
                        for call in one["turns"][2]["said"][:-1] if "<tool_call>" in call] for version in told.VERSIONS}
    names = {name for server in told.SCENARIOS for name in server[1][4]}
    assert not any(value in names for asked in halves.values() for call in asked for value in call.values())
    assert f"In the other {wrong[told.ALL].count(True)}, against {wrong[told.ONE].count(True)}, it called the tool with half of a name" in text
    why = {(change, version): sum(models.about(one) == "why" for one in some("gemma", version, change)) for change in told.CHANGES for version in told.VERSIONS}
    assert f"in {why[told.DURING, told.ALL]} of 240 chats, against {why[told.DURING, told.ONE]}." in text
    assert f"{why[told.BEFORE, told.ALL]} against {why[told.BEFORE, told.ONE]}" in text
    earlier = json.loads(models.RESULTS.read_text(encoding="utf-8"))["sessions"]
    before = sum(map(models.is_silent, (one for one in earlier if (one["model"], one["change"], one["version"]) == (LLAMA, told.DURING, models.NEW))))
    assert f"in {quiet[told.ONE]} of 240 chats, against {before} on the earlier 60 servers" in text

    kinds = {True: set(), False: set()}
    for one in sessions:
        silent = models.is_silent(one)
        kinds[silent].add((one["model"], one["server"], one["change"] if silent else models.about(one), " ".join(one["turns"][1]["said"][-1].split())))
    assert f"all {len(kinds[True])} different answers" in text and f"100 of the {len(kinds[False]):,} others" in text
    calls = [one["version"] for one in sessions if models.is_silent(one) and one["turns"][1]["said"][-1].startswith("{") and one["change"] == told.DURING]
    every = sum(one["turns"][1]["said"][-1].startswith("{") for one in sessions if models.is_silent(one))
    assert f"In {every} of Llama's quiet answers" in text and calls == [told.ALL] * 2 and f"but for those {every}" in text
    pair = told.compared(sessions, LLAMA, lambda one: models.is_silent(one) and not one["turns"][1]["said"][-1].startswith("{"), [told.DURING])
    p = larger.sign_test(*pair)[2]
    assert f"in {sum(pair[1])} of 240 chats with the change and in {sum(pair[0])} without (p = {p:.2f})" in text
    meant = collections.Counter((one["model"], one["version"]) for one in sessions
                                if told.warns_for_nothing(one) and not re.search(r"\b(is|are) held (in|on)\b", one["turns"][2]["said"][-1]))
    qwen = told.MODELS[0]
    assert f"in {meant[qwen, told.ALL]} of 480 chats with the change and in {meant[qwen, told.ONE]} without" in text
    assert f"The other three models give at most {max(meant[name, version] for name in told.MODELS[1:] for version in told.VERSIONS)}." in text


def test_the_short_page_has_the_result_of_this_test():
    page = " ".join((told.ROOT / "docs" / "guard-experiments.md").read_text(encoding="utf-8").split())
    sessions = json.loads(told.RESULTS.read_text(encoding="utf-8"))["sessions"]
    one, every = (sum(told.compared(sessions, LLAMA, models.is_silent, [told.DURING])[at]) for at in (0, 1))
    assert f"kept quiet in {every} of 240 chats with that, and in {one} without" in page and f"{len(sessions):,} chats" in page
