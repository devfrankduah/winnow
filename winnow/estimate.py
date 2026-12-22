"""
estimate.py: a rough token estimator, pure standard library.

We don't ship a full tokenizer here (that keeps Winnow standalone and tiny). We
estimate. The estimate blends two cheap signals that bracket real BPE behavior:

  * characters / 4:    the well-known "~4 chars per token" rule of thumb for
                          English prose,
  * word-ish pieces:   counting words and standalone punctuation, which tracks
                          token count better on code, markup, and dense symbols.

We take the max of the two, because bloated inputs (JSON, HTML, tables) are
dominated by punctuation/structure that the chars/4 rule underestimates. It is
an ESTIMATE, clearly labeled everywhere it surfaces. Nothing here measures how
far it is from a real tokenizer (that would need one as a dependency), so trust
it for comparing a file before and after conversion, not as an absolute count.
Plug in a real tokenizer if you need exactness.
"""

from __future__ import annotations

import re

_WORDISH = re.compile(r"\w+|\s+|[^\w\s]+", re.UNICODE)


def estimate_tokens(text: str) -> int:
    """Rough token count for a string (see module docstring for the method).

    We split into runs of three kinds (word characters, whitespace and
    punctuation) and weight them the way a real BPE tokenizer roughly behaves:
    a word run is about len/4 tokens (subword pieces), a whitespace run is
    usually folded into the next token (cheap), and a punctuation run is a
    fraction of its length because common symbol sequences merge. This avoids the
    trap of counting every '{', ':' and ',' as its own token, which would make
    minified JSON look no cheaper than pretty-printed JSON even though it is.
    """
    if not text:
        return 0
    est = 0.0
    for run in _WORDISH.findall(text):
        ch = run[0]
        if ch.isspace():
            est += 0.3                      # whitespace mostly rides along
        elif run.isalnum() or "_" in run or run[0].isalpha() or run[0].isdigit():
            est += max(1.0, len(run) / 4.0)  # word/number: ~4 chars per token
        else:
            est += max(1.0, len(run) / 2.5)  # punctuation runs partly merge
    # blend with the plain chars/4 rule as a floor for ordinary prose
    return int(round(max(est, len(text) / 4.0 * 0.9)))


def savings(before_text: str, after_text: str) -> dict:
    """Estimated token savings from before_text -> after_text."""
    b = estimate_tokens(before_text)
    a = estimate_tokens(after_text)
    pct = (1 - a / b) * 100 if b else 0.0
    return {
        "tokens_before": b,
        "tokens_after": a,
        "saved": b - a,
        "percent": round(pct, 1),
    }
