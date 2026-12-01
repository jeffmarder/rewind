# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Snapshot discovery and the home-directory handoff, independent of D-Bus.

Security model (see the design notes, "Permission model"):

* Everything the helper acts on comes from root-owned configuration and the
  caller's identity as reported by the bus: the Snapper config is chosen by
  the caller's home directory from passwd, never from arguments. The only
  caller-supplied value is a snapshot number, validated as a positive integer.
* Root is used only to get past ``<subvolume>/.snapshots`` (mode 0750 root),
  opening each path component with O_NOFOLLOW.
* The caller's home inside the snapshot is opened by a child process that has
  switched its filesystem identity and groups to the caller's, using openat2 with
  RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS. The kernel therefore applies the
  caller's own permissions as they stood when the snapshot was taken. The
  result must be a directory owned by the caller.
* What the caller receives is the root of a detached, read-only, nosuid,
  nodev, noexec bind mount of that home directory, so ".." cannot climb out
  of it into the rest of the snapshot.
* The helper never reads file contents for the caller and only returns one
  descriptor per request.
"""

from __future__ import annotations

import ctypes
import fcntl
import os
import pwd
import re
import signal
import socket
import stat
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone

from rewind import safeopen

CONFIG_DIR = "/etc/snapper/configs"
_CONFIG_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
_LINE = re.compile(r'^([A-Z_]+)="(.*)"\s*$')

BTRFS_IOC_SUBVOL_GETFLAGS = 0x80089419  # _IOR(0x94, 25, __u64)
BTRFS_SUBVOL_RDONLY = 1 << 1


class HelperError(Exception):
    """An error reported to the caller; ``name`` becomes the D-Bus error suffix."""

    def __init__(self, name: str, message: str) -> None:
        super().__init__(message)
        self.name = name


@dataclass(frozen=True)
class Config:
    name: str
    subvolume: str


@dataclass(frozen=True)
class Caller:
    uid: int
    gid: int
    groups: tuple[int, ...]
    home: str

    @classmethod
    def from_uid(cls, uid: int) -> "Caller":
        try:
            pw = pwd.getpwuid(uid)
        except KeyError:
            raise HelperError("UnknownUser", f"no account for uid {uid}") from None
        return cls(uid, pw.pw_gid, tuple(os.getgrouplist(pw.pw_name, pw.pw_gid)),
                   os.path.normpath(pw.pw_dir))


def read_configs(config_dir: str = CONFIG_DIR) -> list[Config]:
    configs = []
    try:
        names = sorted(os.listdir(config_dir))
    except FileNotFoundError:
        return []
    for name in names:
        if not _CONFIG_NAME.match(name):
            continue
        values = {}
        try:
            with open(os.path.join(config_dir, name), encoding="utf-8") as f:
                for line in f:
                    m = _LINE.match(line)
                    if m:
                        values[m.group(1)] = m.group(2)
        except (OSError, UnicodeDecodeError):
            continue
        sub = values.get("SUBVOLUME", "")
        if values.get("FSTYPE", "btrfs") == "btrfs" and sub.startswith("/"):
            configs.append(Config(name, os.path.normpath(sub)))
    return configs


def config_for_home(home: str, configs: list[Config]) -> Config:
    """The most specific config whose subvolume contains ``home``.

    The home directory must be on that same subvolume (same st_dev); a root
    config does not count for a home that lives on its own subvolume.
    """
    def covers(c: Config) -> bool:
        return home == c.subvolume or home.startswith(c.subvolume.rstrip("/") + "/")

    try:
        home_dev = os.stat(home).st_dev
    except OSError:
        raise HelperError("NoHome", f"home directory {home} is not accessible") from None
    for c in sorted(filter(covers, configs), key=lambda c: len(c.subvolume), reverse=True):
        try:
            if os.stat(c.subvolume).st_dev == home_dev:
                return c
        except OSError:
            continue
        break  # the most specific covering config is on another subvolume
    raise HelperError("NoConfig", "no Snapper configuration covers your home folder")


BTRFS_SUBVOL_ROOT_INO = 256


def _open_snapshots_dir(config: Config) -> int:
    """Open <subvolume>/.snapshots, refusing one its users could have planted.

    With per-user home configs the parent folder belongs to the user, who
    could swap in their own .snapshots (with FIFOs, symlinks or a FUSE
    mount). Snapper's own directory is a root-owned subvolume that nobody
    else can write to, so require exactly that.
    """
    path = os.path.join(config.subvolume, ".snapshots")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as e:
        raise HelperError("NoSnapshots", f"cannot open {path}: {e.strerror}") from None
    st = os.fstat(fd)
    # Owner is root in production; when running unprivileged (tests) it is us.
    trusted = (st.st_uid == os.geteuid() and not st.st_mode & 0o022
               and (os.geteuid() != 0 or st.st_ino == BTRFS_SUBVOL_ROOT_INO))
    if not trusted:
        os.close(fd)
        raise HelperError("NoSnapshots", f"{path} is not a trusted Snapper snapshot directory")
    return fd


def _parse_date(text: str) -> int | None:
    try:
        dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return int(dt.replace(tzinfo=timezone.utc).timestamp())  # Snapper writes UTC


def list_snapshots(config: Config) -> list[tuple[int, int]]:
    """(number, unix time) for each readable snapshot, oldest first."""
    snaps_fd = _open_snapshots_dir(config)
    try:
        result = []
        for entry in os.listdir(snaps_fd):
            if not (entry.isascii() and entry.isdigit()) or entry.startswith("0"):
                continue
            try:
                info_fd = safeopen.open_file(snaps_fd, f"{entry}/info.xml")
                with os.fdopen(info_fd, "rb") as f:
                    root = ET.fromstring(f.read(64 * 1024))
                os.stat(f"{entry}/snapshot", dir_fd=snaps_fd, follow_symlinks=False)
            except (OSError, ET.ParseError):
                continue
            when = _parse_date(root.findtext("date") or "")
            if when is not None:
                result.append((int(entry), when))
        return sorted(result)
    finally:
        os.close(snaps_fd)


def _open_snapshot_root(config: Config, number: int) -> int:
    if not isinstance(number, int) or number <= 0:
        raise HelperError("NoSuchSnapshot", f"invalid snapshot number {number!r}")
    snaps_fd = _open_snapshots_dir(config)
    try:
        n_fd = os.open(str(number), os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                       dir_fd=snaps_fd)
    except OSError:
        raise HelperError("NoSuchSnapshot", f"snapshot {number} does not exist") from None
    finally:
        os.close(snaps_fd)
    try:
        return os.open("snapshot", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                       dir_fd=n_fd)
    except OSError:
        raise HelperError("NoSuchSnapshot", f"snapshot {number} has no contents") from None
    finally:
        os.close(n_fd)


def _is_read_only_subvolume(fd: int) -> bool:
    buf = bytearray(8)
    try:
        fcntl.ioctl(fd, BTRFS_IOC_SUBVOL_GETFLAGS, buf)
    except OSError:
        return False
    return bool(struct.unpack("=Q", buf)[0] & BTRFS_SUBVOL_RDONLY)


def _open_home_as_caller(root_fd: int, rel_home: str, caller: Caller) -> int:
    try:
        fd = safeopen.open_dir(root_fd, rel_home)
    except PermissionError:
        raise HelperError("NotOwner", "you could not read this folder at that time") from None
    except OSError as e:
        raise HelperError("Unavailable", f"cannot open the home folder: {e.strerror}") from None
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != caller.uid:
        os.close(fd)
        raise HelperError("NotOwner", "the home folder in this snapshot does not belong to you")
    return fd


def open_home(config: Config, number: int, caller: Caller, *,
              require_read_only: bool = True) -> int:
    """Return a read-only descriptor for the caller's home inside snapshot ``number``."""
    rel_home = os.path.relpath(caller.home, config.subvolume)
    if rel_home.startswith(".."):
        raise HelperError("NoConfig", "home folder is outside the configured subvolume")

    root_fd = _open_snapshot_root(config, number)
    try:
        if require_read_only and not _is_read_only_subvolume(root_fd):
            raise HelperError("NotReadOnly", f"snapshot {number} is not read-only")
        if os.geteuid() != 0:
            # Unprivileged (tests, or direct access already granted): open as
            # ourselves. No mount isolation is possible or needed here.
            return _open_home_as_caller(root_fd, rel_home, caller)
        home_fd = _open_in_child(root_fd, rel_home, caller)
        try:
            return _detached_mount(home_fd)
        finally:
            os.close(home_fd)
    finally:
        os.close(root_fd)


# A plain directory descriptor would let the holder open ".." and climb into
# the rest of the snapshot (other users' homes, with their historical
# permissions). Instead, hand out the root of a detached, read-only bind mount
# of the caller's home: ".." at the root of a mount with no parent stays put,
# so the kernel itself bounds what the descriptor can reach.

SYS_OPEN_TREE = 428
SYS_MOUNT_SETATTR = 442
OPEN_TREE_CLONE = 1
AT_EMPTY_PATH = 0x1000
MOUNT_ATTR_RDONLY = 0x1
MOUNT_ATTR_NOSUID = 0x2
MOUNT_ATTR_NODEV = 0x4
MOUNT_ATTR_NOEXEC = 0x8


class _MountAttr(ctypes.Structure):
    _fields_ = [("attr_set", ctypes.c_uint64), ("attr_clr", ctypes.c_uint64),
                ("propagation", ctypes.c_uint64), ("userns_fd", ctypes.c_uint64)]


def _syscall(*args) -> int:
    r = safeopen._libc.syscall(*args)
    if r < 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    return r


def _detached_mount(dir_fd: int) -> int:
    try:
        mnt = _syscall(SYS_OPEN_TREE, ctypes.c_int(dir_fd), ctypes.c_char_p(b""),
                       ctypes.c_uint(OPEN_TREE_CLONE | os.O_CLOEXEC | AT_EMPTY_PATH))
    except OSError as e:
        raise HelperError("Internal", f"cannot isolate the snapshot view: {e.strerror}") from None
    attr = _MountAttr(MOUNT_ATTR_RDONLY | MOUNT_ATTR_NOSUID | MOUNT_ATTR_NODEV | MOUNT_ATTR_NOEXEC,
                      0, 0, 0)
    try:
        _syscall(SYS_MOUNT_SETATTR, ctypes.c_int(mnt), ctypes.c_char_p(b""),
                 ctypes.c_uint(AT_EMPTY_PATH), ctypes.byref(attr), ctypes.c_size_t(ctypes.sizeof(attr)))
    except OSError as e:
        os.close(mnt)
        raise HelperError("Internal", f"cannot make the snapshot view read-only: {e.strerror}") from None
    return mnt


CHILD_TIMEOUT_SECONDS = 5
_libc_fs = ctypes.CDLL(None, use_errno=True)
_libc_fs.setfsuid.argtypes = [ctypes.c_uint32]
_libc_fs.setfsgid.argtypes = [ctypes.c_uint32]
_QUERY = 0xFFFFFFFF  # setfs[ug]id(-1) changes nothing and returns the current value


def _close_fds_except(keep: set[int]) -> None:
    """Close every descriptor from 3 up except those in ``keep``.

    Empty ranges must be skipped: os.closerange(low, high) with high < low
    becomes close_range(low, -1), which closes everything from low upwards.
    """
    low = 3
    for fd in sorted(k for k in keep if k >= 3) + [os.sysconf("SC_OPEN_MAX")]:
        if fd > low:
            os.closerange(low, fd)
        low = max(low, fd + 1)


def _run_as_caller(caller: Caller, keep: set[int], work) -> tuple[bytes, int | None]:
    """Run ``work()`` in a child that has the caller's filesystem identity.

    The child switches only its filesystem identity (setfsuid/setfsgid) and
    supplementary groups, so every permission check is made as the caller,
    and changing fsuid away from 0 also drops the file-access capabilities.
    Its real and effective IDs stay root, so the caller cannot signal it
    (stop it, or crash it for a core dump). The parent still gives up after
    a few seconds and kills it, so nothing can wedge the helper.

    ``work`` returns (payload bytes, descriptor or None); errors come back as
    HelperError.
    """
    parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    pid = os.fork()
    if pid == 0:
        code = 1
        try:
            parent_sock.close()
            _close_fds_except({0, 1, 2, child_sock.fileno()} | keep)
            os.setgroups(list(caller.groups))
            _libc_fs.setfsgid(caller.gid)
            _libc_fs.setfsuid(caller.uid)
            if _libc_fs.setfsuid(_QUERY) != caller.uid or _libc_fs.setfsgid(_QUERY) != caller.gid:
                raise HelperError("Internal", "failed to switch to the caller's identity")
            payload, fd = work()
            socket.send_fds(child_sock, [b"ok:" + payload], [fd] if fd is not None else [])
            code = 0
        except HelperError as e:
            child_sock.sendall(f"{e.name}:{e}".encode()[:4096])
        except OSError as e:
            child_sock.sendall(f"Unavailable:{e.strerror}".encode()[:4096])
        except BaseException as e:  # noqa: BLE001
            try:
                child_sock.sendall(f"Internal:{type(e).__name__}: {e}".encode()[:4096])
            except BaseException:  # noqa: BLE001
                pass
        finally:
            os._exit(code)

    child_sock.close()
    parent_sock.settimeout(CHILD_TIMEOUT_SECONDS)
    try:
        msg, fds, _, _ = socket.recv_fds(parent_sock, 8192, 1)
    except (TimeoutError, OSError):
        msg, fds = b"Unavailable:timed out", []
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    finally:
        parent_sock.close()
        _, status = os.waitpid(pid, 0)
    if msg.startswith(b"ok:") and os.waitstatus_to_exitcode(status) == 0:
        return msg[3:], (fds[0] if fds else None)
    for fd in fds:
        os.close(fd)
    name, _, text = msg.decode(errors="replace").partition(":")
    if name in ("NotOwner", "Unavailable", "Internal", "Sandboxed"):
        raise HelperError(name, text or "the request could not be completed")
    raise HelperError("Internal", f"the helper's worker exited unexpectedly "
                                  f"(status {os.waitstatus_to_exitcode(status)})")


def _open_in_child(root_fd: int, rel_home: str, caller: Caller) -> int:
    """Open the caller's snapshot home with the caller's file permissions."""
    _, fd = _run_as_caller(caller, {root_fd},
                           lambda: (b"", _open_home_as_caller(root_fd, rel_home, caller)))
    if fd is None:
        raise HelperError("Internal", "no descriptor came back")
    return fd


# ----- refusing sandboxed callers ---------------------------------------------
#
# The helper must not let a deliberately restricted program (a Flatpak or
# bwrap sandbox, firejail, Snap, a systemd-sandboxed service) read the user's
# home history just because it can reach the system bus. All of those mark
# their processes with "no new privileges" and/or a seccomp filter, which
# ordinary desktop programs do not have. The caller's /proc status is read
# with the caller's own permissions (the helper's /proc hides other users'
# processes); if it cannot be read, the caller is refused. The process
# handle from the bus makes sure the status belonged to the caller and not
# to a process that later reused its PID. AppArmor/SELinux-only confinement
# is not detected; see SECURITY.md.

def sandbox_reason(status_text: str) -> str | None:
    """Why a process looks sandboxed, from its /proc/<pid>/status, or None."""
    fields = {}
    for line in status_text.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    if "NoNewPrivs" not in fields or "Seccomp" not in fields:
        return "its process status could not be checked"
    if fields["NoNewPrivs"] != "0":
        return "it runs with no-new-privileges"
    if fields["Seccomp"] != "0":
        return "it runs under a seccomp filter"
    return None


def _read_status(pid: int) -> bytes:
    with open(f"/proc/{pid}/status", "rb") as f:
        return f.read(64 * 1024)


def check_caller_process(pid: int, pidfd: int | None, caller: Caller) -> None:
    """Refuse callers that look sandboxed or whose process cannot be checked."""
    if pid <= 0:
        raise HelperError("Sandboxed", "the caller's process is unknown")
    try:
        if os.geteuid() == 0:
            text, _ = _run_as_caller(caller, set(), lambda: (_read_status(pid), None))
        else:
            text = _read_status(pid)
    except (HelperError, OSError):
        raise HelperError("Sandboxed", "Rewind can’t check the calling program, which usually "
                                       "means it runs in a sandbox") from None
    if pidfd is not None:
        try:  # the caller must still be alive, so its PID was not reused
            signal.pidfd_send_signal(pidfd, 0)
        except ProcessLookupError:
            raise HelperError("Sandboxed", "the calling program exited") from None
        except PermissionError:
            pass  # alive; the helper may not signal it, which is fine
    reason = sandbox_reason(text.decode(errors="replace"))
    if reason:
        raise HelperError("Sandboxed", f"Rewind can’t read history from a sandboxed program ({reason})")
