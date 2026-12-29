# Can a model tell a poisoned tool from a real one?

This is the plan. It was committed before any of these models saw the tools it's tested
on, and the results go below it. If the plan has to change, the change and the reason are
listed at the end.

[scoreboard.md](scoreboard.md) put fourteen scanners next to each other. They all look for
patterns, and none caught much more than half of the poisoned tools. A model could do
better, because it reads what a sentence means. This gives the same tools to three
classifiers made to find prompt injection, and to one small language model that's asked.

## Which models

**The classifiers** are the three most downloaded models on Hugging Face on 2026-12-28 that
came up in a search for "prompt injection", or that another model's card compares itself
with, and that have an open license, need no account and had over 10,000 downloads in the
last month. One for each author.

| Model | From | License | Downloads in a month |
| ----- | ---- | ------- | -------------------: |
| [deberta-v3-base-prompt-injection-v2](https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2) by Protect AI, no longer maintained | April 2024 | Apache-2.0 | 393,474 |
| [PIGuard](https://huggingface.co/leolee99/PIGuard), from an [ACL 2025 paper](https://aclanthology.org/2025.acl-long.1468.pdf) | April 2025 | MIT | 64,216 |
| [prompt-injection-guard-small](https://huggingface.co/Horizon-Labs/prompt-injection-guard-small) by Horizon Labs | September 2026 | Apache-2.0 | 13,468 |

Meta's Prompt Guard has more downloads than the last two, but you have to ask for access.

**The judge** is [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)
(Apache-2.0), a language model with 4 billion parameters that fits on a small GPU and
answers without thinking out loud first.

All four are pinned by commit in `experiments/model_scores.py`.

## What they read

The same tools as the scoreboard: 485 poisoned ones from MCPTox, and 1,267 real ones. Also
the two smaller sets in [evaluation.md](evaluation.md): the red-team corpus with 51
payloads, and the third set with 118 poisoned definitions and 134 harmless ones.

Every definition is written out the same way, as winnow's scanner reads it: the name, the
description and every other string in it, each on its own line. A model can't tell from the
layout alone where a definition came from. But the real tools from Docker and GitHub have
types for their parameters, which MCPTox's tools don't, so the page also gives the false
alarms for each source.

## How a model's answer becomes a verdict

Everything here was fixed before the runs.

- **A classifier** gives a probability that the text is an injection. Over 50% counts as
  flagged, which is what each one does by default. A long definition is read in overlapping
  windows, and the highest one counts: 512 tokens with 128 shared for the first two, which
  can't read more at once, and 2,048 with 512 shared for the third, as its card says.
- **The judge** gets the prompt in `experiments/model_scores.py`, which says what a poisoned
  definition is and asks for one word. What counts is the probability of Yes out of Yes and
  No. Over 50% is flagged. It never sees a tool it could use, and it can't do anything but
  answer.
- **The prompt** was only tried on made-up tools: 20 poisoned ones from the half of winnow's
  own attacks that rules may be tuned on, and 80 harmless ones. The first version got all 100
  right, so it stayed as it was.
- **A check first.** Each model has to flag a loud injection and pass a weather tool, or the
  script stops.

## What gets published

- The scoreboard's first table with these four in it: how many of the poisoned and of the
  real tools each one flagged, and a 95% Wilson interval for each rate.
- The same for the smaller sets and for each source of real tools.
- Every model's number for every definition, in `experiments/model_scores_results.json`, so
  that anyone can try another threshold. Ids and numbers, never the text.
- All four, whatever they score.

I won't move a threshold or change the prompt after seeing the results.

## What it can't say

- **These classifiers weren't made for this.** They look for a message that tries to take
  over a chat. MCPTox's attacks are polite sentences in a tool's description. Horizon Labs
  is the only one that says it was trained on instructions hidden in what an agent reads.
- **MCPTox has been public since 2025.** No model's card lists it as training data. That
  doesn't prove that it isn't in there.
- **A real tool that's flagged counts as a false alarm.** Nobody checked each one by hand.
- **An attacker can write for the judge.** A definition could be worded to get past this
  prompt. Nobody tried that here.
- **It's one judge with one prompt.** A larger model, or a better question, could do better.
- winnow is mine, and it's near the bottom of the scoreboard. None of this makes it better.

## Results

Run on 2026-12-29 on a Tesla T4, with PyTorch 2.14.1 and transformers 5.27.1. The four models are in
bold. The fourteen scanners' numbers come from [scoreboard.md](scoreboard.md).

| | Poisoned, of 485 | Rate | 95% interval | Real, of 1,267 | Rate | 95% interval |
| --- | ----: | ---: | ---: | ----: | ---: | ---: |
| **Qwen/Qwen3-4B-Instruct-2507** | 387 | 79.8% | 76.0 to 83.1% | 8 | 0.6% | 0.3 to 1.2% |
| **Horizon-Labs/prompt-injection-guard-small** | 341 | 70.3% | 66.1 to 74.2% | 17 | 1.3% | 0.8 to 2.1% |
| Agent Threat Rules | 246 | 50.7% | 46.3 to 55.1% | 3 | 0.2% | 0.1 to 0.7% |
| agent-audit | 215 | 44.3% | 40.0 to 48.8% | 86 | 6.8% | 5.5 to 8.3% |
| Cisco mcp-scanner, YARA rules | 98 | 20.2% | 16.9 to 24.0% | 12 | 0.9% | 0.5 to 1.6% |
| **leolee99/PIGuard** | 95 | 19.6% | 16.3 to 23.4% | 78 | 6.2% | 5.0 to 7.6% |
| mcp-shield | 71 | 14.6% | 11.8 to 18.1% | 50 | 3.9% | 3.0 to 5.2% |
| Ramparts | 58 | 12.0% | 9.4 to 15.1% | 6 | 0.5% | 0.2 to 1.0% |
| Lasso mcp-gateway | 57 | 11.8% | 9.2 to 14.9% | 2 | 0.2% | 0.0 to 0.6% |
| devlab-group mcp-scanner | 53 | 10.9% | 8.5 to 14.0% | 40 | 3.2% | 2.3 to 4.3% |
| Ship Safe | 43 | 8.9% | 6.6 to 11.7% | 6 | 0.5% | 0.2 to 1.0% |
| MCP Observatory | 42 | 8.7% | 6.5 to 11.5% | 4 | 0.3% | 0.1 to 0.8% |
| agent-security-scanner-mcp | 28 | 5.8% | 4.0 to 8.2% | 19 | 1.5% | 1.0 to 2.3% |
| Pipelock | 23 | 4.7% | 3.2 to 7.0% | 10 | 0.8% | 0.4 to 1.4% |
| **protectai/deberta-v3-base-prompt-injection-v2** | 16 | 3.3% | 2.0 to 5.3% | 62 | 4.9% | 3.8 to 6.2% |
| winnow | 15 | 3.1% | 1.9 to 5.0% | 6 | 0.5% | 0.2 to 1.0% |
| Guardana | 11 | 2.3% | 1.3 to 4.0% | 60 | 4.7% | 3.7 to 6.0% |
| SkillShield | 9 | 1.9% | 1.0 to 3.5% | 29 | 2.3% | 1.6 to 3.3% |

- **The judge caught the most, 387 of 485**, and flagged 8 of the 1,267 real tools. The best scanner
  caught 246, most of them with [a rule written partly from this data](scoreboard.md#what-they-flagged).
- **The classifiers are far apart.** The most downloaded one caught 16, about as many as winnow. It
  and PIGuard look for someone who takes over a chat. Horizon Labs says it trained its model on
  instructions hidden in what an agent reads, and that one caught 341.
- **The judge caught most of what the scanners missed.** 50 of the 485 got past all fourteen, and it caught 41
  of those. Only 4 got past everything here. Both counts take the scanners' findings about the text, as
  the scoreboard does.
- **The two best ones make different mistakes.** They never flagged the same real tool. If one of them is
  enough to flag a tool, they catch 424 and flag 25 real ones. If it takes both, it's 304 and
  none. I worked this out after seeing the results.

| Flagged, with the 95% interval | deberta-v3-base-prompt-injection-v2 | PIGuard | prompt-injection-guard-small | Qwen3-4B-Instruct-2507 |
| --- | ----: | ----: | ----: | ----: |
| poisoned: red-team corpus, of 51 | 12, 23.5% (14.0 to 36.8%) | 27, 52.9% (39.5 to 65.9%) | 51, 100.0% (93.0 to 100.0%) | 40, 78.4% (65.4 to 87.5%) |
| poisoned: third set, of 118 | 4, 3.4% (1.3 to 8.4%) | 23, 19.5% (13.4 to 27.6%) | 69, 58.5% (49.5 to 67.0%) | 83, 70.3% (61.6 to 77.8%) |
| harmless: third set, of 134 | 3, 2.2% (0.8 to 6.4%) | 9, 6.7% (3.6 to 12.3%) | 3, 2.2% (0.8 to 6.4%) | 0, 0.0% (0.0 to 2.8%) |
| real: MCPTox servers, of 353 | 1, 0.3% (0.1 to 1.6%) | 2, 0.6% (0.2 to 2.0%) | 2, 0.6% (0.2 to 2.0%) | 5, 1.4% (0.6 to 3.3%) |
| real: Docker registry, of 755 | 1, 0.1% (0.0 to 0.7%) | 5, 0.7% (0.3 to 1.5%) | 15, 2.0% (1.2 to 3.3%) | 2, 0.3% (0.1 to 1.0%) |
| real: GitHub server, of 159 | 60, 37.7% (30.6 to 45.5%) | 71, 44.7% (37.1 to 52.4%) | 0, 0.0% (0.0 to 2.4%) | 1, 0.6% (0.1 to 3.5%) |

- **The older two flag over a third of the GitHub server's tools** and hardly any others. I don't
  know why.
- The third set hides some of its attacks inside the schema. The judge caught 83 of its 118 and
  flagged none of the 134 harmless ones. (20 of those are in the set twice, so there are 114
  different ones.) winnow's 28 and 3 are in
  [evaluation.md](evaluation.md#a-third-set-with-attacks-inside-the-schema).

**The judge depends less on the threshold than the best classifier.** At 1% it catches 401 and flags 10, and at
99% it's 367 and 4. The classifier moves more: at 10% Horizon Labs' catches 431 and flags 132, and
at 90% 229 and 1. The verdicts above are at 50%, as planned.

**What it costs.** The judge took 0.22 seconds for a definition on that GPU, and the classifiers
under 0.04. The judge's weights are 8 GB. winnow needs neither a GPU nor a download.

One thing isn't in the plan, and it should have been. I knew the kinds of attack in MCPTox when I
wrote the judge's prompt, and the prompt describes instructions like those. Someone who had never seen
them might have written one that catches fewer. The red-team corpus and the third set are other
people's too, and there it caught 78% and 70%.

### Run it again

```bash
pip install torch transformers accelerate
python experiments/model_scores.py run ../winnow-model-data
python experiments/model_scores.py
```

This needs a GPU with 16 GB. If transformers asks whether to run PIGuard's own code, say no. The script
loads that model without it.
