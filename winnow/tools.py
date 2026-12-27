"""
tools.py: the four tools that winnow's server offers, each with its description and schema.

They do two jobs: (1) shrink what enters context by converting documents to
compact Markdown and reporting token savings, and (2) scan text for prompt
injection. Compaction auto-scans and prepends a warning when a document looks like
it is trying to hijack the assistant. The model gets the document either way.

A tool is a function that takes its arguments and the folder winnow may read, and
returns an MCP tool result.
"""

from __future__ import annotations

import re

from . import convert, docx_reader, files, scan
from .estimate import estimate_tokens, savings


def ok(text):
    return {"content": [{"type": "text", "text": text}], "isError": False}


def err(text):
    return {"content": [{"type": "text", "text": "error: " + text}], "isError": True}


def _warn_header(result):
    """If a scan found anything, build a warning banner to prepend to output."""
    if result["risk"] == "none":
        return ""
    return ("[winnow] WARNING: possible prompt injection in this document.\n"
            + scan.format_report(result) + "\n\n---\n\n")


def scan_file(raw: str, markdown: str, kind: str) -> dict:
    """Scan a converted file: its Markdown, and what the conversion left out."""
    if kind == "docx":
        return scan.scan_conversion(markdown, docx_reader.every_text(raw))
    return scan.scan_conversion(raw, markdown)


def _tool_compact_document(args, root):
    path = args.get("path", "")
    if not path:
        return err("provide a 'path' to the document to compact")
    try:
        md, kind, raw = convert.convert_bytes(files.read_confined(path, root), path)
    except ValueError as e:
        return err(str(e))
    warn = _warn_header(scan_file(raw, md, kind))
    s = savings(raw, md)
    action = " -> markdown"
    if kind == "csv":
        action = " passed through unchanged" if md == raw else " cut after 200 rows"
    header = ("[winnow] " + kind + action + " | ~" + str(s["tokens_before"])
              + " tokens -> ~" + str(s["tokens_after"]) + " (saved ~"
              + str(s["saved"]) + ", " + str(s["percent"]) + "%). Estimate.\n\n")
    return ok(warn + header + md)


def _tool_compact_text(args, root):
    text = args.get("text", "")
    fmt = (args.get("format") or "auto").lower()
    if not text:
        return err("provide 'text' to compact")
    kind = fmt if fmt in ("html", "csv", "json", "text") else _guess_kind(text)
    md = convert.convert_text(text, kind)
    warn = _warn_header(scan.scan_conversion(text, md))
    s = savings(text, md)
    header = ("[winnow] treated as " + kind + " | ~" + str(s["tokens_before"])
              + " -> ~" + str(s["tokens_after"]) + " tokens (saved ~"
              + str(s["saved"]) + ", " + str(s["percent"]) + "%). Estimate.\n\n")
    return ok(warn + header + md)


def _tool_scan_for_injection(args, root):
    text = args.get("text", "")
    path = args.get("path", "")
    if path:
        try:
            markdown, kind, raw = convert.convert_bytes(files.read_confined(path, root), path)
        except ValueError as e:
            return err(str(e))
        return ok(scan.format_report(scan_file(raw, markdown, kind)))
    if not text:
        return err("provide 'text' or a 'path' to scan")
    return ok(scan.format_report(scan.scan_text(text)))


def _tool_estimate_tokens(args, root):
    text = args.get("text", "")
    n = estimate_tokens(text)
    return ok("~" + str(n) + " tokens (rough estimate; " + str(len(text)) + " chars).")


# How JSON begins, whether or not the rest of it is valid: JSON Lines and an answer
# that was cut off come back unchanged, while "[2026-01-01] start" in a log is text.
# Python writes NaN and Infinity, though JSON doesn't have them.
_JSON_START = re.compile(r"""\{|\[\s*(?:["{\[\]]|(?:-?\d[\d.]*(?:e[+-]?\d+)?|true|false|null|nan|-?infinity)\s*[,\]])""")


def _guess_kind(text):
    t = text.lstrip()[:400].lower()
    if t.startswith("<") and ("</" in text or "/>" in text):
        return "html"
    return "json" if _JSON_START.match(t) else "text"


TOOLS = {
    "compact_document": (
        "Convert a document on disk (HTML, DOCX, JSON, TXT/MD) into compact "
        "Markdown so it costs far fewer tokens than uploading the raw file, and "
        "automatically scan it for prompt injection. CSV is already compact, so "
        "it comes back unchanged, cut after 200 rows. Returns the Markdown, an "
        "estimated token saving, and a warning if the file looks unsafe. Use this "
        "instead of attaching a large file.",
        {"type": "object",
         "properties": {"path": {"type": "string",
                                 "description": "Path to the document, inside the folder "
                                                "winnow was started with. A relative "
                                                "path starts there."}},
         "required": ["path"]},
        _tool_compact_document,
    ),
    "compact_text": (
        "Compact pasted text/HTML/JSON into lean Markdown to save context "
        "tokens (also scans for prompt injection); CSV comes back unchanged, "
        "cut after 200 rows. "
        "Give 'text' and optionally "
        "'format' (html|csv|json|text; default auto-detect).",
        {"type": "object",
         "properties": {"text": {"type": "string"},
                        "format": {"type": "string",
                                   "enum": ["auto", "html", "csv", "json", "text"]}},
         "required": ["text"]},
        _tool_compact_text,
    ),
    "scan_for_injection": (
        "Scan a document ('path') or a chunk of 'text' for prompt-injection "
        "attempts: instruction overrides, role hijacks, prompt-exfiltration, "
        "secrecy instructions, lookalike letters, and "
        "hidden/invisible characters. Heuristic; "
        "returns a risk level and the specific signals found.",
        {"type": "object",
         "properties": {"text": {"type": "string"},
                        "path": {"type": "string",
                                 "description": "Path to a file inside the folder winnow "
                                                "was started with."}}},
        _tool_scan_for_injection,
    ),
    "estimate_tokens": (
        "Rough estimate of how many tokens a piece of text will cost.",
        {"type": "object",
         "properties": {"text": {"type": "string"}},
         "required": ["text"]},
        _tool_estimate_tokens,
    ),
}
