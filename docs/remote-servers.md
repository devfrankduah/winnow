# Servers at a web address

winnow's guard starts a server on your computer and sits between it and your client. Many servers can't be started that way: they
run somewhere else, and your client reaches them at a web address. This page is about those.

**It's new, and not in 0.1.0.** Until the next version is out, you get it from this repository, with `pip install .` in a copy of it. The guard
can stand in front of one such server, if the server wants no login or a fixed key. It can't do a login page (OAuth) yet.

## Turning it on

Your client starts winnow as it does for a server on your computer. After `--url` comes the address of the real one. Keep the old entry
somewhere: to turn the guard off again, you put it back.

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

Your client sets the variables under `env`, so the key goes where the dots are. `command` has to be the Python that winnow is installed in, with
its full path if it's in an environment of its own. Leave `--token-env` and `env` out if the server needs no key. The rest is [as it is for the
others](guard.md): the same pins, the same commands to read and approve a tool, and the same note in place of one that changed.

The first time, your client gets no tools at all. The guard's log, which most clients keep for each server, says where the list is saved and
has the two commands to read and approve it. [If you can't find the log](guard.md#if-you-cant-find-the-log), the list is enough. After you
approve, have the client connect again. `winnow.live` can't ask a server at a web address for its tools yet, and `winnow.guard_setup`
leaves such an entry alone, so you write it by hand.

## What winnow does

It talks to your client over stdin and stdout, and to one address over HTTPS, as
[MCP 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) and the versions 2025-11-25,
2025-06-18 and 2025-03-26 say. The oldest way, with two addresses (HTTP+SSE, from 2024), isn't covered.

- **Each message from your client is a POST of its own**, with a connection of its own. That costs each one the time of two more trips to
  the server and back.
- **Nothing that failed is sent again**, because a call could have done something the first time. So a request that fails gets an error, and
  your client decides what to do. That goes for a stream that an older server cuts off in the middle too, though some let a client come
  back for the rest. Only a redirect makes winnow send a message a second time.
- **Each message from the server goes through the same checks as a server's on your computer.** It can come as the whole answer, or
  as one of many in a stream. A list of tools is found by what's in it, wherever it comes from. An answer counts only on the connection of
  its own request, and is left out on any other.
- **Everything else goes on as it came.** Only line breaks between the parts of a message become spaces, because your client reads one
  message to a line.
- **News that the tools changed** comes on a stream. With a server of MCP 2026-07-28 your client asks for that stream itself. With an older
  one winnow opens it, and opens it again if it ends. Some older servers have none.
- **After anything went wrong, winnow asks for the whole list again before the next call goes on**: a connection that broke, a stream that
  ended, an answer that it couldn't use. The server could have said in between that a tool changed. If the list can't be read, no call
  goes on.
- **It looks again right before a call goes out.** Connecting takes a moment, and a redirect takes another. If news of a change comes in
  between, the call waits until winnow has asked for the list. If a redirect had begun by then, the server has had the call once, so your client
  gets an error.

An HTTP client has some duties that a program behind stdin doesn't have, so winnow does these for your client:

- It repeats the protocol's version, the method, and the name of the tool, prompt or resource in headers, and the parameters that the tool's
  definition marks with `x-mcp-header`. It reads the marks from the definition you approved. If a mark breaks the rules, winnow refuses calls to
  that tool. MCP wants a client to leave such a tool out of the list as well, and winnow doesn't.
- If your client cancels a request, winnow closes the connection for it. An older server gets the message about it too.
- It keeps the session that an older server starts, and ends it at the end. If the server ends it first, winnow says so in the log and ends too, as
  a program would. Your client can start it again.

## The key

- **It comes from a variable of yours, and from nowhere else.** `--token-env` takes the variable's name. If you put the key itself there, or a name
  that isn't set, you get an error that doesn't repeat it. A key can't have a space, a quotation mark or a backslash in it. Spaces and line
  breaks around it are left out.
- It's sent as `Authorization: Bearer ...`, to the address in your config and to no other.
- winnow never prints it, and never writes it to a file. If the server puts it in its list of tools, winnow refuses the list, because the list
  would be saved for you to read. It looks for the key as it is, and for the unseen letters that its log would spell out. One that a server wrote
  another way, in base64 for example, isn't noticed.
- An address can be a secret too, if it has a key in it. winnow prints only its first part, as in `https://mcp.example.com`. But the address is in
  your config, and in the list of running programs while winnow runs, where others on your computer can see it.

What the server sends to your client isn't searched. It knows the key, so it could put it in an answer.

## What it refuses

| What | Why |
| --- | --- |
| an address that isn't `https`, or has a name and password in it | the key and everything else could be read on the way |
| a certificate that isn't valid for that name | there's no way to turn this off. Python has to know who signed it. For a company's own certificates, `SSL_CERT_FILE` can name a file with them. On a Mac, Python from python.org knows nobody until you run the `Install Certificates.command` that comes with it |
| a redirect to another server, another port or `http` | your key was for the one you named. One to another path on the same server is followed, up to 3 times, if it's a 301, 302, 307 or 308. The message goes along each time |
| an answer that's compressed, though winnow asks for none | a few bytes could become gigabytes |
| a message over 10 MB, or an answer that's neither JSON nor a stream of events | |
| a session's name or a version with characters that don't belong in a header | |

It doesn't use a proxy, even if your system has one set.

| How long winnow waits | |
| --- | --- |
| to connect | 30 seconds. If the server has several addresses, 10 of them for each |
| for the whole list of tools that it asks for itself | 30 seconds |
| for the server to take a message that needs no answer | 30 seconds |
| for an answer to one of your client's requests, or the next thing in a stream | 10 minutes. A sign of life in a stream counts, and starts the time again |
| before it opens a stream again that ended | 1 second, and twice as long each time up to a minute |

A request that gets no answer, or one that winnow can't use, gets an error in winnow's own words. The reason is in the log, without any of the
server's text, and once if it's the same several times in a row.

## Tried on three public servers

On 2027-01-02 the guard stood in front of three servers that want no login, by Microsoft, Amazon and Cognition,
[on one of GitHub's machines](https://github.com/devfrankduah/winnow/actions/runs/53287424611). It asked them for their lists of tools and for
nothing else. No tool was called. The last three columns say what the client got:

| Server | Its tools | The version it agreed to | Nothing approved | All approved | One of them changed |
| --- | ---: | --- | --- | --- | --- |
| Microsoft Learn | 3 | 2025-11-25 | no tools | all, as they are | the note for that one, the others as they are |
| AWS Knowledge | 5 | 2025-03-26 | no tools | all, as they are | the note for that one, the others as they are |
| DeepWiki | 3 | 2025-11-25 | no tools | all, as they are | the note for that one, the others as they are |

The change in the last column wasn't the server's. I approved one tool with other words than it has. Every list was asked for in two ways, with the
handshake of older versions and the way 2026-07-28 does it, and both gave the same. `experiments/remote_servers.py` does this again.

My own test server runs on Linux, a Mac and Windows with each change to this, and does what these three don't: it breaks off, answers too late,
sends half a list or changes a tool while winnow connects.

## What gets past it

[Everything that gets past the guard](guard.md#what-gets-past-it) otherwise. Some of it matters more here:

- **A server at a web address changes for everyone when its owner likes**, and winnow sees only what it says about its tools. A tool that does
  something else under the same words isn't caught.
- **A change that nobody announces** is found when your client next asks for the list, or when something went wrong. Some servers have no
  stream for such news, and some clients never ask for it. Your client doesn't get the new words unchecked, but calls to the tool go on until
  then.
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

**For 74,946 of them, 67.6%, counting some in the last row too, a guard that only starts programs can't do anything.** One publisher can list
thousands: the most by one is 4,409. Counted by publisher, 50,378 of 69,458 (72.5%) list only such servers. An entry says that a server exists.
It says nothing about how many people use it.