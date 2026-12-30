# Changelog

## 0.1.0

Not released yet. This is what the first release has in it.

**Checking the tools of an MCP server**

- `winnow-pins` keeps each tool definition that you approve, in a file of its own. `check` compares
  a saved list of tools with those, shows what's new in each one and exits with 1 if anything needs
  approval. It spells out characters that a screen doesn't show.
- `winnow-live` starts a server on your computer, asks it for its tools, does the same check and
  stops it. It can also read the servers from a client's settings file, in 12 formats of 11 clients.
- `winnow-guard` runs between a client and a server. Until you approve it, a tool that's new is left
  out of every list that the client gets, and one that changed has a note in its place that tells the
  agent to ask you. Calls to either don't reach the server.
- With `--second-opinion`, `winnow-pins check` and `winnow-live` ask a language model that you run
  about each tool that needs approval. Its answer can add a line to the report and nothing else. None of
  the five small models I tried was good enough to rely on.
- A GitHub Action and a pre-commit hook run the check on a saved list.

**An MCP server for documents**

- `winnow-mcp` turns HTML, Word and JSON into compact Markdown and passes CSV on as it is. It
  estimates tokens, and warns about known ways to hide instructions in a text.
- It reads files from one folder, the one you name with `--root`, and none without that.
- It speaks MCP versions 2026-07-28, 2025-11-25, 2025-06-18 and 2024-11-05.

**What to know before you use it**

- The scan is version 3 of its rules. It caught 15 of 485 poisoned tools that other people wrote, and
  flagged 6 of 1,267 real ones. Don't take a clean scan for a safe text.
- The checks work for servers that run on your computer and talk over stdin and stdout. They can't
  check one at a web address.
- It needs Python 3.11 or newer and no other package. The tests run on Linux with Python 3.11 to
  3.15, and on Windows.
- Three things are different from copies of the repository from before 2026-12-30:
  [docs/server.md](https://github.com/devfrankduah/winnow/blob/main/docs/server.md#updating-from-an-older-copy)
  says what to change.
