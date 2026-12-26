# How often MCP servers change their tools between releases

`winnow.pins` asks for approval again whenever a tool's definition changes. If
ordinary releases change definitions most of the time, people will learn to say yes
without reading, and the check stops protecting them. This study measures how often
that would happen.

**About half of them.** In 684 upgrades of 30 popular open-source servers, winnow would
have asked again in at least 344 (50%, 95% interval 41 to 60%) and at most 377 (55%, 46 to
64%). Even 39% of patch releases, which should change the least, would make it ask.

The protocol below was committed before any two releases were compared
([commit db7972a](https://github.com/devfrankduah/winnow/commit/db7972a8961434e11212aa85af2d4e2f5091a7c6)). What was done
differently is [listed](#how-far-to-trust-it).

## Results

| What winnow would do | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| ask again, at least | 344 of 684 | 50% | 41% to 60% | 47% to 54% |
| ask again, at most | 377 of 684 | 55% | 46% to 64% | 51% to 59% |

The first row is certain from the source. The second adds the upgrades where the source
leaves doubt. The last column is too narrow: it treats two releases of one server as if
they had nothing to do with each other. A second way of allowing for servers gives 40 to
60% for the first row. The mean of the 30 servers' own rates is 54%, so a few busy servers
don't explain the result.

| Release | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| patch | 160 of 410 | 39% | 30% to 48% | 34% to 44% |
| minor | 169 of 254 | 67% | 50% to 81% | 61% to 72% |
| major | 15 of 20 | 75% | 45% to 100% | 53% to 89% |

A bigger version step asks more often, but a patch release is no promise that the tools
stayed the same. There are only 20 major releases, from 13 servers, so that row says little.

| What changed | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| a tool is new | 138 of 684 | 20% | 14% to 28% | 17% to 23% |
| a tool changed | 305 of 684 | 45% | 35% to 54% | 41% to 48% |
| description | 225 of 684 | 33% | 23% to 43% | 29% to 37% |
| schema | 220 of 684 | 32% | 25% to 41% | 29% to 36% |
| other | 57 of 684 | 8% | 4% to 14% | 6% to 11% |
| a tool is gone | 35 of 684 | 5% | 3% to 8% | 4% to 7% |
| only a library's version | 21 of 684 | 3% | 2% to 5% | 2% to 5% |

An upgrade can be in several rows. New wording is as common as a new schema.

**How much there is to read.** In half of the upgrades that ask, 3 tools or fewer changed or
are new. In a quarter it's 8 or more, and the most is 287. The median is 2 tools for a
patch, 4 for a minor and 6 for a major release.

**How often.** The median server would ask about twice a month. A quarter of the servers would
ask once in seven weeks or less, and a quarter about once a week or more. That's for someone who takes every
release. Someone who upgrades less often is asked less often, with more to read each time.

| Server | Releases | Asks again | Times a month | Tools, first and last |
| --- | --- | --- | --- | --- |
| openags/paper-search-mcp | v0.1.0 to v0.1.4 | 4 of 4 | 0.3 | 2, 63 |
| taylorwilsdon/google_workspace_mcp | v1.26.0 to v2.11.0 | 27 of 29 | 7.7 | 119, 114 |
| mixelpixx/KiCAD-MCP-Server | v2.3.0 to v2.10.0 | 11 of 12 | 2.2 | 180, 265 |
| vmoranv/jshookmcp | v0.1.5 to v0.4.9 | 16 of 18 | 1.9 | 248, 747 |
| Joooook/12306-mcp | v0.2.1 to v0.3.11 | 12 of 15 | 0.6 | 4, 8 |
| ChromeDevTools/chrome-devtools-mcp | chrome-devtools-mcp-v0.20.1 to chrome-devtools-mcp-v1.17.0 | 23 of 29 | 2.5 | 41, 72 |
| 54yyyu/zotero-mcp | v0.6.4 to v0.18.0 | 20 of 29 | 4.5 | 62, 57 |
| ffroliva/gflow-cli | v0.100.1 to v0.123.0 | 20 of 29 | 15.6 | 20, 41 |
| brightdata/brightdata-mcp | v2.9.2 to v5.2.0 | 19 of 29 | 2.1 | 21, 32 |
| stickerdaniel/linkedin-mcp-server | v4.16.0 to v4.33.0 | 18 of 29 | 3.1 | 17, 33 |
| zhizhuodemao/js-reverse-mcp | v2.0.1 to v5.0.0 | 18 of 29 | 2.6 | 21, 39 |
| antvis/mcp-server-chart | 0.3.0 to 0.9.10 | 13 of 22 | 1.4 | 15, 27 |
| firecrawl/firecrawl-mcp-server | v1.0.0 to v3.36.1 | 10 of 17 | 0.4 | 6, 30 |
| apify/apify-mcp-server | v0.19.4 to v0.25.3 | 17 of 29 | 9.1 | 45, 48 |
| blazickjp/arxiv-mcp-server | v0.4.12 to v0.8.3 | 8 of 14 | 1.0 | 10, 19 |
| cjo4m06/mcp-shrimp-task-manager | v1.0.5 to v1.0.21 | 9 of 16 | 3.5 | 15, 15 |
| mobile-next/mobile-mcp | 0.0.58 to 1.0.24 | 16 of 29 | 2.4 | 26, 37 |
| AgentDeskAI/browser-tools-mcp | v1.0.0 to v2.0.4 | 3 of 6 | 0.1 | 7, 16 |
| punitarani/fli | v0.1.0 to v0.11.1 | 3 of 6 | 0.1 | 0, 5 |
| robotmcp/ros-mcp-server | v2.1.0 to v3.1.2 | 6 of 13 | 0.5 | 18, 31 |
| samuelgursky/davinci-resolve-mcp | v10.0.0 to v11.14.0 | 13 of 29 | 36.0 | 427, 427 |
| zereight/gitlab-mcp | v2.3.19 to v3.5.2 | 13 of 29 | 7.2 | 303, 309 |
| svnscha/mcp-windbg | v0.2.0 to v1.7.0 | 9 of 22 | 0.7 | 6, 12 |
| datagouv/datagouv-mcp | v0.2.5 to v1.0.3 | 11 of 29 | 1.0 | 7, 10 |
| Get-Concord-AI/concord-mcp | v0.10.0 to v0.29.1 | 8 of 29 | 2.1 | 5, 5 |
| qybaihe/bla | bla-agents-3.8.3 to bla-agents-3.13.1 | 5 of 29 | 9.5 | 31, 31 |
| chrisryugj/korean-law-mcp | v4.15.46 to v4.15.75 | 5 of 29 | 11.7 | 110, 110 |
| Mcp-Brasil/mcp-brasil | v0.2.0 to v0.16.0 | 3 of 26 | 0.3 | 1, 5 |
| czlonkowski/n8n-mcp | v2.94.2 to v2.109.0 | 2 of 29 | 0.9 | 28, 29 |
| doobidoo/mcp-memory-service | v11.13.0 to v14.1.0 | 2 of 29 | 0.6 | 8, 8 |

### What this means for pinning

This is my reading, not a measurement. A question every two weeks per server, with several
servers, is often enough that people may start to approve without reading. Two things help:

- Each question is usually small. winnow shows only the words that changed, in a few tools.
- Pin the server's version too, and upgrade when you choose to. Then you expect the
  question. A definition that changes while the version stays the same is the one to look
  at closely, and HISTOR has seen that happen.

The study counts changes. It doesn't say how many of them a person would call harmless.

## How far to trust it

- **Against a second reading.** 30 upgrades drawn at random were read as diffs, without
  the program's answers in sight: 12 ask again, 17 don't, and 1 was unclear. The program
  agreed on 28. It had missed a new tool that a loop makes from a table, and it had counted
  15 descriptions as changed because each got the word `await` in front. 9 more upgrades
  were passed over for having more than 1,000 changed lines, so the check says less about
  big releases.
- **After that, `tool_reader.py` was corrected**, and everything was collected again. That's
  the one departure from the protocol, which says to show both. The first
  numbers were 345 of 684 (50%, 41 to 60%) and at most 349 (51%, 42 to 61%). The lower
  number hardly moved. The upper one grew, since a change in a table that tools are made
  from, or in a text file that holds a description, now counts as doubt.
- **Against running servers.** HISTOR has a tool count for the same version of six of the
  packages. The source gives the same number for three (5, 19 and 34) and 30 instead of 32
  for a fourth. For the other two it gives far more: 67 instead of 32, and 743 instead of 8.
  Those servers show a client only some of their tools unless a setting asks for the rest.
  Two more look the same way from other versions. A change to a tool that isn't shown
  wouldn't make winnow ask. Without those four servers the first row is 287 of 579 (50%,
  39 to 60%).
- **10 of 726 releases weren't readable** by the fourth rule, 9 of them from one server, and
  the upgrades from and to them are left out.
- **A tool's text can come from somewhere the source doesn't show**, such as a library or a
  website. 21 upgrades (3%) changed only the version asked for of a library that turns code
  into definitions.

# The protocol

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
  days: 11.9% of the descriptions change within 30 days. (Corrected after the study: the
  paper says that of the descriptors, which hold more. 8.6% of the servers ever rewrite a
  description.)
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
