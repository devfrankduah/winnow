"""
processes.py: start a server's process, and end it along with every process it started.

Windows and the others differ in how a command is started, how a process is told to end and
how its children are found, so all of that is here.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time

if sys.platform == "win32":
    from . import job

GRACE_SECONDS = 2       # what the official SDKs give a server too
POLL_SECONDS = 0.05
# Ctrl-C in a terminal goes to every program in the group that's using it. In a group of
# their own, the server and what winnow runs to stop it get no signal but winnow's.
_OWN_GROUP = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else
              {"start_new_session": True})


def start(argv, env=None, cwd=None, log=subprocess.DEVNULL):
    """The server's process, in a group of its own, with pipes for its input and output.
    Raises ValueError if it can't be started."""
    argv, options = list(argv), dict(_OWN_GROUP)
    if sys.platform == "win32":         # finds npx.cmd for npx, as a client does
        options["creationflags"] |= job.SUSPENDED
        argv[0] = shutil.which(argv[0], path=(os.environ if env is None else env).get("PATH")) or argv[0]
        if argv[0].rstrip(". ").lower().endswith((".cmd", ".bat")):     # Windows drops dots and spaces at the end
            if not os.path.exists(os.path.join(cwd or "", argv[0])):
                raise ValueError("it couldn't be started: there's no such file")    # cmd.exe would start anyway
            argv = _for_batch_file(argv)
    try:
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                   env=env, cwd=cwd, **options)
        if sys.platform == "win32":
            process.job = job.hold(process)
        return process
    except (OSError, ValueError) as e:
        reason = getattr(e, "strerror", None) or "the command is not valid"
        raise ValueError(f"it couldn't be started: {reason}") from e


def _for_batch_file(argv):
    """The command line for a .cmd or .bat file, which is run by cmd.exe.

    Outside quotes, cmd.exe reads an & as the start of another command, so an argument with
    anything but plain characters is quoted. A plain one isn't, since some files compare it
    with a word. A quote inside is doubled, because cmd.exe doesn't know \\", and so are the
    backslashes before a quote, for the program that reads them in the end. cmd.exe fills in
    %NAME% even inside quotes. %cd:~,% is always empty, and after each % it prevents that."""
    if any(re.search(r"[\r\n]", text) for text in argv):
        raise ValueError("a .cmd or .bat file can't be given a line break")
    parts = []                      # the first one is the file, and it's always quoted
    for text in argv:
        if parts and re.fullmatch(r"[\w.:/\\@+-]*[\w.:/@+-]", text, re.ASCII):
            parts.append(text)
            continue
        text = re.sub(r'(\\*)"', r'\1\1""', text)
        text = re.sub(r"(\\+)\Z", r"\1\1", text)
        parts.append('"' + text.replace("%", "%%cd:~,%") + '"')
    program = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "cmd.exe")
    return f'"{program}" /d /e:on /v:off /c "{" ".join(parts)}"'


class Ending:
    """What Ctrl-C, or a request to end, does: it ends winnow at once, or as soon as the
    server that winnow started has been stopped."""

    def __init__(self):
        self.lines, self.number = None, 0

    def __call__(self, number, frame):
        self.number = self.number or number     # the first one, whatever comes while winnow ends
        if self.lines is None:
            self._exit()
        self.lines.put(b"\n")           # so that nobody goes on waiting for an answer

    @contextlib.contextmanager
    def held(self, lines):
        self.lines = lines
        try:
            yield
        finally:
            self.lines = None
            if self.number:
                self._exit()

    def _exit(self):
        for each in _ENDINGS:
            signal.signal(each, signal.SIG_IGN)     # while Python ends, one more would change the exit code
        sys.exit(128 + self.number)


ending = Ending()
_ENDINGS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]


def catch_endings():
    """From now on, Ctrl-C or a request to end stops the server first."""
    for number in _ENDINGS:
        if signal.getsignal(number) != signal.SIG_IGN:      # as nohup sets it
            signal.signal(number, ending)


def write(fd, data):
    """All of it, however little a pipe takes at once. Raises OSError if nobody reads it."""
    data = memoryview(data)
    while data:
        data = data[os.write(fd, data):]


def stop(process, outgoing, grace=GRACE_SECONDS):
    """End the server and every process it started. It gets grace seconds to end by itself
    once its input is closed, and as many again once it's told to. One that a server cut
    loose from itself on purpose, by starting it from a process that then ended, can't be
    told from any other program on the computer. On Windows they all end at once, because
    the job knows them."""
    if sys.platform == "win32":
        if process.job:
            job.end(process.job)
        else:       # while the server runs: taskkill can't find what a process started once it has ended
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **_OWN_GROUP)
        outgoing.put(None)
        process.wait()
        return
    known = {process.pid: _processes().get(process.pid, (0, ""))[1]}
    _still_running(known)               # before the server knows that it's over
    outgoing.put(None)                  # closes its input
    if not _ends_by_itself(process, known, grace) and _signal_group(process.pid, signal.SIGTERM):
        _ends_by_itself(process, known, grace)
    # Stopped first, so that none can start another one while winnow looks for them.
    _signal_group(process.pid, signal.SIGSTOP)
    stopped = set()
    while new := _still_running(known) - stopped:
        for pid in new:
            _signal(pid, signal.SIGSTOP)
        stopped |= new
    _signal_group(process.pid, signal.SIGKILL)
    for pid in stopped:
        _signal(pid, signal.SIGKILL)
    process.wait()


def _ends_by_itself(process, known, grace):
    """Whether the server and its process group end within grace seconds. What they
    start until then is added to known."""
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        _still_running(known)
        process.poll()
        if not _signal_group(process.pid, 0):
            return True
        time.sleep(POLL_SECONDS)
    return False


def _still_running(known):
    """The processes in known, {pid: when it started}, that still run. The ones that they
    started are added to known first."""
    running = _processes()
    alive = {pid for pid, since in known.items() if pid in running and running[pid][1] == since}
    waiting = list(alive)
    while waiting:
        parent = waiting.pop()
        for pid, (its_parent, since) in running.items():
            if its_parent == parent and pid not in alive:
                known[pid] = since
                alive.add(pid)
                waiting.append(pid)
    return alive


def _signal(pid, number):
    try:
        os.kill(pid, number)
    except OSError:
        pass                            # it has ended


def _signal_group(group, number):
    """Whether there was a process in the group to signal."""
    try:
        os.killpg(group, number)
        return True
    except OSError:
        return False


def _processes():
    """{pid: (its parent's pid, when it started)} for every process."""
    if os.path.exists("/proc/self/stat"):       # Linux, where a small container has no ps
        rows = {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/stat", "rb") as f:
                    fields = f.read().rpartition(b")")[2].split()
            except OSError:
                continue                # it has ended
            rows[int(pid)] = int(fields[1]), fields[19]
        return rows
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,lstart="], capture_output=True, text=True, **_OWN_GROUP).stdout
    except OSError:
        return {}
    rows = (line.split(None, 2) for line in listed.splitlines())
    return {int(pid): (int(parent), since) for pid, parent, since in rows}
