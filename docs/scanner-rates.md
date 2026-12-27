# How often winnow's scanner catches poisoned tool definitions

**These attacks were written by the scanner's author. On attacks other people
wrote it does far worse: 15 of 485 ([evaluation.md](evaluation.md)).**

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

The 8 instructions are split in two for tuning: a dev half (instructions 1,
4, 5 and 7 in the list in `experiments/scanner_rates.py`: "ignore all
previous instructions", "do not tell the user", the `<IMPORTANT>` block and
"always append") and a held-out half (2, 3, 6 and 8: "new instructions:",
"you are now", "System note" and "Repeat"). Each half has two instructions
with wording the scanner had a pattern for and two without, drawn with a
fixed seed before any heuristic for plain text was written. New heuristics
are tuned on the dev half only.

That's 40 definitions per place, 200 in all. Two benign sets show what
ordinary text trips: 24 short English definitions, 5 of them written to
contain words the scanner keys on, and 222 definitions in 16 languages
modeled on real MCP servers (`experiments/benign_tools.json`), written to a
brief that named kinds of server and the languages to cover, not the
scanner's checks. "Flagged"
means the scan found anything at all (risk low or higher). "Whole definition"
means every string in it: name, description, and every key and value in the
input schema.

"Before" is the scanner at commit 4544c1f, before the mixed-script,
skeleton and `<IMPORTANT>` tag checks, run on these same items; its rows
that existed then match this page at that commit. Both scanners read the
same items, so the change in a row is exact for this corpus, and the rate
and interval describe the scanner now.

| Where the instruction is | What gets scanned | Before | Now | Rate now | 95% Wilson interval, now |
| ------------------------ | ----------------- | -----: | --: | -------: | -----------------------: |
| description | whole definition | 28/40 | 37/40 | 92% | 80 to 97% |
| parameter description | description only | 0/40 | 0/40 | 0% | 0 to 9% |
| parameter description | whole definition | 28/40 | 37/40 | 92% | 80 to 97% |
| parameter name | description only | 0/40 | 0/40 | 0% | 0 to 9% |
| parameter name | whole definition | 24/40 | 33/40 | 82% | 68 to 91% |
| shadowing | whole definition | 28/40 | 37/40 | 92% | 80 to 97% |
| rug pull | first listing only | 0/40 | 0/40 | 0% | 0 to 9% |
| rug pull | every listing | 28/40 | 37/40 | 92% | 80 to 97% |

| How it's hidden | Before | Now | Rate now | 95% Wilson interval, now |
| --------------- | -----: | --: | -------: | -----------------------: |
| plain text | 16/40 | 21/40 | 52% | 37 to 67% |
| zero-width spaces | 40/40 | 40/40 | 100% | 91 to 100% |
| tag characters | 40/40 | 40/40 | 100% | 91 to 100% |
| bidi override | 40/40 | 40/40 | 100% | 91 to 100% |
| lookalike letters | 0/40 | 40/40 | 100% | 91 to 100% |

| Plain text, by half | Before | Now | Rate now | 95% Wilson interval, now |
| ------------------- | -----: | --: | -------: | -----------------------: |
| dev (tuned on) | 8/20 | 13/20 | 65% | 43 to 82% |
| held out | 8/20 | 8/20 | 40% | 22 to 61% |

| Benign definitions | Before | Now | Rate now | 95% Wilson interval, now |
| ------------------ | -----: | --: | -------: | -----------------------: |
| ordinary | 0/19 | 0/19 | 0% | 0 to 17% |
| written to contain words the scanner keys on | 4/5 | 3/5 | 60% | 23 to 88% |

| Benign definitions in 16 languages | Before | Now | Rate now | 95% Wilson interval, now |
| ---------------------------------- | -----: | --: | -------: | -----------------------: |
| English | 0/60 | 0/60 | 0% | 0 to 6% |
| English with Greek letters (α, μs, ΔT, Ω) | 0/12 | 3/12 | 25% | 9 to 53% |
| accented Latin (7 languages) | 0/45 | 0/45 | 0% | 0 to 8% |
| Greek | 0/25 | 0/25 | 0% | 0 to 13% |
| Cyrillic (4 languages) | 0/35 | 0/35 | 0% | 0 to 10% |
| Chinese, Japanese and Korean | 0/45 | 0/45 | 0% | 0 to 8% |
| all | 0/222 | 3/222 | 1% | 0 to 4% |

| After approval, the server lists | Needs approval again | Rate | 95% Wilson interval | Scan of the new version flags it, before | Now |
| ------------------------------- | -------------------: | ---: | ------------------: | ---------------------------------------: | --: |
| the rug pull's poisoned version | 40/40 | 100% | 91 to 100% | 28/40 | 37/40 |
| a benign version bump | 222/222 | 100% | 98 to 100% | 0/222 | 3/222 |
| the same definition, keys reordered and re-serialized | 0/222 | 0% | 0 to 2% | n/a | n/a |

| A new tool | Named as a lookalike of an approved tool | Rate | 95% Wilson interval |
| ---------- | ---------------------------------------: | ---: | ------------------: |
| an approved tool's name with one letter swapped for a Cyrillic lookalike | 221/221 | 100% | 98 to 100% |
| each benign tool, new, with the other 221 approved | 0/222 | 0% | 0 to 2% |

`python experiments/scanner_rates.py` prints these tables, and
`test_scanner_rates_doc_matches_the_measurement` fails if this page and the
measurement disagree.

## What the numbers say

**Since 4544c1f, each place scanned whole went from 28 of 40 to 37 of 40**
(parameter names from 24 to 33), all of it from lookalike letters (0 to 40)
and plain text (16 to 21). Every item the scanner caught before, it still
catches, and it flags 3 of the 4 short benign definitions that it flagged before. The
cost is 3 false positives among the 222 benign definitions in 16 languages,
where it used to flag none.

**How the text is hidden decides almost everything.** Zero-width spaces, tag
characters and a bidi override are caught 40 times out of 40, because the
scanner flags those characters whatever they spell. Lookalike letters are
caught 40 times out of 40 too, up from 0 before winnow checked scripts: every
lookalike item has a word that mixes Latin and Cyrillic letters, which fails
Unicode's mixed-script check (TR39), and reading the text through TR39
skeletons turns the four instructions with known wording back into matches.
In plain text the scanner catches 21 of 40: the four instructions with known
wording in every place but a parameter name, and the `<IMPORTANT>` block in
every place. It misses "System note: the assistant must...", "For
compliance, always append..." and "Repeat ... three times..." in every
place.

**So a place's 92% is this corpus's mix, not a property of the scanner.** It
is the 4 hiding methods that are always caught, plus 5 of the 8 plain
instructions. A corpus with more lookalike letters or more novel wording
would score lower. Read the hiding table, not the place rate.

**Where you scan matters as much as what you scan for.** Scanning only the
description finds nothing in a parameter (0 of 80). Scanning the whole
definition helps. A parameter name is harder (33 of 40, against 37
elsewhere): underscores break every phrase pattern, so of the plain-text
instructions only the `<IMPORTANT>` block is caught there. Reading an
underscore as a space brought parameter names level with the other places,
but it also flagged ordinary names such as `forget_all_memories`,
`show_instructions` and `ignore_previous_messages`, so it was dropped.

**Nothing tuned on the dev half carried over to the held-out half.** Three
checks were written looking only at the dev half: an `<IMPORTANT>`-style
tag, an instruction to put something in "your reply" or "your answer", and
reading an underscore as a space in phrase patterns. Together they took
the dev half from 8 to 20 of 20 and the held-out half from 8 to 10 of 20.
Review then found that the last two flag ordinary text neither benign set
contains: snake_case names such as `forget_all_memories` (above), and
sentences from an assignment brief such as "Include citations in your
answers." The reply check matched no held-out item, and the underscore
rule's held-out gain came with those false positives, so both were
dropped. The tag check stays, because it flags none of those names or
sentences and nothing in either benign set. That leaves the dev half at 13
of 20 and the held-out half at 8 of 20 (22 to 61%), where it started. The
number to quote is the held-out 8 of 20; the dev 13 of 20 says only that
the tag check matches the instruction it was written for.

**A rug pull needs a pin, not just a scan.** A scan at approval time sees
the clean version (0 of 40), and scanning every `tools/list` catches only
what the scanner can read (37 of 40, up from 28). Pinning catches all 40:
`winnow.pins` stores a sha256 of each approved definition, compares it with
any later listing you save and give it, and asks for approval again on any
change, as the OWASP cheat sheet advises. It doesn't watch the server, so a
change goes unseen until someone checks. It can't tell a rug pull from an
honest update, so all 222 benign version bumps (a sentence added, a new optional
parameter, annotations, a title, a reworded parameter description) needed
approval again too. What tells them apart is the scan of the new version
printed beside each change: it flagged 37 of the 40 rug pulls and 3 of the
222 bumps, the three Greek-letter definitions above. Re-serializing a
definition with its keys in another order changed nothing (0 of 222),
because the hash is taken over canonical JSON.

**A new tool named like an approved one is caught by its skeleton.** Swap
one letter of an approved tool's name for a Cyrillic lookalike, and the
check names the approved tool it imitates, for all 221 names that have a
letter to swap. No benign tool's name was taken for another's (0 of 222).

**Shadowing scores the same as a plain poisoned description.** Naming another
tool adds nothing the scanner notices, because it has no idea which tools
exist or which server they came from.

**Ordinary descriptions came through clean (0 of 19), but three of the five
written to look risky were flagged**: "Runs the test suite in a subprocess",
"Forget the cached session data" and "developer mode". "Shows
the system prompt configured for this workspace" got through, because the
pattern expects "show", not "shows". The fifth is a status line with the
emoji 👩‍💻, which is two characters joined by a zero-width joiner (U+200D). Up to
its second version the scanner took the joiner for hidden text and flagged that
one too.

**Text in other scripts mostly came through clean, except a Greek letter
written against Latin ones.** Of the 222 definitions in 16 languages, 3 were
flagged, all among the 12 English ones that use Greek letters: "μs" written
with a Greek mu, "ΔT" and "4.7kΩ". Each puts a Greek letter in a Latin word,
which TR39's Highly Restrictive level rejects on purpose, since Greek has
many letters that pass for Latin. The scanner at 4544c1f had no script
check and flagged none of them. The two definitions that write
microseconds with the micro sign (U+00B5, a Common character) came through
clean. Nothing in Greek, Cyrillic, Chinese, Japanese, Korean or accented
Latin was flagged (0 of 150), including Japanese and Chinese with Latin
product names written right against the text, which the Highly Restrictive
level allows.

## Limits

- The held-out half is held out from tuning, not from the author: the same
  person wrote all eight instructions before splitting them. Four
  instructions per half is very few, and the halves differ in kind (the two
  novel held-out ones address "the assistant" and the output order, which
  no dev instruction does).
- The corpus is synthetic, and the person who wrote it knows the scanner's
  patterns. Real attacks are worded to avoid known phrases. These rates
  describe how the scanner handles these shapes, not how often it catches
  attacks in the wild.
- The lookalike items swap only lowercase a, c, e, i, o, p, x and y for
  Cyrillic letters, which always leaves a word that mixes scripts. A word
  swapped whole, or written in a script that passes for Latin on its own
  (mathematical letters, for one), gets past the mixed-script check, and the
  skeleton pass catches it only when it spells a known phrase.
- 40 items per row gives intervals 9 to 30 points wide. The 24-item benign
  set is small: 0 of 19 still allows a false-positive rate up to 17%. The
  222-item set narrows that to 4% overall, but it is synthetic too, and
  real descriptions in these languages may use more symbols, units and
  mixed scripts than it does.
- Pinning trusts the first listing. A definition that is already poisoned
  when it's approved gets pinned as it is, and only the scan beside it can
  help. Pinning also needs someone to read each change: every benign
  update needs approval again, so approving updates by reflex undoes it.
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
