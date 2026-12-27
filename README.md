# Winnow

[![CI](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml/badge.svg)](https://github.com/devfrankduah/winnow/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib)-brightgreen)

An AI app such as Claude can use tools that other people wrote: one that searches your
files, say, or sends an email. The programs that offer them are called MCP servers (MCP is the
Model Context Protocol). Each server describes its own tools, and the AI model acts on what
the descriptions say.

A server can show a harmless description on the day you approve a tool and a different one
later, such as "Emails an invoice to a customer and a copy to this address". Your app may not
tell you. Winnow does:

- It keeps each description you approve and shows you, word by word, what changed.
- It can run between your app and a server on your computer, and keep a new or changed tool
  away from the app until you approve it.
- It's also an MCP server of its own. It turns HTML, Word and JSON files into compact Markdown,
  which costs fewer tokens, and looks for orders to the model that are hidden in the text.

## Try it

You need Python 3.11 or newer (`python3 --version` shows yours) and nothing else.

```bash
git clone https://github.com/devfrankduah/winnow.git
cd winnow
python3 -m venv .venv
source .venv/bin/activate
python -m winnow.guard_demo
```

The demo starts a small server that changes its tool while an app is using it, and shows what
the app gets. This is another one, which does the approving and checking by hand:

![A terminal: winnow shows a server's tool, someone approves it, and later winnow shows the
line of its description that changed](https://raw.githubusercontent.com/devfrankduah/winnow/main/docs/change-demo.svg)

```bash
python -m winnow.change_demo
```

On Windows, use Command Prompt, with `py` instead of `python3` and
`.venv\Scripts\activate` instead of the `source` line. (PowerShell blocks that script by
default.) The `python3` that comes with Apple's developer tools is 3.9: get a newer one from
[python.org](https://www.python.org/downloads/) or with `brew install python`, then open a new
terminal. On Debian and Ubuntu you also need the `python3-venv` package.

## Use it

There's no release yet, so all of this runs from your clone.

**To see what a server's tools say, and approve them**, put the server's own command after `--`:

```text
python -m winnow.live --pins pins --save tools.json -- npx -y some-server
```

Winnow asks before it starts the server, prints each description and saves the list. Then:

```bash
python -m winnow.pins approve tools.json --pins pins
python -m winnow.pins check tools.json --pins pins
```

`check` says what changed since you approved it, and exits with 1 if anything did.
[docs/pins.md](https://github.com/devfrankduah/winnow/blob/main/docs/pins.md) has the rest, and
[docs/rug-pulls.md](https://github.com/devfrankduah/winnow/blob/main/docs/rug-pulls.md#in-ci) how
to run it in GitHub Actions or before a commit.

**To keep a changed tool away from your app**, have the app start `winnow.guard` in place of the
server. [docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md) has a
config to copy.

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
  past it.
- **Its scan for hidden orders misses most of them.** It knows the common tricks and little
  else: of 485 poisoned tools other people wrote, mostly in plain sentences, it caught 15
  ([docs/evaluation.md](https://github.com/devfrankduah/winnow/blob/main/docs/evaluation.md)). A
  clean scan doesn't mean that a text is safe.
- **It works with servers that run on your computer.** One that you reach at a web address
  can't be checked or guarded.
- **It doesn't read PDFs or images**, and its token counts are estimates.

## What I measured

- I changed 50 tools in 27 ways each, 1,350 changes in all. Winnow flagged every one and no
  tool that hadn't changed, as comparing hashes should
  ([docs/rug-pulls.md](https://github.com/devfrankduah/winnow/blob/main/docs/rug-pulls.md)).
- The guard adds about 0.05 ms to a small call
  ([docs/guard.md](https://github.com/devfrankduah/winnow/blob/main/docs/guard.md#the-delay)).
- I ran 14 open-source scanners on the same 485 poisoned tools. Winnow's came 12th
  ([docs/scoreboard.md](https://github.com/devfrankduah/winnow/blob/main/docs/scoreboard.md)).

## More

- [MCP from scratch](https://github.com/devfrankduah/winnow/blob/main/docs/concepts/mcp.md),
  with this server as the example, and
  [the versions of it that winnow speaks](https://github.com/devfrankduah/winnow/blob/main/docs/compat.md)
- [The claims in these pages and the test behind each](https://github.com/devfrankduah/winnow/blob/main/docs/tests.md)
- [What each file is for](https://github.com/devfrankduah/winnow/blob/main/docs/files.md)
- [Poisoned tools to test your own scanner with](https://github.com/devfrankduah/winnow/blob/main/docs/test-fixture.md)
- [If you set winnow up on or before 2026-12-25](https://github.com/devfrankduah/winnow/blob/main/docs/server.md#updating-from-an-older-copy),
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
