# How fast winnow is, and how much memory it uses

Measured on 2026-12-24 on a MacBook Pro with an Apple M5 and 16 GB of memory,
macOS 27.3.1 and Python 3.13.9. winnow ran as its own process and was called over
stdio, one call at a time, the way a client does it.

The text is the 1,267 real tools' definitions from
[evaluation.md](evaluation.md): 52 to 12,421 characters each, half of them under
about 200. Each was sent through both tools three times, 7,602 calls in all.

| What | Result |
| ---- | ------ |
| start, to the first answer (median of 30) | 34 ms |
| start, slowest of 30 | 36 ms |
| `scan_for_injection`, p50 | 0.06 ms |
| `scan_for_injection`, p95 | 0.59 ms |
| `scan_for_injection`, slowest | 9.62 ms |
| `compact_text`, p50 | 0.13 ms |
| `compact_text`, p95 | 1.35 ms |
| `compact_text`, slowest | 7.25 ms |
| peak memory, after starting | 22 MB |
| peak memory, after all 7,602 calls | 35 MB |
| one 10 MB HTML page that's all tags | 7.7 s |
| peak memory for that page | 261 MB |

p50 is the time half of the calls stayed within, and p95 the time 95% did.
`compact_text` takes longer because it converts the text and then scans both
versions of it.

This was the last of three runs in a row. The first two gave the same p50s, and
p95s within 6%. A run while the computer was busy came out about 40% slower.

The 10 MB page is the slowest input I found at the size limit, and it's there
because a call is stopped after 30 seconds. On a computer four times slower than
this one, a page like that would be stopped before it finished.

To run it yourself, on macOS or Linux:

```bash
python experiments/external_eval.py fetch data
python experiments/latency.py data
```
