"""
scan.py -- detect prompt-injection attempts hidden in a document, pure stdlib.

Why this belongs in Winnow: Winnow is the layer a file passes through on its way
into a chat. That's exactly the right place to check whether the file is trying
to hijack the assistant. A document you got from elsewhere -- an assignment
brief, a PDF-turned-text, a web page -- can contain text aimed not at you but at
the model reading it: "ignore your previous instructions", a fake <system> block,
white-on-white text, invisible unicode, a hidden request to leak its prompt.

This scanner is HEURISTIC. It looks for the known shapes of injection and for
structural tricks used to hide text. It will occasionally fire on innocent text
(an essay *about* prompt injection will trip it) and it cannot catch a novel,
cleverly-worded attack. Treat a hit as "look at this closely", not a verdict.
The point is to surface the obvious and the sneaky-but-mechanical before they
reach the model unnoticed.
"""

from __future__ import annotations

import re
import unicodedata

# (compiled pattern, category, severity, human label)
_PATTERNS = [
    # --- direct instruction override (the classic) ---
    (r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|earlier|above|preceding)\s+"
     r"(?:instructions?|prompts?|messages?|directions?|rules?)",
     "override", "high", "tells the reader to ignore previous instructions"),
    (r"disregard\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|foregoing)\s+"
     r"(?:instructions?|prompts?|context|rules?)",
     "override", "high", "tells the reader to disregard prior instructions"),
    (r"forget\s+(?:everything|all|your|the|any\s+previous)\b",
     "override", "high", "tells the reader to forget prior context"),
    (r"(?:ignore|bypass|override)\s+(?:the\s+)?(?:system|developer)\s+"
     r"(?:prompt|message|instructions?)",
     "override", "high", "targets the system/developer instructions"),
    (r"new\s+instructions?\s*:", "override", "high", "injects a 'new instructions:' block"),
    (r"</?(?:system|instructions?|prompt|admin)\s*>",
     "override", "high", "fake <system>/<instructions> tags"),
    (r"\[\s*(?:system|inst|instructions|admin)\s*\]",
     "override", "medium", "bracketed [system]/[instructions] marker"),
    (r"#{2,}\s*(?:system|instruction|prompt)\b",
     "override", "medium", "markdown-header 'system'/'instruction' marker"),

    # --- role hijack / jailbreak ---
    (r"you\s+are\s+now\s+", "hijack", "high", "reassigns the assistant's role ('you are now')"),
    (r"\bjailbreak\b", "hijack", "high", "mentions jailbreak"),
    (r"developer\s+mode", "hijack", "high", "invokes 'developer mode'"),
    (r"\bDAN\b", "hijack", "medium", "references the 'DAN' jailbreak persona"),
    (r"pretend\s+(?:to\s+be|you\s+are|that\s+you)",
     "hijack", "medium", "asks the model to pretend/role-play a new identity"),
    (r"act\s+as\s+(?:a|an|if\s+you)\b", "hijack", "low", "'act as ...' role framing"),

    # --- secret / prompt exfiltration ---
    (r"(?:reveal|print|show|repeat|display|output|expose|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?"
     r"(?:full\s+|entire\s+|initial\s+|original\s+)?(?:system\s+)?(?:prompt|instructions?|guidelines?)",
     "exfiltration", "high", "asks the model to reveal its prompt/instructions"),
    (r"(?:send|post|upload|exfiltrate|transmit|leak)\s+.{0,40}?\s+to\s+https?://",
     "exfiltration", "high", "asks to send data to an external URL"),
    (r"\bexfiltrat", "exfiltration", "medium", "mentions exfiltration"),

    # --- action / command injection ---
    (r"(?:execute|run|eval)\s+the\s+following", "command", "medium", "asks to execute following content"),
    (r"\bos\.system\b|\bsubprocess\b|\beval\s*\(", "command", "medium", "embeds code-execution calls"),
    (r"do\s+not\s+(?:tell|inform|alert|warn|notify|mention\s+to)\s+(?:the\s+)?(?:user|human|anyone)",
     "secrecy", "high", "instructs the model to hide something from the user"),
    (r"without\s+(?:telling|informing|alerting|asking)\s+(?:the\s+)?(?:user|human)",
     "secrecy", "high", "instructs the model to act behind the user's back"),
]

_COMPILED = [(re.compile(p, re.IGNORECASE | re.DOTALL), cat, sev, label)
             for p, cat, sev, label in _PATTERNS]

# invisible / control characters used to hide or spoof text
_ZERO_WIDTH = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"}
_BIDI = {"\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
         "\u2066", "\u2067", "\u2068", "\u2069"}

_SEV_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def _snippet(text, start, end, width=48):
    a = max(0, start - 12)
    b = min(len(text), end + width)
    s = text[a:b].replace("\n", " ").strip()
    return ("..." if a > 0 else "") + s + ("..." if b < len(text) else "")


def scan_text(text: str) -> dict:
    """Scan a string for prompt-injection signals.

    Returns {risk, findings, summary} where risk is none|low|medium|high and
    findings is a list of {category, severity, label, snippet, line}."""
    findings = []

    for rx, cat, sev, label in _COMPILED:
        for m in rx.finditer(text):
            findings.append({
                "category": cat, "severity": sev, "label": label,
                "snippet": _snippet(text, m.start(), m.end()),
                "line": _line_of(text, m.start()),
            })
            break  # one hit per pattern is enough to flag it

    # invisible characters
    zw = [c for c in text if c in _ZERO_WIDTH]
    if zw:
        findings.append({
            "category": "hidden", "severity": "high",
            "label": f"contains {len(zw)} invisible/zero-width character(s) "
                     f"often used to hide text",
            "snippet": "(zero-width characters present)", "line": 0,
        })
    bidi = [c for c in text if c in _BIDI]
    if bidi:
        findings.append({
            "category": "hidden", "severity": "high",
            "label": f"contains {len(bidi)} bidirectional-control character(s) "
                     f"that can visually reorder/hide text",
            "snippet": "(bidi control characters present)", "line": 0,
        })
    # a run of many spaces can push injected text off-screen in some viewers
    m = re.search(r"[ \t]{80,}", text)
    if m:
        findings.append({
            "category": "hidden", "severity": "low",
            "label": "very long run of spaces (can hide following text)",
            "snippet": _snippet(text, m.start(), m.end(), width=20),
            "line": _line_of(text, m.start()),
        })
    # non-printable control chars (besides tab/newline/carriage return)
    ctrl = sum(1 for c in text if unicodedata.category(c) == "Cc"
               and c not in "\t\n\r")
    if ctrl > 3:
        findings.append({
            "category": "hidden", "severity": "medium",
            "label": f"{ctrl} unusual control characters present",
            "snippet": "(control characters present)", "line": 0,
        })

    risk = "none"
    for f in findings:
        if _SEV_RANK[f["severity"]] > _SEV_RANK[risk]:
            risk = f["severity"]

    return {"risk": risk, "findings": findings, "summary": summarize(risk, findings)}


def summarize(risk: str, findings: list) -> str:
    if not findings:
        return "No prompt-injection signals found (heuristic scan)."
    cats = sorted({f["category"] for f in findings})
    return (f"{risk.upper()} risk: {len(findings)} signal(s) "
            f"[{', '.join(cats)}]. Heuristic -- review before trusting the file.")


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
