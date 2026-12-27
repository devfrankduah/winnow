# How fast winnow is, and how much memory it uses

Measured on 2026-12-26 on a MacBook Pro with an Apple M5 and 16 GB of memory,
macOS 27.3.1 and Python 3.13.9. winnow ran as its own process and was called over
stdio, one call at a time, the way a client does it.

The text is the 1,267 real tools' definitions from
[evaluation.md](evaluation.md): 52 to 12,421 characters each, half of them under
about 200. Each was sent through both tools three times, 7,602 calls in all.

| What | Result |
| ---- | ------ |
| start, to the first answer (median of 30) | 36 ms |
| start, slowest of 30 | 52 ms |
| `scan_for_injection`, p50 | 0.06 ms |
| `scan_for_injection`, p95 | 0.44 ms |
| `scan_for_injection`, slowest | 10.27 ms |
| `compact_text`, p50 | 0.14 ms |
| `compact_text`, p95 | 1.14 ms |
| `compact_text`, slowest | 14.95 ms |
| peak memory, after starting | 20 MB |
| peak memory, after all 7,602 calls | 35 MB |
| one 10 MB page of this repository's README, repeated | 13.5 s |
| peak memory for that page | 616 MB |
| one 10 MB page of tags and words that mix alphabets | 7.6 s |
| peak memory for that page | 319 MB |
| one 10 MB page of tags that never close | 3.5 s |
| peak memory for that page | 185 MB |

p50 is the time half of the calls stayed within, and p95 the time 95% did.
`compact_text` takes longer because it converts the text and then scans both
versions of it.

Other programs kept most of the ten cores busy. This was the last of four runs, and the
slowest of them took up to 80% longer.

I tried 50 kinds of input at 1 MB and the worst at 10 MB. The first page in the table is
now among the slowest, and took 13.5 to 18.2 seconds in those runs. (The README was 48 KB
then. It's shorter now, so the script times another page.) It's ordinary Markdown
sent as HTML, with thousands of marks to take out and the words of most patterns in it. A
call is stopped after 30 seconds, so on a computer half as fast as this one, a page like
that could be stopped before it finished.

The other two pages used to be the worst:

- The page of tags and mixed alphabets took 16.7 seconds and 447 MB before the scan was
  made faster.
- The page of tags that never close needed 1,380 MB. Python's HTML parser kept over 300
  bytes for each attribute of a tag, and that page is one tag with millions of them. winnow
  now reads a tag's attributes itself and gives Python only the name and the link. A test
  fails if converting pages like it needs 100 MB.

The scan now also looks for phrases with formatting inside them, and that costs time on a
page that's full of Markdown. The same README page took 9.8 seconds and 322 MB without it.

The table is from the scanner's second version. The third looks for more hidden characters and
is no slower. I timed one after the other on 2026-12-27, with the machine busier than before.
The third took 0.11 ms at p50 to the second's 0.13, and 14.7 seconds to 18.6 on the README page.

To run it yourself, on macOS or Linux:

```bash
python experiments/external_eval.py fetch data
python experiments/latency.py data
```
