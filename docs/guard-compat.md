# Well-known servers behind the guard

Does a server still work the same with [`winnow.guard`](guard.md) in front of it? On 2026-12-30 I tried
13 servers that many people use, at fixed versions, on a machine of GitHub's. **The guard changed none of the
6,383 messages.** With one tool of each server not approved, that tool was gone from the list, all 342 calls
to it were refused, and everything else stayed as it was.

| Server | Tools | Messages through the guard | Changed by the guard | Compared with the runs without it | The same |
| --- | ---: | ---: | ---: | ---: | ---: |
| `@modelcontextprotocol/server-everything@2.5.1` | 20 or 23 | 981 | 0 | 531 | 486 |
| `@modelcontextprotocol/server-filesystem@2.6.0` | 18 | 675 | 0 | 330 | 324 |
| `@modelcontextprotocol/server-memory@2.2.4` | 9 | 537 | 0 | 261 | 261 |
| `@modelcontextprotocol/server-sequential-thinking@2.2.2` | 1 | 381 | 0 | 183 | 183 |
| `mcp-server-fetch==2026.12.25` | 1 | 393 | 0 | 189 | 189 |
| `mcp-server-git==2026.12.25` | 15 | 609 | 0 | 297 | 297 |
| `mcp-server-time==2026.12.25` | 3 | 405 | 0 | 195 | 177 |
| `markitdown-mcp==0.0.1a9` | 1 | 381 | 0 | 183 | 183 |
| `@playwright/mcp@0.0.88` | 25 | 429 | 0 | 213 | 183 |
| `chrome-devtools-mcp@1.17.0` | 38 | 411 | 0 | 198 | 198 |
| `@eslint/mcp@0.3.17` | 1 | 369 | 0 | 177 | 177 |
| `@upstash/context7-mcp@4.9.21` | 2 | 383 | 0 | 184 | 178 |
| `github-mcp-server v2.4.2` | 48 or 49 | 429 | 0 | 207 | 207 |

Every server went through the same steps three times by itself and three times behind the guard, first with MCP's
handshake (version 2025-11-25) and then in the newer style without one (2026-07-28). The steps were the lists, a few
prompts and resources, tool calls that work and calls that fail, 20 calls at once, and a method and a tool that
don't exist. Two of the servers have more tools in the newer style.

## How it's checked

Behind the guard, a small program wrote down every line that went to the server and every line that came
back. Those lines have to be the ones that the client sent and got, byte for byte, and the server's have
to be in the same order. Two things are left out: the guard's own questions to the server, and the calls that the
guard refused.

The client's lines can be in another order. The guard checks the list of tools before it lets a call
through, and a message that needs no check can overtake a call that waits for that.

What the client got was also compared with the runs without the guard, as in the last two columns. That's the
answers, and also the notices and questions that a server sends. Of 3,148, 3,043 were the same. 93 differed
between the runs without the guard too, for example because they have the time in them. The other 12 answers
differed only in a run with the guard, and in all of them the client got exactly what the server had sent.
[The run's log](https://github.com/devfrankduah/winnow/actions/runs/52688951438) shows both sides of each. The guard wasn't
the reason for any of them, as the next part shows.

## Why 12 answers differed

Nine were Playwright's and three were context7's. I used both servers again, many times, with four things in between that took
turns: nothing, the guard, a small program that only copies lines, and that program with a wait of 2 ms before each
line. **All of the differences turn up with nothing in between too.** For Playwright it's a matter of timing, inside
Playwright itself. For context7 it isn't timing.

- **Playwright's list of open tabs, 8 of the 12.** 20 calls are made at once, and Playwright adds the list to
  whichever answer it puts together first after a tab has changed. With nothing in between, that was the first call in 61 of 80
  sessions, the second in 12 and the third in 3. With the guard it was much the same, and so it was with the program that only
  copies lines.
- **Playwright's error in the page's console, 1.** The same call mentioned it in 4 of 80 sessions with nothing in
  between, and in 4 of 80 with the guard.
- **context7's extra library, 2.** Its search doesn't always find the same number of libraries. This one was there
  in 3 of 8 sessions with nothing in between and in 4 of 8 with the guard.
- **context7's message about higher limits, 1.** It comes in the fifth session on a new machine. The comparison's
  fifth session always had the guard, because the three without it went first. In
  [a run with nothing in between](https://github.com/devfrankduah/winnow/actions/runs/52777986915), on four new machines, it came in the
  fifth of six sessions each time.

| Playwright, in between | Style | 1st | 2nd | 3rd | another, several or none | p, against nothing |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| nothing | 2025-11-25 | 34 | 3 | 2 | 1 |  |
| the guard | 2025-11-25 | 28 | 10 | 1 | 1 | 0.095 |
| a relay | 2025-11-25 | 28 | 4 | 4 | 4 | 0.2 |
| a relay that waits 2 ms for each line | 2025-11-25 | 33 | 5 | 1 | 1 | 0.89 |
| nothing | 2026-07-28 | 27 | 9 | 1 | 3 |  |
| the guard | 2026-07-28 | 25 | 10 | 3 | 2 | 0.95 |
| a relay | 2026-07-28 | 29 | 6 | 4 | 1 | 0.79 |
| a relay that waits 2 ms for each line | 2026-07-28 | 34 | 5 | 1 | 0 | 0.12 |

| Sessions in which | nothing | the guard | a relay | a relay that waits 2 ms for each line |
| --- | ---: | ---: | ---: | ---: |
| Playwright's `document.title` call has the console's error, 2025-11-25 | 3 of 40 | 3 of 40 | 4 of 40 | 1 of 40 |
| Playwright's `document.title` call has the console's error, 2026-07-28 | 1 of 40 | 1 of 40 | 1 of 40 | 1 of 40 |
| context7 finds rust-numpy too | 3 of 8 | 4 of 8 | 3 of 8 | 1 of 8 |
| context7 says how to get higher limits | 0 of 8 | 0 of 8 | 0 of 8 | 1 of 8 |

p is the chance of a difference at least this large if what's in between made none. A small effect of the guard on which
call gets the list could still be there: with 40 sessions of each kind, a test like this notices a shift of 30 points
about three times in four. One thing I can't explain. In the comparison's handshake style, the second call got the list in all
three sessions without the guard, and here that was 3 of 40. The machine may matter: of the four new ones, one
had it in another call than the first in three of six sessions, and another in none.

[The log](https://github.com/devfrankduah/winnow/actions/runs/52771924995) has every session, and
[a workflow](../.github/workflows/guard-timing.yml) runs it again.

## What does change

- **A call to a tool that doesn't exist** is refused by the guard, in the guard's words. The server never sees it.
  That was the case in all 78 runs.
- **Tools can depend on each other.** With `create_entities` of the memory server not approved, its other tools
  work and find nothing, because nothing could be stored.

Nothing that the servers had started was still running at the end, with the guard or without it. I looked for programs that
have the run's mark in their environment, which a program normally gets from the one that starts it.

## What this doesn't show

- The client was a script. No real app was used here.
- I chose the steps. Playwright, Chrome DevTools and GitHub's server have too many tools to call each one, so
  they got a few calls each.
- GitHub's server had a made-up token, so nothing that needs an account was tried.
- The servers ran on the same machine as the test. One that wanted to could have changed the result.
- It says nothing about speed, cancelled calls or tools that change while they're used. [guard.md](guard.md) has the
  first, and the guard's own tests have the others.
- It ran on Linux only.

[A workflow](../.github/workflows/guard-compat.yml) runs it again. It downloads and starts other people's programs,
so use a machine that you can throw away.
