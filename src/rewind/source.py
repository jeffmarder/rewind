# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where folder contents come from: real snapshots, or the built-in sample.

A source lists one folder of the user's home at one point in time. ``None``
as the snapshot number means the live home folder. Paths are lists of name
components relative to home and are always opened beneath a descriptor with
no symlinks followed (rewind.safeopen).

Sources are used from the controller's single worker thread only.
"""

from __future__ import annotations

import os
import stat
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

from rewind import safeopen


@dataclass(frozen=True)
class Entry:
    name: str
    is_dir: bool
    is_link: bool
    size: int
    mtime: float


class SourceProblem(Exception):
    """History is unavailable as a whole (helper missing, no config, not authorised)."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class SnapshotGone(Exception):
    """The requested snapshot no longer exists (for example removed by cleanup)."""


def _scan(dir_fd: int) -> list[Entry]:
    entries = []
    with os.scandir(dir_fd) as it:
        for de in it:
            try:
                st = de.stat(follow_symlinks=False)
            except OSError:
                continue
            entries.append(Entry(de.name, stat.S_ISDIR(st.st_mode), stat.S_ISLNK(st.st_mode),
                                 st.st_size, st.st_mtime))
    return entries


def _open_parts(base_fd: int, parts: list[str]) -> int:
    return safeopen.open_dir(base_fd, "/".join(parts) if parts else ".")


def _walk_fd(dir_fd: int, prefix: str, dev: int):
    """Everything under an open directory, as (relative path, is_dir, size or
    None for folders, mtime_ns). Hidden folders are listed but not entered, symlinks are never
    followed, and other filesystems (mounts, nested subvolumes) are skipped."""
    subdirs = []
    try:
        it = os.scandir(dir_fd)
    except OSError:
        return
    with it:
        for de in it:
            try:
                st = de.stat(follow_symlinks=False)
            except OSError:
                continue
            path = prefix + de.name
            is_dir = stat.S_ISDIR(st.st_mode)
            yield path, is_dir, None if is_dir else st.st_size, st.st_mtime_ns
            if is_dir and not de.name.startswith(".") and st.st_dev == dev:
                subdirs.append(de.name)
    for name in subdirs:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                         dir_fd=dir_fd)
        except OSError:
            continue
        try:
            yield from _walk_fd(fd, prefix + name + "/", dev)
        finally:
            os.close(fd)


class HomeSource:
    """The user's live home plus its snapshots, read through the helper."""

    KEEP_OPEN = 4  # snapshot views kept open; others are closed so cleanup is not blocked

    def __init__(self, home: str, client_factory) -> None:
        self.home = home
        self._client_factory = client_factory
        self._client = None
        self._handles: OrderedDict[int, int] = OrderedDict()
        self._home_fd: int | None = None
        self._trash = None

    # -- history ----------------------------------------------------------

    def _get_client(self):
        if self._client is None:
            try:
                self._client = self._client_factory()
            except Exception as e:  # noqa: BLE001 - no system bus, etc.
                raise SourceProblem("unavailable", f"cannot reach the system bus: {e}") from None
        return self._client

    def snapshots(self) -> list[tuple[int, datetime]]:
        from rewind.helperclient import HelperError
        try:
            _, snaps = self._get_client().list_snapshots()
        except HelperError as e:
            raise SourceProblem(_problem_kind(e.name), str(e)) from None
        return snaps

    def _snapshot_fd(self, number: int) -> int:
        from rewind.helperclient import HelperError
        if number in self._handles:
            self._handles.move_to_end(number)
            return self._handles[number]
        try:
            fd = self._get_client().open_home(number)
        except HelperError as e:
            if e.name == "NoSuchSnapshot":
                raise SnapshotGone(str(e)) from None
            if e.name == "NotOwner":
                raise PermissionError(str(e)) from None
            raise SourceProblem(_problem_kind(e.name), str(e)) from None
        self._handles[number] = fd
        while len(self._handles) > self.KEEP_OPEN:
            _, old = self._handles.popitem(last=False)
            os.close(old)
        return fd

    def _base_fd(self, number: int | None) -> int:
        if number is None:
            if self._home_fd is None:
                self._home_fd = os.open(self.home, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            return self._home_fd
        return self._snapshot_fd(number)

    # -- listing ----------------------------------------------------------

    def listdir(self, number: int | None, parts: list[str]) -> list[Entry]:
        fd = _open_parts(self._base_fd(number), parts)
        try:
            return _scan(fd)
        finally:
            os.close(fd)

    def has_dir(self, number: int | None, parts: list[str]) -> bool:
        try:
            os.close(_open_parts(self._base_fd(number), parts))
            return True
        except (OSError, SnapshotGone):
            return False

    def is_live_dir(self, parts: list[str]) -> bool:
        return self.has_dir(None, parts)

    # -- opening and comparing ----------------------------------------------

    def fork(self) -> "HomeSource":
        """An independent source for another thread (its own helper connection)."""
        return HomeSource(self.home, self._client_factory)

    def walk(self, number: int | None):
        """Every item in the home folder at one time; see _walk_fd."""
        base = self._base_fd(number)
        yield from _walk_fd(base, "", os.fstat(base).st_dev)

    def entry(self, number: int | None, parts: list[str], name: str) -> Entry | None:
        """One item of a folder at one time, or None if it wasn't there."""
        try:
            dir_fd = _open_parts(self._base_fd(number), parts)
        except (OSError, SnapshotGone):
            return None
        try:
            st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        except OSError:
            return None
        finally:
            os.close(dir_fd)
        return Entry(name, stat.S_ISDIR(st.st_mode), stat.S_ISLNK(st.st_mode), st.st_size, st.st_mtime)

    def live_path(self, parts: list[str], name: str) -> str:
        return os.path.join(self.home, *parts, name)

    def open_copy(self, number: int, parts: list[str], name: str, stamp: str) -> str:
        from rewind import opencopy
        dir_fd = _open_parts(self._base_fd(number), parts)
        try:
            return opencopy.make_copy(dir_fd, name, number, stamp)
        finally:
            os.close(dir_fd)

    def _open_version(self, number: int | None, parts: list[str], name: str):
        """(stat, fd) of a regular file version, or (stat or None, -1)."""
        try:
            dir_fd = _open_parts(self._base_fd(number), parts)
        except (OSError, SnapshotGone):
            return None, -1
        try:
            st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                return st, -1
            return st, safeopen.open_file(dir_fd, name)
        except OSError:
            return None, -1
        finally:
            os.close(dir_fd)

    def compare(self, number: int | None, parts: list[str], name: str, *,
                text_limit: int, hash_limit: int, other: int | None = None) -> dict:
        """Everything the compare sheet needs for two versions (None = now),
        read in one go on the worker thread."""
        from rewind import fsops
        sides = {}
        try:
            for key, n in (("old", number), ("current", other)):
                st, fd = self._open_version(n, parts, name)
                sides[key] = {"stat": st, "fd": fd, "head": b"", "data": None, "sha": None}
                if fd >= 0:
                    side = sides[key]
                    side["head"] = os.pread(fd, 8192, 0)
                    if st.st_size <= text_limit:
                        side["data"] = os.pread(fd, st.st_size + 1, 0)
                    if st.st_size <= hash_limit:
                        side["sha"] = _sha256(fd)
            old, cur = sides["old"], sides["current"]
            identical = None
            if old["fd"] >= 0 and cur["fd"] >= 0:
                if old["sha"] and cur["sha"]:
                    identical = old["sha"] == cur["sha"]
                else:
                    identical = fsops.same_contents(old["fd"], cur["fd"])
            return {"old": old, "current": cur, "identical": identical,
                    "current_path": self.live_path(parts, name) if other is None else None}
        finally:
            for side in sides.values():
                if side["fd"] >= 0:
                    os.close(side["fd"])
                side.pop("fd", None)

    def checksums(self, number: int | None, parts: list[str], name: str,
                  other: int | None = None) -> dict:
        out = {}
        for key, n in (("old", number), ("current", other)):
            _, fd = self._open_version(n, parts, name)
            if fd >= 0:
                try:
                    out[key] = _sha256(fd)
                finally:
                    os.close(fd)
        return out

    def version_info(self, number: int | None, parts: list[str], name: str,
                     hash_limit: int) -> tuple[os.stat_result | None, str | None]:
        """(stat, sha256 or None) of one version of a file, for file history."""
        st, fd = self._open_version(number, parts, name)
        if fd < 0:
            return st, None
        try:
            return st, (_sha256(fd) if st.st_size <= hash_limit else None)
        finally:
            os.close(fd)

    # -- restoring ----------------------------------------------------------

    def _restorer(self, number: int, stamp: str):
        from rewind.restore import Restorer
        from rewind.trash import Trash
        if self._trash is None:
            self._trash = Trash()
        return Restorer(self._snapshot_fd(number), self._base_fd(None), self.home,
                        self._trash, stamp)

    def restore(self, number: int, parts: list[str], names: list[str], policy: str,
                stamp: str) -> dict:
        outcomes = self._restorer(number, stamp).restore(parts, names, policy)
        return {"outcomes": outcomes, "simulated": False}

    def undo(self, steps: list) -> list[str]:
        from rewind.restore import Restorer
        from rewind.trash import Trash
        if self._trash is None:
            self._trash = Trash()
        return Restorer(-1, self._base_fd(None), self.home, self._trash, "").undo(steps)

    def close(self) -> None:
        if self._trash is not None:
            self._trash.close()
            self._trash = None
        for fd in self._handles.values():
            os.close(fd)
        self._handles.clear()
        if self._home_fd is not None:
            os.close(self._home_fd)
            self._home_fd = None
        if self._client is not None:
            self._client.close()
            self._client = None


def _sha256(fd: int) -> str:
    import hashlib
    h, offset = hashlib.sha256(), 0
    while chunk := os.pread(fd, 1 << 20, offset):
        h.update(chunk)
        offset += len(chunk)
    return h.hexdigest()


def _problem_kind(name: str) -> str:
    return {"NotInstalled": "nohelper", "NoConfig": "noconfig", "NoSnapshots": "noconfig",
            "NotAuthorized": "denied", "Sandboxed": "sandboxed"}.get(name, "unavailable")


class SampleSource:
    """The built-in sample history (rewind.sample), shaped like a real source."""

    def __init__(self, data) -> None:
        self.data = data
        self.home = os.path.expanduser("~")
        self._times = {s.number: s.time for s in data.snapshots}

    def snapshots(self) -> list[tuple[int, datetime]]:
        return [(s.number, s.time) for s in self.data.snapshots]

    def _time(self, number: int | None) -> datetime:
        return self.data.now if number is None else self._times[number]

    def _node(self, number: int | None, parts: list[str]):
        t = self._time(number)
        node = self.data.root
        for name in parts:
            node = node.children.get(name)
            if node is None or not node.exists_at(t):
                raise FileNotFoundError(name)
            if not node.is_dir:
                raise NotADirectoryError(name)
        return node, t

    def listdir(self, number: int | None, parts: list[str]) -> list[Entry]:
        node, t = self._node(number, parts)
        out = []
        for c in node.children.values():
            if c.exists_at(t):
                changes = [m for m in (c.created, *c.modified) if m <= t]
                mtime = max(changes).astimezone(timezone.utc).timestamp()
                out.append(Entry(c.name, c.is_dir, False, 0 if c.is_dir else c.size, mtime))
        return out

    def fork(self) -> "SampleSource":
        return self   # immutable data: safe to share between threads

    def walk(self, number: int | None):
        def visit(parts, prefix):
            for e in sorted(self.listdir(number, parts), key=lambda e: e.name):
                yield (prefix + e.name, e.is_dir, None if e.is_dir else e.size, int(e.mtime * 1e9))
                if e.is_dir and not e.name.startswith("."):
                    yield from visit(parts + [e.name], prefix + e.name + "/")
        yield from visit([], "")

    def entry(self, number: int | None, parts: list[str], name: str) -> Entry | None:
        try:
            return next((e for e in self.listdir(number, parts) if e.name == name), None)
        except OSError:
            return None

    def has_dir(self, number: int | None, parts: list[str]) -> bool:
        try:
            self._node(number, parts)
            return True
        except OSError:
            return False

    def is_live_dir(self, parts: list[str]) -> bool:
        return self.has_dir(None, parts)

    def live_path(self, parts: list[str], name: str) -> str:
        return os.path.join(self.home, *parts, name)

    def open_copy(self, number: int, parts: list[str], name: str, stamp: str) -> str:
        raise SourceProblem("sample", "Sample files can’t be opened")

    def compare(self, number: int | None, parts: list[str], name: str, *,
                text_limit: int, hash_limit: int, other: int | None = None) -> dict:
        from rewind.sample import text_for

        def side(n):
            node = None
            try:
                node, t = self._node(n, parts)
                node = node.children.get(name)
                node = node if node is not None and node.exists_at(t) else None
            except OSError:
                pass
            if node is None:
                return {"stat": None, "head": b"", "data": None, "sha": None}
            e = next(e for e in self.listdir(n, parts) if e.name == name)
            mode = (stat.S_IFDIR | 0o755) if e.is_dir else (stat.S_IFREG | 0o644)
            st = os.stat_result((mode, 0, 0, 1, os.getuid(), os.getgid(), e.size,
                                 int(e.mtime), int(e.mtime), int(e.mtime)))
            data = None
            if not e.is_dir:
                # Text files get sample text; others get stand-in binary bytes
                # (a NUL byte keeps them out of the text diff).
                data = text_for(node, t) or f"\0{name}@{int(e.mtime)}".encode()
            import hashlib
            return {"stat": st, "head": (data or b"")[:8192], "data": data,
                    "sha": hashlib.sha256(data).hexdigest() if data is not None else None}

        old, cur = side(number), side(other)
        identical = None
        if old["stat"] is not None and cur["stat"] is not None and old["data"] is not None:
            identical = old["data"] == cur["data"]
        return {"old": old, "current": cur, "identical": identical,
                "current_path": self.live_path(parts, name) if other is None else None}

    def checksums(self, number: int | None, parts: list[str], name: str,
                  other: int | None = None) -> dict:
        return {}

    def version_info(self, number: int | None, parts: list[str], name: str,
                     hash_limit: int) -> tuple[os.stat_result | None, str | None]:
        info = self.compare(number, parts, name, text_limit=0, hash_limit=hash_limit)["old"]
        return info["stat"], info["sha"]

    def restore(self, number: int, parts: list[str], names: list[str], policy: str,
                stamp: str) -> dict:
        """Simulated: reports what a restore would do and writes nothing."""
        from rewind.restore import Outcome
        live = {e.name for e in self.listdir(None, parts)} if self.has_dir(None, parts) else set()
        outcomes = []
        for n in names:
            if n not in live:
                outcomes.append(Outcome(n, "restored", dest=n, restored=1))
            elif policy == "replace":
                outcomes.append(Outcome(n, "replaced", dest=n, restored=1))
            else:
                stem, ext = os.path.splitext(n)
                outcomes.append(Outcome(n, "kept-both", dest=f"{stem} ({stamp}){ext}", restored=1))
        return {"outcomes": outcomes, "simulated": True}

    def undo(self, steps: list) -> list[str]:
        return []

    def close(self) -> None:
        pass
