# How often MCP servers change their tools between releases

`winnow.pins` asks for approval again whenever a tool's definition changes. If
ordinary releases change definitions most of the time, people will learn to say yes
without reading, and the check stops protecting them. This study measures how often
that would happen.

**A little over half of them.** In 684 upgrades of 30 popular open-source servers, winnow
would have asked again in at least 371 (54%, 95% interval 46 to 63%) and at most 392 (57%,
49 to 65%). Even 40% of patch releases, which should change the least, would make it ask.
That's for someone who has every tool switched on. At least eight of the servers show only
some of their tools by default, and [without them](#how-far-to-trust-it) it's 53%.
That's close to what HISTOR found by running packages: 48% of 33,083 releases changed
their tool list.

The protocol below was committed before any two releases were compared
([commit db7972a](https://github.com/devfrankduah/winnow/commit/db7972a8961434e11212aa85af2d4e2f5091a7c6)). What was done
differently is [listed](#how-far-to-trust-it).

## Results

| What winnow would do | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| ask again, at least | 371 of 684 | 54% | 46% to 63% | 50% to 58% |
| ask again, at most | 392 of 684 | 57% | 49% to 65% | 54% to 61% |

The first row counts tools that are new, or whose own text or schema is different in the
source. The second adds the upgrades where the source leaves doubt. Both rest on a program
that reads source code, and it was [wrong twice](#how-far-to-trust-it) before these
numbers. The last column is too narrow: it treats two releases of one server as if they had
nothing to do with each other. A second way of allowing for servers gives 45 to 63% for the
first row. The mean of the 30 servers' own rates is 57%, so a few busy servers don't
explain the result.

| Release | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| patch | 163 of 410 | 40% | 31% to 49% | 35% to 45% |
| minor | 190 of 254 | 75% | 63% to 85% | 69% to 80% |
| major | 18 of 20 | 90% | 72% to 100% | 70% to 97% |

A bigger version step asks more often, but a patch release is no promise that the tools
stayed the same. There are only 20 major releases, from 13 servers, so that row says little.

| What changed | Upgrades | Share | 95% interval, by server | if every upgrade were independent |
| --- | --- | --- | --- | --- |
| a tool is new | 152 of 684 | 22% | 15% to 30% | 19% to 25% |
| a tool changed | 328 of 684 | 48% | 40% to 56% | 44% to 52% |
| description | 246 of 684 | 36% | 27% to 45% | 32% to 40% |
| schema | 241 of 684 | 35% | 28% to 43% | 32% to 39% |
| other | 55 of 684 | 8% | 5% to 12% | 6% to 10% |
| a tool is gone | 40 of 684 | 6% | 3% to 9% | 4% to 8% |
| only a library's version | 20 of 684 | 3% | 2% to 4% | 2% to 4% |

An upgrade can be in several rows. New wording is as common as a new schema.

**How much there is to read.** In half of the upgrades that ask, 3 tools or fewer changed or
are new. In a quarter it's 8 or more. The median is 2 tools for a patch, 4 for a minor and 6
for a major release. Some of the largest counts are too high: in zereight/gitlab-mcp
v2.3.28, 285 of the 287 tools only call another function that builds the same schema.

**How often.** The median server would ask about twice a month. A quarter of the servers
would ask about once a month or less, and a quarter more than once a week. That's for
someone who takes every release, in the time that the releases span. For four servers
that's under 40 days, so their rates say little about a whole year. Someone who upgrades
less often is asked less often, with more to read each time.

| Server | Releases | Asks again | Times a month | Tools, first and last |
| --- | --- | --- | --- | --- |
| openags/paper-search-mcp | v0.1.0 to v0.1.4 | 4 of 4 | 0.3 | 2, 63 |
| mixelpixx/KiCAD-MCP-Server | v2.3.0 to v2.10.0 | 11 of 12 | 2.2 | 180, 265 |
| taylorwilsdon/google_workspace_mcp | v1.26.0 to v2.11.0 | 26 of 29 | 7.4 | 119, 114 |
| vmoranv/jshookmcp | v0.1.5 to v0.4.9 | 16 of 18 | 1.9 | 248, 747 |
| Joooook/12306-mcp | v0.2.1 to v0.3.11 | 12 of 15 | 0.6 | 4, 8 |
| ChromeDevTools/chrome-devtools-mcp | chrome-devtools-mcp-v0.20.1 to chrome-devtools-mcp-v1.17.0 | 23 of 29 | 2.5 | 41, 72 |
| 54yyyu/zotero-mcp | v0.6.4 to v0.18.0 | 20 of 29 | 4.5 | 62, 57 |
| ffroliva/gflow-cli | v0.100.1 to v0.123.0 | 20 of 29 | 15.6 | 20, 41 |
| brightdata/brightdata-mcp | v2.9.2 to v5.2.0 | 19 of 29 | 2.1 | 21, 32 |
| Mcp-Brasil/mcp-brasil | v0.2.0 to v0.16.0 | 17 of 26 | 1.9 | 148, 537 |
| stickerdaniel/linkedin-mcp-server | v4.16.0 to v4.33.0 | 18 of 29 | 3.1 | 17, 33 |
| zhizhuodemao/js-reverse-mcp | v2.0.1 to v5.0.0 | 18 of 29 | 2.6 | 21, 39 |
| doobidoo/mcp-memory-service | v11.13.0 to v14.1.0 | 18 of 29 | 5.6 | 35, 36 |
| antvis/mcp-server-chart | 0.3.0 to 0.9.10 | 13 of 22 | 1.4 | 15, 27 |
| firecrawl/firecrawl-mcp-server | v1.0.0 to v3.36.1 | 10 of 17 | 0.4 | 6, 30 |
| blazickjp/arxiv-mcp-server | v0.4.12 to v0.8.3 | 8 of 14 | 1.0 | 10, 19 |
| cjo4m06/mcp-shrimp-task-manager | v1.0.5 to v1.0.21 | 9 of 16 | 3.5 | 15, 15 |
| apify/apify-mcp-server | v0.19.4 to v0.25.3 | 16 of 29 | 8.5 | 45, 48 |
| mobile-next/mobile-mcp | 0.0.58 to 1.0.24 | 15 of 29 | 2.2 | 26, 37 |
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
| czlonkowski/n8n-mcp | v2.94.2 to v2.109.0 | 2 of 29 | 0.9 | 28, 29 |

### What changed in the upgrades that ask (exploratory)

This isn't in the protocol. I added it after I had seen the results, so it describes these
371 upgrades and tests nothing. Each upgrade is in the first row that fits, and later rows can
fit it too.

| What changed | Upgrades that ask | Share | 95% interval, by server |
| --- | --- | --- | --- |
| a tool is gone | 40 of 371 | 11% | 7% to 15% |
| a tool is new | 121 of 371 | 33% | 24% to 42% |
| a tool's parameters | 114 of 371 | 31% | 23% to 38% |
| a title, an annotation or the output | 16 of 371 | 4% | 1% to 9% |
| only wording | 80 of 371 | 22% | 14% to 30% |

An annotation is a hint such as "this tool only reads", and the output is the shape of a
tool's answer.

In 80 of the 371 upgrades, only wording changed: a tool's description, or the text about one
of its parameters. That's no reason for winnow to let them through. The model reads that
wording, so [a changed description is how an attack could arrive](concepts/mcp.md#why-tool-descriptions-matter-for-security).
It can also announce something new that the tool does: in six upgrades of
samuelgursky/davinci-resolve-mcp, the new wording names a new action. Nobody has judged
whether these 80 were harmless.

The program had put 85 upgrades in the last row. Five of those also drop tools or add a
parameter, as [a later search found](#how-far-to-trust-it), and here they're in the rows they
belong in. The other rows weren't searched. `experiments/definition_parts.py` makes this
table and lists the five.

If the source only builds a schema in another way, that counts as changed parameters here,
even when the client would get the same schema.

### What this means for pinning

This is my reading, not a measurement. A question every two weeks per server, with several
servers, is often enough that people may start to approve without reading. Two things help:

- For a changed tool, winnow shows only the words that changed. Half of the questions are
  about 3 tools or fewer.
- Pin the server's version too, and upgrade when you choose to. Then you expect the
  question. A definition that changes while the version stays the same is the one to look
  at closely, and HISTOR has seen that happen.

The study counts changes. It doesn't say how many of them a person would call harmless.

## How far to trust it

**The program that reads the source was wrong twice.** Each time it was corrected, and all
releases were read again:

| Reader | Asks again, at least | Asks again, at most |
| --- | --- | --- |
| [first](https://github.com/devfrankduah/winnow/commit/d3bacc4) | 345 (50%, 41 to 60%) | 349 (51%, 41 to 61%) |
| [second](https://github.com/devfrankduah/winnow/commit/ea2a55b) | 344 (50%, 41 to 60%) | 377 (55%, 46 to 64%) |
| third, used above | 371 (54%, 46 to 63%) | 392 (57%, 49 to 65%) |

- **The first correction** came from reading 30 upgrades, drawn at random, as diffs without
  the program's answers in sight: 12 ask again, 17 don't, and 1 was unclear. The program
  agreed on 28. It had missed a new tool that a loop makes from a table, and it had counted
  15 descriptions as changed because each got the word `await` in front. A change in such
  a table, or in a text file that holds a description, now counts as doubt.
- **The second** came from a review of this page. The program had passed over most tools of
  two servers without reporting them: doobidoo/mcp-memory-service lists its tools in a
  table of its own type, and Mcp-Brasil/mcp-brasil hands each function to `mcp.tool()`.
  The review counted both without the program, and got the 17 of 29 and 17 of 26 that the
  corrected one finds there. (Its 18 of 29 above includes a second, smaller way to start
  the first server.) It had also counted three upgrades that change nothing for a client.
  A field that MCP doesn't have, or a parameter that a decorator fills in, now counts as
  doubt.
- **The check after that.** 30 other upgrades, drawn at random, were read the same way, with
  the third reader's answers out of sight: 9 ask again, 21 don't. The program gave the same
  answer, with the same numbers of tools, for 27. It left doubt over 2 that don't ask, and
  it missed 1: in zereight/gitlab-mcp v3.1.4, code outside the definition adds a hint to a
  tool in read-only mode. So "at most" can be a little low too. The reader wasn't changed
  after this check. One of the 30 is an upgrade that led to the second correction.
- **What these checks can't show.** No person has read these 60 upgrades by hand yet. The
  draws passed over 9 and 14 upgrades with more than 1,000 changed lines, so big releases
  are checked less. Neither of the two servers above is among the last 30. A
  [second reader](#a-second-reader) has since read the same 60 and 60 more.
- **Errors found later, and left in.** The source was then searched by name for tools and
  parameters, in the 313 upgrades that don't ask and in the 85 where the program saw only new
  wording. It had misread seven:
  - Joooook/12306-mcp v0.3.10 counts as asking and changes nothing for a client: only the
    function that registers the tools is new. v0.3.11 counts as not asking, and it adds
    parameters to two tools. The two cancel out, so 371 stays.
  - brightdata/brightdata-mcp v3.0.0 also drops 48 tools. svnscha/mcp-windbg v0.15.0 and v1.7.0,
    blazickjp/arxiv-mcp-server v0.7.2 and taylorwilsdon/google_workspace_mcp v2.0.1 also add
    a parameter. All five ask anyway, because of other changes.

  With these put right, a tool is gone in 41 upgrades, a schema changed in 244 and a
  description in 245. The tables keep what the program said. A search by name can't find new
  wording that the program missed. And in vmoranv/jshookmcp v0.2.7 to v0.3.4 it read no
  description for most of the tools. The five upgrades between those ask anyway, because of
  new tools, but the count of changed tools there is too low.

**Against running servers.** HISTOR has a tool count for the same version of seven of the
packages. The source gives the same number for four (5, 19, 27 and 34), and 30 instead of
32 for a fifth. For the other two it gives far more: 67 instead of 32, and 743 instead of 8.

**At least eight servers show a client only some of their tools** unless a setting asks for
the rest: those two, ChromeDevTools/chrome-devtools-mcp and vmoranv/jshookmcp, and by their
source 54yyyu/zotero-mcp, apify/apify-mcp-server, chrisryugj/korean-law-mcp,
Mcp-Brasil/mcp-brasil from v0.3.0 on, samuelgursky/davinci-resolve-mcp and
zereight/gitlab-mcp. A change to a tool that isn't shown wouldn't make winnow ask, so for
someone with the usual settings the numbers above can be too high. Without those eight the first row is 248 of 466 (53%, 43 to 63%).

**Three things were done differently from the protocol:** the two corrections, leaving out
servers in the paragraph above, which was decided after seeing the results, and one server's
tags. qybaihe/bla tags its releases as `bla-agents-3.10.0`, a form that rule 2 doesn't list
and the program accepts. A recount from the data noticed it after the results were known,
so the server stays in. Without it the first row is 366 of 655 (56%, 48 to 64%). The sample
stayed as it was. Seven servers that the first reader couldn't read weren't tried again.

- **10 of 726 releases weren't readable** by the fourth rule, 9 of them from one server, and
  the upgrades from and to them are left out.
- **A tool's text can come from somewhere the source doesn't show**, such as a library or a
  website. 20 upgrades (3%) changed only the version asked for of a library that turns code
  into definitions. They aren't in either row.

## A second reader

The two checks of 30 upgrades each had one reader. Another one has now read the same 60
diffs, mixed at random with 60 new ones that were drawn by the same rule. Both readers were
language models, from two companies. The second wasn't shown the first one's answers and
was told not to look for them, but they were public by then and nothing stopped it.

**On the 60 upgrades that both read, they agree on 58**, with the same numbers of new,
changed and removed tools. That's 97%, and Cohen's kappa is 0.93. If nearly all the answers
were the same, 58 of 60 would say little. They aren't:

| Who, and which upgrades | Ask again | Don't | Unclear |
| --- | --- | --- | --- |
| First reader, the 60 that both read | 21 | 38 | 1 |
| Second reader, the same 60 | 21 | 38 | 1 |
| The program, the 60 new ones | 34 | 24 | 2 |
| Second reader, the same 60 | 33 | 25 | 2 |

Two readers who gave these answers as often, but at random, would agree on about 31 of the
60. What the numbers can't show is how well they agree on hard cases: each called one upgrade
unclear, and it wasn't the same one. These are the two where they differ:

| Upgrade | First reader | Second reader | The second reader's note |
| --- | --- | --- | --- |
| AgentDeskAI/browser-tools-mcp v2.0.0 to v2.0.2 | no | unclear | Exported LIMITS.logLimit.default changed 50 to 500; tool definitions missing to verify if schema uses it. |
| cjo4m06/mcp-shrimp-task-manager v1.0.20 to v1.0.21 | unclear | no | Made template loading async via getDataDir/roots; all 15 tool schemas and built-in descriptions unchanged. |

The first reader was right about browser-tools-mcp: that default is a setting of its
connector and isn't in any tool. For mcp-shrimp-task-manager, what the release changes is
where it looks for a user's own templates, which can replace a tool's description. With
none of those, nothing changes for a client.

**On the 60 new ones, the second reader says that 33 ask again, 25 don't and 2 are unclear.**
The program gives the same answer for 55 (kappa 0.84), and the same numbers of tools too for
52. This is where they differ:

| Upgrade | The program | Second reader | The second reader's note |
| --- | --- | --- | --- |
| apify/apify-mcp-server v0.21.4 to v0.21.5 | yes, 4 changed | yes, 6 changed | send-server-actor-request, apify-api-write, get-dataset-items inputSchemas and get-dataset, call-actor, get-actor-run outputSchemas changed; exact count uncertain (shared/dynamic schemas). |
| chrisryugj/korean-law-mcp v4.15.55 to v4.15.56 | unclear | no | Only runtime page-mismatch handling and output text in constitutional-decisions and precedent search; no tool definitions changed. |
| apify/apify-mcp-server v0.22.0 to v0.23.0 | yes, 1 changed | yes, 2 changed | fetch-actor-details changed outputSchema input/output descriptions; dynamic direct Actor tools changed outputSchema; isClaudeClient may alter descriptions (exact count unknown). |
| taylorwilsdon/google_workspace_mcp v2.2.0 to v2.2.1 | yes, 7 changed | yes, 9 changed | Changed 9 tools: 3 comment tools (annotations/docs), manage_event (this_and_following), batch_update_doc (insert_person), 4 Gmail read tools (include_links/include_headers). |
| zhizhuodemao/js-reverse-mcp v3.0.1 to v3.0.2 | yes, 1 changed | no | Removed redundant .optional() after .default() on listNetworkRequests params; JSON schema unchanged under standard Zod conversion. |
| chrisryugj/korean-law-mcp v4.15.66 to v4.15.67 | unclear | yes, 7 changed | Changed descriptions/schemas/titles for 7 directory tools: advanced_search, get_linked_ordinances, get_delegated_laws, get_linked_laws_from_ordinance, chain_full_research, chain_document_review, analyze_document. |
| zereight/gitlab-mcp v2.3.23 to v2.3.24 | no | unclear | GitLabTagSchema fields loosened to nullish; diff omits tool registrations, so unclear whether sent as outputSchema. |
| chrisryugj/korean-law-mcp v4.15.50 to v4.15.51 | yes, 1 changed | unclear, 1 changed | getPrecedentTextSchema caseNumber description changed; missing tool-registry/tool-profiles to tell if get_precedent_text is in tools/list or only execute_tool. |

- The program is wrong about js-reverse-mcp. Dropping `.optional()` after `.default()` gives
  the same JSON schema, so a client sees no change. It counts as asking in the tables above.
- It's right about gitlab-mcp, where no tool has an output schema.
- korean-law-mcp's `get_precedent_text` did change in v4.15.51, but it isn't one of the tools
  that the server lists.
- The program left doubt over two upgrades. The second reader says that one of them asks.
- For the three where only the counts differ, nobody has settled who is right. They ask
  either way.

The new draw passed over 30 upgrades with more than 1,000 changed lines, so the big ones
are still checked less. Two language models can also make the same mistake, so their
agreement isn't proof. No person has read any of the 120.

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
