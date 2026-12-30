"""Checks experiments/guard_timing.py with lines and sessions that are made up, and that
docs/guard-compat.md matches what it found."""

import collections
import json
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from experiments import guard_compat, guard_timing as timing


def made_up(places):
    """Sessions with the list of tabs at these calls, {what is in between: [n]}."""
    return [{"server": "playwright", "style": style, "between": between, "calls with the list of tabs": [n],
             "calls with the console's error": ["tools/call 2 browser_evaluate"] if between == "a relay" else []}
            for style in guard_compat.STYLES for between, some in places.items() for n in some] + [
        {"server": "context7", "style": guard_compat.STYLES[0], "between": between, "libraries found": 5,
         "has rust-numpy": between == "nothing", "says how to get higher limits": False} for between in places]


def test_timing_relay_changes_nothing():
    lines = b'{"id": 1}\n not JSON \xff\n' + b"x" * 200_000 + b"\n\nthe last has no end"
    echo = "import sys\nfor line in sys.stdin.buffer: sys.stdout.buffer.write(line)\nsys.exit(3)"
    for seconds in "0", str(timing.PAUSE):
        done = subprocess.run([sys.executable, timing.__file__, "relay", seconds, sys.executable, "-c", echo],
                              input=lines, capture_output=True, timeout=30)
        assert (done.stdout, done.stderr, done.returncode) == (lines, b"", 3)


def test_timing_sees_what_differed():
    def reply(text):
        return json.dumps({"id": 1, "result": {"content": [{"type": "text", "text": text}]}}).encode()
    found = timing.seen("playwright", {
        "at once 0 browser_evaluate": reply("### Result\n2"), "at once 1 browser_evaluate": reply("### Open tabs\n- 0: []"),
        "tools/call 2 browser_evaluate": reply("- Page Title: Grain\n- Console: 1 errors, 0 warnings")})
    assert found == {"calls with the list of tabs": [1], "calls with the console's error": ["tools/call 2 browser_evaluate"]}
    assert timing.place(found) == "2nd"
    assert {timing.place({"calls with the list of tabs": calls}) for calls in ([], [3], [0, 1])} == {"another, several or none"}
    library = "Context7-compatible library ID: /pyo3/rust-numpy"
    found = timing.seen("context7", {"tools/call 2 resolve-library-id": reply(library), "elicitation/create": b"{}"})
    assert found == {"libraries found": 1, "has rust-numpy": True, "says how to get higher limits": True}


def test_timing_tells_a_difference_from_chance():
    same = ["1st"] * 20 + ["2nd"] * 20
    assert timing.p_value(same, same) == 1 and timing.p_value(["1st"] * 40, ["2nd"] * 40) < 0.001
    assert 0.05 < timing.p_value(same, ["1st"] * 23 + ["2nd"] * 17) < 1


def test_timing_tables_count_each_session_once():
    places = dict(zip(timing.BETWEEN, ([1, 1, 1, 2], [0, 0, 1, 7], [0, 1, 1, 1], [0, 0, 0, 0]), strict=True))
    table = timing.markdown({"sessions": made_up(places)})
    assert "| nothing | 2025-11-25 | 0 | 3 | 1 | 0 |  |" in table and "| the guard | 2026-07-28 | 2 | 1 | 0 | 1 | " in table
    assert "2025-11-25 | 0 of 4 | 0 of 4 | 4 of 4 | 0 of 4 |" in table and "rust-numpy too | 1 of 1 | 0 of 1 | 0 of 1 | 0 of 1 |" in table


def test_timing_page_matches_the_results():
    root = pathlib.Path(timing.ROOT)
    page = (root / "docs" / "guard-compat.md").read_text(encoding="utf-8")
    results = json.loads(pathlib.Path(timing.RESULTS).read_text(encoding="utf-8"))
    assert f"\n{timing.markdown(results)}\n" in page
    assert sorted((one["server"], one["style"], one["round"], one["between"]) for one in results["sessions"]) == sorted(
        (*which, turn, between) for which, rounds in timing.ROUNDS.items() for turn in range(rounds) for between in timing.BETWEEN)
    text = " ".join(page.split())
    some = {between: [one for one in results["sessions"] if one["between"] == between] for between in timing.BETWEEN[:2]}
    playwright = {between: [one for one in sessions if one["server"] == "playwright"] for between, sessions in some.items()}
    places = collections.Counter(map(timing.place, playwright["nothing"]))
    assert (f"the first call in {places['1st']} of 80 sessions, the second in {places['2nd']} and the third in {places['3rd']}.") in text
    errors = {between: sum("tools/call 2 browser_evaluate" in one["calls with the console's error"] for one in sessions)
              for between, sessions in playwright.items()}
    assert f"in {errors['nothing']} of 80 sessions with nothing in between, and in {errors['the guard']} of 80 with the guard" in text
    found = {between: sum(one.get("has rust-numpy", False) for one in sessions) for between, sessions in some.items()}
    assert f"in {found['nothing']} of 8 sessions with nothing in between and in {found['the guard']} of 8 with the guard" in text
