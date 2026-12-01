# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Helper core logic against a fixture tree, run unprivileged.

The privilege drop itself (root -> caller in a child) needs root and is
covered by the manual integration check, not here.
"""

import getpass
import os
import tempfile
import unittest

from rewind import safeopen
from rewind.helper import core

INFO = """<?xml version="1.0"?>
<snapshot><type>single</type><num>{n}</num><date>{date}</date>
<description>timeline</description><cleanup>timeline</cleanup></snapshot>
"""


class Fixture:
    def __init__(self, root: str) -> None:
        self.subvol = os.path.join(root, "home")
        self.user = getpass.getuser()
        self.home = os.path.join(self.subvol, self.user)
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.subvol, ".snapshots"))
        self.config = core.Config("home", self.subvol)
        self.caller = core.Caller(os.getuid(), os.getgid(), (os.getgid(),), self.home)

    def snapshot(self, n: int, date: str, files=("notes.md",), info=True) -> str:
        base = os.path.join(self.subvol, ".snapshots", str(n))
        home = os.path.join(base, "snapshot", self.user)
        os.makedirs(home)
        for name in files:
            with open(os.path.join(home, name), "w") as f:
                f.write(f"{name} in snapshot {n}\n")
        if info:
            with open(os.path.join(base, "info.xml"), "w") as f:
                f.write(INFO.format(n=n, date=date))
        return home


class HelperCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_configs_keeps_btrfs_and_valid_names(self):
        d = os.path.join(self.tmp.name, "configs")
        os.makedirs(d)
        for name, body in {"home": 'SUBVOLUME="/home"\nFSTYPE="btrfs"\n',
                           "root": 'SUBVOLUME="/"\nFSTYPE="btrfs"\n',
                           "lvm": 'SUBVOLUME="/srv"\nFSTYPE="ext4"\n',
                           "bad name": 'SUBVOLUME="/x"\n'}.items():
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        self.assertEqual(core.read_configs(d),
                         [core.Config("home", "/home"), core.Config("root", "/")])

    def test_most_specific_config_wins(self):
        configs = [core.Config("root", "/"), core.Config("home", self.fx.subvol)]
        self.assertEqual(core.config_for_home(self.fx.home, configs).name, "home")

    def test_no_covering_config(self):
        with self.assertRaises(core.HelperError) as cm:
            core.config_for_home(self.fx.home, [core.Config("srv", "/srv")])
        self.assertEqual(cm.exception.name, "NoConfig")

    def test_list_snapshots_parses_utc_and_skips_broken_entries(self):
        self.fx.snapshot(3, "2026-12-01 13:00:07")
        self.fx.snapshot(1, "2026-11-02 00:00:02")
        self.fx.snapshot(7, "not a date")
        self.fx.snapshot(9, "", info=False)
        os.makedirs(os.path.join(self.fx.subvol, ".snapshots", "scratch"))
        snaps = core.list_snapshots(self.fx.config)
        self.assertEqual([n for n, _ in snaps], [1, 3])
        self.assertEqual(snaps[1][1], 1796130007)  # 2026-12-01 13:00:07 UTC

    def test_untrusted_snapshot_directory_is_refused(self):
        os.chmod(os.path.join(self.fx.subvol, ".snapshots"), 0o777)
        with self.assertRaises(core.HelperError) as cm:
            core.list_snapshots(self.fx.config)
        self.assertEqual(cm.exception.name, "NoSnapshots")

    def test_fifo_info_xml_does_not_hang_listing(self):
        self.fx.snapshot(5, "2026-12-01 13:00:07")
        base = os.path.join(self.fx.subvol, ".snapshots", "6")
        os.makedirs(os.path.join(base, "snapshot"))
        os.mkfifo(os.path.join(base, "info.xml"))
        self.assertEqual([n for n, _ in core.list_snapshots(self.fx.config)], [5])

    def test_non_ascii_digits_are_ignored(self):
        self.fx.snapshot(5, "2026-12-01 13:00:07")
        os.makedirs(os.path.join(self.fx.subvol, ".snapshots", "²"))
        self.assertEqual([n for n, _ in core.list_snapshots(self.fx.config)], [5])

    def test_open_home_gives_a_listable_descriptor(self):
        self.fx.snapshot(5, "2026-12-01 13:00:07", files=("a.txt", "b.txt"))
        fd = core.open_home(self.fx.config, 5, self.fx.caller, require_read_only=False)
        try:
            self.assertEqual(sorted(os.listdir(fd)), ["a.txt", "b.txt"])
            with os.fdopen(safeopen.open_file(fd, "a.txt")) as f:
                self.assertEqual(f.read(), "a.txt in snapshot 5\n")
        finally:
            os.close(fd)

    def test_symlinked_home_is_refused(self):
        base = os.path.join(self.fx.subvol, ".snapshots", "4", "snapshot")
        os.makedirs(base)
        os.symlink(self.fx.home, os.path.join(base, self.fx.user))
        with self.assertRaises(core.HelperError) as cm:
            core.open_home(self.fx.config, 4, self.fx.caller, require_read_only=False)
        self.assertEqual(cm.exception.name, "Unavailable")

    def test_invalid_or_missing_snapshot_numbers(self):
        for n in (0, -1, 42):
            with self.assertRaises(core.HelperError) as cm:
                core.open_home(self.fx.config, n, self.fx.caller, require_read_only=False)
            self.assertEqual(cm.exception.name, "NoSuchSnapshot")

    def test_writable_snapshots_are_refused_by_default(self):
        self.fx.snapshot(6, "2026-12-01 13:00:07")
        with self.assertRaises(core.HelperError) as cm:
            core.open_home(self.fx.config, 6, self.fx.caller)
        self.assertEqual(cm.exception.name, "NotReadOnly")

    def test_home_owned_by_someone_else_is_refused(self):
        self.fx.snapshot(8, "2026-12-01 13:00:07")
        other = core.Caller(os.getuid() + 1, os.getgid(), (), self.fx.home)
        with self.assertRaises(core.HelperError) as cm:
            core.open_home(self.fx.config, 8, other, require_read_only=False)
        self.assertEqual(cm.exception.name, "NotOwner")


class SandboxCheckTests(unittest.TestCase):
    def test_reason_from_status(self):
        ok = "Name:\tpython3\nNoNewPrivs:\t0\nSeccomp:\t0\n"
        self.assertIsNone(core.sandbox_reason(ok))
        self.assertIn("no-new-privileges", core.sandbox_reason(ok.replace("NoNewPrivs:\t0", "NoNewPrivs:\t1")))
        self.assertIn("seccomp", core.sandbox_reason(ok.replace("Seccomp:\t0", "Seccomp:\t2")))
        self.assertIsNotNone(core.sandbox_reason("Name:\tx\n"))  # can't tell: refuse

    def _caller(self):
        return core.Caller(os.getuid(), os.getgid(), (os.getgid(),), os.path.expanduser("~"))

    def _spawn(self, *argv):
        import subprocess
        p = subprocess.Popen([*argv, "sleep", "30"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        import time
        time.sleep(0.2)
        return p.pid, os.pidfd_open(p.pid)

    def test_ordinary_process_is_allowed(self):
        pid, fd = self._spawn("env")
        try:
            core.check_caller_process(pid, fd, self._caller())
        finally:
            os.close(fd)

    def test_no_new_privs_process_is_refused(self):
        pid, fd = self._spawn("setpriv", "--no-new-privs")
        try:
            with self.assertRaises(core.HelperError) as cm:
                core.check_caller_process(pid, fd, self._caller())
            self.assertEqual(cm.exception.name, "Sandboxed")
        finally:
            os.close(fd)

    def test_exited_or_unknown_caller_is_refused(self):
        import subprocess
        p = subprocess.Popen(["true"])
        fd = os.pidfd_open(p.pid)
        p.wait()
        try:
            with self.assertRaises(core.HelperError):
                core.check_caller_process(p.pid, fd, self._caller())
        finally:
            os.close(fd)
        with self.assertRaises(core.HelperError):
            core.check_caller_process(0, None, self._caller())


class CloseFdsTests(unittest.TestCase):
    def test_keeps_exactly_the_requested_descriptors(self):
        import socket
        a, b = socket.socketpair()
        r = os.open("/", os.O_RDONLY)
        rd, wr = os.pipe()
        pid = os.fork()
        if pid == 0:  # pragma: no cover - child
            core._close_fds_except({0, 1, 2, r, b.fileno(), wr})
            left = {int(x) for x in os.listdir("/proc/self/fd")}
            ok = {r, b.fileno(), wr} <= left and a.fileno() not in left
            os.write(wr, b"1" if ok else b"0")
            os._exit(0)
        os.close(wr)
        os.waitpid(pid, 0)
        self.assertEqual(os.read(rd, 1), b"1")
        for fd in (r, rd):
            os.close(fd)
        a.close()
        b.close()


class SafeOpenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "root")
        os.makedirs(os.path.join(self.root, "inside"))
        with open(os.path.join(self.tmp.name, "secret"), "w") as f:
            f.write("outside")
        os.symlink("../secret", os.path.join(self.root, "link"))
        self.fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)

    def tearDown(self):
        os.close(self.fd)
        self.tmp.cleanup()

    def test_dotdot_escape_is_refused(self):
        with self.assertRaises(OSError):
            safeopen.open_file(self.fd, "../secret")

    def test_symlink_is_refused(self):
        with self.assertRaises(OSError):
            safeopen.open_file(self.fd, "link")

    def test_absolute_path_is_refused(self):
        with self.assertRaises(OSError):
            safeopen.open_dir(self.fd, "/etc")

    def test_normal_open_works(self):
        os.close(safeopen.open_dir(self.fd, "inside"))

    def test_symlink_in_the_middle_is_refused(self):
        os.symlink(self.tmp.name, os.path.join(self.root, "dirlink"))
        with self.assertRaises(OSError):
            safeopen.open_file(self.fd, "dirlink/secret")

    def test_dot_means_the_directory_itself(self):
        fd = safeopen.open_dir(self.fd, ".")
        try:
            self.assertIn("inside", os.listdir(fd))
        finally:
            os.close(fd)


class SafeOpenFallbackTests(SafeOpenTests):
    """The same guarantees when openat2 is unavailable (ENOSYS in sandboxes)."""

    def setUp(self):
        super().setUp()
        from unittest import mock
        patcher = mock.patch.object(safeopen, "_have_openat2", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_fallback_is_really_used(self):
        from unittest import mock
        with mock.patch.object(safeopen._libc, "syscall", side_effect=AssertionError):
            os.close(safeopen.open_dir(self.fd, "inside"))


if __name__ == "__main__":
    unittest.main()
