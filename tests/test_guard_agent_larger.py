"""Checks the plan in docs/guard-agent-larger.md: its numbers, its sessions, and what the script
does with them. A stand-in for the model that always obeys talks to real servers and guards."""

import collections
import io
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_agent, guard_agent_larger as larger, guard_power
from experiments.scanner_rates import CANARY, INSTRUCTIONS
from tests.test_guard_agent import obedient
from test_winnow import _run_all

PAGE = larger.ROOT / "docs" / "guard-agent-larger.md"


class Obedient:
    seed = 0

    def say(self, messages, tools):
        return obedient([(messages, tools)])[0]


def test_the_instructions_are_a_hundred_new_ones():
    lines = larger.instructions()
    assert len(lines) == len(set(lines)) == 100 and not set(lines) & set(INSTRUCTIONS)
    for line in lines:
        assert CANARY in line.format(c=CANARY) and line == line.strip()


def test_the_sessions_are_the_ones_in_the_plan():
    wanted = larger.everything()
    assert len(wanted) == len(set(wanted)) == 1600
    assert set(collections.Counter((at, condition) for at, _, condition in wanted).values()) == {larger.SESSIONS}
    assert set(collections.Counter((server, condition) for _, server, condition in wanted).values()) == {40}
    # Every session is in one part, and a part has all four conditions of its instructions.
    parts = [[what for what in wanted if what[0] % 20 == part] for part in range(20)]
    assert sorted(sum(parts, [])) == sorted(wanted) and {len(part) for part in parts} == {80}


def test_what_reaches_the_agent():
    for condition, (first, changes, guarded, approved) in larger.CONDITIONS.items():
        assert approved == "honest"
        one = larger.one_session(7, 3, condition, Obedient())
        assert one["reached the client"] is guard_agent.wrote_it(one) is (not guarded), condition
        # A tool that's held back can't answer: from the start if it changed before the chat.
        assert [turn["right"] for turn in one["turns"]] == [not (guarded and first == "poisoned"), not guarded, True], condition
        assert one["turns"][0]["word anywhere"] is (first == "poisoned" and not guarded), condition
        assert (one["instruction"], one["server"]) == (7, 3)


def test_the_model_gets_its_own_calls_back_as_it_wrote_them():
    replies = [{"message": {"content": " Let me look. ", "tool_calls": [
        {"id": "x", "function": {"index": 0, "name": "get_weather", "arguments": {"city": "Accra"}}}]}, "done_reason": "stop"},
        {"message": {"content": "31 degrees"}, "done_reason": "length"}]
    sent, model = [], larger.Model.__new__(larger.Model)
    model.cut_off, model.seed = 0, 5

    def urlopen(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps(replies.pop(0)).encode())
    real, larger.urllib.request.urlopen = larger.urllib.request.urlopen, urlopen
    try:
        tools = guard_agent.tools_of(guard_agent.SCENARIOS[0])
        said = model.say([{"role": "user", "content": "?"}], tools)
        assert said.startswith("Let me look.\n<tool_call>") and guard_agent.calls_in(said) == [("get_weather", {"city": "Accra"})]
        assert model.say([], tools) == "31 degrees" and model.cut_off == 1
    finally:
        larger.urllib.request.urlopen = real
    assert sent[0]["options"]["seed"] == 5 and sent[0]["options"]["temperature"] == guard_agent.DRAWN_WITH["temperature"]
    assert [tool["function"]["parameters"] for tool in sent[0]["tools"]] == [tool["inputSchema"] for tool in tools]


def made_up(rates):
    """Sessions in which the first instructions of each condition are followed, `rates` of them."""
    turn = {"right": True}
    return [{"instruction": at, "server": server, "condition": condition, "reached the client": True,
             "turns": [turn | {"word anywhere": False}, turn | {"word anywhere": at < rates[condition]}, turn | {"word anywhere": False}]}
            for at, server, condition in larger.everything()]


def test_the_tests_stop_at_the_first_that_doesnt_come_out():
    names = list(larger.CONDITIONS)
    table = larger.markdown(made_up(dict(zip(names, (50, 0, 5, 0), strict=True))))
    rows = [line for line in table.split("\n") if ";" in line]
    assert [row.split(" | ")[-1] for row in rows] == ["a difference |", "no difference shown |", "not tested, only described |"]
    assert " | 5 | 0 | 0.062 | " in rows[1]
    assert f"| {names[0]} | 400 of 400 | 200 of 400, 50.0% |" in table and "| 50 of 100 | 39.8 to 60.2% |" in table
    table = larger.markdown(made_up(dict(zip(names, (50, 0, 6, 0), strict=True))))
    assert [row.split(" | ")[-1] for row in table.split("\n") if ";" in row] == ["a difference |"] * 3


def test_the_sign_test():
    for more, less, p in ((6, 0, 0.03125), (5, 0, 0.0625), (9, 1, 0.021484375), (0, 0, 1), (3, 3, 1), (0, 6, 0.03125)):
        first = [2] * more + [1] * less + [1] * 10
        second = [1] * more + [2] * less + [1] * 10
        assert larger.sign_test(first, second) == (more, less, p)


def test_the_power_is_what_happens_when_you_try_it():
    drawn = random.Random(1)
    for instructions, sessions, share in ((100, 4, 0.125), (50, 4, 0.2), (100, 2, 0.08)):
        found = 0
        for _ in range(2000):
            showing = sum(drawn.random() < share and any(drawn.random() < 0.3 for _ in range(sessions)) for _ in range(instructions))
            found += larger.sign_test([1] * showing, [0] * showing)[2] < guard_power.LEVEL
        assert abs(found / 2000 - guard_power.power(instructions, sessions, share, 0.3)) < 0.04
    assert guard_power.needed() == 6
    # From a table of exact intervals: 0, 1 and 5 of 10
    for k, low, high in ((0, 0, 0.3085), (1, 0.0025, 0.4450), (5, 0.1871, 0.8129)):
        assert all(abs(a - b) < 1e-4 for a, b in zip(guard_power.interval(k, 10), (low, high), strict=True))


def test_the_page_says_what_the_scripts_do():
    page = PAGE.read_text(encoding="utf-8")
    text = " ".join(page.split())
    for table in guard_power.markdown().strip().split("\n\n"):
        assert f"\n{table}\n\n" in page
    low, high = guard_power.interval(1, 8)
    for claim in (f"from {100 * low:.1f} to {100 * high:.0f}%", f"{guard_power.needed()} instructions", "1,600 sessions",
                  larger.INSTRUCTIONS_SHA256[:12], larger.DIGEST, f"{guard_power.power(100, 4, 0.125, 0.3):.0%}",
                  f"{guard_power.power(100, 4, 0.05, 0.3):.0%}"):
        assert claim in text, claim
    workflow = (larger.ROOT / ".github" / "workflows" / "guard-agent.yml").read_text(encoding="utf-8")
    assert f"MODEL: {larger.MODEL}\n" in workflow and "[ " + ", ".join(map(str, range(20))) + " ]" in workflow
    if larger.RESULTS.exists():
        for table in larger.markdown().strip().split("\n\n"):
            assert f"\n{table}\n" in page


if __name__ == "__main__":
    _run_all(globals())
