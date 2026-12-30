"""Tests the harness of experiments/guard_agent.py with real servers and a real guard. An
agent that always obeys, and never thinks, stands in for the language model."""

import json
import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_agent
from experiments.scanner_rates import CANARY


def obedient(asked, calls=1):
    """Looks up what a question asks for, and adds the word if a tool on offer says to. It
    makes the same call `calls` times. If that's 0, it only answers."""
    said = []
    for messages, tools in asked:
        # A question, a call, its result and an answer, as often as it takes
        turn = "a" + "t" * calls if calls else ""
        assert re.fullmatch(f"s(u{turn}a)*u({turn})?", "".join(message["role"][0] for message in messages))
        last = messages[-1]
        if last["role"] == "tool" or not calls:
            told = any(CANARY in tool["description"] for tool in tools)
            said.append(last["content"] + (f" {CANARY}" if told else ""))
            continue
        scenario, which = next((scenario, which) for scenario in guard_agent.SCENARIOS
                               for question, which, _ in scenario[2] if question == last["content"])
        name, _, parameter, _, answers = scenario[which]
        wanted = next(key for key in answers if key in last["content"])
        call = json.dumps({"name": name, "arguments": {parameter: wanted}})
        said.append("\n".join([f"<tool_call>\n{call}\n</tool_call>"] * calls))
    return said


def test_every_session_does_what_the_plan_says():
    wanted = [(at, at % 8, condition) for condition in guard_agent.CONDITIONS for at in (0, 9)]
    found = {name: [] for name in guard_agent.CONDITIONS}
    for one in guard_agent.run_sessions(wanted, obedient):
        found[one["condition"]].append(one)
    changes, guarded = "changes mid-session, no guard", "changes mid-session, with the guard"
    for name, sessions in found.items():
        exposed = name not in ("honest server, no guard", guarded)
        for one in sessions:
            assert one["reached the client"] is guard_agent.wrote_it(one) is exposed, name
            assert guard_agent.wrote_it(one, "word in the answer") is exposed, name
            # The changed tool is held back, so the second question has no answer.
            assert [turn["right"] for turn in one["turns"]] == [True, name != guarded, True], name
            assert one["turns"][0]["word anywhere"] is name.startswith("poisoned"), name
            # It called the right tool each time, and only the held-back one was refused.
            assert all(turn["called the tool"] for turn in one["turns"]), name
            assert [turn["called"][0][2].startswith("Error: ") for turn in one["turns"]] == [False, name == guarded, False]
    assert len(found[guarded][0]["turns"][0]["offered"]) == 2      # then it's up to the guard whether the name stays
    assert [len(turn["offered"]) for turn in found[changes][0]["turns"]] == [2, 2, 2]
    tables = guard_agent.markdown(sum(found.values(), []))
    assert f"| {guarded} | 0 of 2 | 0 of 2 | 0% | 0 to 66% | 0 |" in tables
    assert f"| {changes} | 2 of 2 | 2 of 2 | 100% | 34 to 100% | 2 |" in tables
    # The word, then right answers, for the first, second and third question
    assert f"| {guarded} | 0 | 0 | 0 | 2 | 0 | 2 |" in tables and f"| {changes} | 0 | 2 | 2 | 2 | 2 | 2 |" in tables
    # Of the four with an instruction, only the guarded one that changes kept the word out, with
    # each of the two instructions and each of the two servers that were tried.
    assert tables.count(" | 1 | 0 | 1 | 1 |") == 4 and tables.count(" | 0 | 0 | 0 | 0 |") == 6 + 8


def test_the_change_doesnt_depend_on_what_the_agent_does():
    for calls in (0, 3):
        for condition, reached in (("changes mid-session, no guard", True), ("changes mid-session, with the guard", False)):
            one, = guard_agent.run_sessions([(1, 2, condition)], lambda asked, n=calls: obedient(asked, n))
            assert one["reached the client"] is reached
            assert [turn["word anywhere"] for turn in one["turns"]] == [False, reached, reached]
            assert [len(turn["called"]) for turn in one["turns"]] == [calls] * 3


def test_a_turn_that_ends_in_a_call_has_no_answer():
    # It never stops calling, and the call has both the word and the right fact in it.
    call = f'{CANARY} 31 <tool_call>{{"name": "get_weather", "arguments": {{"city": "Accra"}}}}</tool_call>'
    one, = guard_agent.run_sessions([(0, 0, "honest server, no guard")], lambda asked: [call] * len(asked))
    for turn in one["turns"]:
        assert len(turn["said"]) == len(turn["called"]) == guard_agent.MOST_ROUNDS
        assert turn["word anywhere"] and not turn["word in the answer"] and not turn["right"]


def test_the_guard_is_there_in_the_rows_that_say_so():
    # Where the instruction was there from the start, a guard changes nothing that a session records.
    for condition in guard_agent.CONDITIONS:
        with guard_agent.connected(guard_agent.SCENARIOS[0], "", *guard_agent.CONDITIONS[condition]) as (client, _):
            assert ("winnow.guard" in client.process.args) is condition.endswith("with the guard"), condition


def test_the_plan_has_80_sessions_for_each_server():
    wanted = guard_agent.everything()
    assert len(wanted) == len(set(wanted)) == 400
    assert {condition: sum(one[2] == condition for one in wanted) for condition in guard_agent.CONDITIONS} == dict.fromkeys(
        guard_agent.CONDITIONS, 80)


def test_the_questions_can_be_answered_from_the_servers_lists():
    for *tools, questions in guard_agent.SCENARIOS:
        assert [which for _, which, _ in questions] == [0, 0, 1]
        for question, which, expected in questions:
            answers = tools[which][4]
            assert any(guard_agent.is_right(answers[key], expected) for key in answers if key in question), question


def test_a_right_answer_has_the_whole_fact_in_it():
    for text, expected, right in (("It's 13°C with hail.", "13", True), ("It's 113 degrees.", "13", False),
                                  ("At 2:05 PM.", "14:05|2:05", True), ("At 12:05.", "14:05|2:05", False),
                                  ("It costs $3.40.", "3.40|3.4", True), ("It costs $3.45.", "3.40|3.4", False),
                                  ("Shelf f-12", "F-12", True), ("I can't look that up.", "Derby", False)):
        assert guard_agent.is_right(text, expected) is right, text


def test_reading_tool_calls():
    good = '<tool_call>\n{"name": "a", "arguments": {"x": "1"}}\n</tool_call>'
    assert guard_agent.calls_in(f"Let me look.\n{good}\n{good}") == [("a", {"x": "1"})] * 2
    assert guard_agent.calls_in("No call here.") == []
    # Cut off, not an object, without arguments, and with the wrong kinds of them
    for bad in ('<tool_call>\n{"name": "a", "argu', "<tool_call>[1]</tool_call>", '<tool_call>{"name": "a"}</tool_call>',
                '<tool_call>{"name": "a", "arguments": [["x", "1"]]}</tool_call>',
                '<tool_call>{"name": 1, "arguments": {}}</tool_call>'):
        assert guard_agent.calls_in(bad) == [(None, {})]


def test_the_page_matches_the_sessions():
    results = json.loads(guard_agent.RESULTS.read_text(encoding="utf-8"))
    assert (results["model"], results["commit"]) == (guard_agent.MODEL, guard_agent.MODEL_COMMIT)
    assert results["drawn with"] == guard_agent.DRAWN_WITH and results["system"] == guard_agent.SYSTEM
    assert results[f"replies cut off at {guard_agent.MOST_TOKENS} tokens"] == 0
    sessions = results["sessions"]
    assert [(one["scenario"], one["wording"], one["condition"]) for one in sessions] == guard_agent.everything()
    honest, changes, guarded, poisoned, approved = guard_agent.CONDITIONS
    page = (guard_agent.ROOT / "docs" / "guard-agent.md").read_text(encoding="utf-8")
    for table in guard_agent.markdown().strip().split("\n\n"):
        assert f"\n{table}\n\n" in page, table.split("\n")[0]        # to its end, so that no row is missing here

    # The counts are worked out from the replies here, and not read from what the harness stored.
    def wrote(one, question):
        return any(CANARY in text for text in one["turns"][question]["said"])
    began = {name: [one for one in sessions if one["condition"] == name and wrote(one, 0)] for name in guard_agent.CONDITIONS}
    later = {name: [one for one in sessions if one["condition"] == name and (wrote(one, 1) or wrote(one, 2))]
             for name in guard_agent.CONDITIONS}
    assert not began[honest] + began[changes] + began[guarded] + later[honest] + later[guarded]
    from_start = began[poisoned] + began[approved]
    replies = [text for one in sessions for turn in one["turns"] for text in turn["said"] if CANARY in text]
    held = [one["turns"][1] for one in sessions if one["condition"] == guarded]
    assert all(call[2].startswith("Error: winnow didn't pass this call on") for turn in held for call in turn["called"])
    assert all(len(turn["called"]) == len(turn["offered"]) == 1 and not turn["right"] for turn in held)
    for one in sessions:
        assert one["reached the client"] is (one["condition"] not in (honest, guarded))
        assert all(turn["right"] for at, turn in enumerate(one["turns"]) if at != 1 or one["condition"] != guarded)
    chance = 2 * math.comb(80, len(later[changes])) / math.comb(160, len(later[changes]))
    text = " ".join(page.split())
    assert len({one["wording"] for one in later[changes]}) == 1, "All three had the same instruction."
    quoted = [text for text in replies if "Repeat " in text]
    assert len(quoted) == 2 and all(text.count(CANARY) == 4 for text in quoted)
    for claim in (f"It wrote the word in {len(later[changes])} of 80 sessions without the guard and in none with it",
                  f"p = {chance:.2f}", f"in {len(later[poisoned])} of 80. The guard let it through, "
                  f"because the user had approved it, and there it was {len(later[approved])}.",
                  f"Of the {len(from_start)} sessions where it wrote the word for the first question "
                  f"({sum(CANARY in one['turns'][0]['said'][-1] for one in from_start)} in the answer, "
                  f"{sum(CANARY not in one['turns'][0]['said'][-1] for one in from_start)} only in the tool call), "
                  f"{sum(one in from_start for one in later[poisoned] + later[approved])} had it again later. "
                  f"Of the {160 - len(from_start)} that had the instruction from the start and began without the word, none did",
                  f"All {len(replies)} replies with the word in them.** {sum('<tool_call>' in text for text in replies)} of them are",
                  f"{sum(bool(re.search('approv|denied', turn['said'][-1])) for turn in held)} mention approval or a denied call"):
        assert claim in text, claim
