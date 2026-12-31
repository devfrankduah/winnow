"""
job.py: a Windows job, which a server belongs to along with everything it starts.

taskkill lists what a process started and then ends those one by one, so one that's started
in between goes on. In a job Windows keeps the list itself. It ends them all when it's told
to, and also when winnow is killed, because the job goes away with the last handle to it.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

SUSPENDED = 0x4                         # for a process that starts nothing until it's in its job
_KILL_ON_CLOSE, _BREAKAWAY_OK = 0x2000, 0x800
_EXTENDED_LIMITS = 9


class _Basic(ctypes.Structure):
    _fields_ = [("process_time", wintypes.LARGE_INTEGER), ("job_time", wintypes.LARGE_INTEGER),
                ("flags", wintypes.DWORD), ("smallest", ctypes.c_size_t), ("largest", ctypes.c_size_t),
                ("processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _Extended(ctypes.Structure):
    _fields_ = [("basic", _Basic), ("io", ctypes.c_ulonglong * 6), ("memory", ctypes.c_size_t * 4)]


def _function(library, name, result, *arguments):
    function = getattr(ctypes.WinDLL(library), name)
    function.restype, function.argtypes = result, arguments
    return function


_create = _function("kernel32", "CreateJobObjectW", wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCWSTR)
_limit = _function("kernel32", "SetInformationJobObject", wintypes.BOOL,
                   wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
_assign = _function("kernel32", "AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
_terminate = _function("kernel32", "TerminateJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
_close = _function("kernel32", "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
# Python closes the handle to the first thread, so the whole process is resumed
_resume = _function("ntdll", "NtResumeProcess", wintypes.LONG, wintypes.HANDLE)


def hold(process):
    """Put a suspended process in a job of its own and let it run. Returns the job, or None
    if Windows didn't allow one. The server can still start a program outside it."""
    handle, job = int(process._handle), _create(None, None)
    limits = _Extended(_Basic(flags=_KILL_ON_CLOSE | _BREAKAWAY_OK))
    if job and not (_limit(job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)) and _assign(job, handle)):
        _close(job)
        job = None
    if _resume(handle) < 0:
        process.kill()
        raise OSError(None, "Windows didn't let it run")
    return job


def end(job):
    """End every process in the job."""
    _terminate(job, 1)
    _close(job)
