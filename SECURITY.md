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
- a tool, a model or its server that makes `--second-opinion` hide or change any other line of the
  report, show words of theirs, or send a tool's text to an address the user didn't give
- a definition in the listing you check that differs from the approved one and still
  passes `winnow.pins check`
- a tool whose text can pass for winnow's own words in what `check` prints, or
  whose name makes `approve` write outside the folder

## What doesn't

- **An injection the scanner misses.** It misses most of them: 470 of the 485
  poisoned tools in [docs/evaluation.md](docs/evaluation.md). A clean scan was
  never a promise. An ordinary issue is the right place for these.
- **A model that `--second-opinion` asks and that gets it wrong.** It can miss an attack or be
  talked out of a warning, and [docs/second-opinion.md](docs/second-opinion.md) says so.
- **A tool that was bad when you approved it, or that changed after your last check.**
  `winnow.pins` compares a listing you saved with what you approved, when you run it. It
  doesn't watch a running server.
- **The poisoned tools behind `--poisoned-tools-fixture`.** They're meant to be
  there, and they only ask for a harmless phrase.
- **Another program on your computer** that changes files while winnow reads
  them. It could read them itself.
