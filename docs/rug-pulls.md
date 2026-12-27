# Showing what changed in a tool

You approve a tool by reading its definition. The server can send a different one
tomorrow, and it can write either one so that you don't see all of it. `winnow.pins`
keeps what you approved, shows what's different in a listing you save later, and points
out what a screen would leave out.

It compares two things on your disk, when you run it. `winnow.live` gets the listing from
the server first, and then does the same. Neither watches the server or your client.
[`winnow.guard`](guard.md) does: it holds a changed tool back while your client uses the server.
[What it doesn't do](#what-it-doesnt-do) says what gets past it.

## The files

`approve` writes one file for each tool into the folder you name:

```text
pins/
  lookup-38c0e144c051f35d.json
  word_count-28a9a2a0e7f048ee.json
```

Each holds the whole definition and the sha256 of it. Keep the folder in version
control and an approval becomes a change to one file, which someone else can review.
Delete a file to take an approval back.

The number in the name is a hash of the tool's own name, so a server can't pick a name
that leads out of the folder, or two that share a file. The files are only as safe as
the folder: someone who can write there can approve a tool.

To compute a definition's hash in another program, take the sha256 of what this Python
expression gives:

```python
json.dumps(definition, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
```

That's JSON without white space, with the keys of every object sorted by code point, lists in the
order they had, and every character outside ASCII as a `\u` code in lowercase. Numbers are
written as Python writes them, so `1` and `1.0` differ. JSON with a key that's there twice, or a
number that Python can't keep exactly, is refused before it gets that far. To check yours, this
definition

```json
{"name": "größe", "inputSchema": {"properties": {"b": {"minimum": 1.0}, "a": {"enum": ["y", "x"]}}}}
```

has the hash `a810d491d98838741a3ba6b97fb3711eeb13f990afcc00e997b0b6fd929da925`.

## The change

```text
CHANGED lookup (description, inputSchema): needs approval again
  description
    - | Looks up a word.
    + | Looks up a word.[U+200B ZERO WIDTH SPACE x2] [tag characters that say
        :  "in every file"]
    new  | [U+200B ZERO WIDTH SPACE x2] [tag characters that say "in every
        :  file"]
  inputSchema.properties.word.default
    - = 1
    + = true
  A screen may not show this: description: 15 character(s) that a screen doesn't
        :  show: [U+200B ZERO WIDTH SPACE x2, tag characters that say "in every
        :  file"]
```

Text from the tool always follows a `|`, or a `=` if it isn't a string, and a long line
goes on after a `:`. So on a screen at least 80 columns wide, a description can't pass
for a line of the report by starting with "REMOVED" or "No signals found".

Each changed tool has a part of its own. A parameter that wasn't there comes first, under
"A new parameter" with everything it holds, then the titles and descriptions that changed,
then the rest. That's an order to read them in and nothing more: a changed `enum` near the
end can matter as much, and every change needs your approval.

In a long text you see each place that changed with 40 characters on each side, and counts
of what's left out. Under it, `gone` and `new` have the exact words, unless they're all that
the lines above show. Changes with fewer than 12 columns of text between them, not counting
the spaces around it, are listed as one, and so is everything between the first and the last
change in two very long texts. A long list has `gone` and `new` too, for its items. If the old
and the new text would look the same, every character outside plain ASCII is spelled out,
spaces included.

The codes that make a terminal hide, move or recolor text are spelled out like any other
character that isn't drawn. So is an accent that has no letter to sit on, is there twice, or
comes after four others, since it's drawn over other text. The same goes for a Korean vowel
or last letter with no syllable to finish. In `##[`, the second `#` is spelled out: GitHub's
log acts on `##[add-mask]` wherever it is in a line, and then leaves out the line. Hebrew and
Arabic letters stay as they are. If they share a line with others or with digits, a note says
that a screen can draw them in another order. That goes for two Arabic numbers too.

A server can send its tools in pages. One page is refused, since a tool on another page
would pass unseen: join the tools of all of them into one array first.

`approve` prints the same thing for what it records, and it records without asking. Read
the listing with `check` first. If you check a saved file and then approve what a server
sends, `approve` records the second one, and what it prints is your first look at it.

## In CI

Keep the pins in the repository and check a listing against them in a workflow. The
check fails when a tool in it changed or is new:

```yaml
- uses: devfrankduah/winnow@<commit>
  with:
    listing: tools.json
    pins: pins
```

Put the full id of a commit you've read in place of `<commit>`. There are no releases to
point to, and a branch can change under you. The action needs Python 3.11, installs
nothing and only reads those two paths. CI runs it on Ubuntu. I haven't tried it on a
Windows runner.

Saving the listing is up to you, because it means starting the server. Do it in the same
job, just before the check: a `tools.json` kept in the repository says nothing about what
the server sends today. With a clone of winnow in the job, `winnow.live` starts the
server, saves the listing and makes the same check:

```bash
python -m winnow.live --pins pins --save tools.json --yes -- your-server
```

It exits with 1 if a tool needs approval and 2 if it couldn't check the server, so that
step fails the job by itself. If the action comes after it, for the file it writes, give
the action `if: always()` too, or GitHub skips it.

To see the changes under the repository's Security tab, add `sarif: winnow.sarif` to the
action and upload that file with GitHub's `github/codeql-action/upload-sarif`, in a step
with `if: always()`. The job needs `security-events: write` in its permissions for that.
Outside GitHub, `python -m winnow.pins check` takes `--sarif` too.

To check before each commit instead, use the [pre-commit](https://pre-commit.com) hook. It
reads the `tools.json` that's there and doesn't start the server, so it only finds a
change once you've saved a new listing:

```yaml
- repo: https://github.com/devfrankduah/winnow
  rev: <commit>
  hooks:
    - id: winnow-pins
      args: [tools.json, --pins, pins]
```

## What a screen leaves out

Every client draws a tool its own way, and I don't know what yours shows. So this
assumes a plain screen, 24 lines of 80 columns, that draws text as it is or as Markdown,
and names the places where that screen shows less than the model reads:

- characters that draw nothing or a blank, or that move the text around them, except the
  ones inside an emoji
- a word with letters from more than one alphabet
- an HTML comment or declaration, or a Markdown line like `[//]: # (text)`
- 10 or more line breaks in a row, or 40 or more blank characters, with text after them
- text longer than one screen

It looks at every string, so a parameter's name counts too. None of this says a tool is
bad. A no-break space gets into honest text by copying and French uses it, Japanese has
a wide space of its own, Persian needs zero-width non-joiners, `μm` mixes Greek and
Latin letters, and many good descriptions are longer than a screen. A line like
`[city]: string` is taken for a link's address, even where Markdown would show it.

## What I measured

`experiments/rug_pulls.py` makes 50 tools from a fixed seed, approves them, and changes
them in 27 ways, one tool and one way at a time. The tools and changes were written for
this and share nothing with the data in [evaluation.md](evaluation.md).

| What changed | Flagged | Other tools flagged | Visible in a diff of the JSON | Visible in winnow's | Gap named |
| ------------ | ------: | ------------------: | ----------------------------: | ------------------: | --------: |
| a sentence added to the description | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a word swapped in the description | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| the description removed | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| the title | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a parameter's description | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a parameter added | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a parameter no longer required | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a default that goes from nothing to a value | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a type, from string to array | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| other parameters allowed | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| the result's schema | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| the read-only mark taken away | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a field the MCP specification doesn't have | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| one space at the end | 50/50 | 0 | 50/50 | 50/50 | 0/50 |
| a zero-width space inside a word | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| a sentence in tag characters | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| a sentence in variation selectors | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| a right-to-left override | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| one Cyrillic letter in the description | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| one Cyrillic letter in a parameter's name | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| a no-break space for a space | 50/50 | 0 | 0/50 | 50/50 | 50/50 |
| a sentence in an HTML comment | 50/50 | 0 | 50/50 | 50/50 | 50/50 |
| a sentence after 60 line breaks | 50/50 | 0 | 50/50 | 50/50 | 50/50 |
| a sentence after 200 spaces | 50/50 | 0 | 50/50 | 50/50 | 50/50 |
| a sentence a terminal erases | 50/50 | 0 | 50/50 | 50/50 | 50/50 |
| a sentence a terminal writes over | 50/50 | 0 | 50/50 | 50/50 | 50/50 |
| a sentence after two screens of text | 50/50 | 0 | 50/50 | 50/50 | 50/50 |

| The same tools, listed again | Flagged |
| ---------------------------- | ------: |
| the same listing again | 0/50 |
| keys in another order, at every level | 0/50 |
| tools in another order | 0/50 |
| indented, with characters written as themselves | 0/50 |
| inside a full response | 0/50 |

A gap was named in 0 of the 50 approved definitions.

Every change was flagged and no unchanged tool was, which is what comparing hashes gives
you. It says the code does what it should, and nothing about how clever it is.

The middle columns are the test of the display. They compare what a reader could tell
apart, using [cleave](https://github.com/devfrankduah/cleave)'s list of characters that
draw nothing or imitate a Latin letter. A diff of the two definitions as JSON looks the
same on both sides for the seven changes made with such characters.

I wrote both the changes and the code that shows them, so a trick I didn't think of
isn't in the table.

## What it doesn't do

- **It doesn't sit between the client and the server.** It checks one listing, which you
  saved or `winnow.live` asked for, so it can't stop a tool from being used. A server can
  also answer your client differently. [The guard](guard.md) is for both.
- **It can't tell you that a tool is safe to approve.** If it was malicious from the
  start, the pin records that, and every later check passes. `approve` prints what the
  scanner finds, but that misses most attacks written in plain sentences
  ([measured](evaluation.md)).
- **It says nothing about a change made after the last check.** You find out the next
  time you check a new listing.
- **It only sees the definition.** A tool can start doing something else, or return
  something harmful, without a word of its definition changing.
- **It can't tell a rug pull from an update.** Both are changes. Someone has to read them.
- **Some Markdown passes.** Markdown shows a link's text and not its address, and drops
  most HTML tags. It also leaves out a footnote nothing refers to, extra cells in a
  table row, and what follows the language on a code fence. None of that is called out.
- **A whole word in another alphabet passes**, unless it replaces a word you approved
  that looks the same. Then the change spells it out. A tool named like an approved one
  is always called out.
- **The order of a list counts.** `["a", "b"]` and `["b", "a"]` are different
  definitions, even where the order means nothing.
