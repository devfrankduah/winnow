# Servers at a web address: a design, not built

winnow's guard covers servers that run on your computer. This page says how many servers that leaves out, what you can do today, and
what covering the rest would take. **None of the design is built.**

## How many there are

The [public MCP registry](https://registry.modelcontextprotocol.io) lists servers that their authors registered. I counted the
110,831 active ones on 2026-12-30 (`experiments/registry_count.py`):

| How a server can be reached | Servers | Share |
| --- | ---: | ---: |
| only at a web address | 74,510 | 67.2% |
| only as a program that your client starts | 28,152 | 25.4% |
| both ways | 6,506 | 5.9% |
| any other mix, or it isn't said | 1,663 | 1.5% |

**For 74,946 of them, 67.6%, there's no way to run it that the guard could cover.** One publisher can list thousands: the most by one is
4,409. Counted by publisher, 50,378 of 69,458 (72.5%) list only such servers. An entry says that a server exists. It says nothing about how
many people use it.

## What you can do today

Put a bridge behind the guard. That's a program on your computer that your client can start and that passes the messages on to a web address:

```text
python3 -P -m winnow.guard --pins /home/me/pins/remote --save /home/me/pins/remote.json -- npx -y mcp-remote@0.18.4 https://mcp.example.com/mcp
```

I tried that with [mcp-remote](https://github.com/punkpeye/mcp-remote) 0.18.4 and a small server of my own over HTTP,
[on one of GitHub's machines](https://github.com/devfrankduah/winnow/actions/runs/52880217897). With nothing approved the client
got no tools. With one of two approved it got that one, and a call came back. When the server changed it, the client got winnow's note and never
the new text. Nothing was left running. The server had no login, so I don't know how it goes with one.

The bridge sees everything, and your login if there is one. It has had
[three security advisories](https://github.com/advisories?query=mcp-remote), one of them critical, so give it a fixed version and keep up with its
updates.

An app that connects from its maker's own computers, as web apps do, can't be covered this way, or by the design below.

## The design

Your client would start winnow as it does now, and winnow would talk to the address in place of a program.

1. **The decisions stay as they are.** `winnow/gate.py` takes one message at a time and doesn't know where it came from.
2. **A new part sends the messages.** Each one is a POST. The answer is one message or a stream of them, and each message in a stream goes to the
   gate by itself. [MCP 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) has no
   sessions any more. Older servers do, and send news of a changed list on a second stream.
3. **No login at first.** A server that wants a fixed key gets it from a variable that the config names. One with a login page (OAuth) stays with a
   bridge.
4. **Narrow by default.** Only `https`, no redirect to another host, and the guard's limits of today: 10 MB and 30 seconds.
5. `winnow.guard_setup` would write the entry, as it does for the others.

I also thought about a web address on your own computer that passes everything on. Your client could then stay as it is. But someone has to start it
before the client, any program on the computer could talk to it, and a login that's meant for the server's address doesn't fit another one.

## The risks

- **Keys.** winnow holds none today. It would then be a place to steal them from, and mcp-remote's advisories show how that goes wrong: all
  three are about the login or its key.
- **winnow goes online.** Now it opens no connection at all, and that's easy to check. Afterwards it would have to be right about
  certificates, proxies and redirects.
- **More questions.** A server on your computer changes when you update it. One at a web address changes for everyone when its owner likes. So the
  guard would be worth more there, and it would ask you more often. Someone who's asked too often says yes to everything.
- **The app's own part goes.** Many apps have a login and settings for servers at a web address. Behind winnow, the app sees a program.

## What should come first

I'd build none of it before 0.1.0, and then only if people ask for it. Before that, one thing needs measuring: how often do the tools
of such servers change? A list from a few servers that need no login, once a day for a month, would tell. If it's every week, the
questions are the problem to solve, and not HTTP.
