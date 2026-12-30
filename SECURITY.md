# Security

## Reporting a problem

Use **Report a vulnerability** on this repository's
[Security tab](https://github.com/devfrankduah/winnow/security). It's private.
If the button isn't there, open an issue that says you've found a security
problem and nothing about what it is, and I'll arrange a private way to send
the details.

Only the newest commit on `main` gets fixes. There are no releases yet.

## What counts

winnow runs on your computer and reads files and text that other people wrote.
These would be vulnerabilities:

- a tool call that reads a file outside `--root`, or any file without `--root`
- a message or a file that stops the server, or keeps it busy past the 30-second
  limit (Windows has no such limit)
- a file that makes winnow run code, open a network connection or write to disk
- a definition in the listing you check that differs from the approved one and still
  passes `winnow.pins check`
- a tool whose text can pass for winnow's own words in what `check` prints, or
  whose name makes `approve` write outside the folder
- a way to make `winnow.pins approve` record a tool when nobody typed the answer at its
  terminal

## What doesn't

- **An injection the scanner misses.** It misses most of them: 470 of the 485
  poisoned tools in [docs/evaluation.md](docs/evaluation.md). A clean scan was
  never a promise. An ordinary issue is the right place for these.
- **A tool that was bad when you approved it, or that changed after your last check.**
  `winnow.pins` compares a listing you saved with what you approved, when you run it. It
  doesn't watch a running server.
- **An agent with full access to your shell, running as you.** It can approve a tool by
  itself. `winnow.pins approve` wants an answer typed at a terminal, which stops an agent
  that only runs the command from the guard's log. One that sets out to get around it can
  edit the file in the pins folder, or open a terminal of its own and type the answer
  there. I tried both, and both work. winnow can't prevent that, because the agent can do
  whatever you can. Keep the pins where your agent can't write.
- **The poisoned tools behind `--poisoned-tools-fixture`.** They're meant to be
  there, and they only ask for a harmless phrase.
- **Another program on your computer** that changes files while winnow reads
  them. It could read them itself.
