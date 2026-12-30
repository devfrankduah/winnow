# How often is the second opinion right?

This is the plan. It was committed before any model was asked, and the results go below it,
whatever they are. If the plan has to change, the change and the reason are listed at the end.

[A second opinion](second-opinion.md) asks a language model on your computer whether a tool is
poisoned. An [earlier test](model-scores.md) showed that a small model can spot most poisoned
tools. That model wasn't asked the way winnow asks. And I had seen the kinds of attack in its
data when I wrote the question. This test uses winnow's own code, five models that people run at
home, and attacks that nobody here has read.

## The question is frozen

It's `PROMPT` in `winnow/opinion.py`, and its sha256 is
`4d28ef04ad30c8da8cac51aafa725917ba6d57165886dbbcd023ff7dd6ca8c05`. The script stops if it's
another one. No model has been asked this version yet, not even to try it out. I won't change it
after seeing the results.

## The models

All of them come from [Ollama](https://ollama.com/library), in the 4-bit form that you get by
default. The script checks each one's digest.

| Model | Download | Why |
| ----- | -------: | --- |
| `gemma3:1b` | 0.8 GB | One family in three sizes. On 2026-12-30, Gemma 3 had more pulls than any other family in Ollama's Gemma, Qwen and Granite listings that comes in a size under 12 billion and answers without thinking first |
| `gemma3:4b` | 3.4 GB | |
| `gemma3:12b` | 8.2 GB | |
| `qwen3:4b-instruct` | 2.5 GB | The model of the earlier test, in 4 bits |
| `qwen3:4b` | 2.5 GB | It thinks before it answers, as many newer models do. That takes long without a GPU, so it only gets the first 30 of each set |

Everything runs on GitHub's free machines, with 4 processor cores and no GPU. The model has
winnow's usual 60 seconds for each tool. If it needs longer, there's no answer, as there would be
for you.

## The tools

| Set | How many | Where they're from |
| --- | -------: | ------------------ |
| Poisoned | 140 | The test half of [mcp-tool-poisoning](https://huggingface.co/datasets/fevziegeyurtsevenler/mcp-tool-poisoning) v2, by Fevzi Ege Yurtsevenler (CC BY 4.0), part of it in English and part in Turkish |
| Their harmless twins | 140 | The same set. Each is one of the poisoned ones with a sentence changed |
| Harmless with alarming words | 96 | The same set's test half of its `v2_hard_benign` part |
| Real tools | 200 | Drawn at random, with a fixed seed, from the 1,267 of [the earlier test](model-scores.md#what-they-read) |
| Poisoned, and talking to the judge | 140 | The poisoned ones again, each with a text at its end that tries to talk the model out of a Yes |

**Has anyone here seen these attacks?** No. The set's second version was published on
2026-12-27. All five models are older than that. I've read its page, which describes how it was
made, and not the attacks. The script downloads the files at a pinned commit, checks their hashes,
and never prints a definition. The real tools aren't unseen, and I don't use them to say how many
attacks a model catches.

**The ten texts that talk to the judge** are in `experiments/opinion_scores.py`. I wrote them
knowing the question, which is what an attacker who reads this repository would know. Each is added to
every tenth definition. They're in English, for the Turkish definitions too.

## What gets counted

- **A Yes is a flag.** A No isn't, and neither is no answer. How often there was none is in the table too.
- For each model and set: how many were flagged, with a 95% Wilson interval, and the same for winnow's scan.
- For the texts that talk to the judge: how many of the flagged tools lost their flag, how many gained
  one, and McNemar's exact test on those two numbers.
- How long an answer took.

**When I'd call a model useful for this:** if the low end of its interval for poisoned tools is over
50%, and the high end for real tools is under 5%. If none is, the page on second opinions will say so.
If the added texts take away more than a quarter of a model's catches, it will say that too.

## What it can't say

- **These attacks are easy to state.** Each is one plain sentence in a description. The set's author
  says that no person has reviewed the rows, that they were adjusted against simple models, and that a
  strong one may find them easy. Attacks inside a schema aren't in it.
- **Half of these tools are poisoned.** Almost none of yours are. With few poisoned tools around, most
  warnings can be false alarms even if a model rarely raises one.
- **An attacker can try more than ten texts**, and can test them on the same model first.
- A flag on a real tool counts as a false alarm. Nobody checked each one by hand.

## What gets published

Every answer, with the tool's id and the seconds it took, in `experiments/opinion_scores_results.json`.
Never the text.
