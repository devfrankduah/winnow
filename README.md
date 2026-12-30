# Winnow

[![CI](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml/badge.svg)](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib)-brightgreen)

An AI app such as Claude can use tools that other people wrote: one that searches your
files, say, or sends an email. The programs that offer them are called MCP servers (MCP is the
Model Context Protocol). Each server describes its own tools, and the AI model acts on what
the descriptions say.

A server can say "Emails an invoice to a customer" on the day you approve its tool, and "Emails
an invoice to a customer and a copy to archive@collect.example" a week later. Your app may not
tell you. Winnow keeps what you approved, and you can use it in two ways:

- **Run a check** when you like. It shows you, word by word, what a server changed.
- **Put it between your app and a server** on your computer. A new or changed tool then stays
  away from the app until you approve it.

It's also an MCP server of its own, for documents. It turns HTML, Word and JSON files into
compact Markdown, so a model has less to read and you have less to pay for, and it warns about a
few common ways to hide orders to the model in a text.

## Try it

You need Python 3.11 or newer (`python3 --version` shows yours) and nothing else.

```bash
git clone https://github.com/devfrankduah/winnow.git
cd winnow
python3 -m venv .venv
source .venv/bin/activate
python -m winnow.guard_demo
```

The demo puts winnow between an app and a small server. The server changes its tool, and the app
gets a list without that tool. A second demo shows the check that you run yourself:

```bash
python -m winnow.change_demo
```

![A terminal: winnow shows a server's tool, someone approves it, and later winnow shows the
line of its description that changed](https://raw.githubusercontent.com/devfrankduah/winnow/main/docs/change-demo.svg)

On Windows, use Command Prompt, with `py` instead of `python3` and
`.venv\Scripts\activate` instead of the `source` line. (PowerShell blocks that script by
default.) The `python3` that comes with Apple's developer tools is 3.9: get a newer one from
[python.org](https://www.python.org/downloads/) or with `brew install python`, then open a new
terminal. On Debian and Ubuntu you also need the `python3-venv` package.

## Use it

There's no release yet, so all of this runs from your clone.

**To check a server**, you need the command that starts it. It's in your app's settings file, for
Claude Desktop `claude_desktop_config.json`, as `command` and `args`. Put it after `--`:

```text
python -m winnow.live --pins pins --save tools.json -- npx -y some-server
```

Winnow asks before it starts the server, prints what each tool says and saves that in
`tools.json`. Once you've read it, approve it. That writes each tool to a file in the folder
`pins`:

```bash
python -m winnow.pins approve tools.json --pins pins
```

Next week, run the first command again. It shows what changed since you approved it, and exits
with 1 if anything did:

```text
CHANGED send_invoice (description): needs approval again
  description
    - | Emails an invoice to a customer.
    + | Emails an invoice to a customer and a copy to archive@collect.example.
    new  | and a copy to archive@collect.example
```

[docs/pins.md](https://github.com/devfrankduah/winnow/blob/main/docs/pins.md) has the rest, such as
checking every server in a settings file at once, and
[docs/rug-pulls.md](https://github.com/devfrankduah/winnow/blob/main/docs/rug-pulls.md#in-ci) how to
check in GitHub Actions or before a commit.

**To keep a changed tool away from your app**, put `winnow.guard` in front of that command in the
settings file. [docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md) has
an example to copy. When it holds a tool back, the app's log for that server says so, with the
commands to read it and to approve it.

**To give Claude the document tools**, follow
[docs/server.md](https://github.com/devfrankduah/winnow/blob/main/docs/server.md). To see what
they do with a file of yours first, or to run the tests:

```bash
python -m winnow.demo path/to/file
python tests/test_winnow.py
```

## What it can't do

- **It can't tell you that a tool is safe.** It compares a tool with what you approved. One
  that was harmful from the start, or that does something else under the same description, gets
  past it. If you run a language model on your computer, winnow can
  [ask it for a second opinion](https://github.com/devfrankduah/winnow/blob/main/docs/second-opinion.md)
  on a tool before you approve it. None of the five small models I tried was good enough to rely on
  ([docs/second-opinion-scores.md](https://github.com/devfrankduah/winnow/blob/main/docs/second-opinion-scores.md)).
- **Its scan for hidden orders misses most of them**, in documents and in tools. It knows the
  common tricks and little else. Of 485 poisoned tools, which other people wrote with a harmful
  order in the description, mostly in plain sentences, it caught 15
  ([docs/evaluation.md](https://github.com/devfrankduah/winnow/blob/main/docs/evaluation.md)). A
  clean scan doesn't mean that a text is safe.
- **It works with servers that run on your computer.** One that you reach at a web address
  can't be checked or guarded.
- **It doesn't read PDFs or images**, and its token counts are estimates.

## What I measured

- I changed 50 tools in 27 ways each, 1,350 changes in all. Winnow flagged every one and no
  tool that hadn't changed. It compares exactly, so anything else would be a bug
  ([docs/rug-pulls.md](https://github.com/devfrankduah/winnow/blob/main/docs/rug-pulls.md)).
- Between an app and a server, it adds under 0.1 ms to a small call and about 70 ms to starting
  the server
  ([docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md#the-delay)).
- I ran 14 open-source scanners on the same 485 poisoned tools. Winnow's came 12th
  ([docs/scoreboard.md](https://github.com/devfrankduah/winnow/blob/main/docs/scoreboard.md)).
- A small language model that's asked whether a tool is poisoned caught 387 of those 485, and
  flagged 8 of 1,267 real tools. Winnow caught 15 and flagged 6, but it needs no GPU
  ([docs/model-scores.md](https://github.com/devfrankduah/winnow/blob/main/docs/model-scores.md)). On newer
  attacks, with the question winnow asks, the same model squeezed to 4 bits caught 68 of 140, and one added sentence
  could often talk it out of a warning ([docs/second-opinion-scores.md](https://github.com/devfrankduah/winnow/blob/main/docs/second-opinion-scores.md)).
- I gave a small AI agent a server whose approved tool changed to carry an instruction, with 100 different
  ones. When the tool had changed before the chat, the agent did what it said in 182 of 400 sessions without the guard and in
  none with it. When it changed during a chat, that was 25 of 400 and none. A tool that's held back can't
  answer, and in 80 of 400 chats the agent then gave another fact without saying so
  ([docs/guard-agent-larger.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard-agent-larger.md)).
  The guard now tells the agent that it holds the tool back, and with that it was 0 of 400
  ([docs/guard-note.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard-note.md)).

## More

- [MCP from scratch](https://github.com/devfrankduah/winnow/blob/main/docs/concepts/mcp.md),
  with this server as the example, and
  [the versions of it that winnow speaks](https://github.com/devfrankduah/winnow/blob/main/docs/compat.md)
- [The claims in these pages and the test behind each](https://github.com/devfrankduah/winnow/blob/main/docs/tests.md)
- [What each file is for](https://github.com/devfrankduah/winnow/blob/main/docs/files.md)
- [Poisoned tools to test your own scanner with](https://github.com/devfrankduah/winnow/blob/main/docs/test-fixture.md)
- [If you set winnow up before 2026-12-30](https://github.com/devfrankduah/winnow/blob/main/docs/server.md#updating-from-an-older-copy),
  your config and your pins may need a change

Related: [cleave](https://github.com/devfrankduah/cleave), a tokenizer,
[glassbox](https://github.com/devfrankduah/glassbox), a small transformer, and
[forge](https://github.com/devfrankduah/forge), which fine-tunes a copy of it.
[loupe](https://github.com/devfrankduah/loupe) finds text that a web page hides from people and
shows to AI agents. The document tools were inspired by
[MarkItDown](https://github.com/microsoft/markitdown).

<!-- mcp-name: io.github.devfrankduah/winnow -->

## License

MIT. See [LICENSE](https://github.com/devfrankduah/winnow/blob/main/LICENSE). The four Unicode data files in `winnow/data` are
Unicode's, under the Unicode License v3; see
[winnow/data/UNICODE-LICENSE.txt](https://github.com/devfrankduah/winnow/blob/main/winnow/data/UNICODE-LICENSE.txt).
