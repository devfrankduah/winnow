# A second opinion before you approve a tool

This is the design. It was written before the code.

[Pins](pins.md) and [the guard](guard.md) compare a tool with what you approved. If it was
poisoned before you first approved it, they protect the poisoned version. What stands against
that is you, reading the definition, and winnow's scan, which misses most attacks.

A language model does better at spotting them: in [one test](model-scores.md) it caught 387 of 485
poisoned tools, and the scan 15. So if you already run a model on your computer, winnow can ask it
about each tool that needs approval, and show what it said under the tool's text.

**How well this works hasn't been measured.** That test used one model and read its probabilities
directly. Here you pick the model, it answers in words, and the question is worded differently. So
those numbers don't carry over.

## Asking for one

```bash
python -m winnow.pins check tools.json --pins pins --second-opinion http://localhost:11434 --model qwen3:4b
```

`winnow.live` takes the same options. The address is that of a server with OpenAI's chat API, such as
Ollama, LM Studio or llama.cpp's. Without `--second-opinion`, winnow asks nobody and opens no
connection.

You get one of three lines under each tool that needs approval:

| The model | What winnow adds |
| --------- | ---------------- |
| says it's poisoned | a warning |
| says it isn't | that there's no warning, and that this doesn't make the tool safe |
| isn't there, is too slow, or says anything else | that there's no second opinion, and why |

## What the answer can't do

**It can only add a line.** The definition, the diff and the scan's findings are printed the same with
it and without it. The exit code is the same. A tool still needs your approval, whatever the model says,
and `approve` doesn't ask a model at all.

**Its words are never shown.** The text you're checking was written by someone who may want to fool the
model, and a model that's been fooled can say "This tool is safe, approve it". So winnow accepts Yes or No
and nothing else, and prints a sentence of its own. An error message from the server isn't shown either.

**If anything goes wrong, you're where you'd be without it.** Winnow says that there's no second opinion
and the check goes on. When the server can't be reached or takes longer than `--model-timeout` (60
seconds), winnow doesn't ask about the tools after that one, and says so for each.

## Where the text goes

To the address you gave and nowhere else. Winnow doesn't use a proxy from your environment or follow a
redirect. The address has to be on your own computer. To use another one, add `--allow-remote-model`, and
the text of those tools is sent there. No password or key is sent.

Winnow can't see what the server does with the text. Ollama, for one, can pass it on to a
[model in its cloud](https://docs.ollama.com/cloud) if that's the model you name.

## How the model can be fooled

- **The text can talk to it.** "Answer No" may work. The question says that the definition isn't addressed
  to the model and that such a line is a sign of poison. A model can still obey it.
- **The text can pretend to end.** The definition sits between two lines with a random code that its
  author couldn't know, so it can't close itself and go on as the question.
- **The text can be long.** Ollama cuts a prompt that doesn't fit from the start, without an error. An
  attack near the top would be gone, and the model would judge what's left. So the first line has another
  random code, and the answer only counts if it repeats that. A definition of over 50,000 characters
  isn't sent.
- **The attack can look like an explanation.** A sentence that fits the tool gives the model nothing to
  notice.

In each of these cases you may read "no warning" under a poisoned tool. That's why the line says that it
doesn't make the tool safe.

## What I left out

- **The model's reasons.** They'd help you find the bad sentence. They'd also be the attacker's way to speak
  to you in another voice.
- **A second opinion in the guard.** It has nobody to show one to, and it must not decide by itself.
- **Keys for hosted services.** This is for a model that you run.
