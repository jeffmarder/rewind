# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""The user's home Trash (freedesktop.org Trash specification 1.0).

Rewind moves things to the Trash instead of deleting them, so a Replace or
an Undo can always be reversed from Dolphin's Trash as well.
"""

from __future__ import annotations

import errno
import os
from datetime import datetime
from urllib.parse import quote

from rewind import fsops


class Trash:
    def __init__(self, root: str | None = None) -> None:
        if root is None:
            data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
            root = os.path.join(data, "Trash")
        self.root = root
        for sub in ("files", "info"):
            os.makedirs(os.path.join(root, sub), mode=0o700, exist_ok=True)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
        self.files_fd = os.open(os.path.join(root, "files"), flags)
        self.info_fd = os.open(os.path.join(root, "info"), flags)

    def close(self) -> None:
        os.close(self.files_fd)
        os.close(self.info_fd)

    def _reserve(self, name: str, original_path: str) -> str:
        """Create the .trashinfo exclusively; its name reserves the slot in files/."""
        stem, ext = os.path.splitext(name)
        body = ("[Trash Info]\n"
                f"Path={quote(original_path, safe='/')}\n"
                f"DeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n").encode()
        for n in range(1, 10000):
            candidate = name if n == 1 else f"{stem}.{n}{ext}"
            try:
                fd = os.open(candidate + ".trashinfo", os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_CLOEXEC, 0o600, dir_fd=self.info_fd)
            except FileExistsError:
                continue
            try:
                os.write(fd, body)
                os.fsync(fd)
            finally:
                os.close(fd)
            if fsops.lexists(self.files_fd, candidate):  # stale entry without info
                os.unlink(candidate + ".trashinfo", dir_fd=self.info_fd)
                continue
            return candidate
        raise OSError(errno.EEXIST, "no free name in the Trash")

    def put(self, dir_fd: int, name: str, original_path: str) -> str:
        """Move ``name`` (in ``dir_fd``) to the Trash; returns its name in Trash/files."""
        trashed = self._reserve(os.path.basename(original_path), original_path)
        try:
            fsops.rename(dir_fd, name, self.files_fd, trashed, fsops.RENAME_NOREPLACE)
        except OSError:
            os.unlink(trashed + ".trashinfo", dir_fd=self.info_fd)
            raise
        return trashed

    def take_back(self, trashed: str, dir_fd: int, name: str) -> None:
        """Move a trashed item back to ``name`` in ``dir_fd`` (never over something)."""
        fsops.rename(self.files_fd, trashed, dir_fd, name, fsops.RENAME_NOREPLACE)
        try:
            os.unlink(trashed + ".trashinfo", dir_fd=self.info_fd)
        except FileNotFoundError:
            pass
