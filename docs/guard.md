# A guard between the client and the server

`winnow.pins` tells you that a tool changed when you run it. `winnow.guard` is there while
the server is being used: it starts a local server for your client, and a tool that's new,
or that changed since you approved it, stays out of the client's reach until you approve it.

```json
{
  "mcpServers": {
    "files": {
      "command": "python3",
      "args": ["-m", "winnow.guard", "--pins", "/home/me/pins/files", "--save", "/home/me/pins/files.json",
               "--", "npx", "-y", "some-server@1.2.3"]
    }
  }
}
```

What follows `--` is the server's own command. It gets the same environment and folder as
before, and its log goes where it went before.

With no pins yet, every tool is held back. The guard writes the server's whole list to the
`--save` file and puts the two commands to run in the client's log for that server:
`winnow.pins check`, which shows you each definition, and `winnow.pins approve`. After you
approve, have the client connect again, so that it asks for the list.

## What it checks and what it doesn't

The guard reads tool definitions and nothing else.

| Message | What happens |
| ------- | ------------ |
| a list of tools, from the server | A tool goes on only if its definition has the hash you approved. If all of them do, the line goes on byte for byte. |
| `notifications/tools/list_changed` | It goes on. The guard asks the server for the whole list itself, and calls wait until it has checked that. |
| `tools/call`, from the client | It goes on if the tool was in the last list the guard asked for, with the definition you approved. Otherwise the guard asks again, and refuses the call if that doesn't help. |
| anything else, in either direction | It goes on byte for byte. |

A tool's result is in that last row. What a page or a file tells your agent is a different
problem, and [loupe](https://github.com/devfrankduah/loupe) works on that one, for web pages.
The guard doesn't read results, so it can't tell you that one is safe.

## When something goes wrong

It never lets a definition through because it couldn't check it.

- **A list it can't read in only one way**, because it gives a key twice, spells `tools`
  as `Tools`, has two tools with one name or a number that Python can't keep: the client
  gets an error in its place.
- **A line that isn't a JSON-RPC message**, is cut off, isn't UTF-8, or gives `id`, `method`
  or `result` twice: it's left out, since the client could read it differently.
- **A list that never comes**: after 30 seconds the calls that wait for it are refused. So
  they are if the list comes to over 10 MB or its pages go round in a circle.
- **Pins it can't read**: it doesn't start. If they break later, all tools are held back.
- **A line over 10 MB**: the guard stops the server and ends.
- **The client goes away, or the guard is told to end**: it closes the server's input, tells
  the server to end after 1.5 seconds and kills it after 1.5 more, along with every process
  it started. The official SDKs give a server 2 seconds for each, so the guard is done in time.

A refused call gets an error in the guard's words. Text from the server isn't in it.

## What gets past it

- **A tool that does something else under the same definition.** Only what a tool says about
  itself is compared. A call that has gone on can't be taken back either.
- **A tool that was bad when you approved it.** The guard compares, and doesn't judge.
- **A change that nobody announces** is found when the client next asks for the list, or at a
  call that isn't allowed. The client never gets the new definition, but until then calls to
  that tool still go through.
- **Other text from the server**: its instructions, prompts, resources, and a request that has
  the client's model use tools.
- **Someone who can write to the pins folder**, which goes for an agent that has a shell. Keep
  the folder where your agent can't write.
- **A server that isn't started by its client.** The guard is for servers on this computer that
  talk over stdin and stdout.

`winnow.live --config` starts what the config says. If that's the guard, it sees what your
client sees, without the tools that are held back.
