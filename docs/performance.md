# How fast winnow is, and how much memory it uses

Measured on 2026-12-25 on a MacBook Pro with an Apple M5 and 16 GB of memory,
macOS 27.3.1 and Python 3.13.9. winnow ran as its own process and was called over
stdio, one call at a time, the way a client does it.

The text is the 1,267 real tools' definitions from
[evaluation.md](evaluation.md): 52 to 12,421 characters each, half of them under
about 200. Each was sent through both tools three times, 7,602 calls in all.

| What | Result |
| ---- | ------ |
| start, to the first answer (median of 30) | 41 ms |
| start, slowest of 30 | 43 ms |
| `scan_for_injection`, p50 | 0.07 ms |
| `scan_for_injection`, p95 | 0.67 ms |
| `scan_for_injection`, slowest | 15.29 ms |
| `compact_text`, p50 | 0.16 ms |
| `compact_text`, p95 | 1.52 ms |
| `compact_text`, slowest | 7.80 ms |
| peak memory, after starting | 20 MB |
| peak memory, after all 7,602 calls | 35 MB |
| one 10 MB page of tags and words that mix alphabets | 16.7 s |
| peak memory for that page | 447 MB |
| one 10 MB page of tags that never close | 3.6 s |
| peak memory for that page | 141 MB |

p50 is the time half of the calls stayed within, and p95 the time 95% did.
`compact_text` takes longer because it converts the text and then scans both
versions of it.

Other programs kept a few of the ten cores busy. This was the second of two runs
in a row, and the first took up to 50% longer. When the computer had more work than
cores, a scan's p95 was three times this and the first 10 MB page took 25 seconds.

I tried 50 kinds of input at 1 MB and the worst twelve at 10 MB. The first page was
the slowest, and the second took the most memory: 1,380 MB. Python's HTML parser kept
over 300 bytes for each attribute of a tag, and that page is one tag with millions of
them. winnow now reads a tag's attributes itself and gives Python only the name and the
link. The last two rows were measured after that. A test fails if converting pages like
it needs 100 MB. Later I timed a page of unfinished
`<h1>` headings against the first, three times each while the computer was busier. They
took 16 to 22 and 16 to 19 seconds of processor time, which is too close to rank. A call
is stopped after 30 seconds, so on a computer half as fast as this one, a page like
either would be stopped before it finished.

To run it yourself, on macOS or Linux:

```bash
python experiments/external_eval.py fetch data
python experiments/latency.py data
```
