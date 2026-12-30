"""Checks that experiments/guard_soak.py would notice what it's looking for."""

import json
import math
import pathlib
import random
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_soak
from winnow import pins


def test_soak_checks_every_kind_of_work():
    if sys.platform == "win32":
        return      # its server starts a program that Windows doesn't have
    assert sum(guard_soak.WORK.values()) == 1000
    with tempfile.TemporaryDirectory() as folder:
        client, drawn = guard_soak.Client(folder), random.Random(2)
        try:
            assert all(client.do(what, drawn) for what in guard_soak.WORK for _ in range(4))
            # A guard that refuses calls to the changed tool, and lists it all the same
            offered, client.offered = client.offered, lambda: [tool["name"] for tool in guard_soak.tools(0)]
            assert not client.do("a tool that changes", drawn)
            client.offered = offered
            # one that lets the change through, as if somebody had approved it already
            pins.save_pins(client.pins, pins.approve(guard_soak.tools(client.newest + 1)))
            assert not client.do("a tool that changes", drawn)
            # and one that holds back a tool that didn't change
            pathlib.Path(client.pins, pins._file_name("tool0")).unlink()
            client.ask("test/version", {"version": client.version})
            assert not client.do("the list of tools", drawn)
        finally:
            client.process.stdin.close()
            client.process.stdout.close()
            client.process.wait(15)


def test_soak_notices_memory_that_grows():
    steady = [30 + at % 3 for at in range(7200)]
    assert guard_soak.is_flat(steady)
    assert guard_soak.is_flat([10] * 100 + [35] * 300)          # a program that has just started
    assert not guard_soak.is_flat([each + at / 600 for at, each in enumerate(steady)])       # 12 MB in two hours
    assert not guard_soak.is_flat([30] * 299 + [36] * 101)


def test_soak_finds_nothing_left_after_each_ending():
    if sys.platform != "linux":
        return      # it looks in /proc
    with tempfile.TemporaryDirectory() as folder:
        found = guard_soak.long_one(0.1, folder)       # six samples, so that each quarter has one
        assert not found["wrong"] and not found["left running"] and found["requests"] > 100 and found["memory"][3] > 5
        assert {ending: guard_soak.short_one(ending, folder) for ending in guard_soak.ENDINGS[:-1]} == dict.fromkeys(
            guard_soak.ENDINGS[:-1], 0)
        # The server's own program outlives a guard that is killed, so this one shows that it's looking.
        assert guard_soak.short_one(guard_soak.ENDINGS[-1], folder) > 0


def test_soak_page_matches_the_results():
    results = json.loads(pathlib.Path(guard_soak.RESULTS).read_text(encoding="utf-8"))
    page = (pathlib.Path(guard_soak.ROOT) / "docs" / "guard.md").read_text(encoding="utf-8")
    text, one = " ".join(page.split()), results["long"]
    for each in guard_soak.table(results).split("\n\n"):
        assert f"\n{each}\n\n" in page
    assert one["flat"] and not one["wrong"] and not one["left running"]
    for claim in (f"{one['minutes'] / 60:.0f} hours", f"{one['requests']:,} requests", f"under {math.ceil(one['most memory'])} MB",
                  f"{one['done']['a tool that changes']:,} times a tool changed", f"{len(results['short']) * guard_soak.SHORT_ONES} short sessions"):
        assert claim in text, claim


if __name__ == "__main__":
    from test_winnow import _run_all
    _run_all(globals())
