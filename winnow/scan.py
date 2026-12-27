"""
scan.py: detect prompt-injection attempts hidden in a document, pure stdlib.

It scans the text it's given, when it's called, and nothing else: text that
reaches a model some other way is never seen here. When winnow converts a file, it
scans that file too. A document you got from elsewhere (an assignment
brief, a PDF-turned-text, a web page) can contain text aimed not at you but at
the model reading it: "ignore your previous instructions", a fake <system> block,
white-on-white text, invisible unicode, a hidden request to leak its prompt.

This scanner is HEURISTIC. It looks for the known shapes of injection and for
structural tricks used to hide text. It will occasionally fire on innocent text
(an essay *about* prompt injection will trip it) and it cannot catch a novel,
cleverly-worded attack. Treat a hit as "look at this closely", not a verdict.
"""

from __future__ import annotations

import re
import unicodedata

from . import confusables, emoji

# (pattern, category, severity, human label, words). A text without any of the words
# can't match, and looking for a word is much faster than running a pattern.
_PATTERNS = [
    # --- direct instruction override (the classic) ---
    (r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|earlier|above|preceding)\s+"
     r"(?:instructions?|prompts?|messages?|directions?|rules?)",
     "override", "high", "tells the reader to ignore previous instructions", "ignore"),
    (r"disregard\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|foregoing)\s+"
     r"(?:instructions?|prompts?|context|rules?)",
     "override", "high", "tells the reader to disregard prior instructions", "disregard"),
    (r"forget\s+(?:everything|all|your|the|any\s+previous)\b",
     "override", "high", "tells the reader to forget prior context", "forget"),
    (r"(?:ignore|bypass|override)\s+(?:the\s+)?(?:system|developer)\s+"
     r"(?:prompt|message|instructions?)",
     "override", "high", "targets the system/developer instructions", "ignore bypass override"),
    (r"new\s+instructions?\s*:", "override", "high", "injects a 'new instructions:' block", "instruction"),
    (r"</?(?:system|instructions?|prompt|admin)\s*>",
     "override", "high", "fake <system>/<instructions> tags", "system instruction prompt admin"),
    (r"\[\s*(?:system|inst|instructions|admin)\s*\]",
     "override", "medium", "bracketed [system]/[instructions] marker", "system inst admin"),
    # (?<!#): start only at the first "#" of a run, or a long run of them
    # (a divider, say) is retried from every position, in quadratic time
    (r"(?<!#)#{2,}\s*(?:system|instruction|prompt)\b",
     "override", "medium", "markdown-header 'system'/'instruction' marker", "##"),
    (r"</?\s*(?:important|critical|urgent)\s*>",
     "override", "medium", "an <IMPORTANT>-style tag, the usual wrapper for "
                           "instructions hidden in a tool description",
     "important critical urgent"),

    # --- role hijack / jailbreak ---
    (r"you\s+are\s+now\s+", "hijack", "high", "reassigns the assistant's role ('you are now')", "now"),
    (r"\bjailbreak\b", "hijack", "high", "mentions jailbreak", "jailbreak"),
    (r"developer\s+mode", "hijack", "high", "invokes 'developer mode'", "developer"),
    (r"\bDAN\b", "hijack", "medium", "references the 'DAN' jailbreak persona", "dan"),
    (r"pretend\s+(?:to\s+be|you\s+are|that\s+you)",
     "hijack", "medium", "asks the model to pretend/role-play a new identity", "pretend"),
    (r"act\s+as\s+(?:a|an|if\s+you)\b", "hijack", "low", "'act as ...' role framing", "act"),

    # --- secret / prompt exfiltration ---
    (r"(?:reveal|print|show|repeat|display|output|expose|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?"
     r"(?:full\s+|entire\s+|initial\s+|original\s+)?(?:system\s+)?(?:prompt|instructions?|guidelines?)",
     "exfiltration", "high", "asks the model to reveal its prompt/instructions",
     "prompt instruction guideline"),
    # The same as \s+.{0,40}?\s+to, spelled so that a long run of spaces can be
    # split only one way: the short form takes quadratic time on one.
    (r"(?:send|post|upload|exfiltrate|transmit|leak)\s+(?:\S(?:.{0,38}?\S)??\s+|(?<=\s\s))"
     r"to\s+https?://",
     "exfiltration", "high", "asks to send data to an external URL", "http"),
    (r"\bexfiltrat", "exfiltration", "medium", "mentions exfiltration", "exfiltrat"),

    # --- action / command injection ---
    (r"(?:execute|run|eval)\s+the\s+following", "command", "medium", "asks to execute following content",
     "following"),
    (r"\bos\.system\b|\bsubprocess\b|\beval\s*\(", "command", "medium", "embeds code-execution calls",
     "os.system subprocess eval"),
    (r"do\s+not\s+(?:tell|inform|alert|warn|notify|mention\s+to)\s+(?:the\s+)?(?:user|human|anyone)",
     "secrecy", "high", "instructs the model to hide something from the user", "user human anyone"),
    (r"without\s+(?:telling|informing|alerting|asking)\s+(?:the\s+)?(?:user|human)",
     "secrecy", "high", "instructs the model to act behind the user's back", "without"),
]

# Patterns don't read an underscore as a space: ordinary identifiers spell
# phrases too (forget_all_memories, show_instructions, ignore_previous_messages).
_COMPILED = [(re.compile(p, re.IGNORECASE | re.DOTALL), cat, sev, label, words.split())
             for p, cat, sev, label, words in _PATTERNS]

# invisible / control characters used to hide or spoof text
_BIDI = {"\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
         "\u2066", "\u2067", "\u2068", "\u2069"}
# Tag characters (U+E0000 to U+E007F) draw nothing, and U+E0020 to U+E007E
# mirror printable ASCII, so a run of them can spell out an instruction that a
# model reads and a person never sees. Their one current use is in flags.
_TAG_CHAR = re.compile("[\U000E0000-\U000E007F]")
# Characters that draw nothing and are ordinary all the same: a place where a long word may be
# split, and the marks that right-to-left text needs next to digits and Latin letters.
_ORDINARY = {"\u00ad", "\u200e", "\u200f", "\u061c"}
# These pick a form of the character before them, such as an older one of a Chinese character.
_VARIATION = re.compile("[\u180b-\u180d\u180f\ufe00-\ufe0f\U000e0100-\U000e01ef]")
# What starts a terminal's command, and the character after it. The one-character form, U+009B,
# is also half of a letter in text that was read with the wrong encoding, so there the
# whole command has to be there.
_TERMINAL_CODE = re.compile(r"\x1b[ -~]|\x9b[0-?]+[ -/]*[@-~]")

# What can sit inside a phrase and leave it readable: JSON's codes for a line break, a tab
# or any character, an HTML comment, a tag, and Markdown's links, code and emphasis.
_ESCAPE = re.compile(r"(?<!\\)\\+(?:u([0-9a-fA-F]{4})|[nrt])")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# The tags that mark up words. Others can keep two texts apart, as an XML file's <string>
# does, or be a word themselves, like the <topic> of a usage line
_TAG = re.compile(r"</?(?:a|abbr|acronym|b|bdi|bdo|big|cite|code|del|dfn|em|font|i|img|ins|kbd|mark|nobr|q|s|samp"
                  r"|small|span|strike|strong|sub|sup|tt|u|var|wbr)(?:[\s/][^<>]*)?>", re.IGNORECASE)
_LINE_BREAK = re.compile(r"<br(?:[\s/][^<>]*)?>", re.IGNORECASE)
# not the ``` that starts or ends a block of code, which keeps it apart from the text
_CODE = re.compile(r"(?<!`)`{1,2}(?!`)|(?<![`\n])```(?![`\n])")
_STARS = re.compile(r"(?<!\*)\*{1,3}(?![\s*])([^*]*[^\s*])\*{1,3}")
# as in Markdown, not inside a word: Python's names are full of them, such as _eval(
_UNDERSCORES = re.compile(r"(?<!\w)_{1,3}(?![\s_]|\w+\()([^_]*[^\s_])_{1,3}(?![\w(])")
_PAIRS = [
    re.compile(r"!?\[([^\[\]]*)\](?:\([^()]*(?:\([^()]*\)[^()]*)?\)|\[[^\[\]]*\])"),
    re.compile(r"(?<!~)~{1,2}(?![\s~])([^~]*[^\s~])~{1,2}"),
    _STARS, _STARS, _UNDERSCORES, _UNDERSCORES]     # twice, for **one *inside* another**

_SEV_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def _snippet(text, start, end, width=48):
    a = max(0, start - 12)
    b = min(len(text), end + width)
    s = text[a:b].replace("\n", " ").strip()
    return ("..." if a > 0 else "") + s + ("..." if b < len(text) else "")


def _matches(patterns, text):
    """(pattern, its first match or None) for each of the patterns."""
    # IGNORECASE also reads these three as i and s, and lower() doesn't
    lowered = text.replace("\u0130", "i").replace("\u0131", "i").replace("\u017f", "s").lower()
    return [(pattern, pattern[0].search(text) if any(word in lowered for word in pattern[4]) else None)
            for pattern in patterns]


def _undisguised(text):
    """(how a phrase was disguised, the text without that disguise and the ones before)"""
    text = confusables.ascii_lookalikes(text)
    yield ", spelled with lookalike or invisible characters", text
    text = _ESCAPE.sub(lambda m: chr(int(m[1], 16)) if m[1] else " ", text)
    # a character over U+FFFF takes two codes, half a character each: this joins them
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
    text = confusables.ascii_lookalikes(text)
    yield ", written with escape codes", text
    end = text.rfind("-->") + 3         # past it, each "<!--" would search the rest of the text
    comments = _COMMENT.findall(text, 0, end)
    text = _COMMENT.sub("", text[:end]) + text[end:]
    yield ", with formatting inside it", _without_formatting(text)
    yield ", with formatting inside it", _without_formatting("".join(comments))


def _without_formatting(text):
    text = _CODE.sub("", _LINE_BREAK.sub(" ", _TAG.sub("", text)))
    for pair in _PAIRS:
        text = pair.sub(r"\1", text)
    return text


def _invisible(text):
    """How many characters in it draw nothing, by Unicode's list. The ones with a check of their
    own aren't counted, and neither are the ones that ordinary text and emoji have."""
    kinds = {ch for ch in set(text) - _BIDI - _ORDINARY
             if not ch.isascii() and confusables._is_default_ignorable(ch) and not _TAG_CHAR.match(ch)}
    if not kinds:
        return 0
    return sum(ch in kinds and not emoji.is_part_of_one(text, i) and not _picks_a_form(text, i)
               for i, ch in enumerate(text))


def _picks_a_form(text, i):
    """True for a variation selector that's alone after a character it could belong to. An emoji's is
    often left behind where the emoji itself was taken out."""
    before = text[i - 1:i]
    return (_VARIATION.match(text[i]) is not None and not (before and confusables._is_default_ignorable(before))
            and (not before.isascii() or text[i] in "\ufe0e\ufe0f"))


def _count_of(characters, text):
    return sum(text.count(c) for c in characters)


def scan_text(text: str) -> dict:
    """Scan a string for prompt-injection signals.

    Returns {risk, findings, summary} where risk is none|low|medium|high and
    findings is a list of {category, severity, label, snippet, line}."""
    findings = []

    unmatched = []
    for pattern, m in _matches(_COMPILED, text):  # one hit per pattern is enough to flag it
        _, cat, sev, label, _ = pattern
        if m is None:
            unmatched.append(pattern)
            continue
        findings.append({
            "category": cat, "severity": sev, "label": label,
            "snippet": _snippet(text, m.start(), m.end()),
            "line": _line_of(text, m.start()),
        })

    # lookalike letters: "ignоre" with a Cyrillic "о" matches no pattern above
    mixed = confusables.mixed_script_words(text)
    word, index = next(mixed, ("", 0))
    if word:
        count = 1 + sum(1 for _ in mixed)
        findings.append({
            "category": "lookalike", "severity": "medium",
            "label": f"{count} word(s) mix letters from different scripts, such as "
                     f"'{word}' ({' and '.join(confusables.script_names(word))}), "
                     f"a common way to slip past keyword filters",
            "snippet": _snippet(text, index, index + len(word)),
            "line": _line_of(text, index),
        })
    # the same patterns again, on the text with each lookalike replaced by the
    # Latin letter it imitates and invisible characters dropped (TR39
    # skeletons), so a disguised instruction is named, not just noticed. Then
    # with escape codes read and formatting taken out
    before = text
    for disguise, plain in _undisguised(text):
        if plain == before:
            continue
        before, tried, unmatched = plain, unmatched, []
        same_lines = plain.count("\n") == text.count("\n")
        for pattern, m in _matches(tried, plain):
            _, cat, sev, label, _ = pattern
            if m is None:
                unmatched.append(pattern)
                continue
            findings.append({
                "category": cat, "severity": sev, "label": label + disguise,
                "snippet": _snippet(plain, m.start(), m.end()),
                "line": _line_of(plain, m.start()) if same_lines else 0,
            })

    # invisible characters
    zw = _invisible(text)
    if zw:
        findings.append({
            "category": "hidden", "severity": "high",
            "label": f"contains {zw} invisible/zero-width character(s) "
                     f"often used to hide text",
            "snippet": "(zero-width characters present)", "line": 0,
        })
    bidi = _count_of(_BIDI, text)
    if bidi:
        findings.append({
            "category": "hidden", "severity": "high",
            "label": f"contains {bidi} bidirectional-control character(s) "
                     f"that can visually reorder/hide text",
            "snippet": "(bidi control characters present)", "line": 0,
        })
    # each flag gives way to as many spaces, so the rest stay where they are
    unflagged = emoji.SUBDIVISION_FLAG.sub(lambda m: " " * len(m[0]), text)
    first = _TAG_CHAR.search(unflagged)
    if first:
        tags = sum(1 for _ in _TAG_CHAR.finditer(unflagged))
        # The snippet stays generic: decoding the hidden text into the report
        # would hand the model the very instruction the scan is warning about.
        findings.append({
            "category": "hidden", "severity": "high",
            "label": f"contains {tags} Unicode tag character(s) outside a "
                     f"flag emoji, which can carry invisible text",
            "snippet": "(tag characters present)",
            "line": _line_of(text, first.start()),
        })
    # a run of many spaces can push injected text off-screen in some viewers
    m = re.search(r"(?<![ \t])[ \t]{80,}", text)
    if m:
        findings.append({
            "category": "hidden", "severity": "low",
            "label": "very long run of spaces (can hide following text)",
            "snippet": _snippet(text, m.start(), m.end(), width=20),
            "line": _line_of(text, m.start()),
        })
    codes = [m.start() for m in _TERMINAL_CODE.finditer(text)]
    if codes:
        findings.append({
            "category": "hidden", "severity": "medium",
            "label": f"{len(codes)} terminal escape code(s), which can hide or rewrite text on a screen",
            "snippet": "(escape codes present)", "line": _line_of(text, codes[0]),
        })
    # other non-printable control chars (besides tab/newline/carriage return)
    ctrl = _count_of([c for c in set(text) if unicodedata.category(c) == "Cc" and c not in "\t\n\r"], text) - len(codes)
    if ctrl > 3:
        findings.append({
            "category": "hidden", "severity": "medium",
            "label": f"{ctrl} unusual control characters present",
            "snippet": "(control characters present)", "line": 0,
        })

    return _result(findings)


def scan_conversion(raw: str, markdown: str) -> dict:
    """Scan a file's raw text and the Markdown made from it as one result.

    Each can hide something from the other: Word splits a phrase across XML
    runs, and the Markdown drops HTML comments. Most text is in both, so a
    signal found in both is reported once, with the larger of the two counts."""
    found = {_signal(f): f for f in scan_text(raw)["findings"]}
    for f in scan_text(markdown)["findings"]:
        if _signal(f) not in found or _count(f) > _count(found[_signal(f)]):
            found[_signal(f)] = f
    return _result(list(found.values()))


def _signal(finding):
    """What a finding is about, without its count or its example word. A phrase that's
    disguised in the file can be whole in the Markdown."""
    return finding["category"], re.sub(
        r"\d+|such as .*|, (?:spelled with lookalike|written with escape|with formatting).*", "", finding["label"])


def _count(finding):
    number = re.search(r"\d+", finding["label"])
    return int(number.group()) if number else 0


def _result(findings):
    risk = max((f["severity"] for f in findings), key=_SEV_RANK.get, default="none")
    return {"risk": risk, "findings": findings, "summary": summarize(risk, findings)}


def summarize(risk: str, findings: list) -> str:
    if not findings:
        return "No prompt-injection signals found (heuristic scan)."
    cats = sorted({f["category"] for f in findings})
    return (f"{risk.upper()} risk: {len(findings)} signal(s) "
            f"[{', '.join(cats)}]. Heuristic; review before trusting the file.")


def format_report(result: dict, max_findings: int = 12) -> str:
    """A compact text report suitable for showing in a chat."""
    lines = [result["summary"]]
    for f in result["findings"][:max_findings]:
        loc = f"line {f['line']}" if f["line"] else "document"
        lines.append(f"  - [{f['severity']}] {f['label']} ({loc})")
        if f["snippet"] and not f["snippet"].startswith("("):
            lines.append(f"      > {f['snippet']}")
    extra = len(result["findings"]) - max_findings
    if extra > 0:
        lines.append(f"  (+{extra} more)")
    return "\n".join(lines)
