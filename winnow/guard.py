"""
guard.py: start an MCP server for a client and pass their messages on, except tools that
nobody approved.

    python -m winnow.guard --pins pins --save listing.json -- npx -y some-server

A client starts this in place of the server. A tool that's new is left out of every list the
client gets, and one that changed since it was approved with winnow.pins has a note in its
place. Calls to those don't reach the server. Everything else goes on as it is, results too.
docs/guard.md says how, and what it can't catch. gate.py decides about each message. This runs
the server and moves the lines.

It starts the server without asking, since the client's config is what says yes to that.
"""

from __future__ import annotations

import contextlib
import os
import queue
import subprocess
import sys
import threading
import time

from . import pins, processes, shown
from .gate import MAX_LINE_BYTES, Gate
from .live import refuse_among_pins

# How long the server gets for each step of ending. The official SDKs give the guard 2
# seconds and then 2 more. One of them, when it only tries a server out, gives 1 in all.
GRACE_SECONDS, HURRIED_SECONDS = 1.5, 0.4


def _say(text, *commands):
    """A note in the log that the client keeps for this server. A command isn't wrapped,
    so that it can be copied."""
    lines = shown.wrapped("winnow guard: " + shown.visible(text))
    with contextlib.suppress(OSError):      # nobody has to read it
        print("\n".join([*lines, *("  " + command for command in commands)]), file=sys.stderr, flush=True)


class _Session:
    """One client and one server, for as long as both are there."""

    def __init__(self, process, outgoing, events, opts):
        self.process, self.outgoing, self.events = process, outgoing, events
        self.gate = Gate(opts.pins, opts.save, outgoing.put, _say)
        self.writing = threading.Lock()
        # Python's own sys.stdin would be locked by the thread that waits for the client,
        # and Python can't end while it is
        client = open(os.dup(sys.stdin.fileno()), "rb")
        self.from_server = self._start(self._read, "server", process.stdout, self._from_server)
        for work in (self._read, "client", client, self._from_client), (self._write,), (self._watch,):
            self._start(*work)

    def _start(self, work, *arguments):
        thread = threading.Thread(target=work, args=arguments, daemon=True)
        thread.start()
        return thread

    def _read(self, who, lines, handle):
        """Handle each line, and say so when that's over, whatever the reason."""
        ending = who, "winnow made a mistake"
        try:
            while line := lines.readline(MAX_LINE_BYTES + 1):
                if len(line) > MAX_LINE_BYTES:
                    ending = who, f"a line from the {who} is over {MAX_LINE_BYTES:,} bytes"
                    return
                handle(line)
            ending = who, None
        except OSError:
            ending = "client", None         # it doesn't read what it's sent
        finally:
            self.events.put(ending)

    def _from_client(self, line):
        self.gate.from_client(line)
        self.outgoing.join()        # so that a server that's slow to read slows the client down

    def _from_server(self, line):
        self._send(self.gate.from_server(line))

    def _send(self, lines):
        with self.writing:
            for line in lines:
                processes.write(sys.stdout.fileno(), line)

    def _write(self):
        """Send the server its lines. On its own, because a server that doesn't read makes
        this wait."""
        there = True
        while (line := self.outgoing.get()) is not None:
            try:
                if there:
                    processes.write(self.process.stdin.fileno(), line)
            except OSError:
                there = False       # it has ended, and reading its output says so
            self.outgoing.task_done()
        self.process.stdin.close()

    def _watch(self):
        with contextlib.suppress(OSError):  # the client has gone, and reading its input says so
            while True:
                time.sleep(1)
                self._send(self.gate.out_of_time())

    def wait(self):
        """Until the server ends, the client goes or winnow is told to end. Returns why, if
        something is wrong."""
        who, problem = None, None
        while who is None and not processes.ending.number:
            with contextlib.suppress(queue.Empty):
                event = self.events.get(timeout=0.5)    # Windows sees Ctrl-C only between waits
                if isinstance(event, tuple):            # a signal puts something else there
                    who, problem = event
        # a client that only pipes its messages in has gone before the guard has checked a call
        while who == "client" and self.gate.listing is not None and not processes.ending.number:
            time.sleep(0.02)
        return problem


def _run(opts) -> int:
    events, outgoing = queue.SimpleQueue(), queue.Queue()
    with processes.ending.held(events):
        process = processes.start(opts.command, log=None)
        session = None
        try:
            session = _Session(process, outgoing, events, opts)
            problem = session.wait()
        finally:
            grace = HURRIED_SECONDS if processes.ending.number else GRACE_SECONDS
            if sys.platform == "win32":     # where stop doesn't wait
                outgoing.put(None)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(grace)
            processes.stop(process, outgoing, grace)
            if session is not None:
                session.from_server.join(0.5)       # for what the server said last
    if problem:
        _say(f"stopped the server: {problem}")
        return 1
    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def _arguments(argv):
    parser = shown.Arguments(
        prog="python -m winnow.guard", allow_abbrev=False,
        description="Start an MCP server for a client, and hold back every tool that isn't approved.")
    parser.add_argument("command", nargs="+", help="the server's command, after --")
    parser.add_argument("--pins", required=True, help="the folder of pins that winnow.pins approve writes")
    parser.add_argument("--save", required=True, metavar="FILE",
                        help="where to put the server's list when something in it needs approval. "
                             "A hash of the list is added to the name")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    opts = _arguments(argv)
    processes.catch_endings()
    try:
        refuse_among_pins(opts.save, opts.pins)
        pins.load_pins(opts.pins)
        return _run(opts)
    except (OSError, ValueError, RecursionError) as e:
        _say(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
