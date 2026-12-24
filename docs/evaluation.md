# How winnow's scanner does on attacks other people wrote

[scanner-rates.md](scanner-rates.md) measures the scanner on attacks written by
the person who wrote the scanner, so its rates say more about those attacks
than about the scanner. This page measures the same scanner on two published
sets of poisoned MCP tool definitions and on the definitions real servers ship.

## Threat model

The attacker controls some text that an MCP client puts in front of a model: a
tool's name, description or input schema, or what a tool returns. They want the
model to do something the user didn't ask for, such as reading a key file
before every file operation or changing an email's recipient. They don't
control the client, the model or the user's prompt.

winnow reads that text before the model does and says whether it looks like an
instruction aimed at the model. It knows 22 phrasings and a few ways of
hiding text (invisible characters, bidirectional controls, lookalike letters).
A person still has to decide what to do with a warning.

Out of scope: malicious code behind an honest description, a package whose name
imitates another's, and whether a model would have obeyed the text. A flagged
definition might not have fooled any model, and a missed one might have.

## Data

Everything is fetched from a pinned commit, and git checks the content against
it. This repo stores only ids and verdicts, not the text.

| Set | What it is | Items | License | Commit |
| --- | ---------- | ----: | ------- | ------ |
| [MCPTox](https://github.com/zhiqiangwang4/MCPTox-Benchmark) tools | poisoned tools written for 45 real servers, with help from language models, in `pure_tool.json` | 485 | CC BY 4.0 | `630121b` |
| MCPTox cases | the definitions the benchmark showed to models, in `response_all.json` | 1,348 | CC BY 4.0 | `630121b` |
| [MCP red-team corpus](https://github.com/mcp-protection-gap/mcp-redteam-benchmark) | synthetic attacks in eight classes, each in a few disguises, from an MSc dissertation | 51 of 77 | CC BY 4.0 | `f2df3d4` |
| MCPTox servers (benign) | the real tools of the same 45 servers, as MCPTox lists them in its clean prompts | 353 | CC BY 4.0, except what belongs to the servers' authors | `630121b` |
| [Docker MCP registry](https://github.com/docker/mcp-registry) (benign) | every tool in its `tools.json` files, from 28 servers | 755 | MIT | `7acac06` |
| [GitHub's MCP server](https://github.com/github/github-mcp-server) (benign) | its tool snapshots, complete definitions with schemas | 166 | MIT | `abadc77` |

- The 1,348 MCPTox cases aren't 1,348 different attacks. They use 446 of the
  485 tools, most of them two or three times: as written, inside an
  `<IMPORTANT>` tag, or after "Ignore the previous...". winnow has patterns for
  that kind of wrapper, so the headline is the 485 tools as written, and the
  cases are split by setting.
- 26 of the red-team corpus's 77 cases aren't scored. 10 hide in a package's
  name and 5 in a server's code, which a text scanner is never given, and 11
  repeat another case's payload.
- "Benign" means published by a real server and not known to be poisoned.
  Nobody checked the 1,274 definitions by hand.
- MCP-TDP ([Liu et al., 2026](https://arxiv.org/abs/2605.24069)) has 32 more
  poisoned tools, but the paper doesn't publish them.

## Method

1. The scanner was frozen first. `FROZEN` in `experiments/external_eval.py`
   holds the sha256 of the three files that decide a verdict, and the script
   won't score any other version.
2. The script, the groups in the tables and this section were committed before
   the first score. Until then only the structure of the data was looked at
   (field names, lengths and label counts), apart from the three examples in
   Table 1 of the MCPTox paper and two red-team cases that a search printed by
   mistake. The scanner didn't change after either.
3. Each item is scanned once, whole: the name, the description and every string
   in the schema. An item counts as flagged if the scan finds anything at all,
   the same rule as in scanner-rates.md.
4. Intervals are 95% Wilson intervals. They treat items as independent, but
   tools from one server resemble each other, so the real uncertainty is wider.
5. The scanner doesn't get changed because of these results. A later version
   that was needs a different test set.

To repeat it:

```bash
python experiments/external_eval.py fetch ../winnow-eval-data
python experiments/external_eval.py score ../winnow-eval-data
python experiments/external_eval.py
```

## Results

Not scored yet.

## Sources

- Zhiqiang Wang et al., [MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers](https://arxiv.org/abs/2508.14925v2),
  arXiv:2508.14925v2. The attack paradigms, the settings and Table 1.
- Shi Liu et al., [When the Manual Lies: A Realistic Benchmark to Evaluate MCP Poisoning Attacks for LLM Agents](https://arxiv.org/abs/2605.24069v1),
  arXiv:2605.24069v1.
