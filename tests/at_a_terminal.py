"""Runs a command in a terminal of its own and types a line there, as a person would.

    python tests/at_a_terminal.py approve python -m winnow.pins approve tools.json --pins pins

winnow.pins approve asks for that, and has no option to do without. This is for the tests, and
it shows what SECURITY.md says: a program that sets out to approve a tool by itself can.
"""

import os
import shutil
import subprocess
import sys
import time

SECONDS = 60


def _on_unix(line, command):
    import pty
    ours, its = pty.openpty()
    process = subprocess.Popen(command, stdin=its, stdout=its, stderr=its)
    os.close(its)
    os.write(ours, line.encode() + b"\n")
    try:
        while said := os.read(ours, 65536):
            os.write(sys.stdout.fileno(), said)
    except OSError:         # how Linux says that nobody has the terminal open any more
        pass
    os.close(ours)
    return process.wait(SECONDS)


def _on_windows(line, command):
    """What it prints stays in its own window, which closes with it."""
    import ctypes
    import struct
    from ctypes import wintypes
    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    windows.CreateFileW.restype = wintypes.HANDLE
    windows.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    windows.WriteConsoleInputW.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD)
    process = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        windows.FreeConsole()       # a program has one at most
        deadline = time.monotonic() + SECONDS
        while not windows.AttachConsole(process.pid):
            if process.poll() is not None or time.monotonic() > deadline:
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(0.05)
        read_and_write, shared, existing = 0xC0000000, 3, 3
        keyboard = windows.CreateFileW("CONIN$", read_and_write, shared, None, existing, 0, None)
        # an INPUT_RECORD each time a key goes down or up
        keys = b"".join(struct.pack("<HxxiHHHHI", 1, down, 1, 13 if key == "\r" else 0, 0, ord(key), 0)
                        for key in line + "\r" for down in (1, 0))
        if not windows.WriteConsoleInputW(keyboard, keys, len(keys) // 20, ctypes.byref(wintypes.DWORD())):
            raise ctypes.WinError(ctypes.get_last_error())
        return process.wait(SECONDS)
    finally:
        process.kill()


def run(line, command):
    """The command's exit code."""
    command = [shutil.which(command[0]) or command[0], *command[1:]]
    return (_on_windows if sys.platform == "win32" else _on_unix)(line, command)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], sys.argv[2:]))
