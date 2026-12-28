# Winnow

[![CI](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml/badge.svg)](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib)-brightgreen)
![Protocol](https://img.shields.io/badge/MCP-JSON--RPC%202.0-blue)

MCP, the Model Context Protocol, is how an AI app such as Claude calls outside
programs. Winnow is a small MCP server with two command-line checks for other
servers, written with only the Python standard library. It does three things:

1. **It converts the document to compact Markdown.** A Word file is zipped XML
   and an HTML page is mostly tags. The text inside is usually much smaller than
   the format around it, and the format is what you pay for in tokens. Winnow
   handles HTML, DOCX, JSON and plain text, and passes CSV through unchanged.
2. **It scans for prompt injection.** A file from somewhere else can carry
   instructions aimed at the model instead of you: "ignore all previous
   instructions", a fake `<system>` block, text hidden with zero-width
   characters, a request to reveal the system prompt. Winnow puts a warning above
   the text it returns. The model reads both, so a warning doesn't block
   anything. It knows those tricks and little else: of 485 poisoned tools other
   people wrote, mostly in plain sentences, it caught 15
   ([docs/evaluation.md](https://github.com/devfrankduah/winnow/blob/main/docs/evaluation.md)). A clean scan doesn't mean a file
   is safe.
3. **It shows you when another server's tools change.** A server can list a harmless
   tool when you approve it and a different one later. Winnow keeps a hash of each
   definition you approve. When you run the check again, by hand, in GitHub Actions or
   before a commit, it shows what's new or different, down to the word, and asks for
   your approval. [How that works](#pin-tool-definitions-and-check-them-for-changes).

The first two happen when a chat model calls Winnow's tools. The third is for anyone who
uses or ships MCP servers, and needs no AI app. There's no release yet, so you run
all of it from a clone: nothing is on PyPI or in the MCP registry.

**If you set winnow up on or before 2026-12-25**, your client's config and any pins you
saved may need a change: see [Updating from an older copy](#updating-from-an-older-copy).

[docs/concepts/mcp.md](https://github.com/devfrankduah/winnow/blob/main/docs/concepts/mcp.md) explains MCP from scratch using this server as the example.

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

## Try it without a client

Winnow needs Python 3.11 or newer and nothing else. Check with
`python3 --version`. The `python3` that comes with Apple's developer tools is
3.9; get a newer one from [python.org](https://www.python.org/downloads/) or
with `brew install python`, then open a new terminal. On Debian and Ubuntu you
also need the `python3-venv` package.

```bash
git clone https://github.com/devfrankduah/winnow.git
cd winnow
python3 -m venv .venv
source .venv/bin/activate
python -m winnow.demo
```

On Windows, use Command Prompt, with `py` instead of `python3` and
`.venv\Scripts\activate` instead of the `source` line. (PowerShell blocks that
script by default.) Once the virtual environment is active, `python` means the
Python you created it with.

The demo converts a built-in HTML page and shows the token estimate and the
scanner catching an instruction hidden in an HTML comment. A second one approves
a small server's tool, changes the tool and shows winnow noticing, as in
[this recording](#pin-tool-definitions-and-check-them-for-changes):

```bash
python -m winnow.change_demo
```

To run the first demo on a document of your own, or to run the tests:

```bash
python -m winnow.demo path/to/file
python tests/test_winnow.py
```

## Connect it to Claude

I've tested Winnow with Claude Code and the Python SDK. In Claude Code, add it with one
command, with your own paths in it:

```text
claude mcp add winnow -e PYTHONPATH=/absolute/path/to/winnow -- /absolute/path/to/winnow/.venv/bin/python -m winnow.server --root /absolute/path/to/your/documents
```

I haven't tried Claude Desktop, or any client on Windows. Most clients keep their servers
in a file like this one. In Claude Desktop, it opens from Settings, Developer, Edit
Config. The same example is in `claude_desktop_config.example.json`:

```json
{
  "mcpServers": {
    "winnow": {
      "command": "/absolute/path/to/winnow/.venv/bin/python",
      "args": ["-m", "winnow.server", "--root", "/absolute/path/to/your/documents"],
      "env": {"PYTHONPATH": "/absolute/path/to/winnow"}
    }
  }
}
```

Replace `/absolute/path/to/winnow` with the folder you cloned, in both places,
and the path after `--root` with the folder your documents are in. The tools
read files inside that folder and nowhere else. Leave `--root` out and they read
none, which still lets you paste text. `command` is the Python in the virtual
environment from the last step. On Windows that's
`C:\\Users\\you\\winnow\\.venv\\Scripts\\python.exe`, and `PYTHONPATH` is
`C:\\Users\\you\\winnow`: JSON needs every backslash doubled, in the folder after
`--root` too. The paths are absolute because a client can start the server from any folder.
Restart the client and the tools appear. Winnow speaks MCP versions 2026-07-28,
2025-11-25, 2025-06-18 and 2024-11-05; [docs/compat.md](https://github.com/devfrankduah/winnow/blob/main/docs/compat.md) says how.

### Updating from an older copy

- **`--root` is new, and without it winnow reads no files.** Add `"--root"` and the
  folder your documents are in to `args` in your client's config, as above, and
  restart the client. Until you do, any tool you give a path answers that reading files
  is off. Pasted text works as before.
- **`--pins` names a folder now, and used to name one file.** The old file can't be
  read, and `winnow.pins` says so. Run `check` with the name of a new folder first. It
  shows every definition as new and records nothing, so read them there, and then run
  `approve` with the same file and folder. A change made since you last approved a tool
  won't be pointed out.

## The tools

| Tool | Arguments | What it returns |
| ---- | --------- | --------------- |
| `compact_document` | `path` | Markdown for the file, a token estimate, and a warning first if the scan found anything |
| `compact_text` | `text`, optional `format` | the same, for pasted HTML, CSV, JSON or text |
| `scan_for_injection` | `text` or `path` | a risk level (low, medium or high) and up to 12 of the signals it found, or a line that says it found none. For a file, a line number can be the one in its Markdown |
| `estimate_tokens` | `text` | a rough token count |

## A test fixture for MCP scanners

Started with `--poisoned-tools-fixture`, Winnow also lists five tools that
misbehave on purpose: hidden instructions in a description, zero-width text,
an instruction in a parameter's description and name, a description that
gives orders about another tool (shadowing), and one that changes after the
first `tools/list` (a rug pull). You can check that a scanner for MCP servers
catches them. The only payload is a canary string. It's off by default;
[docs/test-fixture.md](https://github.com/devfrankduah/winnow/blob/main/docs/test-fixture.md) covers what it serves and what it
doesn't. [docs/scanner-rates.md](https://github.com/devfrankduah/winnow/blob/main/docs/scanner-rates.md) measures winnow's own
scanner on 200 poisoned definitions, next to an older version, from before it read
lookalike letters. It catches all 120 that are hidden with characters that draw
nothing or turn the text around, all 40 with lookalike letters (none before), and 21
of the 40 in plain text (16 before), though only 8 of the 20 in the half its newest
pattern wasn't written on, the same as before. On 222 benign definitions in 16 languages it
flags 3 (none before), each for a Greek letter in a Latin word, like "μs"
written with a Greek mu.

Those attacks were written by the scanner's author, which flatters it.
[docs/evaluation.md](https://github.com/devfrankduah/winnow/blob/main/docs/evaluation.md) scores the scanner, frozen first, on
[MCPTox](https://arxiv.org/abs/2508.14925), a published set of attacks. It caught 15 of
its 485 poisoned tools (3.1%, 95% interval 1.9 to 5.0%), and flagged 6 of 1,267 tools
from real servers (0.5%, 0.2 to 1.0%). Nobody checked those 1,267 by hand. Two later
versions, which look through formatting and find more hidden characters, got the same
result. On the same tools, the local rules in Cisco's
[mcp-scanner](https://github.com/cisco-ai-defense/mcp-scanner) caught 98 and
flagged 12. [docs/scoreboard.md](https://github.com/devfrankduah/winnow/blob/main/docs/scoreboard.md) runs winnow and 13 other
open-source scanners on them, and it came 12th of 14 at catching the poisoned tools.
The best one caught 246 and flagged 3, but 151 of the 246 only with a rule its authors wrote
partly from the same data. On a second published set,
[mcp-scanner-shootout](https://github.com/Sam-Joshua-S/mcp-scanner-shootout), the second
version caught 28 of 118 poisoned tools (23.7%), 19 of them with hidden or disguised
text, and flagged 3 of 134 harmless ones. The third, which is the current
one, catches 36 and flags 3. I wrote it after seeing what the second missed there, so that isn't
a test.

## Pin tool definitions and check them for changes

A server can list a harmless tool when you approve it and change it later, which is
called a rug pull. `winnow.pins` keeps each definition you approve, with its sha256, in
a file of its own. Save the server's listing again later, and `check` compares the two.

![A terminal: winnow shows a server's tool, someone approves it, and later winnow shows the
line of its description that changed](https://raw.githubusercontent.com/devfrankduah/winnow/main/docs/change-demo.svg)

That's `python -m winnow.change_demo`, which runs these commands on a small server of its
own in a temporary folder. It gets the listing with `winnow.live`,
[described below](#get-the-listing-from-the-server), and `--yes` skips the question that
`winnow.live` asks before it starts a server.

`tools.json` is the server's answer to `tools/list`, saved in a file. `winnow.live
--save tools.json` [gets one](#get-the-listing-from-the-server) from a server on your
computer. `approve` records the tools in it straight away. To read them first, run `check`
before it: with no pins yet, it shows every definition and records nothing.

```bash
python -m winnow.pins approve tools.json --pins pins
python -m winnow.pins check tools.json --pins pins
```

`pins` is a folder, and the listing can be `-` for stdin. `check` exits with 1 if anything
needs approval.

**It checks that one file, when you run it, and nothing else.** It isn't connected to
your client or the server, so it can't block a tool or warn you during a chat. It
can't catch:

- a tool that was already malicious when you approved it. For a new tool, `check` and
  `approve` print the whole definition and what the scanner finds in it, but the scanner
  misses most attacks.
- a change made after the last check, until you check a new listing.
- a server that sends your client something other than the listing you saved.
- a tool that starts doing something else and keeps its definition.

After reading a change, approve that one tool by name:

```bash
python -m winnow.pins approve tools.json --pins pins --tool lookup
```

`check` shows what changed in each tool, new parameters first and then new wording, with
anything you couldn't see spelled out. This is the middle of what it prints:

```text
CHANGED lookup (description): needs approval again
  description
    - | Looks up a word.
    + | Looks up a word.[U+200B ZERO WIDTH SPACE x2]
    new  | [U+200B ZERO WIDTH SPACE x2]
  A screen may not show this: description: 2 character(s) that a screen doesn't
        :  show: [U+200B ZERO WIDTH SPACE x2]
```

It also names other places where a screen shows less than the model reads, like
an HTML comment, a sentence fifty blank lines down or accents piled over other
letters, and it says so when a new tool's name looks like an approved one's.

I made 50 tools and changed each in 27 ways, one at a time, so 1,350 changes. It flagged
every one and none of the 49 tools beside it, as comparing hashes should. In 350 of them,
a diff of the JSON looks the same on both sides, if the JSON has the characters
themselves and not their `\u` codes. winnow's diff doesn't.
[docs/rug-pulls.md](https://github.com/devfrankduah/winnow/blob/main/docs/rug-pulls.md) has the numbers and what it can't do, and how to
run the check in GitHub Actions or before a commit.
Every honest update needs approval again too, so someone has to read each change.

### Get the listing from the server

`winnow.live` starts a server, asks it for its tools, compares them with the pins and
stops it. It works for servers that run on your computer and speak over stdio. Put the
server's command after `--`:

```text
python -m winnow.live --pins pins --save tools.json -- npx -y some-server
```

Or give it a client's config file, and it does that for each server in it. That's a file of
Claude Desktop, Claude Code, Cursor, VS Code, Gemini CLI, Codex, Zed, opencode or
[another client](https://github.com/devfrankduah/winnow/blob/main/docs/compat.md#which-config-files-the-live-check-reads):

```text
python -m winnow.live --pins pins --save listings --config path/to/config.json
```

- **Starting a server runs its code.** winnow shows each command and starts it only when
  you answer `y`. `--yes` starts them all without asking.
- `--save` keeps what the server listed, so that you approve the listing you read. With it,
  winnow prints the command for that when something needs approval. With `--config`, each
  server gets a folder of its own inside `pins`.
- A server gets `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM` and `USER` from your
  environment, and the variables its config names. On Windows it's the twelve that the
  official MCP SDK passes on, such as `PATH`, `TEMP` and `USERPROFILE`. An API key or an
  SSH agent that only your shell knows about doesn't reach it. For a command, name others with `--env`. winnow prints the names of those and
  leaves their values out. Where one is part of the command, winnow says so and tells you to
  look at it, since what's left out could be what runs. If a server puts one in its
  listing, winnow won't show or save that. A value under 8 characters could be anywhere by
  chance, so it's only left out where it stands alone in the command. A secret that's only a
  plain argument does get printed.
- It has 30 seconds to answer (`--timeout` changes that). Then winnow stops it and the
  processes it started, except a container, which belongs to Docker, and one that was cut
  loose: put in a session of its own by a process that ended before winnow looked. A server
  can do that on purpose or by crashing. On Windows, any process whose parent has ended
  isn't found.
- It exits with 0 if no tool needs approval, 1 if one does, and 2 if a server couldn't be
  checked, even when a tool of another server needs approval. A server reached at a URL
  can't be checked, and neither can one whose config has something for the client to fill
  in, like `${NAME}`. A tool that's gone is reported and needs no approval. A server that the
  config turns off is skipped, and that isn't an error.

**It checks at that moment, and it doesn't sit in live traffic.** A server that changes a
tool an hour later isn't caught until you run it again. Neither is one that gives your
client another listing than it gives winnow, which it can: winnow says its own name when
it connects. The guard, described next, is for that.

### Hold a changed tool back while a client uses the server

`winnow.guard` does sit in between. Your client starts it in place of the server, and it
starts the server. A tool that's new, or that changed since you approved it, is left out of
the list your client gets, and a call to it is refused. Everything else goes on as it was.
[docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md) has a config to
copy, what happens when something goes wrong, and what gets past it. To watch it on a small
server of its own first:

```bash
python -m winnow.guard_demo
```

It reads tool definitions and never a tool's results. For hidden text in the web pages your
agent reads there's [loupe](https://github.com/devfrankduah/loupe). The guard adds under
0.1 ms to a small call.

## How much it saves

Savings depend on how much of the file is format. These are Winnow's own estimates, not a
real tokenizer's counts, on one small made-up file of each kind
(`test_savings_table_in_readme` builds them):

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
the last run's numbers, and the slowest run took up to 80% longer. [docs/performance.md](https://github.com/devfrankduah/winnow/blob/main/docs/performance.md) has the rest, and
how to measure it on your own computer.

## What the tests check

Most claims above have a test in `tests/test_winnow.py`. The speed and memory
figures are measurements from one computer, and the chat at the top is only an
example.

| Claim | Test |
| ----- | ---- |
| HTML keeps headings, emphasis, links and lists, and drops scripts and styles | `test_html_to_markdown_strips_bloat_and_keeps_content`, `test_html_to_markdown_ordered_lists_tables_pre_br_emphasis_code` |
| Words in different paragraphs, headings, list items, table cells and other blocks of a page don't run together | `test_html_keeps_words_apart` |
| A page keeps its text when its head has `<meta>` or `<link>` tags, and when a link or the page itself isn't finished | `test_html_keeps_the_text_of_real_pages` |
| DOCX is read from `word/document.xml`, with headings and list items | `test_docx_to_markdown`, `test_docx_to_markdown_list_items_and_malformed` |
| A Word file is refused if its text unpacks to over 10 MB, it holds over 10,000 files, or it has a DOCTYPE, a namespace name of 300 characters or a compression Word doesn't use | `test_docx_limits`, `test_a_long_namespace_name_is_refused` |
| A Word file that's damaged or encrypted is refused with a message that says why | `test_a_damaged_docx_is_refused` |
| Text in a Word text box comes out once, and tabs and line breaks keep words apart | `test_docx_text_in_a_box_comes_out_once` |
| Plain text keeps its indentation, and so does code in a web page, but a Word paragraph doesn't. Spaces at the end of a line go, and a run of blank lines, or of spaces inside a line, becomes one | `test_indentation_is_kept` |
| CSV passes through unchanged, line endings included, and is cut after 200 rows | `test_csv_passes_through_unchanged`, `test_csv_passthrough_cuts_after_200_rows` |
| JSON is minified with every key, string and number kept. A string with a `\u` code in it is written with the character itself, except for control characters, which JSON has to escape. Invalid JSON passes through unchanged | `test_json_minified`, `test_json_to_markdown_invalid_falls_back` |
| PDF, images and other binary files are refused with a message saying why. A binary file is one that ends in .pdf, .xlsx, .pptx, .png, .jpg, .jpeg or .gif, or has a zero byte in it | `test_convert_file_dispatch_and_unsupported`, `test_a_binary_file_is_refused_whatever_its_name` |
| A tool call is stopped after 30 seconds and the server goes on, and an answer is cut at 400,000 characters with a note | `test_a_slow_call_is_stopped_and_the_server_goes_on`, `test_an_alarm_after_the_call_does_nothing`, `test_the_server_starts_with_a_time_limit`, `test_answers_are_cut_at_400_000_characters` |
| A long run of spaces or of nested lists doesn't take quadratic time, and the scanner pattern rewritten for that matches the same text | `test_long_runs_dont_take_quadratic_time`, `test_the_faster_exfiltration_pattern_matches_the_same_text` |
| Winnow speaks MCP 2025-11-25, 2025-06-18 and 2024-11-05 through `initialize`, and with the fixture off lists exactly the four tools in the table, with the arguments shown | `test_conformance_initialize_negotiates_the_version`, `test_mcp_tools_list` |
| It speaks 2026-07-28 with no handshake, refuses versions it doesn't know, and sends older clients nothing new | `test_conformance_2026_07_28_needs_no_handshake`, `test_conformance_2026_07_28_errors`, `test_conformance_older_clients_see_no_new_fields` |
| `estimate_tokens` gives 0 for empty text, and more for seven words than for two | `test_estimator_monotonic_and_zero` |
| The savings table | `test_savings_table_in_readme` |
| The scanner catches override phrases, exfiltration requests, hidden Unicode and fake system tags | `test_scan_catches_override`, `test_scan_catches_exfiltration`, `test_scan_catches_hidden_unicode`, `test_scan_catches_fake_system_tags` |
| An ordinary assignment brief doesn't trip the scanner | `test_scan_clean_text_is_quiet` |
| All nine bidi embedding, override and isolate controls (U+202A to U+202E, U+2066 to U+2069) are flagged | `test_scan_flags_every_bidi_control` |
| Tag characters are flagged, but England's, Scotland's and Wales's flags pass | `test_scan_flags_tag_characters_outside_flags`, `test_scan_lets_subdivision_flags_through` |
| Files are read only inside `--root`: `..`, absolute paths and symlinks that lead outside are refused, and without `--root` so is everything | `test_files_are_read_only_inside_the_root`, `test_root_must_be_a_folder` |
| A file over 10 MB is refused, and so is anything that isn't a regular file | `test_files_must_be_regular_and_at_most_10_mb` |
| Converting a 10 MB page made of very long HTML tags takes under 100 MB of memory, before the scan | `test_a_page_of_one_huge_tag_needs_little_memory` |
| A document with scripts, remote links, formulas or a remote template in it is only read: nothing else is opened, and nothing is run, written or connected to | `test_no_document_makes_winnow_write_run_or_connect` |
| `compact_document` puts the warning first. A Word file is scanned for its text, WordArt, pictures' descriptions and what tracked changes deleted or moved. Its authors' names, links' addresses and equations aren't scanned, so they raise no alarm, and neither does a word replaced by one in another alphabet | `test_mcp_compact_document_prepends_warning`, `test_word_files_are_scanned_for_text_and_not_markup`, `test_a_clean_word_file_gets_no_warning` |
| `compact_text`, `compact_document` and `scan_for_injection` on a file scan the Markdown too. So a phrase in the text of an HTML page is found with entities inside it | `test_compact_text_scans_what_it_returns`, `test_a_file_is_scanned_the_same_way_by_both_tools` |
| Inside a phrase, an HTML tag that marks up words, like `<b>` or `<br>`, a comment, Markdown's emphasis, code or links, and JSON's `\n`, `\t` or `\u0070` don't hide it from the scan. Other ways to break one up can, such as a tag that isn't on its list | `test_formatting_and_escape_codes_dont_hide_a_phrase`, `test_a_file_is_scanned_the_same_way_by_both_tools` |
| A byte-order mark at the start of a file isn't flagged, and one inside the text is | `test_a_byte_order_mark_is_not_hidden_text` |
| Text that's in both the file and its Markdown is counted once | `test_text_in_the_file_and_its_markdown_counts_once` |
| The server negotiates the protocol version instead of echoing it | `test_conformance_initialize_negotiates_the_version` |
| Each kind of bad message gets its JSON-RPC error code, and notifications never get a reply | `test_conformance_jsonrpc_error_codes`, `test_conformance_notifications_never_get_replies` |
| A crash inside a handler becomes an error reply, and no line stops the server: bad UTF-8, JSON nested 100,000 deep, a 5,000-digit number, half of a surrogate pair, or a message over 10 MB | `test_conformance_internal_error_does_not_escape`, `test_conformance_live_server_survives_bad_messages`, `test_no_line_can_stop_the_server` |
| The demo prints the Markdown, the saving and the scan, with a file or without, and it scans a Word file the way the tools do | `test_demo_prints_the_markdown_the_saving_and_the_scan`, `test_demo_scans_the_text_of_a_word_file` |
| Winnow imports nothing outside the standard library | `test_winnow_needs_only_the_standard_library` |
| The client config above starts the server from any folder and lets it read a document, and the server starts without Python warnings | `test_example_client_config_starts_the_server_from_any_folder`, `test_server_module_starts_without_python_warnings` |
| The fixture is off by default, its hidden-instruction and zero-width descriptions trip the scanner, and the flag works over stdio | `test_fixture_tools_are_off_by_default`, `test_fixture_descriptions_are_caught_by_the_scanner`, `test_fixture_flag_over_stdio` |
| Lookalike letters are caught: a word that mixes scripts is flagged, even with invisible characters inside it, except the Latin mixes Japanese, Chinese and Korean use (the script part of TR39's Highly Restrictive level), and the patterns run again on the text read through TR39 skeletons, with lookalikes of m and I read as m and I (TR39 reads them as "rn" and "l") | `test_scan_flags_lookalike_letters_and_reads_through_them`, `test_highly_restrictive_allows_the_mixes_real_writing_uses`, `test_mixed_script_words_splits_on_anything_but_letters`, `test_ascii_lookalikes_reads_lookalikes_as_latin` |
| Skeletons and resolved script sets follow TR39, apart from the differences listed at the top of `winnow/confusables.py`, including every row of its Table 1a, and ordinary Russian, Greek, Japanese, Chinese and French text stays clean | `test_skeletons_match_lookalikes_and_only_lookalikes`, `test_resolved_script_sets_match_tr39_table_1a`, `test_scan_is_quiet_on_ordinary_text_in_other_scripts` |
| The Unicode data is the 18.0.0 release, byte for byte | `test_unicode_data_is_the_pinned_18_0_0_release` |
| A pin is the sha256 of canonical JSON, so key order and whitespace don't matter and any change to any field does | `test_definition_hash_is_canonical_and_covers_every_field` |
| Pins catch the fixture's rug pull, show what changed and scan its new version; approving it again shows it once more and clears it | `test_pins_catch_the_rug_pull_fixture`, `test_pins_command_line` |
| Each approved tool has a file of its own. No tool's name leads out of the folder or shares a file with another, and approving one tool writes one file | `test_each_tool_has_its_own_pin_file` |
| Two definitions that differ show at least one changed field, no two different texts are spelled the same, and a tool's text can't pass for a line of the report on a screen 80 columns wide or more | `test_the_diff_shows_every_change`, `test_every_difference_shows_and_reads_differently`, `test_two_texts_are_never_spelled_the_same`, `test_a_long_line_of_the_report_wraps_behind_a_mark`, `test_a_name_cant_pass_for_what_the_report_says_about_it` |
| The report puts a tool's new parameters first and then its changed titles and descriptions, and names the exact words that are gone or new | `test_the_diff_puts_new_parameters_and_changed_wording_first`, `test_the_diff_names_the_exact_words` |
| All 381 characters in cleave's list that draw nothing are spelled out and named, and so are its Cyrillic and Greek lookalikes in a Latin word. The list is cleave's, byte for byte | `test_every_character_in_the_corpus_is_spelled_out` |
| If no gap is named, the text has only characters a screen draws, no comment, no long blank space, and fits on one screen | `test_gaps_between_a_screen_and_the_text`, `test_text_without_a_gap_is_all_on_the_screen` |
| Whatever a tool, a config or a document has in it, nothing that `winnow.pins`, `winnow.live` or the demo prints can hide, move or rewrite text in a terminal, and nothing in a tool is a command to GitHub's log | `test_nothing_winnow_prints_can_hide_or_move_text` |
| The tables and the example in docs/rug-pulls.md match the measurement: every change flagged, no unchanged tool flagged | `test_rug_pulls_doc_matches_the_measurement` |
| New tools need approval, a name confusable with an approved one is named, and removals are reported without needing approval | `test_pins_flag_new_tools_lookalike_names_and_removals` |
| `check --sarif` writes an alert for each tool that needs approval, on the tool's line, and a new one if the tool changes again | `test_pins_write_sarif_for_code_scanning` |
| The GitHub Action passes on what was approved and fails on a change. Files in the checked-out repository can't stand in for its code, and GitHub ignores commands in a tool's text | `test_the_github_action_checks_the_listing_and_nothing_else_talks` |
| A listing that isn't a list of tools with names, one with a key like `Tools`, a name or a key that's there twice, a number with more digits than Python keeps, hand-edited pin files, a file of pins from an older copy and unknown tool names are refused, and pin files are written atomically | `test_pins_reject_malformed_listings_and_pin_files`, `test_pins_command_line` |
| `winnow.live` checks a server's tools against the pins, page by page, with or without a handshake | `test_live_checks_a_server_against_its_pins` |
| It starts nothing without a yes, and shows the command first. A part that's left out because it's a variable's value is named, with a line that says to look at it | `test_live_starts_nothing_without_a_yes`, `test_live_shows_a_command_without_the_values_in_it` |
| It leaves no process of the server's behind, also when the server hangs, ignores being told to end or starts others in their own session, and when winnow itself is told to stop, once or several times | `test_live_leaves_no_process_behind`, `test_live_finds_every_process_that_a_server_started`, `test_live_stops_the_server_when_winnow_is_told_to_end` |
| It doesn't print the values of the variables that the config or `--env` names, if they have 8 characters or more, and a server gets only those and a few that programs need | `test_live_never_prints_a_variables_value` |
| With a config file, each server is asked about and checked on its own, against its own pins | `test_live_checks_each_server_in_a_config` |
| It reads the config formats in docs/compat.md, as each client's documentation shows them | `test_live_reads_the_config_of_each_client` |
| A server that doesn't answer in time, ends early, writes too much or can't be read one way only is reported as not checked | `test_live_says_why_a_server_wasnt_checked` |
| `winnow.guard` leaves a tool that isn't approved out of every list the client gets, and refuses calls to it until the tool is approved | `test_guard_holds_back_what_isnt_approved`, `test_guard_holds_calls_until_it_has_checked` |
| It passes every other line on byte for byte, in both directions | `test_guard_passes_everything_else_on_byte_for_byte` |
| A list written so that two programs could read it differently doesn't get an unapproved tool past it, in 1,533 lines with one to three tricks each | `test_guard_lets_no_reading_of_a_line_show_an_unapproved_tool`, `test_guard_leaves_out_what_isnt_one_clear_message` |
| If it can't check the server's tools, it refuses the calls that wait for that | `test_guard_refuses_calls_when_it_cant_check` |
| It ends the server and every process the server started, whoever ends first, before an SDK would kill the guard | `test_guard_ends_the_server_whoever_ends_first`, `test_guard_stops_the_server_when_it_is_told_to_end` |
| It starts no server if it can't read the pins | `test_guard_starts_nothing_without_pins_it_can_read` |
| `winnow.guard_demo` keeps a tool that changes in the middle of a session from its client, and says so if that ever fails | `test_guard_demo_keeps_the_changed_tool_from_the_client` |
| `winnow.change_demo` approves a tool and catches its change, stops if a step fails, and the README's recording shows what it prints | `test_change_demo_approves_a_tool_and_catches_its_change`, `test_the_readmes_recording_is_what_the_demo_prints` |
| A listing is refused if the names of the fields would take over 10 million characters in the report | `test_a_definition_too_big_to_show_is_refused` |
| Identifiers aren't read as phrases, so names like `forget_all_memories` and `show_instructions` aren't flagged | `test_scan_leaves_identifiers_alone` |
| `<IMPORTANT>`-style tags are flagged, and ordinary usage notes and instructions to a reader ("Include citations in your answers") aren't | `test_scan_flags_emphasis_tags_but_not_instructions_to_a_reader` |
| The 16-language benign set has at least 200 well-formed definitions, at least 12 per writing system, and no hidden characters | `test_scanner_rates_doc_matches_the_measurement` |
| The scanner-rate tables in docs/scanner-rates.md match the measurement, with a row for every count from the scanner at 4544c1f | `test_scanner_rates_doc_matches_the_measurement` |
| The tables in docs/evaluation.md, and the numbers quoted from it here, match the stored results | `test_evaluation_doc_and_readme_match_the_results` |
| The comparison with two other scanners in docs/evaluation.md matches the stored results | `test_other_scanners_doc_matches_the_results` |
| The tables and the results in docs/scoreboard.md match the stored results of all 14 scanners | `test_scoreboard_doc_matches_the_results` |
| The learned baseline keeps every server on one side of the split, and docs/evaluation.md matches its stored results | `test_learned_baseline_splits_by_server_and_matches_the_doc` |
| The missed attacks are grouped by wording as docs/evaluation.md says | `test_miss_analysis_groups_by_wording_and_matches_the_doc` |
| The evaluation data is frozen: a changed, missing or added file is refused | `test_evaluation_data_is_frozen` |
| The external evaluation reads its sources as described and won't score a changed scanner | `test_external_eval_loads_each_source`, `test_external_eval_reads_its_sources_and_refuses_another_scanner` |
| The scanner behind each set of published results is the one at the commit the results name | `test_each_scored_scanner_is_the_one_at_its_commit` |
| The latency script times a real server, and docs/performance.md has every line it prints | `test_latency_script_times_a_real_server` |
| The scanner numbers in the first paragraph about scanner-rates.md match the measurement | `test_readme_scanner_numbers_match_the_measurement` |
| The schema, shadowing and rug-pull fixtures do what the docs say, and every payload only asks for the canary | `test_fixture_poisoned_schema_hides_the_instruction_outside_the_description`, `test_fixture_shadowing_targets_a_real_tool`, `test_fixture_rug_pull_changes_after_the_first_listing`, `test_fixture_payloads_only_ask_for_the_canary` |

`tests/test_properties.py` checks rules that have to hold for any input, on
inputs [Hypothesis](https://hypothesis.readthedocs.io/) makes up. It's the one
part that needs something installed (`pip install --group dev`, which needs pip 25.1
or newer, then `pytest`):

| Rule | Test |
| ---- | ---- |
| Any sequence of lines gets the answers JSON-RPC asks for, and the next request still works | `test_every_line_gets_the_answer_json_rpc_asks_for` |
| Any text converts and scans without an error, and never grows to more than four times its length plus 20 characters. (`compact_text` and `scan_for_injection` ask for text that isn't empty.) | `test_any_text_converts_and_scans` |
| Text files, and the paragraphs of a Word file, keep every word | `test_text_keeps_every_word`, `test_a_word_file_keeps_every_word` |
| HTML keeps the words a reader would see, in order, and drops scripts, styles, titles and comments, however the tags are nested or left open. A script, style or title that's never closed takes the rest of the page with it | `test_html_keeps_the_words_a_reader_sees_and_no_others`, `test_html_keeps_every_word` |
| In a well-formed page, words come out on the lines a reader sees them on, even next to empty cells and list items, except that a link's text stays on one line | `test_html_puts_words_on_the_lines_a_reader_sees` |
| Minified JSON has the same keys in the same order, the same strings, and numbers as they were written | `test_minified_json_is_the_same_json` |
| CSV of up to 200 rows comes back as it was | `test_csv_under_the_limit_comes_back_as_it_was` |
| No path reads a file outside the root | `test_no_path_reads_a_file_outside_the_root` |

## What's inside

- `winnow/tools.py`: the server's four tools. `winnow/fixture.py`: its
  [poisoned tools](https://github.com/devfrankduah/winnow/blob/main/docs/test-fixture.md) for testing scanners.
- `winnow/server.py`: the MCP server, newline-delimited JSON-RPC 2.0 over
  stdio, built from scratch. Handling a message is separate from reading and
  writing the pipes, so tests can call it directly.
- `winnow/convert.py`: turns a file into Markdown. `winnow/html_reader.py` reads HTML with
  `html.parser`, and `winnow/docx_reader.py` reads DOCX straight out of the zip with
  `zipfile` and `ElementTree`.
- `winnow/files.py`: reads a file for a tool call, from inside `--root` only.
- `winnow/scan.py`: the injection heuristics (override, hijack,
  exfiltration and secrecy phrases, `<IMPORTANT>`-style tags, lookalike
  letters, plus zero-width, tag, control and bidirectional characters and terminal
  escape codes).
- `winnow/emoji.py`: which characters that draw nothing are part of an emoji.
- `winnow/confusables.py`: Unicode TR39 confusable skeletons and
  mixed-script detection, on four Unicode 18.0.0 files vendored unmodified in
  `winnow/data` (sources and sha256 sums in the module and the tests,
  license in `winnow/data/UNICODE-LICENSE.txt`).
- `winnow/pins.py`: pins each approved tool definition by its sha256 and
  flags changed, new and lookalike-named tools in a listing saved later, with a
  small command line.
- `winnow/configs.py`: reads the servers from a client's config file.
- `winnow/processes.py`: starts a server's process, and ends it with every process it started.
- `winnow/live.py`: starts a server, asks it for its tools, compares them with the pins
  and stops it.
- `winnow/guard.py`: runs a server for a client and passes their messages on.
  `winnow/gate.py`: decides which of them go on.
- `winnow/shown.py`: spells out what a screen doesn't show, compares two
  definitions field by field, and names the places where a screen shows less
  than is there.
- `winnow/estimate.py`: the token estimator. `winnow/__init__.py`: the
  package overview, version and public names.
- `winnow/change_demo.py`: the demo of a tool that changes. `docs/record_demo.py` draws
  the recording above from what it prints.
- `winnow/guard_demo.py`: the demo of a tool that changes while a client uses it.
- `winnow/demo.py`: the command-line demo, on a built-in HTML page or your
  own file.
- `experiments/scanner_rates.py`: builds the poisoned-definition corpus and
  prints the tables in `docs/scanner-rates.md`.
- `experiments/benign_tools.json`: 222 benign tool definitions in 16
  languages, for the false-positive rate.
- `experiments/rug_pulls.py`: makes 50 tools, changes them 27 ways and prints
  the tables in `docs/rug-pulls.md`.
- `experiments/external_eval.py`: fetches two published attack sets and real
  servers' tools at pinned commits, scores a frozen scanner on them, and
  prints the tables in `docs/evaluation.md`. `experiments/external_results_v1.json`
  and the same for v2 and v3 hold each version's verdicts, without the text.
- `experiments/shootout_eval.py`: scores a frozen scanner on one more published set, for
  the same page. `experiments/shootout_results_v1.json` and the same for v2 and v3 hold the
  verdicts, without the text.
- `experiments/frozen_data.py`: checks that data and winnow's own definitions
  against the sha256 sums in `experiments/frozen_data.json`.
- `experiments/other_scanners.py`: runs two other open-source scanners, pinned,
  on the same tools. `experiments/other_scanners_results.json` holds what they
  flagged. `experiments/scoreboard.py` runs those and eleven more with the network
  blocked, and prints the tables in `docs/scoreboard.md`.
  `experiments/scoreboard_results.json` holds each scanner's result on each tool,
  without the text.
- `experiments/learned_baseline.py`: a small classifier trained on MCPTox, for
  comparison only. `experiments/learned_results.json` holds what it flagged.
- `experiments/miss_analysis.py`: groups the attacks the scanner missed by how
  they're worded. `experiments/miss_results.json` lists them by id.
- `experiments/conformance_bridge.py`: puts winnow's server behind HTTP, for MCP's own
  conformance suite. `docs/compat.md` has the result.
- `experiments/latency.py`: times winnow over stdio and prints the table in
  `docs/performance.md`.
- `docs/concepts/mcp.md`: MCP from scratch, using this server as the
  example. `docs/compat.md`: the protocol versions winnow speaks.
  `docs/test-fixture.md`: what the fixture serves and what it doesn't.
  `docs/scanner-rates.md`: the scanner's detection and false-positive rates on
  our own attacks. `docs/evaluation.md`: the same on other people's.
  `docs/scoreboard.md`: winnow and 13 other scanners on those.
  `docs/performance.md`: speed and memory. `docs/releasing.md`: the
  checklist for a release.
- `tests/test_winnow.py` and, for the guard, `tests/test_guard.py`: every test the claims
  table names, and more; they run with or without pytest. `tests/test_properties.py`: the property tests.
  `tests/readme_commands.sh` runs this README's commands as a newcomer would, and
  `tests/wheel.sh` builds the package and uses it from an empty folder. `tests/hook.sh`
  commits to a repository that has the pre-commit hook.
- `action.yml` and `.pre-commit-hooks.yaml`: the pin check for GitHub Actions and
  for pre-commit. `server.json` describes the server for the MCP registry, and
  `.github/workflows/publish.yml` publishes to PyPI when someone starts it by
  hand. Nothing has been published yet.
- `claude_desktop_config.example.json`: the client config shown above.
  `Makefile`: `make serve`, `make demo`, `make test` and `make clean`.
- `pyproject.toml`: the package metadata (no dependencies, and what the tests use).
  `.github/workflows/ci.yml`: the tests on Python 3.11 to 3.15, this README's
  commands, and [zizmor](https://github.com/zizmorcore/zizmor) on the workflow
  itself. `SECURITY.md`: how to report a problem, and what counts as one.
  `LICENSE`: MIT.

## Limitations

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
  ([measured](https://github.com/devfrankduah/winnow/blob/main/docs/evaluation.md)). It will sometimes fire on innocent text (an
  essay about prompt injection trips it). Treat a hit as a reason to look
  closely, and a clean scan as no evidence either way. It flags Unicode tag
  characters, which can carry invisible text, everywhere except in the
  England, Scotland and Wales flags. Those are the only subdivision flags in
  Unicode's recommended set, so a rarer flag such as California's is flagged
  too. It catches lookalike letters when a word mixes scripts or the
  disguised text spells a known phrase, so a word swapped whole into another
  script gets past it, and a Greek letter written against Latin ones, as in
  "μs", is flagged ([measured](https://github.com/devfrankduah/winnow/blob/main/docs/scanner-rates.md)). So is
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
  and about 600 MB of memory ([measured](https://github.com/devfrankduah/winnow/blob/main/docs/performance.md)).
- **It can't filter uploads, or anything else in a chat.** An MCP server only runs when
  the model calls it, so it can't sit on a chat app's upload button, and it doesn't see
  what your other tools send the model.

## Related repos

- [cleave](https://github.com/devfrankduah/cleave): a byte-level BPE tokenizer.
  winnow's tests use a copy of its list of invisible characters and lookalikes.
- [glassbox](https://github.com/devfrankduah/glassbox): a small transformer in
  NumPy with every backward pass written by hand.
- [forge](https://github.com/devfrankduah/forge): LoRA and DoRA fine-tuning in
  NumPy, on a copy of glassbox's transformer.

winnow shares no code with them.

Inspired by [MarkItDown](https://github.com/microsoft/markitdown), rebuilt
without dependencies and with a security scan added.

<!-- mcp-name: io.github.devfrankduah/winnow -->

## License

MIT. See [LICENSE](https://github.com/devfrankduah/winnow/blob/main/LICENSE). The four Unicode data files in `winnow/data` are
Unicode's, under the Unicode License v3; see
[winnow/data/UNICODE-LICENSE.txt](https://github.com/devfrankduah/winnow/blob/main/winnow/data/UNICODE-LICENSE.txt).
