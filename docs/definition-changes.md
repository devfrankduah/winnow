# How often MCP servers change their tools between releases

`winnow.pins` asks for approval again whenever a tool's definition changes. If
ordinary releases change definitions most of the time, people will learn to say yes
without reading, and the check stops protecting them. This study measures how often
that would happen.

**Status: this is the protocol. It was committed before any two releases were
compared.** The results will go above it, and anything done differently will be listed.

## What's already known

These were read before the protocol was written.

- [The Name Is Not the Tool](https://arxiv.org/abs/2612.25397) replays 21,902 changes
  from the HISTOR record against 17 defenses. A hash pin stops 99.3% of the changes,
  and 28.8% of them widen what an earlier approval covered. It counts changes, so it
  doesn't say how many releases have none.
- HISTOR runs npm and PyPI packages in a sandbox and records their tool lists. Its
  maker's [summary of 33,083 releases](https://dev.to/alexar76/half-of-mcp-package-releases-leave-the-tool-list-unchanged-some-tool-lists-change-without-a-release-5ec)
  says 52% kept the same list, 29% changed only text or schemas, and 19% added or
  removed tools. It gives no rates by server or by kind of release.
- [Same Name, Different Server](https://arxiv.org/abs/2609.14119) finds that 51.1% of
  the registry's servers with several versions changed what they advertise there, and
  that the registry keeps no version of the tool definitions.
- [Bharti](https://arxiv.org/abs/2608.00997) follows 19,099 registry entries for 89
  days: 11.9% of the descriptions change within 30 days.
- [MCPEvol-Bench](https://arxiv.org/abs/2607.14642) follows 515 servers over 9,273
  versions. By the latest one, 54.6% of the first version's tools were modified or
  deprecated.

So the overall rate is roughly known, from running packages. What's added here: a
rate for each server, an interval that allows for a few servers having most of the
releases, the difference between patch, minor and major releases, and what someone
using winnow would be asked, all from source anyone can read again at the same commits.

## The servers

`experiments/definition_sample.json` lists all 200 candidates and why each one is in or
out. They're the most starred results of GitHub's search for the topic `mcp-server` in
Python, TypeScript and JavaScript on 26 December 2026, without forks and archived
repositories. Going down the list, a candidate is out at the first rule it fails:

1. GitHub recognizes an open-source licence.
2. At least 5 stable versions are tagged, as `1.2.3`, `v1.2.3` or `name-v1.2.3`.
3. The repository is one MCP server. Its name or the first thing its description
   says has to say so. An app, a library or a framework that also has a server is
   out, and so is a proxy, a gateway, a client or a collection.
4. At the newest version the reader finds tools, and reads at least 80% of the places
   that register one.

The first 30 that pass are the sample. The third rule is a judgement, made from the
name and description alone. The fourth favors servers whose tools are written out in
the source over ones that build them while running.

These are popular servers that tag their releases. The results are about those, and
not about MCP servers in general.

## Reading a release

`experiments/tool_reader.py` parses the source at a tag and never runs it. It was
written on eight other servers. One crash was fixed while choosing the sample. For
each tool it takes the name, the description, the schema and the rest (such as
annotations), with layout, comments and key order removed and constants filled in.

An upgrade is a step from one stable version to the next, in version order, among a
server's newest 30. It counts only if both ends pass the fourth rule. The ones that
don't are reported.

Reading source gives a range for what changed:

- **At least**: a tool is new, or none of its definitions in the source stayed the same.
- **At most**: also upgrades where the source leaves doubt. Code that finishes a
  definition changed, only some of a tool's several definitions changed, or the
  unreadable places changed.

## What's reported

The main number is the share of upgrades where winnow would ask again, because a tool
changed or is new. A removed tool doesn't need approval, so it's counted on its own.

Also reported, without tests of significance:

- the same share for patch, minor and major releases
- which part changed: description, schema or the rest
- how many tools someone would have to read again in an upgrade that asks
- how often a server's releases would ask in a month
- the share for each server, and the mean of those shares
- upgrades where only the version asked for of an MCP or schema library changed. That
  can change what's sent, and the source doesn't show it.

Releases of one server resemble each other, so 30 servers with 600 upgrades aren't 600
independent observations. The 95% intervals draw whole servers with replacement, 10,000
times. A second interval, from the variance between servers, checks the first. The
interval that ignores servers is printed beside them to show the difference.

## What the reader misses

- Unreadable places are counted for each release.
- 30 upgrades, drawn at random, are read as diffs by a reader who hasn't seen what
  the program said, and the two are compared. One with over 1,000 changed lines of
  source is replaced by the next in the random order, and counted.
- Where HISTOR has a tool count for the same package and version, it's compared with
  the reader's. That's a check on the tools that a server registers but doesn't show,
  or shows only with some setting.

## Rules

Nothing is dropped after seeing its result. If the reader turns out to be wrong about a
server, the first numbers stay in and the corrected ones go beside them. The repository
gets counts, tags and commits, not other people's text.
