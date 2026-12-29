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

Not run yet.
