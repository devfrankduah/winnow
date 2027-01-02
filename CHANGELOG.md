# Changelog

## 0.1.0

The first release, on 2026-12-30. This is what it has in it.

**Checking the tools of an MCP server**

- `winnow-pins` keeps each tool definition that you approve, in a file of its own. `check` compares
  a saved list of tools with those, shows what's new in each one and exits with 1 if anything needs
  approval. It spells out characters that a screen doesn't show. `approve` asks you to type an answer at
  a terminal, so an agent or a script can't approve a tool by just running the command.
- `winnow-live` starts a server on your computer, asks it for its tools, does the same check and
  stops it. It can also read the servers from a client's settings file, in 12 formats of 11 clients.
- `winnow-guard` runs between a client and a server. Until you approve it, a tool that's new is left
  out of every list that the client gets, and one that changed has a note in its place that tells the
  agent to ask you. Calls to either don't reach the server.
- `winnow-live` and `winnow-guard` stop the server together with the programs it started.
  [docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md#when-something-goes-wrong) names the
  exceptions.
- A GitHub Action and a pre-commit hook run the check on a saved list.
- `winnow-guard-setup` shows how to put the guard in front of the servers in a client's settings file, or does it
  and keeps a copy of the file.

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
- An agent that has full access to your shell can still approve a tool, for example by editing its file.
  Keep the folder of pins where your agent can't write.
- The note in place of a changed tool doesn't work with every model. One that I tried still often didn't say
  that anything was missing.
- It needs Python 3.11 or newer and no other package. The tests run on Linux with Python 3.11 to
  3.15, and on Windows.
- Four things are different from copies of the repository from before 2026-12-30:
  [docs/server.md](https://github.com/devfrankduah/winnow/blob/main/docs/server.md#updating-from-an-older-copy)
  says what to change.
