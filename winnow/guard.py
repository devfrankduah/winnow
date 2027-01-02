"""
guard.py: start an MCP server for a client and pass their messages on, except tools that
nobody approved.

    python -m winnow.guard --pins pins --save listing.json -- npx -y some-server
    python -m winnow.guard --pins pins --save listing.json --url https://mcp.example.com/mcp

A client starts this in place of the server. A tool that's new is left out of every list the
client gets, and one that changed since it was approved with winnow.pins has a note in its
place. Calls to those don't reach the server. Everything else goes on as it is, results too.
docs/guard.md says how, and what it can't catch. gate.py decides about each message. This runs
the server and moves the lines. With --url the server is at a web address, and remote.py reaches
it. docs/remote-servers.md is about that.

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
from typing import NoReturn

from . import pins, processes, shown
from .gate import MAX_LINE_BYTES, Gate
from .live import refuse_among_pins

# How long the server gets for each step of ending. The official SDKs give the guard 2
# seconds and then 2 more. One of them, when it only tries a server out, gives 1 in all.
GRACE_SECONDS, HURRIED_SECONDS = 1.5, 0.4
LAST_SECONDS, GOODBYE_SECONDS = 1.1, 0.6        # the same for a server at a web address


def _say(text, *commands):
    """A note in the log that the client keeps for this server. A command isn't wrapped,
    so that it can be copied."""
    lines = shown.wrapped("winnow guard: " + shown.visible(text))
    with contextlib.suppress(OSError):      # nobody has to read it
        print("\n".join([*lines, *("  " + command for command in commands)]), file=sys.stderr, flush=True)


class _Session:
    """One client and one server, for as long as both are there."""

    def __init__(self, outgoing, events, opts, secret=None):
        self.outgoing, self.events = outgoing, events
        self.gate = Gate(opts.pins, opts.save, outgoing.put, _say, secret=secret)
        self.writing = threading.Lock()

    def begin(self, send, hang_up, *watched):
        """send gives the server one line. hang_up is for when there won't be any more. The watched
        are called about once a second, each on its own, because a client that doesn't read makes the
        guard's own one wait."""
        # Python's own sys.stdin would be locked by the thread that waits for the client,
        # and Python can't end while it is
        client = open(os.dup(sys.stdin.fileno()), "rb")
        for work in [(self.read, "client", client, self._from_client), (self._write, send, hang_up),
                     *((self._watch, each) for each in (self._give_up_in_time, *watched))]:
            self.start(*work)

    def start(self, work, *arguments):
        thread = threading.Thread(target=work, args=arguments, daemon=True)
        thread.start()
        return thread

    def read(self, who, lines, handle):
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

    def from_server(self, line):
        self.send(self.gate.from_server(line))

    def send(self, lines):
        if not lines:           # or this would wait for a client that doesn't read, with nothing to say
            return
        with self.writing:
            for line in lines:
                processes.write(sys.stdout.fileno(), line)

    def _write(self, send, hang_up):
        """Send the server its lines. On its own, because a server that doesn't read makes
        this wait."""
        there = True
        while (line := self.outgoing.get()) is not None:
            try:
                if there:
                    send(line)
            except OSError:
                there = False       # it has ended, and reading its output says so
            self.outgoing.task_done()
        hang_up()

    def _give_up_in_time(self):
        self.send(self.gate.out_of_time())

    def _watch(self, each):
        with contextlib.suppress(OSError):  # the client has gone, and reading its input says so
            while True:
                time.sleep(1)
                each()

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
        reading = None
        try:
            session = _Session(outgoing, events, opts)
            reading = session.start(session.read, "server", process.stdout, session.from_server)
            session.begin(lambda line: processes.write(process.stdin.fileno(), line), process.stdin.close)
            problem = session.wait()
        finally:
            grace = HURRIED_SECONDS if processes.ending.number else GRACE_SECONDS
            if sys.platform == "win32":     # where stop doesn't wait
                outgoing.put(None)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(grace)
            processes.stop(process, outgoing, grace)
            if reading is not None:
                reading.join(0.5)       # for what the server said last
    if problem:
        _say(f"stopped the server: {problem}")
        return 1
    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def _run_at_an_address(opts) -> NoReturn:
    from . import remote        # only here, so that winnow can't open a connection without --url
    address, key = remote.Address(opts.url), remote.token(opts.token_env) if opts.token_env is not None else None
    events, outgoing = queue.SimpleQueue(), queue.Queue()

    def to_client(send):
        def passed_on(what):
            with contextlib.suppress(OSError):      # the client has gone, and reading its input says so
                send(what)
        return passed_on

    with processes.ending.held(events):
        session = _Session(outgoing, events, opts, key)
        server = remote.Server(address, key, session.gate, to_client(session.from_server), to_client(session.send),
                               lambda reason: events.put(("server", reason)), _say)
        session.begin(server.send, lambda: None, server.out_of_time)
        try:
            problem = session.wait()
        finally:
            hurried = bool(processes.ending.number)
            server.finish(lambda: outgoing.unfinished_tasks, *((HURRIED_SECONDS,) * 2 if hurried else (LAST_SECONDS, GOODBYE_SECONDS)))
    if problem:
        _say(f"ended: {problem}")
    # no return, because some threads are still there, and Python aborts if one of them is writing to the log
    os._exit(1 if problem else 0)


def _arguments(argv):
    parser = shown.Arguments(
        prog="python -m winnow.guard", allow_abbrev=False,
        description="Start an MCP server for a client, and hold back every tool that isn't approved.")
    parser.add_argument("command", nargs="*", help="the server's command, after --")
    parser.add_argument("--url", help="in place of a command: the https address of a server somewhere else")
    parser.add_argument("--token-env", metavar="NAME", help="the variable that has the key for that server")
    parser.add_argument("--pins", required=True, help="the folder of pins that winnow.pins approve writes")
    parser.add_argument("--save", required=True, metavar="FILE",
                        help="where to put the server's list when something in it needs approval. "
                             "A hash of the list is added to the name")
    opts, unknown = parser.parse_known_args(argv)
    if unknown:         # not repeated, since it could be a key
        parser.error("there's an argument that winnow doesn't know. A server's own arguments go after --")
    if bool(opts.command) == (opts.url is not None):
        parser.error("give a server's command after --, or --url with an address")
    if opts.token_env is not None and opts.url is None:
        parser.error("--token-env goes with --url. A server that winnow starts gets your variables as they are")
    return opts


def main(argv=None) -> int:
    opts = _arguments(argv)
    processes.catch_endings()
    try:
        refuse_among_pins(opts.save, opts.pins)
        pins.load_pins(opts.pins)
        return _run(opts) if opts.url is None else _run_at_an_address(opts)
    except (OSError, ValueError, RecursionError) as e:
        _say(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
