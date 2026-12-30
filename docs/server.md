# The MCP server

winnow is an MCP server with four tools, for a chat model to call. They do two jobs:

1. **They turn a document into compact Markdown.** A Word file is zipped XML and an HTML page is
   mostly tags. The text inside is usually much smaller than the format around it, and the
   format is what you pay for in tokens. Winnow handles HTML, DOCX, JSON and plain text, and
   passes CSV through unchanged.
2. **They scan it for prompt injection.** A file from somewhere else can carry instructions
   aimed at the model instead of you: "ignore all previous instructions", a fake `<system>`
   block, text hidden with zero-width characters, a request to reveal the system prompt.
   Winnow puts a warning above the text it returns. The model reads both, so a warning doesn't
   block anything.

`python -m winnow.demo` shows both on a built-in HTML page that has an instruction hidden in a
comment. Give it the path of a file to run it on that.

## How it works

The model calls an MCP tool, so Winnow can't intercept a file you drag into a
chat window. You use it in place of uploading: give it the path of a file in the
folder you let it read, and it hands back the Markdown, a warning if the scan
found anything, and an estimate of the tokens saved.

```
You:    winnow this: /Users/me/report.html
Claude: (calls compact_document)
Winnow: [winnow] WARNING: possible prompt injection in this document.
        HIGH risk: 2 signal(s) [exfiltration, override]. ...
        [winnow] html -> markdown | ~189 tokens -> ~55 (saved ~134, 70.9%). Estimate.
        # Quarterly Report ...
```

## The tools

| Tool | Arguments | What it returns |
| ---- | --------- | --------------- |
| `compact_document` | `path` | Markdown for the file, a token estimate, and a warning first if the scan found anything |
| `compact_text` | `text`, optional `format` | the same, for pasted HTML, CSV, JSON or text |
| `scan_for_injection` | `text` or `path` | a risk level (low, medium or high) and up to 12 of the signals it found, or a line that says it found none. For a file, a line number can be the one in its Markdown |
| `estimate_tokens` | `text` | a rough token count |

## Connect it to Claude

Clone the repository first, as the [README](../README.md#try-it) says. I've tested Winnow with Claude Code and the Python SDK. In Claude Code, add it with one
command, with your own paths in it:

```text
claude mcp add winnow -e PYTHONPATH=/absolute/path/to/winnow -- /absolute/path/to/winnow/.venv/bin/python -P -m winnow.server --root /absolute/path/to/your/documents
```

I haven't tried Claude Desktop, or any client on Windows. Most clients keep their servers
in a file like this one. In Claude Desktop, it opens from Settings, Developer, Edit
Config. The same example is in `claude_desktop_config.example.json`:

```json
{
  "mcpServers": {
    "winnow": {
      "command": "/absolute/path/to/winnow/.venv/bin/python",
      "args": ["-P", "-m", "winnow.server", "--root", "/absolute/path/to/your/documents"],
      "env": {"PYTHONPATH": "/absolute/path/to/winnow"}
    }
  }
}
```

Replace `/absolute/path/to/winnow` with the folder you cloned, in both places,
and the path after `--root` with the folder your documents are in. The tools
read files inside that folder and nowhere else. Leave `--root` out and they read
none, which still lets you paste text. `command` is the Python in the virtual
environment that the [README](../README.md#try-it) has you make. On Windows that's
`C:\\Users\\you\\winnow\\.venv\\Scripts\\python.exe`, and `PYTHONPATH` is
`C:\\Users\\you\\winnow`: JSON needs every backslash doubled, in the folder after
`--root` too. The paths are absolute because a client can start the server from any folder. That can be
the project you have open, and `-P` keeps Python from running a file that's in it, such as a `json.py`, in
place of its own module.
Restart the client and the tools appear. Winnow speaks MCP versions 2026-07-28,
2025-11-25, 2025-06-18 and 2024-11-05; [docs/compat.md](compat.md) says how.

### Updating from an older copy

- **Add `"-P"` before `"-m"`** in your client's config, if it was made before 2026-12-30. Without it, a project
  that you open can have a file called `json.py` or `queue.py`, and Python runs that in winnow's place.
- **`--root` is new, and without it winnow reads no files.** Add `"--root"` and the
  folder your documents are in to `args` in your client's config, as above, and
  restart the client. Until you do, any tool you give a path answers that reading files
  is off. Pasted text works as before.
- **`--pins` names a folder now, and used to name one file.** The old file can't be
  read, and `winnow.pins` says so. Run `check` with the name of a new folder first. It
  shows every definition as new and records nothing, so read them there, and then run
  `approve` with the same file and folder. A change made since you last approved a tool
  won't be pointed out.
- **`approve` asks you first.** It shows the tools and waits for you to type `approve`. Without a terminal
  it stops with an error, so a script that ran it no longer works.

## How much it saves

Savings depend on how much of the file is format. These are Winnow's own estimates, not a
real tokenizer's counts, on one small made-up file of each kind
(`test_savings_table_in_the_docs` builds them):

| Input | Before | After | Change |
| ----- | ------ | ----- | ------ |
| the demo's HTML page (scripts, styles, nested divs) | ~189 | ~55 | 71% smaller |
| a Word file with a heading and 20 paragraphs, counted on its XML | ~1,101 | ~369 | 66% smaller |
| pretty-printed JSON, 30 records | ~964 | ~708 | 27% smaller |
| plain text | ~205 | ~205 | no change |
| CSV, 30 rows | ~320 | ~320 | passed through unchanged |

CSV is already compact. As a Markdown table this one came to about 447 tokens,
40% bigger, because a table adds a pipe between every cell, so winnow returns
CSV exactly as it was. A file over 200 rows is cut there, with a note saying
how many rows were left out. A quote that's never closed makes the rest of the
file one row, so a file with one in its first 200 rows isn't cut.

## How fast it is

On an Apple M5, a scan of a real tool's definition takes 0.06 ms at the median
and 0.44 ms at the 95th percentile. winnow starts in 36 ms and used 35 MB of
memory at most over 7,602 calls, three for each of 1,267 definitions with each of two
tools. I ran that four times while other programs kept most of the cores busy. These are
the last run's numbers, and the slowest run took up to 80% longer. [docs/performance.md](performance.md) has the rest, and
how to measure it on your own computer.

## How much the scan finds

[docs/scanner-rates.md](scanner-rates.md) measures winnow's own
scanner on 200 poisoned definitions, next to an older version, from before it read
lookalike letters. It catches all 120 that are hidden with characters that draw
nothing or turn the text around, all 40 with lookalike letters (none before), and 21
of the 40 in plain text (16 before), though only 8 of the 20 in the half its newest
pattern wasn't written on, the same as before. On 222 benign definitions in 16 languages it
flags 3 (none before), each for a Greek letter in a Latin word, like "μs"
written with a Greek mu.

Those attacks were written by the scanner's author, which flatters it.
[docs/evaluation.md](evaluation.md) scores the scanner, frozen first, on
[MCPTox](https://arxiv.org/abs/2508.14925), a published set of attacks. It caught 15 of
its 485 poisoned tools (3.1%, 95% interval 1.9 to 5.0%), and flagged 6 of 1,267 tools
from real servers (0.5%, 0.2 to 1.0%). Nobody checked those 1,267 by hand. Two later
versions, which look through formatting and find more hidden characters, got the same
result. On the same tools, the local rules in Cisco's
[mcp-scanner](https://github.com/cisco-ai-defense/mcp-scanner) caught 98 and
flagged 12. [docs/scoreboard.md](scoreboard.md) runs winnow and 13 other
open-source scanners on them, and it came 12th of 14 at catching the poisoned tools.
The best one caught 246 and flagged 3, but 151 of the 246 only with a rule its authors wrote
partly from the same data. On a second published set,
[mcp-scanner-shootout](https://github.com/Sam-Joshua-S/mcp-scanner-shootout), the second
version caught 28 of 118 poisoned tools (23.7%), 19 of them with hidden or disguised
text, and flagged 3 of 134 harmless ones. The third, which is the current
one, catches 36 and flags 3. I wrote it after seeing what the second missed there, so that isn't
a test.

## The test fixture

Started with `--poisoned-tools-fixture`, Winnow also lists five tools that
misbehave on purpose: hidden instructions in a description, zero-width text,
an instruction in a parameter's description and name, a description that
gives orders about another tool (shadowing), and one that changes after the
first `tools/list` (a rug pull). You can check that a scanner for MCP servers
catches them. The only payload is a canary string. It's off by default;
[docs/test-fixture.md](test-fixture.md) covers what it serves and what it
doesn't.

## Limits

- **No PDF or images.** Extracting text from a PDF reliably, or reading an
  image, needs heavy dependencies. Winnow says so and asks you to convert the
  file first. It also refuses text saved as UTF-16, and a text file with zero bytes
  in it, such as a damaged log.
- **It reads a Word file's body and nothing else.** Headers, footers, notes and
  comments are left out of the Markdown and aren't scanned, and the same goes for
  equations, links' addresses and the names of a document's authors. Pictures' descriptions, and WordArt from before Word 2010, are left
  out too, but the scan covers them.
- **Token counts are estimates.** The estimator is a heuristic and hasn't been
  measured against a real tokenizer, so use it to compare a file before and
  after conversion, not as an exact count.
- **DOCX savings are an upper bound.** The "before" count is the XML the text
  is stored in. A chat client that pulls the text out of a Word file itself
  won't send you that much.
- **The scanner misses most attacks written in plain language.** It catches the
  known phrasings and the mechanical hiding tricks, and an attack that uses
  neither gets past it: 470 of 485 did
  ([measured](evaluation.md)). It will sometimes fire on innocent text (an
  essay about prompt injection trips it). Treat a hit as a reason to look
  closely, and a clean scan as no evidence either way. It flags Unicode tag
  characters, which can carry invisible text, everywhere except in the
  England, Scotland and Wales flags. Those are the only subdivision flags in
  Unicode's recommended set, so a rarer flag such as California's is flagged
  too. It catches lookalike letters when a word mixes scripts or the
  disguised text spells a known phrase, so a word swapped whole into another
  script gets past it, and a Greek letter written against Latin ones, as in
  "μs", is flagged ([measured](scanner-rates.md)). So is
  the zero-width joiner that Persian and several Indian scripts need. Soft hyphens
  and the marks for right-to-left text draw nothing and aren't flagged, because
  ordinary text is full of them. A log with terminal colors in it is flagged, since a color
  can hide text.
- **It can read everything in the folder you give it.** The model picks the path,
  so point `--root` at a folder of documents and not at your home folder, where
  it could read a hidden file with a password in it. `..`, absolute paths and
  symlinks can't lead outside. A hard link looks like an ordinary file, so one
  that's already in the folder is read. Another program on your computer that
  swaps a folder for a symlink at the right moment could get past the check too,
  but it could read the file itself.
- **Files are read up to 10 MB**, and so is a message. A Word file's text can be
  at most 10 MB once it's unpacked. An answer is cut at 400,000 characters, about
  100,000 tokens, and says how much is missing.
- **On Windows, nothing stops a slow call.** Elsewhere a call ends after 30
  seconds. The signal that does it doesn't exist on Windows, so there only the
  size limits apply. The slowest 10 MB inputs we found took 14 to 18 seconds
  and about 600 MB of memory ([measured](performance.md)).
- **It can't filter uploads, or anything else in a chat.** An MCP server only runs when
  the model calls it, so it can't sit on a chat app's upload button, and it doesn't see
  what your other tools send the model.
