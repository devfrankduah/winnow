# A guard between the client and the server

`winnow.pins` tells you that a tool changed when you run it. `winnow.guard` is there while
the server is being used: it starts a local server for your client, and a tool that's new,
or that changed since you approved it, can't be used until you approve it.

## Turning it on

Winnow can change your client's config for you. Install it first with `pip install winnow-mcp`, because the
client starts the guard from another folder. Then:

```bash
python -m winnow.guard_setup path/to/config.json --pins ~/pins
```

That shows the new entry of each server and changes nothing. It leaves out the values of variables, and
passwords in an argument like `TOKEN=abc`. If it looks right, run it again with `--write`. Winnow then puts a copy
of the file beside it, named `config.json.before-winnow`, and changes the command and arguments of
each server. Comments and everything else stay as they are. To go back, put the copy in the file's place.

- Name servers after the file to change only those.
- It reads the [configs of 11 clients](compat.md#which-config-files-the-live-check-reads). It doesn't write
  TOML, which Codex and Grok Build use. For those it shows the lines to put in yourself.
- A server at a web address is left alone, and so is one that's turned off or runs in the client's sandbox. For a web address,
  [you write the entry by hand](remote-servers.md#turning-it-on).
- It starts no server. To approve the tools before the guard is there, run
  `python -m winnow.live --config path/to/config.json --pins ~/pins --save ~/listings` first. It keeps each
  server's pins in the same folder.
- Close your client first. If it changes the file at the same moment, winnow writes nothing and says so.

I tried it in Claude Code 2.1.358 on 2026-12-30, in an empty project with winnow's own server. With nothing
approved, Claude Code got no tools. With three of the four approved it got those three, and a call to one of
them came back as usual.

I tried it in Codex CLI 0.180.0 on the same day, in an empty project. That was through its app server and without a
model. Codex's config is TOML, so I pasted in the lines that winnow shows. With nothing approved Codex got no tools, and
with three of four approved it got those three. When the server then changed one, Codex had winnow's note in its place, in the list
and as the answer to a call. One thing went differently: at its normal settings the app server didn't keep the guard's log, which
has the commands for approving a tool. [You can do without the log](#if-you-cant-find-the-log).

This is what an entry looks like afterwards, and you can write it by hand too:

```json
{
  "mcpServers": {
    "files": {
      "command": "python3",
      "args": ["-P", "-m", "winnow.guard", "--pins", "/home/me/pins/files", "--save", "/home/me/pins/files.json",
               "--", "npx", "-y", "some-server@1.2.3"]
    }
  }
}
```

`python -m winnow.guard_demo` shows it at work on a small server that changes its tool in the
middle of a session.

Keep the `-P`. A client can start its servers in the project you have open. Without it, Python would
run a file called `queue.py` from there in place of its own module.

What follows `--` is the server's own command. It gets the same environment and folder as
before, and its log goes where it went before.

With no pins yet, every tool is held back. The guard saves the server's whole list and puts the
two commands to run in the client's log for that server: `winnow.pins check`, which shows you
each definition, and `winnow.pins approve`, which shows them too and asks you to type `approve`. It has to be
you, in a terminal: an agent that only runs the command gets an error. (Some agents
[can have a terminal too](threat-model.md#what-gets-past-it).) After you approve, have the client connect again, so
that it asks for the list.

The file is `files-` and a hash of the list, for `--save files.json`. If the server changes a tool
while you read, the new list gets another name and the first file is removed. So `approve`
approves the list that `check` showed you, or nothing.

### If you can't find the log

Some clients don't keep it. The saved list is enough. It's beside the server's folder of pins, so for the entry above,
look in `/home/me/pins` for a file whose name starts with `files-`. Then run this in a terminal, with the real name of the file:

```text
python -P -m winnow.pins check /home/me/pins/files-HASH.json --pins /home/me/pins/files
python -P -m winnow.pins approve /home/me/pins/files-HASH.json --pins /home/me/pins/files
```

## What it checks and what it doesn't

The guard judges tool definitions and nothing else.

| Message | What happens |
| ------- | ------------ |
| a list of tools, from the server | A tool goes on only if its definition has the hash you approved. If all of them do, the line goes on byte for byte. A tool that changed gets [a note](#what-your-agent-is-told) in its place. A new one is left out. |
| `notifications/tools/list_changed` | It goes on. Once the client has asked for tools or called one, the guard also asks the server for the whole list itself, and calls wait until it has checked that. |
| `tools/call`, from the client | It goes on if the tool was in the last list the guard asked for, with the definition you approved. Otherwise the guard asks again. If that doesn't help, the call is refused, or gets the note if the tool changed. |
| anything else, in either direction | It goes on byte for byte, apart from the three cases below. |

Three things don't go on exactly as they came. A batch, which one version of MCP had, becomes a
line for each message in it. A carriage return inside a line becomes a space, because a client
could end the line there. And if a client cancels a call that still waits for the guard's check,
the server hears of neither.

In [a test with 13 well-known servers](guard-compat.md) the guard changed none of their messages.

A tool's result is in the table's last row. What a page or a file tells your agent is a different
problem, and [loupe](https://github.com/devfrankduah/loupe) works on that one, for web pages.
The guard doesn't judge what a result says, so it can't tell you that one is safe.

## What your agent is told

A tool that changed keeps its name in the list, and the guard's own words take the place of everything
else about it:

> winnow is holding this tool back. It changed after the user approved it, and it can't be used until the
> user approves it again. If you need it, tell the user that, and don't guess what it would have said. This
> server's log says how to approve it.

A call to it gets the same words, as an error of the tool. MCP says that clients should show a model
those errors, and leaves it open for the protocol's own. Nothing in the note comes from the changed tool. Its
name is the one you approved.

In [a test](https://github.com/devfrankduah/winnow/pull/68) with a small model, a tool was held back in the middle of
400 chats. The agent then said each time that something was missing, and in 375 chats that the tool was held back or had
to be approved. With the guard as it was before the note, 80 of 400 answers gave another fact and mentioned nothing,
and 59 of those were wrong.

A new tool isn't mentioned to the agent at all, because even its name is the server's own text. The guard's log
has it.

## When something goes wrong

It never lets a definition through because it couldn't check it.

- **A list it can't read in only one way**, because it gives a key twice, spells `tools`
  as `Tools`, has two tools with one name or a number that Python can't keep: the client
  gets an error in its place.
- **A line that isn't a JSON-RPC message**, is cut off, isn't UTF-8, or gives `id`, `method`
  or `result` twice: it's left out, since the client could read it differently. So is one that
  Python can't read, with a number of over 4,300 digits or many thousands of brackets inside each
  other. If it was an answer, the client goes on waiting for that.
- **A list that never comes**: after 30 seconds the calls that wait for it are refused. So
  they are if the list comes to over 10 MB or its pages go round in a circle.
- **Pins it can't read**: it doesn't start. If they break later, all tools are held back.
- **A line over 10 MB**: the guard stops the server and ends.
- **A list that would take over 50 MB once it's saved**, which a small one does if it's nested deeply: it isn't
  saved, and the log says so. What's approved already still works.
- **The client goes away, or the guard is told to end**: it closes the server's input, tells
  the server to end after 1.5 seconds and kills it after 1.5 more, along with the processes
  it started. The official SDKs give a server 2 seconds for each, so the guard is done in time.
  When a signal told it to end, each step takes 0.4 seconds. On Windows there's no step in
  between: it kills them after the first.
  If a client goes while a call waits for the list of tools, the guard waits for that first, for
  up to 30 seconds. A signal to end cuts that short, and the SDKs send one.
- **A program that the server cut loose on purpose**, as a daemon is, can't be told from any
  other on the computer. It keeps running. On Windows it's stopped too, unless the server started it in a
  way that leaves it out of the server's [job](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects).

A call that the guard doesn't pass on gets an error in the guard's words. Text from the server isn't in it.

## If the guard itself is killed

On Windows, the server and everything in its job end with the guard. The rest of this section is about a Mac
and Linux.

`kill -9`, "Force Quit" and a computer that runs out of memory end the guard at once, before it can
stop anything. The server's input closes then, and most servers end because of that: all 13 in
[this comparison](guard-compat.md) do. Two kinds of program stay: a server that doesn't end when its input
closes, and one that the server had started, such as a browser. A new guard doesn't find them again. It starts a new server.

To find them on a Mac or on Linux, look for a word from the server's command:

```text
ps -Ao pid,ppid,command | grep some-server
```

The first number is the program's own, and the second is that of the program that started it. If the second is 1,
the one that started it is gone, so it's left over. (Some Linux desktops have the number of `systemd --user` there
instead.) A server that's in use has the number of its guard there. For a browser that a server started, look for the
browser's name. Yours can have a 1 there too, so read the whole line before you stop one. One that you
can't see on your screen often has `--headless` in it.

```text
kill 12345
```

Give it a few seconds, and use `kill -9 12345` if it's still there. Then look again: what it had started can be
left over in turn.

## The delay

Measured on 2026-12-27 on a MacBook Pro with an Apple M5 and 16 GB of memory, macOS 27.3.1
and Python 3.13.9, with other programs running:

| What the client asks for | Without the guard, p50 | With it, p50 | Delay, p50 | Delay, p95 | The guard's memory |
| ------------------------ | ---------------------: | -----------: | ---------: | ---------: | -----------------: |
| a call with a 1 KB result | 0.01 ms | 0.04 ms | 0.03 ms | 0.06 ms | 28 MB |
| a call with a 100 KB result | 0.17 ms | 0.37 ms | 0.20 ms | 0.27 ms | 35 MB |
| a call with a 5 MB result | 9.46 ms | 17.61 ms | 8.57 ms | 23.27 ms | 233 MB |
| the list of 20 approved tools | 0.05 ms | 0.99 ms | 0.94 ms | 1.89 ms | 29 MB |
| the list of 200 approved tools | 0.46 ms | 10.00 ms | 9.54 ms | 17.71 ms | 36 MB |
| a first call, from starting it | 49 ms | 123 ms | 72 ms | | |

Each number is the middle of three runs, so a delay can differ from the two columns before it. In
those runs the delay of a small call was 0.02 to 0.05 ms and that of starting 46 to 73 ms.

The server in this test answers at once, so what's left is the guard. p50 is the time half of
the requests stayed within, and p95 the time 95% did. A list takes longer because every pin
is read again, so that an approval counts from the next list on. The memory for 5 MB results
went from 120 to 300 MB between runs, and 200 of them took no more than 5 did.

`python experiments/guard_delay.py` measures it again.

## A long session

On 2026-12-30 one client used a server through the guard for 2 hours without a break, on a machine of
GitHub's. It sent 13,032,528 requests: calls with small and large results, ten at once, lists, calls that it
cancelled, and lines that weren't messages. 174,226 times a tool changed, and was then approved or changed
back. Every answer was the right one.

| Quarter of the session | First | Second | Third | Last |
| --- | ---: | ---: | ---: | ---: |
| The guard's memory, median | 26.2 MB | 26.2 MB | 26.2 MB | 26.2 MB |

I looked once a second, and the most I saw was under 41 MB. A 5 MB result can take more than that for a
moment, as the table above shows.

Then came 300 short sessions, with a server that starts a program of its own. Afterwards I looked for anything of
theirs that was still running:

| How a short session ended | Sessions | With something left running |
| --- | ---: | ---: |
| the client closes the connection | 50 | 0 |
| the client goes away during a call | 50 | 0 |
| SIGTERM to the guard | 50 | 0 |
| SIGINT to the guard | 50 | 0 |
| the server ends by itself | 50 | 0 |
| SIGKILL to the guard | 50 | 50 |

Nothing can clean up after itself when it's killed with `SIGKILL`. The server's input closes, so the server
ended, but the program that it had started went on. [Here's how to find and stop one](#if-the-guard-itself-is-killed).

`python experiments/guard_soak.py run 120` does it again, on Linux.

## What gets past it

- **A tool that does something else under the same definition.** Only what a tool says about
  itself is compared. A call that has gone on can't be taken back either.
- **A tool that was bad when you approved it.** The guard compares, and doesn't judge.
- **A change that nobody announces** is found when the client next asks for the list, or at a
  call that isn't allowed. The client never gets the new definition, but until then calls to
  that tool still go through.
- **Other text from the server**: its instructions, prompts, resources, and a request that has
  the client's model use tools.
- **A server that is itself malware.** It runs on your computer as you do, so it could change the
  pins, and it wouldn't need to. The guard is for what a server says: a tool whose text comes from
  a service somewhere else, or that has new words after an upgrade.
- **A faked note.** The server writes to the same log, so it can print a command that looks like
  the guard's and approves a file of its own. The guard's own commands have your `--save` and
  `--pins` paths in them. Run `check` on a file before you approve it.
- **Someone who can write to the pins folder**, which goes for an agent that has a shell. The note tells it that the
  log says how to approve the tool, and in the test above 15 of 400 answers offered to see to the approval. Running the
  command from the log gets it nowhere, because `approve` asks at a terminal. It can still edit the pin, or
  open a terminal of its own and type the answer there. Keep the folder where your agent can't write.
- **A server that wants you to log in on a web page.** The guard is for servers on this computer that
  talk over stdin and stdout, and for [those at a web address](remote-servers.md) that want no login or a fixed key.

`winnow.live --config` starts what the config says. If that's the guard, it sees what your
client sees: the note for a tool that changed, and nothing of a new one.
