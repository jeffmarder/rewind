"""Descriptor-relative opens that cannot escape their starting directory.

Wraps Linux openat2(2) with RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS so a path
inside a snapshot can never resolve through a symlink, a magic link, ".." or
a mount point to somewhere else. Python has no binding for openat2, so this
calls the syscall through ctypes. Requires Linux 5.6 or later.

Used by both the privileged helper and the unprivileged app.
"""

from __future__ import annotations

import ctypes
import errno
import os

SYS_OPENAT2 = 437  # same number on every architecture that has it

RESOLVE_NO_XDEV = 0x01
RESOLVE_NO_MAGICLINKS = 0x02
RESOLVE_NO_SYMLINKS = 0x04
RESOLVE_BENEATH = 0x08

STRICT = RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS | RESOLVE_NO_MAGICLINKS | RESOLVE_NO_XDEV


class _OpenHow(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_uint64),
                ("mode", ctypes.c_uint64),
                ("resolve", ctypes.c_uint64)]


_libc = ctypes.CDLL(None, use_errno=True)
_libc.syscall.restype = ctypes.c_long


def openat2(dir_fd: int, path: str, flags: int, resolve: int = STRICT, mode: int = 0) -> int:
    """Open ``path`` relative to ``dir_fd``; raises OSError like os.open."""
    if not path or path.startswith("/"):
        raise OSError(errno.EINVAL, "path must be relative and non-empty", path)
    how = _OpenHow(flags | os.O_CLOEXEC, mode, resolve)
    encoded = os.fsencode(path)
    while True:
        fd = _libc.syscall(SYS_OPENAT2, ctypes.c_int(dir_fd), ctypes.c_char_p(encoded),
                           ctypes.byref(how), ctypes.c_size_t(ctypes.sizeof(how)))
        if fd >= 0:
            return fd
        err = ctypes.get_errno()
        if err in (errno.EINTR, errno.EAGAIN):  # EAGAIN: a racing rename; retry
            continue
        raise OSError(err, os.strerror(err), path)


def open_dir(dir_fd: int, path: str) -> int:
    """Open a directory beneath ``dir_fd`` for listing."""
    return openat2(dir_fd, path, os.O_RDONLY | os.O_DIRECTORY)


def open_file(dir_fd: int, path: str) -> int:
    """Open a regular file beneath ``dir_fd`` for reading."""
    return openat2(dir_fd, path, os.O_RDONLY | os.O_NOFOLLOW)
