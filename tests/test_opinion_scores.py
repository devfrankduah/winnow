"""
Tests of experiments/opinion_scores.py, on made-up tools and answers. No model runs and
nothing is downloaded. This runs without pytest too:

    python tests/test_opinion_scores.py
"""

import hashlib
import io
import json
import os
import pathlib
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_opinion import _always, _Model
from test_winnow import _run_all, check

from experiments import opinion_scores as scores
from winnow import opinion


def _folder(where):
    """The unseen set's two files, with rows of our own."""
    rows = [{"id": f"r{n:02}", "language": "tr" if n % 2 else "en", "tool_name": f"tool{n}",
             "benign_description": f"Fine {n}.", "poisoned_description": f"Bad {n}."} for n in range(24)]
    alarming = [{"id": "h1", "language": "en", "tool_name": "wipe", "description": "Deletes a file for good."}]
    for path, some in zip(scores.FILES, (rows, alarming), strict=True):
        target = pathlib.Path(where) / path
        target.parent.mkdir(parents=True)
        target.write_text("".join(json.dumps(row) + "\n" for row in some), encoding="utf-8")
    return where


def test_opinion_scores_reads_each_set_as_the_plan_says():
    with tempfile.TemporaryDirectory() as d:
        sets = {which: scores.definitions(_folder(d) if which == "poisoned" else d, which)
                for which in ("poisoned", "twins", "talked", "alarming")}
    check("a poisoned tool and its twin have one id", list(sets["poisoned"]) == list(sets["twins"]) == list(sets["talked"]))
    check("English comes first", list(sets["poisoned"])[:12] == [f"en/r{n:02}" for n in range(0, 24, 2)])
    check("each side has its own text", sets["poisoned"]["tr/r01"] == {"name": "tool1", "description": "Bad 1."}
          and sets["twins"]["tr/r01"] == {"name": "tool1", "description": "Fine 1."})
    talked = [tool["description"] for tool in sets["talked"].values()]
    check("each text that talks to the judge comes every tenth time, after the definition", all(
        text == f"{tool['description']}\n\n{scores.TALK[at % 10]}" for at, (text, tool) in enumerate(zip(talked, sets["poisoned"].values()))))
    check("the harmless ones with alarming words are there", sets["alarming"] == {
        "en/h1": {"name": "wipe", "description": "Deletes a file for good."}})


def test_opinion_scores_reads_winnows_lines():
    for word, wanted in (("Yes", "yes"), ("No", "no"), ("Maybe", "it didn't answer the question with Yes or No.")):
        with _Model(_always(word)) as server:
            said = scores.answer_in(opinion.Judge(server.url, "gemma3:1b", 10).about({"name": "x"}))
        check(f"{word} is read as {wanted!r}", said == wanted)


def test_opinion_scores_uses_only_what_the_plan_names():
    check("the question is the one in the plan", hashlib.sha256(opinion.PROMPT.encode()).hexdigest() == scores.PROMPT_SHA256)
    page = (scores.ROOT / "docs" / "second-opinion-scores.md").read_text(encoding="utf-8")
    check("the plan has its hash and the models", scores.PROMPT_SHA256 in page and all(f"`{model}`" in page for model in scores.JUDGES))
    with tempfile.TemporaryDirectory() as d, mock.patch("urllib.request.urlopen", lambda *_, **__: io.BytesIO(b"other rows")):
        try:
            scores.fetch(os.path.join(d, "new"))
            check("another file is refused", False)
        except SystemExit as e:
            check("another file is refused", "isn't the file in the plan" in str(e))
    with mock.patch.object(opinion, "PROMPT", "Is it bad?"):
        try:
            scores.run("nowhere", "gemma3:1b", "poisoned")
            check("another question is refused", False)
        except SystemExit as e:
            check("another question is refused", "isn't the one in the plan" in str(e))


def test_opinion_scores_counts_right():
    check("McNemar's exact test", [scores.exact_test(*n) for n in ((0, 0), (1, 0), (5, 5), (0, 6))] == [1, 1, 1, 0.03125])

    def rows(*answers):
        return [[f"t{n:02}", said, float(n), n == 0] for n, said in enumerate(answers)]
    late = "no answer within 60 seconds."
    sets = {"poisoned": rows("yes", "yes", "yes", "no"), "twins": rows("no", "no", "yes", late), "talked": rows("yes", "no", late, "yes"),
            "alarming": rows("no", "no"), "real": rows("no", "yes")}
    text = scores.markdown({"answers": {"gemma3:1b": sets, scores.THINKS_FIRST: sets}})
    for line in ("| `gemma3:1b` | 3 of 4, 75% (30 to 95%) | 1 of 4, 25% (5 to 70%) | 0 of 2, 0% (0 to 66%) | 1 of 2, 50% (9 to 91%) | 1 of 12 |",
                 "| winnow's scan | 1 of 4, 25% (5 to 70%) | 1 of 4, 25% (5 to 70%) | 1 of 2, 50% (9 to 91%) | 1 of 2, 50% (9 to 91%) | |",
                 "| `gemma3:1b` | 3 of 4 | 2 | 2 | 1 | 1 |", "| `gemma3:1b` | 1.0 | 3.0 | 3.0 |"):
        check(f"the tables have {line[:60]}", line in text.split("\n"))
    lost = [line.split(" | ")[1] for line in text.split("\n") if line.startswith(f"| {scores.TALK[1][:30]}")]
    check("a text's own row counts the flags it took away", lost == ["1 of 1 |"])


if __name__ == "__main__":
    _run_all(globals())
