# Winnow

[![CI](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml/badge.svg)](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml)

**A lightweight MCP server that shrinks what you feed a chat model — and checks
it isn't trying to hijack the model on the way in.** Pure Python standard
library, no dependencies. Connect it to Claude and call it as a tool.

Two jobs:

1. **Compact documents to Markdown.** A Word file is zipped XML, an HTML page is
   mostly tags, exported JSON is mostly whitespace. The *content* is small; the
   *encoding* is what costs tokens. Winnow converts HTML, DOCX, CSV, JSON, and
   text into clean Markdown, keeping the meaning while cutting the token count —
   typically **25–75%** on real documents.
2. **Scan for prompt injection.** A document you got from elsewhere (an
   assignment brief, a web page, a PDF-turned-text) can contain instructions
   aimed at the *model*, not you: "ignore all previous instructions", a fake
   `<system>` block, an invisible-unicode payload, a request to leak its prompt.
   Winnow flags these before the file reaches the model.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib)-brightgreen)
![Tests](https://img.shields.io/badge/tests-39%20passing-brightgreen)
![Protocol](https://img.shields.io/badge/MCP-JSON--RPC%202.0-blue)

---

## How it actually works (the honest version)

An MCP tool is called *by the model*, so Winnow **can't silently intercept files
you drag into the chat UI**. It saves tokens by being the thing you use *instead*
of uploading: point it at a file and it returns lean Markdown plus a measured
token saving, so the compact version enters the context window rather than the
bloated original.

```
You:    winnow this: /Users/me/assignment.docx
Claude: (calls compact_document)
Winnow: [warns if injection found] + clean markdown + "~4,100 -> ~1,300 tokens (saved 68%)"
```

## Try it without a client

```bash
python -m winnow.demo                 # built-in bloated + injected HTML sample
python -m winnow.demo path/to/file    # your own document
python tests/test_winnow.py           # the test suite (39 tests)
```

The zero-argument demo shows compaction, the token estimate, and the injection
scan catching a payload hidden in an HTML comment.

## Connect it to Claude

Add Winnow to your MCP client config (see `claude_desktop_config.example.json`):

```json
{
  "mcpServers": {
    "winnow": {
      "command": "python3",
      "args": ["-m", "winnow.server"],
      "cwd": "/absolute/path/to/winnow"
    }
  }
}
```

Restart the client and Winnow's tools appear.

## The tools

- **`compact_document`** `{path}` — convert a file to compact Markdown, auto-scan
  it, and report token savings. Prepends a warning if the file looks unsafe.
- **`compact_text`** `{text, format?}` — same, for pasted text/HTML/CSV/JSON.
- **`scan_for_injection`** `{text | path}` — just the security scan: returns a
  risk level (none/low/medium/high) and the specific signals found.
- **`estimate_tokens`** `{text}` — a rough token count.

## What's inside

- `server.py` — the MCP server: newline-delimited JSON-RPC 2.0 over stdio,
  implemented from scratch (`initialize`, `tools/list`, `tools/call`, `ping`).
  The message handler is a pure function, so it unit-tests without pipes.
- `convert.py` — the converters. DOCX is parsed by reading `word/document.xml`
  straight out of the zip with `ElementTree`; HTML via `html.parser`.
- `scan.py` — the prompt-injection heuristics (override / hijack / exfiltration /
  secrecy patterns, plus invisible-unicode and bidi-control detection).
- `estimate.py` — the token estimator.
- `demo.py`, `tests/`.

## Honest limitations

- **PDF and images are out of scope.** Reliable PDF text extraction and image OCR
  need heavy dependencies; Winnow stays stdlib-only and returns a clear message
  telling you to convert first. (This is the main thing MarkItDown does that
  Winnow deliberately doesn't.)
- **The token counts are estimates**, not a real tokenizer — good to within
  roughly 10–20%, which is enough to see that a conversion helped. Plug in a real
  tokenizer for exact numbers.
- **The injection scanner is heuristic.** It catches the known shapes of attack
  and the mechanical hiding tricks; it will occasionally fire on innocent text
  (an essay *about* prompt injection trips it) and cannot guarantee it will catch
  a novel, cleverly-worded attack. Treat a hit as "look closely", not a verdict.
- **It can't auto-intercept UI uploads** — by MCP's design, it's a tool you call,
  not a filter on the upload button (see "How it actually works" above).

Inspired by Microsoft's [MarkItDown](https://github.com/microsoft/markitdown),
rebuilt dependency-free and extended with a security scan.
