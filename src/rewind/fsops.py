# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small descriptor-relative filesystem operations Python lacks: renameat2, cloning."""

from __future__ import annotations

import ctypes
import errno
import fcntl
import os

RENAME_NOREPLACE = 1
RENAME_EXCHANGE = 2

_libc = ctypes.CDLL(None, use_errno=True)
_libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                            ctypes.c_uint]


def rename(src_dir: int, src: str, dst_dir: int, dst: str, flags: int = 0) -> None:
    """renameat2(2). RENAME_NOREPLACE fails with EEXIST instead of overwriting;
    RENAME_EXCHANGE atomically swaps two existing names."""
    if _libc.renameat2(src_dir, os.fsencode(src), dst_dir, os.fsencode(dst), flags) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), dst)


def lexists(dir_fd: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def copy_contents(src_fd: int, dst_fd: int) -> str:
    """Copy file data; returns "reflink" or "copy". Prefers an instant Btrfs reflink."""
    try:
        fcntl.ioctl(dst_fd, fcntl.FICLONE, src_fd)
        return "reflink"
    except OSError as e:
        if e.errno not in (errno.EXDEV, errno.EOPNOTSUPP, errno.EINVAL, errno.ENOTTY,
                           errno.EPERM):
            raise
    os.lseek(src_fd, 0, os.SEEK_SET)
    os.lseek(dst_fd, 0, os.SEEK_SET)
    try:
        while os.copy_file_range(src_fd, dst_fd, 1 << 30):
            pass
    except OSError as e:
        if e.errno not in (errno.EXDEV, errno.EOPNOTSUPP, errno.EINVAL, errno.ENOSYS):
            raise
        os.lseek(src_fd, 0, os.SEEK_SET)
        os.ftruncate(dst_fd, 0)
        os.lseek(dst_fd, 0, os.SEEK_SET)
        while chunk := os.read(src_fd, 1 << 20):
            view = memoryview(chunk)
            while view:
                view = view[os.write(dst_fd, view):]
    return "copy"


def same_contents(a_fd: int, b_fd: int) -> bool:
    """Byte-for-byte comparison of two open files."""
    if os.fstat(a_fd).st_size != os.fstat(b_fd).st_size:
        return False
    offset = 0
    while True:
        a = os.pread(a_fd, 1 << 20, offset)
        b = os.pread(b_fd, 1 << 20, offset)
        if a != b:
            return False
        if not a:
            return True
        offset += len(a)
