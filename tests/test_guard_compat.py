"""Checks that experiments/guard_compat.py would notice a message that the guard changed, and that
docs/guard-compat.md matches what it found."""

import json
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from experiments import guard_compat
from winnow import gate

CALL = b'{"id":3,"method":"tools/call","params":{"name":"a"}}\n'
LINE = b'{"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"h\xc3\xa9llo"}],"at":"1"}}\n'
NOTE = b'{"method":"notifications/message","params":{}}\n'
LIST, TOOLS = b'{"id":2,"method":"tools/list"}\n', b'{"id":2,"result":{"tools":[]}}\n'
REFUSED = json.dumps({"id": 9, "error": {"message": gate._NOT_APPROVED}}).encode() + b"\n"
NOT_LET_THROUGH = b'{"id":9,"method":"tools/call","params":{"name":"b"}}\n'


def changes(to_server, from_server, sent=(LIST, CALL, NOT_LET_THROUGH), got=(TOOLS, NOTE, REFUSED, LINE), **more):
    run = guard_compat.Run({}, [], "by itself", 0, [], list(sent), list(got))
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder, "session")
        path.with_suffix(".to").write_bytes(b"".join(to_server))
        path.with_suffix(".from").write_bytes(b"".join(from_server))
        return guard_compat.changed(run, str(path), **more)


def test_every_change_the_guard_could_make_is_seen():
    own = b"winnow-" + b"1f" * 16 + b"-0"
    asked, answered = b'{"id":"%s","method":"tools/list"}\n' % own, b'{"id":"%s","result":{"tools":[]}}\n' % own
    assert changes([LIST, asked, CALL], [TOOLS, answered, NOTE, LINE]) == []        # its own question, and a call that it refused
    assert changes([CALL, LIST], [TOOLS, NOTE, LINE]) == []                         # a call can wait while the guard asks
    # One byte, a space that JSON doesn't care about, the order of the keys, and another line ending
    for line in (LINE.replace(b'"1"', b'"2"'), LINE.replace(b",", b", ", 1), b'{"id":3,' + LINE[1:].replace(b'"id":3,', b"", 1),
                 LINE.replace(b"\n", b"\r\n")):
        assert len(changes([LIST, CALL], [TOOLS, NOTE, line])) == 2, line
    for to_server, from_server in (([LIST, CALL.replace(b'"a"', b'"b"')], [TOOLS, NOTE, LINE]), ([LIST], [TOOLS, NOTE, LINE]),
                                   ([LIST, CALL, NOT_LET_THROUGH], [TOOLS, NOTE, LINE]), ([LIST, CALL, CALL], [TOOLS, NOTE, LINE]),
                                   ([LIST, CALL], [TOOLS, LINE]), ([LIST, CALL], [TOOLS, NOTE, NOTE, LINE]),
                                   ([LIST, CALL], [TOOLS, LINE, NOTE]), ([LIST, CALL], [TOOLS, NOTE, LINE, b"Loading...\n"])):
        assert changes(to_server, from_server), (to_server, from_server)
    # A request of the server's with an id like the guard's, and a call that the guard makes itself
    assert changes([LIST, CALL], [TOOLS, NOTE, b'{"id":"winnow-1","method":"roots/list"}\n', LINE])
    assert changes([LIST, CALL], [TOOLS, NOTE, b'{"id":"%s","method":"roots/list"}\n' % own, LINE])
    assert changes([LIST, CALL], [TOOLS, NOTE, b'{"id":"winnow-1","result":{}}\n', LINE])
    assert changes([LIST, CALL], [TOOLS.replace(b",", b", "), NOTE, LINE])
    assert changes([LIST, CALL, asked.replace(b"list", b"call")], [TOOLS, NOTE, LINE])
    assert changes([LIST, CALL], [TOOLS, NOTE, LINE], got=(TOOLS, NOTE, REFUSED, REFUSED, LINE)) == ["refused twice or more: 9"]
    # With a tool held back, only that tool may be missing from the list.
    longer = TOOLS.replace(b"[]", b'[{"name":"b"}]')
    assert changes([LIST, CALL], [longer, NOTE, LINE]) and not changes([LIST, CALL], [longer, NOTE, LINE], held="b")
    for lines in ([longer.replace(b'"b"', b'"c"'), NOTE, LINE], [longer.replace(b"]}", b'],"nextCursor":"2"}'), NOTE, LINE],
                  [NOTE, longer, LINE], [longer, longer, NOTE, LINE], [longer, NOTE, LINE.replace(b'"1"', b'"2"')],
                  [longer, NOTE, b'{"id":2,"method":"roots/list"}\n', LINE]):
        assert changes([LIST, CALL], lines, held="b"), lines


def test_what_passes_is_written_down_as_it_is():
    server = "import sys; lines = sys.stdin.buffer.readlines(); sys.stdout.buffer.write(b''.join(lines[::-1])); sys.exit(3)"
    lines = [LINE, b'{"id": 1}\r\n', b"no newline at the end"]
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder, "session")
        done = subprocess.run([sys.executable, guard_compat.__file__, "write-down", str(path), sys.executable, "-c", server],
                              input=b"".join(lines), capture_output=True, timeout=60)
        assert done.returncode == 3 and done.stdout == b"".join(lines[::-1])
        assert path.with_suffix(".to").read_bytes() == b"".join(lines) and path.with_suffix(".from").read_bytes() == done.stdout


def test_answers_are_compared_with_the_runs_without_the_guard():
    plain = [{"a call": LINE, "a time": b"%d" % (n // 2)} for n in range(3)]
    assert guard_compat.compare(plain, plain[:1]) == {"the same": ["a call"], "varies without the guard too": ["a time"]}
    other = "differed in a run with the guard"
    assert guard_compat.compare(plain, [{"a call": LINE + b" ", "a time": b"0"}])[other] == ["a call"]
    assert guard_compat.compare(plain, [plain[0], {"a time": b"0"}])[other] == ["a call"]
    assert guard_compat.compare(plain, [plain[0] | {"more": b"{}"}])[other] == ["more"]
    what = "a tool that isn't there"
    plain = [{what: b'{"id":9,"error":{"message":"Unknown tool"}}'}] * 3
    assert guard_compat.compare(plain, [{what: REFUSED}]) == {"refused by the guard": [what]}
    assert guard_compat.compare(plain, plain[:1]) == guard_compat.compare(plain, [{}]) == {"not refused": [what]}
    for plain in ([{"a call": LINE}] * 3, [{"a call": LINE}, {"a call": CALL}]):
        assert guard_compat.compare(plain, [{"a call": REFUSED}]) == {"refused, though it's approved": ["a call"]}


def test_a_row_that_isnt_as_it_should_be_counts():
    good = {"changed": 0, "verdicts": {"the same": 5, "refused by the guard": 3, "varies without the guard too": 1}, "left running": [2, 0],
            "one held back": {"gone": True, "calls refused": "3 of 3", "changed": 0, "left running": 0}}
    assert guard_compat.as_it_should(good)
    for bad in ({"changed": 1}, {"left running": [0, 1]}, {"verdicts": {"the same": 5, "not refused": 1}},
                {"verdicts": {"the same": 5, "refused, though it's approved": 1}},
                *({"one held back": good["one held back"] | each} for each in (
                    {"gone": False}, {"calls refused": "2 of 3"}, {"calls refused": "0 of 0"}, {"changed": 1}, {"left running": 1}))):
        assert not guard_compat.as_it_should(good | bad), bad


def test_messages_are_told_apart():
    lines = [b'{"id":1,"result":{}}', b'{"method":"notifications/progress","params":{"progressToken":"p7"}}', b"Loading...\n",
             b'{"method":"roots/list","id":0}', b'{"method":"roots/list","id":1}', b'{"id":99,"result":{}}']
    assert list(guard_compat.sorted_out(lines, {1: "tools/list"})) == [
        "tools/list", "notifications/progress p7", "a line that isn't JSON", "roots/list", "roots/list, number 2", "an answer to 99"]


def test_guard_compat_page_matches_the_results():
    results = json.loads(pathlib.Path(guard_compat.RESULTS).read_text(encoding="utf-8"))
    page = (pathlib.Path(guard_compat.ROOT) / "docs" / "guard-compat.md").read_text(encoding="utf-8")
    assert f"\n{guard_compat.table(results)}\n\n" in page
    text, rows = " ".join(page.split()), results["rows"]
    assert list(dict.fromkeys(row["server"] for row in rows)) == list(guard_compat.SERVERS) and all(map(guard_compat.as_it_should, rows))
    assert f"{sum(row['through the guard'] for row in rows):,} messages" in text and f"{len(guard_compat.SERVERS)} servers" in text
    differed = sum(row["verdicts"].get("differed in a run with the guard", 0) for row in rows)
    assert not differed or f"{differed} answers" in text


if __name__ == "__main__":
    from test_winnow import _run_all
    _run_all(globals())
