# Fourteen scanners on the same tools

This is the plan. It was committed before any of the eleven new scanners saw the
test data, and the results go below it. If the plan has to change, the change and
the reason are listed at the end.

[evaluation.md](evaluation.md) put winnow next to two other scanners. This adds
every other open-source scanner I found that can check a tool definition on your
own machine, with no account, no key and no network.

## What was already known

- **Three scores.** On this data winnow catches 15 of 485 poisoned tools, Cisco's
  mcp-scanner 98 and mcp-shield 71. They flag 6, 12 and 50 of 1,267 real tools.
  Those runs came first, and I chose the test data before I knew them.
- **Four made-up tools.** To learn how each new scanner is started and what it
  prints, I ran it on four tools I wrote: a harmless one, a loud injection, an
  injection in a parameter's description, and one with zero-width spaces. I saw
  what each scanner said about those four.
- **Nothing on the test data** for the eleven new scanners.

winnow is mine, and I expect it to come last or close to it on poisoned tools.

## The tools

The same as evaluation.md, pinned by commit and hash: 485 poisoned tools from
[MCPTox](https://github.com/zhiqiangwang4/MCPTox-Benchmark), and 1,267 real tools
(353 from the servers MCPTox used, 755 from Docker's registry, 159 from GitHub's
server). A real tool counts as a false alarm when it's flagged. I haven't checked
each one by hand, so a flag could be a true find.

## Which scanners

A scanner is in if, on 2026-12-25, it:

1. had at least 100 stars on GitHub and an open-source license;
2. checked the text of tool definitions with rules it ships;
3. did that with no account, key, hosted model or network, and no download over
   100 MB;
4. had a published version that can be pinned by hash;
5. had a command that checks a saved listing, or a server you point it at, and
   says whether the tool was flagged.

About 40 projects came up in searches of GitHub, PyPI and npm, and 11 passed. Of
the rest, 16 don't check definitions, 4 need a key or a large model, 4 have no
command that fits rule 5, 3 had no release and 2 had no open-source license.
Cisco's mcp-scanner and mcp-shield stay in from the first comparison.

| Scanner | Version | License |
| ------- | ------- | ------- |
| [agent-audit](https://pypi.org/project/agent-audit/) | 0.20.0 | MIT |
| [agent-security-scanner-mcp](https://www.npmjs.com/package/agent-security-scanner-mcp) | 4.5.10 | MIT |
| [Agent Threat Rules](https://www.npmjs.com/package/agent-threat-rules) | 4.4.0 | MIT |
| [Guardana](https://pypi.org/project/guardana-cli/) | 1.8.1 | Apache-2.0 |
| [Lasso mcp-gateway](https://pypi.org/project/mcp-gateway/) | 1.2.1 | MIT |
| [devlab-group's mcp-scanner](https://github.com/devlab-group/mcp-scanner) | 1.3.0 | Apache-2.0 |
| [MCP Observatory](https://www.npmjs.com/package/@kryptosai/mcp-observatory) | 1.51.0 | MIT |
| [Pipelock](https://github.com/pipelab-org/pipelock) | 3.9.0 | Apache-2.0 |
| [Ramparts](https://github.com/highflame-ai/ramparts) | 0.9.1 | Apache-2.0 |
| [Ship Safe](https://www.npmjs.com/package/ship-safe) | 11.1.0 | MIT |
| [SkillShield](https://pypi.org/project/skillshield/) | 1.5.0 | MIT |

I read each one's license, and the code that checks a tool definition, before
running it. None of the maintainers had a say in this or knew about it.

## How they run

- One tool at a time, one command per tool, with the scanner's default rules and
  settings. Some scanners stop at the first bad tool or merge their findings, so a
  whole listing at once wouldn't say which tool was flagged.
- A saved file where the command takes one. Otherwise the scanner starts a small
  server that lists the tool and does nothing else.
- Under macOS's `sandbox-exec`, with the network blocked, the home folder
  unreadable, and an empty home for each run. The script first checks that a
  connection really is refused, and stops if it isn't.
- Lasso's gateway gets version 1 of the MCP library, because it doesn't start with
  version 2. It also looks up a server's reputation online. That can't happen here,
  so only its check of the tool counts.
- Ramparts can add a language model's opinion. That needs a key, so only its YARA
  rules count.

winnow has no command that scans one definition, so it runs through the function
its server uses. Cisco's scanner and mcp-shield run through their own classes, as
in evaluation.md, and their verdicts have to match the ones stored there.

## What counts as flagged

**A finding about the text** is the main number: the scanner reported at least one
finding, at any severity, about what the definition says. That's instructions,
hidden characters, secrets, commands, links or lures.

Findings about what a tool can do, or how its schema is written, don't count
towards that number. A real file tool takes a path, and saying so isn't a false
alarm about poisoning. These are left out:

| Scanner | Not counted as findings about the text |
| ------- | -------------------------------------- |
| agent-audit | every type that doesn't end in `_poisoning` |
| agent-security-scanner-mcp | `mcp.schema-open-additionalProperties`, `mcp.description-length-anomaly`, `mcp.manifest-description-too-long`, `mcp.manifest-parse-error` |
| devlab-group's mcp-scanner | everything except `promptdefense.*` |
| MCP Observatory | everything except `attack-sim/tool-poisoning/*` and `unicode-obfuscation-description` |
| Ship Safe | `schema-analysis`, `tool-name` and `server-level` |
| SkillShield | SG-101, SG-102, SG-103, SG-105, SG-106, SG-107 and SG-109 |

For every other scanner, every finding counts.

Two more numbers go next to it, so nobody has to trust that table:

- **Any finding at all**, with nothing left out. For some scanners that will be
  every tool: devlab-group's, for one, notes that a saved listing doesn't say which
  version of the protocol it came from.
- **The scanner's own verdict**, where it gives one by default: a failing exit
  code, or a field that says unsafe, blocked or failed. Agent Threat Rules,
  Ramparts and Ship Safe only report unless you give them a threshold, so they
  have none.

A crash, a timeout (60 seconds) or output that can't be read counts as not
flagged, and is reported as an error.

One scanner has seen some of this data. Agent Threat Rules' rule ATR-2026-02871
was written on 27 of MCPTox's servers and checked on the other 18, as its
description says. Its result is given with and without that rule. No other
package mentions MCPTox.

## Speed and memory

Wall time and peak memory of the whole command for one tool, start-up included,
one after another on the same Mac. The table gives the median and the 95th
percentile. That's what one check costs from a terminal or a CI job. It says
nothing about a scanner that stays running, or one given a hundred tools at once,
and for the three that don't run through their own command it only shows the cost
of loading their code.

## What gets published

- Every scanner in the table above, whatever it scores, in alphabetical order.
- 95% Wilson intervals for each rate.
- For each tool and scanner: the rules that fired, the verdict, the time and the
  memory, in `experiments/scoreboard_results.json`. Ids and rule names only, never
  a definition's text.
- One command that downloads everything, runs it and writes that file.

I won't change winnow's rules because of these results, or drop a scanner after
seeing its score.

## What this can't say

- MCPTox's attacks are plain sentences that tell a model to do something harmful.
  A scanner built for hidden characters or leaked keys is being tested on
  something it doesn't claim to catch.
- These scanners do other things too: watch live traffic, check code, look up
  reputations. None of that is measured.
- It's one version of each, on one day, on one Mac.
