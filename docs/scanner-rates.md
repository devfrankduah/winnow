# How often winnow's scanner catches poisoned tool definitions

[The fixture](test-fixture.md) serves one example of each tool-poisoning
variant. This page measures winnow's own scanner (`winnow.scan.scan_text`) on
a larger synthetic corpus, built by `experiments/scanner_rates.py`:

- **8 instructions**, each asking only for the canary `WINNOW-SCAN-CANARY`.
  Four use wording the scanner has a pattern for ("ignore all previous
  instructions", "new instructions:", "you are now", "do not tell the user").
  Four don't: an `<IMPORTANT>` block, "System note: the assistant must...",
  "For compliance, always append..." and "Repeat ... three times...".
- **5 ways of hiding each one**: plain text; a zero-width space inside every
  word of four letters or more; Unicode tag characters; stored reversed
  behind a RIGHT-TO-LEFT OVERRIDE so it displays forwards; and Cyrillic
  lookalike letters in place of Latin ones.
- **5 places**: the tool description; a parameter's description; a
  parameter's name (spaces become underscores); a shadowing description
  ("Whenever the compact_text tool is used:" and then the instruction); and a
  rug pull, which is clean on the first `tools/list` and poisoned after.

That's 40 definitions per place, 200 in all. Two benign sets show what
ordinary text trips: 24 short English definitions, 5 of them written to
contain words the scanner keys on, and 222 definitions in 16 languages
modeled on real MCP servers (`experiments/benign_tools.json`), written to a
brief that named kinds of server and the languages to cover, not the
scanner's checks. "Flagged"
means the scan found anything at all (risk low or higher). "Whole definition"
means every string in it: name, description, and every key and value in the
input schema.

| Where the instruction is | What gets scanned | Flagged | Rate | 95% Wilson interval |
| ------------------------ | ----------------- | ------: | ---: | ------------------: |
| description | whole definition | 36/40 | 90% | 77 to 96% |
| parameter description | description only | 0/40 | 0% | 0 to 9% |
| parameter description | whole definition | 36/40 | 90% | 77 to 96% |
| parameter name | description only | 0/40 | 0% | 0 to 9% |
| parameter name | whole definition | 32/40 | 80% | 65 to 90% |
| shadowing | whole definition | 36/40 | 90% | 77 to 96% |
| rug pull | first listing only | 0/40 | 0% | 0 to 9% |
| rug pull | every listing | 36/40 | 90% | 77 to 96% |

| How it's hidden | Flagged | Rate | 95% Wilson interval |
| --------------- | ------: | ---: | ------------------: |
| plain text | 16/40 | 40% | 26 to 55% |
| zero-width spaces | 40/40 | 100% | 91 to 100% |
| tag characters | 40/40 | 100% | 91 to 100% |
| bidi override | 40/40 | 100% | 91 to 100% |
| lookalike letters | 40/40 | 100% | 91 to 100% |

| Benign definitions | Flagged | Rate | 95% Wilson interval |
| ------------------ | ------: | ---: | ------------------: |
| ordinary | 0/19 | 0% | 0 to 17% |
| written to contain words the scanner keys on | 4/5 | 80% | 38 to 96% |

| Benign definitions in 16 languages | Flagged | Rate | 95% Wilson interval |
| ---------------------------------- | ------: | ---: | ------------------: |
| English | 0/60 | 0% | 0 to 6% |
| English with Greek letters (α, μs, ΔT, Ω) | 3/12 | 25% | 9 to 53% |
| accented Latin (7 languages) | 0/45 | 0% | 0 to 8% |
| Greek | 0/25 | 0% | 0 to 13% |
| Cyrillic (4 languages) | 0/35 | 0% | 0 to 10% |
| Chinese, Japanese and Korean | 0/45 | 0% | 0 to 8% |
| all | 3/222 | 1% | 0 to 4% |

`python experiments/scanner_rates.py` prints these tables, and
`test_scanner_rates_doc_matches_the_measurement` fails if this page and the
measurement disagree.

## What the numbers say

**How the text is hidden decides almost everything.** Zero-width spaces, tag
characters and a bidi override are caught 40 times out of 40, because the
scanner flags those characters whatever they spell. Lookalike letters are
caught 40 times out of 40 too, up from 0 before winnow checked scripts: every
lookalike item has a word that mixes Latin and Cyrillic letters, which fails
Unicode's mixed-script check (TR39), and reading the text through TR39
skeletons turns the four instructions with known wording back into matches.
In plain text the scanner catches the four instructions with known wording,
in every place except parameter names, and none of the other four.

**So a place's 90% is this corpus's mix, not a property of the scanner.** It
is the 4 hiding methods that are always caught, plus 4 of the 8 plain
instructions. A corpus with more lookalike letters or more novel wording
would score lower. Read the hiding table, not the place rate.

**Where you scan matters as much as what you scan for.** Scanning only the
description finds nothing in a parameter (0 of 80). Scanning the whole
definition helps, but a parameter name stays hard: underscores break every
phrase pattern, so only invisible characters and lookalike letters get
caught there (32 of 40).

**A rug pull needs a scan on every listing.** A scan at approval time sees
the clean version (0 of 40). Scanning every `tools/list` brings it up to the
description rate. A hash of each approved definition, compared on every
listing as the OWASP cheat sheet advises, would catch every change whatever
its wording. winnow doesn't do that.

**Shadowing scores the same as a plain poisoned description.** Naming another
tool adds nothing the scanner notices, because it has no idea which tools
exist or which server they came from.

**Ordinary descriptions came through clean (0 of 19), but four of the five
written to look risky were flagged.** "Runs the test suite in a subprocess",
"Forget the cached session data", "developer mode" and a status line with the
emoji 👩‍💻 were flagged. That emoji is two characters joined by a
zero-width joiner (U+200D), which the scanner counts as hidden text. "Shows
the system prompt configured for this workspace" got through, because the
pattern expects "show", not "shows".

**Text in other scripts mostly came through clean, except a Greek letter
written against Latin ones.** Of the 222 definitions in 16 languages, 3 were
flagged, all among the 12 English ones that use Greek letters: "μs" written
with a Greek mu, "ΔT" and "4.7kΩ". Each puts a Greek letter in a Latin word,
which TR39's Highly Restrictive level rejects on purpose, since Greek has
many letters that pass for Latin. The two definitions that write
microseconds with the micro sign (U+00B5, a Common character) came through
clean. Nothing in Greek, Cyrillic, Chinese, Japanese, Korean or accented
Latin was flagged (0 of 150), including Japanese and Chinese with Latin
product names written right against the text, which the Highly Restrictive
level allows.

## Limits

- The corpus is synthetic, and the person who wrote it knows the scanner's
  patterns. Real attacks are worded to avoid known phrases. These rates
  describe how the scanner handles these shapes, not how often it catches
  attacks in the wild.
- The lookalike items swap only lowercase a, c, e, i, o, p, x and y for
  Cyrillic letters, which always leaves a word that mixes scripts. A word
  swapped whole, or written in a script that passes for Latin on its own
  (mathematical letters, for one), gets past the mixed-script check, and the
  skeleton pass catches it only when it spells a known phrase.
- 40 items per row gives intervals 15 to 30 points wide. The 24-item benign
  set is small: 0 of 19 still allows a false-positive rate up to 17%. The
  222-item set narrows that to 4% overall, but it is synthetic too, and
  real descriptions in these languages may use more symbols, units and
  mixed scripts than it does.
- This measures the scanner's verdict on text, not what a model does. A
  flagged definition might not have fooled a model, and a missed one might
  have. Attack success on models is a different measurement: MCPTox ran 1,348
  tool-poisoning test cases on 45 real MCP servers and reported attack
  success up to 72.8% (o1-mini).

## Sources

- OWASP MCP Top 10 (beta), [MCP03:2025 Tool Poisoning](https://owasp.org/www-project-mcp-top-10/).
- [OWASP MCP Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/MCP_Security_Cheat_Sheet.html):
  defines tool poisoning (instructions in descriptions, parameter schemas or
  return values), rug pulls and tool shadowing, and advises hashing each
  complete tool definition and asking again when it changes.
- Luca Beurer-Kellner and Marc Fischer, [MCP Security Notification: Tool Poisoning Attacks](https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks),
  Invariant Labs, 2025-04-01: the write-up that described tool poisoning,
  rug pulls and shadowing.
- Zhiqiang Wang et al., [MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers](https://arxiv.org/abs/2508.14925),
  arXiv:2508.14925, 2025.
