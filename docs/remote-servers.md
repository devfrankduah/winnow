# Servers at a web address

winnow's guard starts a server on your computer and sits between it and your client. Many servers can't be started that way: they
run somewhere else, and your client reaches them at a web address. This page is about those.

**It's new, and not in 0.1.0.** The guard can stand in front of one such server, if the server wants no login or a fixed key.
It can't do a login page (OAuth) yet.

## Turning it on

Your client starts winnow as it does for a server on your computer. Where the server's command was, the config has its address:

```json
{
  "mcpServers": {
    "docs": {
      "command": "python3",
      "args": ["-P", "-m", "winnow.guard", "--pins", "/home/me/pins/docs", "--save", "/home/me/pins/docs.json",
               "--url", "https://mcp.example.com/mcp", "--token-env", "DOCS_TOKEN"],
      "env": {"DOCS_TOKEN": "..."}
    }
  }
}
```

Leave `--token-env` and `env` out if the server needs no key. The rest is [as it is for the others](guard.md): the same pins, the same
commands to read and approve a tool, and the same note in place of one that changed.

`winnow.guard_setup` doesn't write such an entry yet. It leaves servers at a web address alone.

## What winnow does

It talks to your client over stdin and stdout, and to one address over HTTPS, as
[MCP 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) and the three versions before
it say. The oldest way, with two addresses (HTTP+SSE, from 2024), isn't covered.

- **Each message from your client is a POST of its own**, with a connection of its own. Nothing is ever sent twice, because a call
  could have done something the first time. So a request that fails gets an error, and your client decides what to do.
- **Each message from the server goes through the same checks as a server's on your computer.** It can come as the whole answer, or
  as one of many in a stream. A list of tools is found by what's in it, wherever it comes from.
- **Everything else goes on as it came.** Only line breaks between the parts of a message become spaces, because your client reads one
  message to a line.
- **News that the tools changed** comes on a stream. With a server of MCP 2026-07-28 your client asks for that stream itself. With an older
  one winnow opens it, and opens it again if it ends.
- **After anything went wrong, winnow asks for the whole list again before the next call goes on**: a connection that broke, a stream that
  ended, an answer that it couldn't use. The server could have said in between that a tool changed. If the list can't be read, no call
  goes on.

An HTTP client has some duties that a program behind stdin doesn't have, so winnow does these for your client:

- It repeats the protocol's version, the method, and the tool's name in headers, and the parameters that the tool's definition marks with
  `x-mcp-header`. It reads the marks from the definition you approved. If a mark breaks the rules, winnow refuses calls to that tool.
- If your client cancels a request, winnow closes the connection for it. Older servers get the message about it instead.
- It keeps the session that an older server starts, and ends it at the end. If the server ends it first, winnow says so in the log and ends
  too, as a program would. Your client can start it again.

## The key

- **It comes from a variable of yours, and from nowhere else.** `--token-env` takes the variable's name. A value there, or a name that isn't
  set, is an error that doesn't repeat what you gave.
- It's sent as `Authorization: Bearer ...`, to the address in your config and to no other.
- winnow never prints it, and never writes it to a file. If the server puts it in its list of tools, winnow refuses the list, because the list
  would be saved for you to read.
- An address can be a secret too, if it has a key in it. winnow prints only the server's name. But the address is in your config, and other
  programs on your computer can see it while winnow runs.

What the server sends to your client isn't searched. It knows the key, so it could put it in an answer.

## What it refuses

| What | Why |
| --- | --- |
| an address that isn't `https`, or has a name and password in it | the key and everything else could be read on the way |
| a certificate that isn't valid for that name | there's no way to turn this off. A company's own certificates count if Python knows them, for example through `SSL_CERT_FILE` |
| a redirect to another server, another port or `http` | your key was for the one you named. One to another path on the same server is followed, up to 3 times |
| an answer that's compressed, though winnow asks for none | a few bytes could become gigabytes |
| a message over 10 MB, or an answer that's neither JSON nor a stream of events | |
| a session's name or a version with characters that don't belong in a header | |

It doesn't use a proxy, even if your system has one set.

| How long winnow waits | |
| --- | --- |
| to connect | 30 seconds |
| for the whole list of tools that it asks for itself | 30 seconds |
| for the server to take a message that needs no answer | 30 seconds |
| for an answer to one of your client's requests, or the next thing in a stream | 10 minutes. A sign of life in a stream counts, and starts the time again |
| before it opens a stream again that ended | 1 second, and twice as long each time up to a minute |

A request that gets no answer, or one that winnow can't use, gets an error in winnow's own words. The reason is in the log, without any of the
server's text.

## What gets past it

[Everything that gets past the guard](guard.md#what-gets-past-it) otherwise. Some of it matters more here:

- **A server at a web address changes for everyone when its owner likes**, and winnow sees only what it says about its tools. A tool that does
  something else under the same words isn't caught.
- **A change that nobody announces** is found when your client next asks for the list, or when something went wrong. Some servers have no
  stream for such news. Your client never gets the new words unchecked, but calls to the tool go on until then.
- **Your client sees a program.** What it offers for servers at a web address, such as a login, isn't there.

## If the server has a login page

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

An app that connects from its maker's own computers, as web apps do, can't be covered at all.

## The risks of this

- **Keys.** winnow held none before. mcp-remote's advisories show how that goes wrong: all three are about the login or its key. That's why
  there's no login page here, and no file with keys in it.
- **winnow goes online.** Without `--url` it still opens no connection at all, and doesn't load the code that could.
- **More questions.** A server on your computer changes when you update it. This kind can change any day, and someone who's asked too often says
  yes to everything. How often the tools of such servers change isn't measured yet.

I also thought about a web address on your own computer that passes everything on. Your client could then stay as it is. But someone has to
start it before the client, any program on the computer could talk to it, and a login that's meant for the server's address doesn't fit another
one.

## How many there are

The [public MCP registry](https://registry.modelcontextprotocol.io) lists servers that their authors registered. I counted the
110,831 active ones on 2026-12-30 (`experiments/registry_count.py`):

| How a server can be reached | Servers | Share |
| --- | ---: | ---: |
| only at a web address | 74,510 | 67.2% |
| only as a program that your client starts | 28,152 | 25.4% |
| both ways | 6,506 | 5.9% |
| any other mix, or it isn't said | 1,663 | 1.5% |

**For 74,946 of them, 67.6%, a guard that only starts programs can't do anything.** One publisher can list thousands: the most by one is
4,409. Counted by publisher, 50,378 of 69,458 (72.5%) list only such servers. An entry says that a server exists. It says nothing about how
many people use it.
