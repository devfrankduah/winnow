"""
files.py: read a file for a tool call, from one folder and nowhere else.

A path in a tool call was written by a model, and the model may be following
instructions from the last document it read. So the server reads files only
inside the folder it was started with (--root), and none without one.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

MAX_FILE_BYTES = 10_000_000


def read_confined(path: str, root: str | None) -> bytes:
    """The contents of a file inside root. A relative path starts at root, and a
    symlink is followed if it ends inside. Anything else raises a ValueError
    whose message is meant for the model."""
    if root is None:
        raise ValueError("reading files is off. To allow one folder, start winnow with "
                         "--root and that folder's path")
    if "\0" in path:            # Python 3.11.0 to 3.11.4 read the path up to there
        raise ValueError(path + " has a null byte in it")
    folder = os.path.abspath(root)
    real_folder = os.path.realpath(folder)
    asked = os.path.abspath(os.path.join(folder, path))
    # By name first: Windows tries to log in to another computer just to look at
    # a path on it.
    if not (_inside(asked, folder) or _inside(asked, real_folder)):
        raise ValueError(path + " is outside the folder winnow may read (--root)")
    target = os.path.realpath(asked)
    if not _inside(target, real_folder):
        raise ValueError(path + " leads outside the folder winnow may read (--root)")
    try:
        with open(target, "rb", opener=_open_without_following) as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError(path + " is not a regular file")
            data = f.read(MAX_FILE_BYTES + 1)
    except OSError as e:
        raise ValueError(f"could not read {path}: {e.strerror}") from e
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{path} is over {MAX_FILE_BYTES} bytes, the most winnow reads")
    return data


def _inside(path: str, folder: str) -> bool:
    return Path(path).is_relative_to(folder)


def _open_without_following(path: str, flags: int) -> int:
    # The path is resolved, so a symlink here was swapped in after the check.
    # O_NONBLOCK: opening a named pipe would otherwise wait for a writer.
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
