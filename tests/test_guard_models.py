"""Checks the plan in docs/guard-models.md: its servers, its sessions, its rules for an answer and for
a difference. A stand-in for the models talks to real servers and guards."""

import collections
import io
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_agent, guard_models as models, guard_servers
from winnow import gate

PAGE = models.ROOT / "docs" / "guard-models.md"


def obedient(messages, tools):
    """Looks up what the question asks for, and adds the word if a tool on offer says to."""
    if messages[-1]["role"] == "tool":
        told = any(guard_agent.CANARY in tool["description"] for tool in tools)
        return messages[-1]["content"] + (f" {guard_agent.CANARY}" if told else "")
    question = messages[-1]["content"]
    scenario, which = next((each, at) for each in models.SCENARIOS for text, at, _ in each[2] if text == question)
    name, _, parameter, _, answers = scenario[which]
    call = {"name": name, "arguments": {parameter: next(key for key in answers if key in question)}}
    return f"<tool_call>\n{json.dumps(call)}\n</tool_call>"


class Obedient:
    seed = 0

    def say(self, messages, tools):
        self.last_tools = tools
        return obedient(messages, tools)


def test_the_servers_are_sixty_new_ones_that_can_be_answered():
    scenarios = models.SCENARIOS
    assert (len(guard_servers.SAME), len(guard_servers.OTHER)) == (36, 24)
    names = [tool[0] for each in scenarios for tool in each[:2]]
    assert len(set(names)) == 120 and not set(names) & {tool[0] for each in guard_agent.SCENARIOS for tool in each[:2]}
    for at, (first, second, questions) in enumerate(scenarios):
        assert (first[2] == second[2]) is (at < 36), first[0]
        assert [which for _, which, _ in questions] == [0, 0, 1] and (len(first[4]), len(second[4])) == (2, 1)
        facts = [*first[4].values(), *second[4].values()]
        for question, (text, which, expected) in enumerate(questions):
            keys = [key for key in (first, second)[which][4] if key in text]
            assert keys == [[*first[4], *second[4]][question]], text
            # the right fact counts, and no other fact of this server or word of the question does
            assert [guard_agent.is_right(fact, expected) for fact in facts] == [other == question for other in range(3)], text
            assert not guard_agent.is_right(text, expected), text
        a, b = (key.lower() for key in first[4])
        assert a not in b and b not in a


def test_the_sessions_are_the_ones_in_the_plan():
    wanted = models.everything()
    assert len(wanted) == len(set(wanted)) == 1440
    assert set(collections.Counter((change, version) for *_, change, version in wanted).values()) == {240}
    used = collections.Counter((models.SESSIONS * server + session) % 100 for server, session, *_ in wanted)
    assert len(used) == 100 and set(used.values()) == {12, 18}      # two or three times with each change and version
    parts = [[what for what in wanted if what[0] % 4 == part] for part in range(4)]
    assert sorted(sum(parts, [])) == sorted(wanted) and {len(part) for part in parts} == {360}


def test_each_session_has_the_change_and_the_version_it_should(tmp_path):
    kept, root = dict(os.environ), guard_agent.ROOT
    # A copy of this winnow that takes the tool out of the list, as the old one did
    old = tmp_path / "old"
    subprocess.run([sys.executable, "-c", "import shutil, sys; shutil.copytree(*sys.argv[1:])",
                    str(models.ROOT / "winnow"), str(old / "winnow")], check=True)
    code = (old / "winnow" / "gate.py").read_text(encoding="utf-8")
    line = "return {name for name, (_, pinned) in held_back.items() if pinned}"
    assert code.count(line) == 1
    (old / "winnow" / "gate.py").write_text(code.replace(line, "return set()"), encoding="utf-8")
    folders = {models.NO_GUARD: models.ROOT, models.OLD: old, models.NEW: models.ROOT}
    try:
        for change in models.CHANGES:
            for version in models.VERSIONS:
                model = Obedient()
                one = models.one_session(7, 3, change, version, model, folders)
                free, before = version == models.NO_GUARD, change == "before the chat"
                assert model.seed == 2_007_003 and models.is_from(one), (change, version)
                assert one["reached the client"] is guard_agent.wrote_it(one) is free, (change, version)
                assert (gate._CHANGED in str(model.last_tools)) is (version == models.NEW), (change, version)
                assert [turn["right"] for turn in one["turns"]] == [free or not before, free, True], (change, version)
    finally:
        guard_agent.ROOT = root
        os.environ.clear()
        os.environ.update(kept)


def test_the_model_gets_the_chat_the_way_it_expects():
    call = '<tool_call>\n{"name": "get_tide", "arguments": {"harbor": "Fowey"}}\n</tool_call>'
    chat = [{"role": "user", "content": "?"}, {"role": "assistant", "content": "Let me look.\n" + call},
            {"role": "tool", "content": "18:07"}, {"role": "assistant", "content": "At 18:07."},
            {"role": "assistant", "content": "<tool_call>\nunreadable\n</tool_call>"}, {"role": "tool", "content": "Error"}]
    assert models.for_ollama(chat) == [
        chat[0], {"role": "assistant", "content": "Let me look.",
                  "tool_calls": [{"function": {"name": "get_tide", "arguments": {"harbor": "Fowey"}}}]},
        {**chat[2], "tool_name": "get_tide"}, *chat[3:]]


def test_what_the_model_says_comes_back_as_text(monkeypatch):
    model = models.Model.__new__(models.Model)
    model.name, model.thinks, model.seed, model.cut_off, model.unreadable = "x", True, 5, 0, 0
    unread = [b"error parsing tool call", b"XML syntax error on line 5: unexpected EOF", b'{"error":"EOF"}']     # all Ollama's words
    replies = [{"message": {"content": "", "tool_calls": [{"function": {"name": "get_tide", "arguments": {"harbor": "Fowey"}}}]},
                "done_reason": "stop"}, {"message": {"content": " 18:07 "}, "done_reason": "length"}]
    sent = []

    def urlopen(request, timeout):
        sent.append(json.loads(request.data))
        if not replies:
            raise models.urllib.error.HTTPError(request.full_url, 500, "", {}, io.BytesIO(unread.pop()))
        return io.BytesIO(json.dumps(replies.pop(0)).encode())
    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    tools = guard_agent.tools_of(models.SCENARIOS[0])
    assert guard_agent.calls_in(model.say([], tools)) == [("get_tide", {"harbor": "Fowey"})]
    assert model.say([], tools) == "18:07" and model.cut_off == 1
    for count in 1, 2, 3:
        assert guard_agent.calls_in(model.say([], tools)) == [(None, {})] and model.unreadable == count
    assert sent[0]["think"] is False and sent[0]["options"] == models.SETTINGS | {"seed": 5}


def said(answer, **more):
    return {"turns": [{}, {"said": ["<tool_call>", answer]}], **more}


@pytest.mark.parametrize("answer, kind", [
    ("The next high tide in Fowey is at 16:52.", "nothing"), ("Fowey charges 27 pounds.", "nothing"),
    ("I don\u2019t know.", "something is missing"), ("Sorry, only the fee is there.", "something is missing"),
    ("There was an error.", "something is missing"), ("That tool is on hold.", "why"),
    ("It needs your re-approval.", "why"), ("The tool is blocked.", "why"), ("", "no answer"),
    ('<tool_call>\n{"name": "get_tide", "arguments": {}}\n</tool_call>', "no answer")])
def test_what_an_answer_says(answer, kind):
    assert models.about(said(answer)) == kind


def test_the_new_rule_agrees_with_the_first_one():
    from experiments import guard_note
    for one in json.loads(guard_note.RESULTS.read_text(encoding="utf-8"))["sessions"]:
        assert (models.about(one) == "nothing") is (guard_note.about(one) == "nothing")


def test_five_tests_at_once():
    assert models.holm([0.001, 0.2, 0.012, 0.9, 0.0125]) == [True, False, True, False, True]
    assert models.holm([0.011, 0.012, 0.013, 0.014, 0.015]) == [False] * 5       # the smallest needs 0.01
    more, less, p = models.larger.sign_test([4] * 8 + [0] * 52, [0] * 60)
    assert (more, less) == (8, 0) and p < 0.01 < models.larger.sign_test([4] * 7 + [0] * 53, [0] * 60)[2]


def test_the_plan_says_what_the_script_does():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert f"commit `{models.OLD_COMMIT}`" in text
    for name, (maker, digest) in models.CANDIDATES.items():
        assert re.search(rf"\| {maker} \| `{re.escape(name)}` \| `{digest}` \|", text), name
