# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only copies of historical files that other applications can open.

The snapshot view only exists inside Rewind's process, so an older version is
reflinked (instant, no extra space on Btrfs) into ~/.cache/rewind/open/,
named with its time so the application's title shows which version it is,
and made read-only so applications fall back to "Save As" instead of
silently saving into the cache. Copies older than a week are removed when
Rewind starts.
"""

from __future__ import annotations

import os
import stat
import time

from rewind import fsops, safeopen

MAX_AGE_SECONDS = 7 * 24 * 3600


def cache_root() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "rewind", "open")


def stamped_name(name: str, stamp: str) -> str:
    stem, ext = os.path.splitext(name)
    if stem.startswith(".") and not ext:
        stem, ext = name, ""
    return f"{stem} ({stamp}){ext}"


def make_copy(src_dir_fd: int, name: str, number: int, stamp: str, root: str | None = None) -> str:
    """Copy ``name`` from ``src_dir_fd`` into the cache; returns the copy's path."""
    root = root or cache_root()
    folder = os.path.join(root, str(number))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    target = os.path.join(folder, stamped_name(name, stamp))

    src = safeopen.open_file(src_dir_fd, name)
    try:
        st = os.fstat(src)
        if not stat.S_ISREG(st.st_mode):
            raise IsADirectoryError(name)
        try:
            existing = os.stat(target, follow_symlinks=False)
            if stat.S_ISREG(existing.st_mode) and existing.st_size == st.st_size \
                    and existing.st_mtime_ns == st.st_mtime_ns:
                return target  # already made this session or recently
            os.unlink(target)   # unlinking needs no write permission on the file
        except FileNotFoundError:
            pass
        tmp = target + ".partial"
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        dst = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                      0o600)
        try:
            fsops.copy_contents(src, dst)
            os.fchmod(dst, 0o444)
            os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
        finally:
            os.close(dst)
        os.rename(tmp, target)
        return target
    finally:
        os.close(src)


def clean_old(root: str | None = None, now: float | None = None) -> None:
    root = root or cache_root()
    now = now or time.time()
    try:
        folders = os.listdir(root)
    except FileNotFoundError:
        return
    for folder in folders:
        path = os.path.join(root, folder)
        try:
            for name in os.listdir(path):
                f = os.path.join(path, name)
                # ctime is when the copy was made; mtime is the old version's own time.
                if now - os.stat(f, follow_symlinks=False).st_ctime > MAX_AGE_SECONDS:
                    os.unlink(f)
            if not os.listdir(path):
                os.rmdir(path)
        except OSError:
            continue
