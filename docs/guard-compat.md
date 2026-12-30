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
differed only in a run with the guard, and in all of them the client got exactly what the server had sent:

- **Playwright, 9.** It adds a list of open tabs to one of the calls that are made at once, and that can be the first, the second or
  the third. That's 8 of them. The other one also mentions an error in the page's console.
- **context7, 3.** Its search found one more library in two runs, and once it told the user how to get higher limits.

The guard could still have a hand in the first kind. It takes a moment for each message, and which of 20 calls
gets the list is a matter of moments. In the handshake style it was the second call in the three runs without the guard, and
the first in the three with it. In an earlier run it was the first without the guard, and the second in one of the three with it.

[The run's log](https://github.com/devfrankduah/winnow/actions/runs/52688951438) shows both sides of each.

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
