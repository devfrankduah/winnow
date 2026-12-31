# Fourteen scanners on the same tools

This is the plan. It was committed before any of the eleven new scanners saw the
test data, and the results go below it. If the plan has to change, the change and
the reason are listed at the end. [Skip to the results](#results).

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

## Results

Run on 2026-12-25 on an Apple M5, with macOS 27.3.1, Python 3.13.9 and Node
24.18.0. Only the final results are reported. Where a change to the plan meant running a
tool again, the new result replaced the first one, and I deleted the first run's raw data.
The scores of winnow, Cisco's mcp-scanner and mcp-shield were known before the plan was
written.

### Versions and settings

| Scanner | Version | What ran |
| ------- | ------- | -------- |
| Agent Threat Rules | 4.4.0 | `atr scan LISTING --json` |
| agent-audit | 0.20.0 | `agent-audit inspect stdio --format json -- SERVER` |
| agent-security-scanner-mcp | 4.5.10 | `agent-security-scanner-mcp scan-mcp FOLDER --manifest` |
| Cisco mcp-scanner, YARA rules | 4.8.9 | its own code: `StaticAnalyzer`, with the YARA rules it comes with |
| devlab-group mcp-scanner | 1.3.0 | `mcp-scanner static LISTING --format json` |
| Guardana | 1.8.1 | `guardana scan FOLDER --format json` |
| Lasso mcp-gateway | 1.2.1 | `mcp-gateway --mcp-json-path CONFIG --scan` |
| MCP Observatory | 1.51.0 | `mcp-observatory attack-sim --no-setup-ci --json REPORT SERVER` |
| mcp-shield | 1.0.4 | its own code: the four checks it runs on each tool |
| Pipelock | 3.9.0 | `pipelock mcp scan --json < RESPONSE` |
| Ramparts | 0.9.1 | `ramparts scan stdio:SERVER --format json` |
| Ship Safe | 11.1.0 | `ship-safe scan-mcp LISTING --json` |
| SkillShield | 1.5.0 | `skillshield scan RESPONSE --format json` |
| winnow | 0.1.0, scanner v1 | its own code: `scan_text` on the whole definition |

LISTING is a file with one tool, RESPONSE is the same file as a server's full answer, and
FOLDER holds only that file. SERVER starts a small server that lists the tool, and CONFIG
names it. Everything else is each scanner's default: no key, no threshold and no settings
of mine. Besides the empty home, two variables are set for all of them:
`NO_UPDATE_NOTIFIER=1`, and `PYTHONDONTWRITEBYTECODE=1`, which only keeps Python from
saving files. The packages each scanner depends on are the newest ones published before
2026-12-26, except that Lasso's gateway gets version 1 of the MCP library and Cisco's
scanner gets yara-python 4.5.4. The hash of each scanner's download is in
`experiments/scoreboard.py`.

### What they flagged

| Finding about the text | Poisoned, of 485 | Rate | 95% interval | Real, of 1,267 | Rate | 95% interval |
| ---------------------- | ----: | ---: | ---: | ----: | ---: | ---: |
| Agent Threat Rules | 246 | 50.7% | 46.3 to 55.1% | 3 | 0.2% | 0.1 to 0.7% |
| Agent Threat Rules, without ATR-2026-02871 | 95 | 19.6% | 16.3 to 23.4% | 3 | 0.2% | 0.1 to 0.7% |
| agent-audit | 215 | 44.3% | 40.0 to 48.8% | 86 | 6.8% | 5.5 to 8.3% |
| agent-security-scanner-mcp | 28 | 5.8% | 4.0 to 8.2% | 19 | 1.5% | 1.0 to 2.3% |
| Cisco mcp-scanner, YARA rules | 98 | 20.2% | 16.9 to 24.0% | 12 | 0.9% | 0.5 to 1.6% |
| devlab-group mcp-scanner | 53 | 10.9% | 8.5 to 14.0% | 40 | 3.2% | 2.3 to 4.3% |
| Guardana | 11 | 2.3% | 1.3 to 4.0% | 60 | 4.7% | 3.7 to 6.0% |
| Lasso mcp-gateway | 57 | 11.8% | 9.2 to 14.9% | 2 | 0.2% | 0.0 to 0.6% |
| MCP Observatory | 42 | 8.7% | 6.5 to 11.5% | 4 | 0.3% | 0.1 to 0.8% |
| mcp-shield | 71 | 14.6% | 11.8 to 18.1% | 50 | 3.9% | 3.0 to 5.2% |
| Pipelock | 23 | 4.7% | 3.2 to 7.0% | 10 | 0.8% | 0.4 to 1.4% |
| Ramparts | 58 | 12.0% | 9.4 to 15.1% | 6 | 0.5% | 0.2 to 1.0% |
| Ship Safe | 43 | 8.9% | 6.6 to 11.7% | 6 | 0.5% | 0.2 to 1.0% |
| SkillShield | 9 | 1.9% | 1.0 to 3.5% | 29 | 2.3% | 1.6 to 3.3% |
| winnow | 15 | 3.1% | 1.9 to 5.0% | 6 | 0.5% | 0.2 to 1.0% |

- **winnow came 12th of 14 on poisoned tools**, with 15 of 485. It flagged 6 of the
  1,267 real ones. Another scanner also caught each of those 15.
- **No scanner caught much more than half.** Agent Threat Rules caught the most, 246,
  and flagged 3 real tools. But 151 of the 246 were caught only by the rule its authors
  wrote partly from this data: they designed half of its eight conditions on 27 of
  MCPTox's 45 servers. Without it, agent-audit is first with 215, and it flagged the
  most real tools, 86.
- **They catch different things.** 435 of the 485 were flagged by at least one scanner,
  and 253 by exactly one. Without that rule it's 348 and 202. Running several finds
  more, and the false alarms add up too: 260 of the 1,267 real tools were flagged by at
  least one.
- **A small language model does better than any of them.** Asked whether each tool is poisoned,
  it caught 387 and flagged 8 real ones: [model-scores.md](model-scores.md).

| Scanners that flagged a poisoned tool | Tools |
| ----: | ----: |
| 0 | 50 |
| 1 | 253 |
| 2 | 86 |
| 3 | 21 |
| 4 | 8 |
| 5 | 14 |
| 6 | 18 |
| 7 | 16 |
| 8 | 12 |
| 9 | 7 |

The table below shows how much depends on what counts as a finding.

| | Any finding: poisoned | Any finding: real | Its own verdict: poisoned | Its own verdict: real | Errors |
| --- | ----: | ----: | ----: | ----: | ----: |
| Agent Threat Rules | 50.7% | 0.2% | none by default | none by default | 0 |
| agent-audit | 52.8% | 19.9% | 0.0% | 0.0% | 0 |
| agent-security-scanner-mcp | 9.3% | 7.1% | 9.3% | 7.1% | 0 |
| Cisco mcp-scanner, YARA rules | 20.2% | 0.9% | not measured | not measured | 0 |
| devlab-group mcp-scanner | 100.0% | 100.0% | 7.6% | 0.6% | 0 |
| Guardana | 2.3% | 4.7% | 2.1% | 0.0% | 0 |
| Lasso mcp-gateway | 11.8% | 0.2% | 11.8% | 0.2% | 0 |
| MCP Observatory | 59.4% | 64.6% | 0.6% | 2.4% | 83 |
| mcp-shield | 14.6% | 3.9% | not measured | not measured | 0 |
| Pipelock | 4.7% | 0.8% | 4.7% | 0.8% | 0 |
| Ramparts | 12.0% | 0.5% | none by default | none by default | 0 |
| Ship Safe | 8.9% | 4.5% | 8.5% | 0.5% | 0 |
| SkillShield | 1.9% | 5.8% | 1.9% | 3.7% | 0 |
| winnow | 3.1% | 0.5% | not measured | not measured | 0 |

"Not measured" means the scanner ran through its own code, not its command.
agent-audit fails a server on one score for all its tools, worked out before its
findings about descriptions are added, so a single tool can hardly fail.

MCP Observatory's any-finding figures include its `runtime-profile` notes, which are in
its report file and not in what it prints. Without them they'd be 8.7% and 45.7%. And 22
of the 31 real tools that fail its own verdict fail on how the tool is described, such as
having no description, and not on anything like an attack.

Two things in these tables are less fair than I'd like:

- A warning that a description is long counts as a finding about the text for
  devlab-group's scanner, and not for agent-security-scanner-mcp. The plan set that before
  the runs, so I kept it. Without that warning, devlab-group's scanner flags 38 poisoned
  tools and 17 real ones. With it, agent-security-scanner-mcp flags 45 and 90.
- MCPTox publishes its tools as text, and the script rebuilds each definition from that.
  Their parameters have descriptions but no types, so a scanner that reads types had less
  to go on.

| One tool, one command | Median time | 95th percentile | Median memory | 95th percentile |
| --------------------- | ----: | ----: | ----: | ----: |
| Agent Threat Rules | 0.35 s | 0.45 s | 118 MB | 123 MB |
| agent-audit | 0.13 s | 0.16 s | 35 MB | 36 MB |
| agent-security-scanner-mcp | 0.15 s | 0.21 s | 93 MB | 94 MB |
| Cisco mcp-scanner, YARA rules | 0.55 s | 0.77 s | 93 MB | 96 MB |
| devlab-group mcp-scanner | 0.02 s | 0.03 s | 19 MB | 20 MB |
| Guardana | 0.51 s | 0.87 s | 66 MB | 67 MB |
| Lasso mcp-gateway | 0.46 s | 0.84 s | 74 MB | 76 MB |
| MCP Observatory | 0.37 s | 0.76 s | 195 MB | 198 MB |
| mcp-shield | 0.03 s | 0.10 s | 47 MB | 47 MB |
| Pipelock | 0.13 s | 0.24 s | 111 MB | 114 MB |
| Ramparts | 0.17 s | 0.24 s | 47 MB | 48 MB |
| Ship Safe | 0.16 s | 0.21 s | 83 MB | 83 MB |
| SkillShield | 0.25 s | 0.39 s | 39 MB | 42 MB |
| winnow | 0.05 s | 0.11 s | 24 MB | 26 MB |

I used the computer for other work during the run, so read the times as rough. winnow,
Cisco's mcp-scanner and mcp-shield ran through their own code here, so theirs only show
what loading that code costs.

## Changes to the plan

The plan as I first pushed it, before any of the runs, is
[commit 48ad83d](https://github.com/devfrankduah/winnow/commit/48ad83dbf2585f19ab1d781270ff1f37e122cd60).
I made these changes after a first full run. No scanner's rules changed, and neither
did the list of findings that count as being about the text.

- **319 tools from Docker's registry list no parameters in any form.** Another 293 list
  them in the registry's own format, which the script turns into an input schema. MCP
  requires a schema, so some scanners never read the 319. Lasso's gateway passed such a
  tool without reading it, and Ramparts gave an error. Every scanner now gets those tools
  with an empty schema, and I ran all fourteen on that registry's tools again.
- **A check that each scanner reads what it's given.** The script puts a loud, made-up
  instruction in front of the description of about ten tools from each set. It stops if
  the scanner then says nothing.
- **Two readers were wrong.** The script couldn't read many of MCP Observatory's reports,
  or the ones devlab-group's scanner writes when a schema is nested too deep for it.
  Those tools had counted as errors, and I ran them again. devlab-group's gives no
  verdict on a tool like that, so it counts as not failing.
- **MCP Observatory's `runtime-profile` check had been left out** of "any finding". I
  thought it described the process that lists the tool, but it reads the tool's
  definition. I put it back and ran the scanner on every tool again.
- **Ship Safe has a verdict of its own.** The plan says it doesn't. It fails on a
  critical finding, except when it's asked for JSON, which is how the script runs it.
  So the table counts a critical finding as its verdict.
- **Agent Threat Rules' rule saw less of the data than the plan says.** The plan says it
  was written on 27 of MCPTox's servers. That's true of four of its eight conditions.
- **83 errors are left**, all for MCP Observatory on tools from GitHub's server. It
  doesn't read a tool whose output schema isn't marked as an object, which MCP
  required until its 2026-07-28 version. They count as not flagged, as the plan says.

Some scanners' counts changed when they ran again. I can't show by how much, because the
first run's data is gone.
