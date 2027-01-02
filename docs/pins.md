# Approving a server's tools

A server can list a harmless tool when you approve it and change it later, which is
called a rug pull. `winnow.pins` keeps each definition you approve, with its sha256, in
a file of its own. Save the server's listing again later, and `check` compares the two.

![A terminal: winnow shows a server's tool, someone approves it, and later winnow shows the
line of its description that changed](change-demo.svg)

That's `python -m winnow.change_demo`, which runs these commands on a small server of its
own in a temporary folder and answers `approve` itself. It gets the listing with `winnow.live`,
[described below](#get-the-listing-from-the-server), and `--yes` skips the question that
`winnow.live` asks before it starts a server.

`tools.json` is the server's answer to `tools/list`, saved in a file. `winnow.live
--save tools.json` [gets one](#get-the-listing-from-the-server) from a server on your
computer. `approve` shows the tools in it and records them once you type `approve`. `check` only
shows them: with no pins yet, that's every definition.

```bash
python -m winnow.pins approve tools.json --pins pins
python -m winnow.pins check tools.json --pins pins
```

Run them in a folder whose files you trust. Python looks for its own modules there first, so it would run a
`json.py` that someone else put there. Once winnow is installed, `python -P -m winnow.pins` prevents that, and
the commands that winnow prints for you have the `-P` in them.

`pins` is a folder. `check` exits with 1 if anything needs approval, and it can read the listing
from stdin, as `-`.

**Approving takes someone at a terminal.** In a script, in CI, or when an agent runs the command, there's
nobody to ask, so `approve` records nothing and exits with 2. With any other answer it records nothing and exits
with 1. No option skips the question: whoever could use it would be the one approving. An agent with
full access to your shell [can still get around it](../SECURITY.md#what-doesnt).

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
[docs/rug-pulls.md](rug-pulls.md) has the numbers and what it can't do, and how to
run the check in GitHub Actions or before a commit.
Every honest update needs approval again too, so someone has to read each change.

## Get the listing from the server

`winnow.live` starts a server, asks it for its tools, compares them with the pins and
stops it. It works for servers that run on your computer and speak over stdio. Put the
server's command after `--`:

```text
python -m winnow.live --pins pins --save tools.json -- npx -y some-server
```

Or give it a client's config file, and it does that for each server in it. That's a file of
Claude Desktop, Claude Code, Cursor, VS Code, Gemini CLI, Codex, Zed, opencode or
[another client](compat.md#which-config-files-the-live-check-reads):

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
  can do that on purpose or by crashing. On Windows, only one that the server
  started outside its [job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) goes on.
- It exits with 0 if no tool needs approval, 1 if one does, and 2 if a server couldn't be
  checked, even when a tool of another server needs approval. A server reached at a URL
  can't be checked, and neither can one whose config has something for the client to fill
  in, like `${NAME}`. A tool that's gone is reported and needs no approval. A server that the
  config turns off is skipped, and that isn't an error.

**It checks at that moment, and it doesn't sit in live traffic.** A server that changes a
tool an hour later isn't caught until you run it again. Neither is one that gives your
client another listing than it gives winnow, which it can: winnow says its own name when
it connects. The guard, described next, is for that.

## Hold a changed tool back while a client uses the server

`winnow.guard` does sit in between. Your client starts it in place of the server, and it
starts the server. A tool that's new is left out of the list your client gets. One that changed
since you approved it has a note in its place, which tells your agent to ask you, though
[not every model does](guard.md#what-your-agent-is-told). Calls to either don't reach the server, and
everything else goes on as it was.
[docs/guard.md](guard.md) has a config to
copy, what happens when something goes wrong, and what gets past it. To watch it on a small
server of its own first:

```bash
python -m winnow.guard_demo
```

It reads tool definitions and never a tool's results. For hidden text in the web pages your
agent reads there's [loupe](https://github.com/devfrankduah/loupe). The guard adds under
0.1 ms to a small call.
