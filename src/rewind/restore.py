# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Put items from a snapshot back into the live home folder. Runs as the user.

Rules (see the design notes, "Restore behaviour" and "Restoration and safety"):

* Nothing in the live home is ever overwritten silently or deleted. Replace
  swaps the restored file in atomically and moves the current one to the
  Trash; Undo only moves things to and from the Trash.
* Each file is staged as a hidden temporary file in its destination folder
  (a reflink when possible, so it is instant and needs no space), then
  committed with renameat2: RENAME_NOREPLACE for new names, so a file that
  appears meanwhile is never clobbered, or RENAME_EXCHANGE for Replace.
* Folders are merged: missing items are restored and unrelated live files
  are left alone. Replace applies only to the items the user chose and saw
  in the conflict dialog; conflicts further inside folders always keep both.
* Permissions are restored without setuid or setgid bits (folders keep the
  sticky bit); ownership
  is always the user's. Timestamps are restored. Extended attributes are not.
* Every item gets its own outcome; a multi-item restore is not atomic.
"""

from __future__ import annotations

import errno
import os
import secrets
import stat
from dataclasses import dataclass, field

from rewind import fsops, safeopen
from rewind.trash import Trash

KEEP_BOTH = "keep-both"
REPLACE = "replace"


@dataclass
class Outcome:
    name: str
    status: str            # restored, kept-both, replaced, merged, unchanged, failed, skipped
    dest: str = ""         # name written in the live folder
    message: str = ""
    restored: int = 0      # files written (folders count their contents)
    failed: int = 0
    undo: list = field(default_factory=list)


def _errmsg(e: OSError) -> str:
    return {errno.ENOSPC: "Not enough free space",
            errno.EDQUOT: "Disk quota exceeded",
            errno.EACCES: "Permission denied",
            errno.EPERM: "Not permitted",
            errno.EROFS: "The destination is read-only",
            errno.EXDEV: "Couldn’t move the current version to the Trash"}.get(
        e.errno, e.strerror or str(e))


def _mode(st: os.stat_result) -> int:
    """Permissions to restore: never setuid or setgid. Folders keep the sticky
    bit, which stops users deleting each other's files in a shared folder."""
    keep = 0o1777 if stat.S_ISDIR(st.st_mode) else 0o777
    return stat.S_IMODE(st.st_mode) & keep


class Restorer:
    def __init__(self, src_home_fd: int, live_home_fd: int, home_path: str, trash: Trash,
                 stamp: str) -> None:
        self.src_home = src_home_fd
        self.live_home = live_home_fd
        self.home_path = home_path
        self.trash = trash
        self.stamp = stamp

    # ----- entry point ----------------------------------------------------

    def restore(self, parts: list[str], names: list[str], policy: str) -> list[Outcome]:
        try:
            src_dir = safeopen.open_dir(self.src_home, "/".join(parts) or ".")
        except OSError as e:
            return [Outcome(n, "failed", message=_errmsg(e)) for n in names]
        try:
            try:
                dest_dir = self._ensure_dir(parts)
            except OSError as e:
                return [Outcome(n, "failed", message=f"Couldn’t recreate the folder: {_errmsg(e)}")
                        for n in names]
            try:
                return [self._item(src_dir, dest_dir, parts, n, policy) for n in names]
            finally:
                os.close(dest_dir)
        finally:
            os.close(src_dir)

    def _ensure_dir(self, parts: list[str]) -> int:
        """Open the live folder, recreating missing levels from the snapshot."""
        cur = os.dup(self.live_home)
        for i, name in enumerate(parts):
            try:
                nxt = safeopen.open_dir(cur, name)
            except FileNotFoundError:
                src_st = os.stat("/".join(parts[:i + 1]), dir_fd=self.src_home,
                                 follow_symlinks=False)
                os.mkdir(name, 0o700, dir_fd=cur)
                nxt = safeopen.open_dir(cur, name)
                os.fchmod(nxt, _mode(src_st))
            os.close(cur)
            cur = nxt
        return cur

    def _item(self, src_dir: int, dest_dir: int, parts: list[str], name: str,
              policy: str) -> Outcome:
        try:
            st = os.stat(name, dir_fd=src_dir, follow_symlinks=False)
        except OSError as e:
            return Outcome(name, "failed", message=_errmsg(e), failed=1)
        try:
            if stat.S_ISDIR(st.st_mode):
                return self._dir(src_dir, dest_dir, parts, name, st, policy)
            if stat.S_ISREG(st.st_mode):
                return self._file(src_dir, dest_dir, parts, name, st, policy)
            if stat.S_ISLNK(st.st_mode):
                return self._link(src_dir, dest_dir, parts, name, policy)
            return Outcome(name, "skipped", message="Special files can’t be restored")
        except OSError as e:
            return Outcome(name, "failed", message=_errmsg(e), failed=1)

    # ----- names ----------------------------------------------------------

    def _keep_both_name(self, dest_dir: int, name: str) -> str:
        stem, ext = os.path.splitext(name)
        if stem.startswith(".") and not ext:  # ".bashrc" -> ".bashrc (stamp)"
            stem, ext = name, ""
        for n in range(1, 1000):
            suffix = self.stamp if n == 1 else f"{self.stamp} {n}"
            candidate = f"{stem} ({suffix}){ext}"
            if not fsops.lexists(dest_dir, candidate):
                return candidate
        raise OSError(errno.EEXIST, "no free name")

    def _commit_new(self, dest_dir: int, tmp: str, name: str) -> str:
        """Move tmp to ``name``, or to a keep-both name if something took it; never overwrite."""
        target = name
        for _ in range(100):
            try:
                fsops.rename(dest_dir, tmp, dest_dir, target, fsops.RENAME_NOREPLACE)
                return target
            except FileExistsError:
                target = self._keep_both_name(dest_dir, name)
        raise OSError(errno.EEXIST, "no free name")

    def _full(self, parts: list[str], name: str) -> str:
        return os.path.join(self.home_path, *parts, name)

    # ----- files ----------------------------------------------------------

    def _stage(self, src_dir: int, dest_dir: int, name: str, st: os.stat_result) -> str:
        tmp = f".{name[:200]}.rewind-{secrets.token_hex(4)}"
        src = safeopen.open_file(src_dir, name)
        try:
            dst = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                          0o600, dir_fd=dest_dir)
            try:
                fsops.copy_contents(src, dst)
                os.fchmod(dst, _mode(st))
                os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
                os.fsync(dst)
            except BaseException:
                os.close(dst)
                os.unlink(tmp, dir_fd=dest_dir)
                raise
            os.close(dst)
        finally:
            os.close(src)
        return tmp

    def _identical(self, src_dir: int, dest_dir: int, name: str) -> bool:
        try:
            a = safeopen.open_file(src_dir, name)
        except OSError:
            return False
        try:
            b = safeopen.open_file(dest_dir, name)
        except OSError:
            os.close(a)
            return False
        try:
            return fsops.same_contents(a, b)
        finally:
            os.close(a)
            os.close(b)

    def _file(self, src_dir: int, dest_dir: int, parts: list[str], name: str,
              st: os.stat_result, policy: str) -> Outcome:
        live = _lstat(dest_dir, name)
        if live is not None and stat.S_ISREG(live.st_mode) and self._identical(src_dir, dest_dir, name):
            return Outcome(name, "unchanged", dest=name, message="Already identical")
        if live is not None and stat.S_ISDIR(live.st_mode) and policy == REPLACE:
            return Outcome(name, "failed", failed=1,
                           message="A folder with this name exists now")

        tmp = self._stage(src_dir, dest_dir, name, st)
        try:
            if live is None or policy == KEEP_BOTH or stat.S_ISDIR(live.st_mode):
                target = self._commit_new(dest_dir, tmp, name)
                created = _lstat(dest_dir, target)
                status = "restored" if target == name else "kept-both"
                return Outcome(name, status, dest=target, restored=1,
                               undo=[("trash", parts + [target], created.st_ino, created.st_mtime_ns)])
            # Replace: swap atomically, then move the previous version to the Trash.
            fsops.rename(dest_dir, tmp, dest_dir, name, fsops.RENAME_EXCHANGE)
            try:
                trashed = self.trash.put(dest_dir, tmp, self._full(parts, name))
            except OSError:
                fsops.rename(dest_dir, tmp, dest_dir, name, fsops.RENAME_EXCHANGE)  # swap back
                raise
            tmp = ""
            now = _lstat(dest_dir, name)
            return Outcome(name, "replaced", dest=name, restored=1,
                           # undo runs in reverse: trash the restored copy, then untrash
                           undo=[("untrash", trashed, parts + [name]),
                                 ("trash", parts + [name], now.st_ino, now.st_mtime_ns)])
        finally:
            if tmp and fsops.lexists(dest_dir, tmp):
                os.unlink(tmp, dir_fd=dest_dir)

    def _link(self, src_dir: int, dest_dir: int, parts: list[str], name: str,
              policy: str) -> Outcome:
        target = os.readlink(name, dir_fd=src_dir)
        live = _lstat(dest_dir, name)
        if live is not None and stat.S_ISDIR(live.st_mode) and policy == REPLACE:
            return Outcome(name, "failed", failed=1,
                           message="A folder with this name exists now")
        if live is not None and stat.S_ISLNK(live.st_mode) \
                and os.readlink(name, dir_fd=dest_dir) == target:
            return Outcome(name, "unchanged", dest=name, message="Already identical")
        tmp = f".{name[:200]}.rewind-{secrets.token_hex(4)}"
        os.symlink(target, tmp, dir_fd=dest_dir)
        try:
            if live is None or policy == KEEP_BOTH:
                dest = self._commit_new(dest_dir, tmp, name)
                created = _lstat(dest_dir, dest)
                return Outcome(name, "restored" if dest == name else "kept-both", dest=dest,
                               restored=1,
                               undo=[("trash", parts + [dest], created.st_ino, created.st_mtime_ns)])
            fsops.rename(dest_dir, tmp, dest_dir, name, fsops.RENAME_EXCHANGE)
            try:
                trashed = self.trash.put(dest_dir, tmp, self._full(parts, name))
            except OSError:
                fsops.rename(dest_dir, tmp, dest_dir, name, fsops.RENAME_EXCHANGE)
                raise
            tmp = ""
            now = _lstat(dest_dir, name)
            return Outcome(name, "replaced", dest=name, restored=1,
                           # undo runs in reverse: trash the restored copy, then untrash
                           undo=[("untrash", trashed, parts + [name]),
                                 ("trash", parts + [name], now.st_ino, now.st_mtime_ns)])
        finally:
            if tmp and fsops.lexists(dest_dir, tmp):
                os.unlink(tmp, dir_fd=dest_dir)

    # ----- folders --------------------------------------------------------

    def _dir(self, src_dir: int, dest_dir: int, parts: list[str], name: str,
             st: os.stat_result, policy: str) -> Outcome:
        live = _lstat(dest_dir, name)
        target, created = name, False
        if live is not None and not stat.S_ISDIR(live.st_mode):
            target = self._keep_both_name(dest_dir, name)  # never replace a file by a folder
            live = None
        if live is None:
            os.mkdir(target, 0o700, dir_fd=dest_dir)
            created = True

        sub_src = safeopen.open_dir(src_dir, name)
        sub_dest = safeopen.open_dir(dest_dir, target)
        try:
            outcome = Outcome(name, "restored" if created else "merged", dest=target)
            children: list[Outcome] = []
            for child in sorted(os.listdir(sub_src)):
                # Nested conflicts were never shown to the user: keep both.
                children.append(self._item(sub_src, sub_dest, parts + [target], child, KEEP_BOTH))
            outcome.restored = sum(c.restored for c in children)
            outcome.failed = sum(c.failed for c in children)
            if created:
                os.fchmod(sub_dest, _mode(st))
                os.utime(sub_dest, ns=(st.st_atime_ns, st.st_mtime_ns))
                now = os.fstat(sub_dest)
                outcome.undo = [("trash", parts + [target], now.st_ino, None)]
            else:
                outcome.undo = [step for c in children for step in c.undo]
                if outcome.restored == 0 and outcome.failed == 0:
                    outcome.status, outcome.message = "unchanged", "Already identical"
            if outcome.failed:
                outcome.status = "failed" if outcome.restored == 0 else outcome.status
                first = next(c for c in children if c.failed)
                outcome.message = (f"{outcome.failed} item(s) couldn’t be restored "
                                   f"(first: {first.name}: {first.message})")
            return outcome
        finally:
            os.close(sub_src)
            os.close(sub_dest)

    # ----- undo -----------------------------------------------------------

    def undo(self, steps: list) -> list[str]:
        """Reverse restore steps (latest first). Returns messages for steps skipped."""
        problems = []
        for step in reversed(steps):
            try:
                if step[0] == "trash":
                    _, rel, ino, mtime_ns = step
                    parent = safeopen.open_dir(self.live_home, "/".join(rel[:-1]) or ".")
                    try:
                        st = _lstat(parent, rel[-1])
                        if st is None:
                            continue
                        if st.st_ino != ino or (mtime_ns is not None and st.st_mtime_ns != mtime_ns):
                            problems.append(f"“{rel[-1]}” changed after it was restored; left in place")
                            continue
                        self.trash.put(parent, rel[-1], os.path.join(self.home_path, *rel))
                    finally:
                        os.close(parent)
                elif step[0] == "untrash":
                    _, trashed, rel = step
                    parent = safeopen.open_dir(self.live_home, "/".join(rel[:-1]) or ".")
                    try:
                        self.trash.take_back(trashed, parent, rel[-1])
                    finally:
                        os.close(parent)
            except OSError as e:
                problems.append(f"{'/'.join(step[1] if step[0] == 'trash' else step[2])}: {_errmsg(e)}")
        return problems


def _lstat(dir_fd: int, name: str) -> os.stat_result | None:
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
