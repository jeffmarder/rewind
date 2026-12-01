# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

import errno
import os
import stat
import tempfile
import unittest
from unittest import mock

from rewind import fsops, restore
from rewind.restore import KEEP_BOTH, REPLACE, Restorer
from rewind.trash import Trash

STAMP = "Nov 30, 9 PM"


def write(path, text, mode=0o644, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)
    if mtime:
        os.utime(path, (mtime, mtime))


def read(path):
    with open(path) as f:
        return f.read()


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.snap, self.live = os.path.join(t, "snap"), os.path.join(t, "live")
        os.makedirs(self.snap)
        os.makedirs(self.live)
        self.trash = Trash(os.path.join(t, "Trash"))
        self.snap_fd = os.open(self.snap, os.O_RDONLY | os.O_DIRECTORY)
        self.live_fd = os.open(self.live, os.O_RDONLY | os.O_DIRECTORY)
        self.r = Restorer(self.snap_fd, self.live_fd, self.live, self.trash, STAMP)

    def tearDown(self):
        os.close(self.snap_fd)
        os.close(self.live_fd)
        self.trash.close()
        self.tmp.cleanup()

    def s(self, *p):
        return os.path.join(self.snap, *p)

    def l(self, *p):  # noqa: E743
        return os.path.join(self.live, *p)

    def leftovers(self, *p):
        return [n for n in os.listdir(self.l(*p)) if ".rewind-" in n]

    def trashed(self):
        return os.listdir(os.path.join(self.trash.root, "files"))

    # ----- files ----------------------------------------------------------

    def test_restores_deleted_file_with_metadata(self):
        write(self.s("notes.md"), "old notes", mode=0o640, mtime=1_700_000_000)
        [o] = self.r.restore([], ["notes.md"], KEEP_BOTH)
        self.assertEqual((o.status, o.dest), ("restored", "notes.md"))
        self.assertEqual(read(self.l("notes.md")), "old notes")
        st = os.stat(self.l("notes.md"))
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o640)
        self.assertEqual(int(st.st_mtime), 1_700_000_000)
        self.assertEqual(self.leftovers(), [])

    def test_keep_both_never_touches_the_current_file(self):
        write(self.s("budget.ods"), "old")
        write(self.l("budget.ods"), "current")
        [o] = self.r.restore([], ["budget.ods"], KEEP_BOTH)
        self.assertEqual((o.status, o.dest), ("kept-both", f"budget ({STAMP}).ods"))
        self.assertEqual(read(self.l("budget.ods")), "current")
        self.assertEqual(read(self.l(o.dest)), "old")

    def test_keep_both_names_do_not_collide(self):
        write(self.s("a.txt"), "old")
        write(self.l("a.txt"), "current")
        write(self.l(f"a ({STAMP}).txt"), "earlier restore")
        [o] = self.r.restore([], ["a.txt"], KEEP_BOTH)
        self.assertEqual(o.dest, f"a ({STAMP} 2).txt")

    def test_replace_trashes_current_version_and_undo_brings_it_back(self):
        write(self.s("plan.odt"), "old plan")
        write(self.l("plan.odt"), "current plan")
        [o] = self.r.restore([], ["plan.odt"], REPLACE)
        self.assertEqual(o.status, "replaced")
        self.assertEqual(read(self.l("plan.odt")), "old plan")
        [t] = self.trashed()
        self.assertEqual(read(os.path.join(self.trash.root, "files", t)), "current plan")
        with open(os.path.join(self.trash.root, "info", t + ".trashinfo")) as f:
            info = f.read()
        self.assertIn(f"Path={self.l('plan.odt')}", info)

        self.assertEqual(self.r.undo(o.undo), [])
        self.assertEqual(read(self.l("plan.odt")), "current plan")
        # the restored copy went to the Trash, not oblivion
        self.assertEqual(len(self.trashed()), 1)
        self.assertEqual(read(os.path.join(self.trash.root, "files", self.trashed()[0])), "old plan")

    def test_identical_file_is_left_alone(self):
        write(self.s("same.txt"), "same")
        write(self.l("same.txt"), "same")
        [o] = self.r.restore([], ["same.txt"], REPLACE)
        self.assertEqual(o.status, "unchanged")
        self.assertEqual(self.trashed(), [])

    def test_setuid_and_sticky_bits_are_not_restored(self):
        write(self.s("tool"), "#!/bin/sh\n", mode=0o4755)
        self.r.restore([], ["tool"], KEEP_BOTH)
        self.assertEqual(stat.S_IMODE(os.stat(self.l("tool")).st_mode), 0o755)

    def test_symlink_is_restored_as_a_link(self):
        os.symlink("/etc/hostname", self.s("link"))
        [o] = self.r.restore([], ["link"], KEEP_BOTH)
        self.assertEqual(o.status, "restored")
        self.assertEqual(os.readlink(self.l("link")), "/etc/hostname")

    def test_file_appearing_at_commit_time_is_not_overwritten(self):
        write(self.s("race.txt"), "old")
        real_stage = self.r._stage

        def stage_then_race(*args):
            tmp = real_stage(*args)
            write(self.l("race.txt"), "appeared meanwhile")
            return tmp

        with mock.patch.object(self.r, "_stage", side_effect=stage_then_race):
            [o] = self.r.restore([], ["race.txt"], KEEP_BOTH)
        self.assertEqual(o.status, "kept-both")
        self.assertEqual(read(self.l("race.txt")), "appeared meanwhile")
        self.assertEqual(read(self.l(o.dest)), "old")

    def test_disk_full_leaves_everything_intact(self):
        write(self.s("big.iso"), "old")
        write(self.l("big.iso"), "current")
        with mock.patch.object(fsops, "copy_contents",
                               side_effect=OSError(errno.ENOSPC, "No space left on device")):
            [o] = self.r.restore([], ["big.iso"], REPLACE)
        self.assertEqual(o.status, "failed")
        self.assertEqual(o.message, "Not enough free space")
        self.assertEqual(read(self.l("big.iso")), "current")
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.trashed(), [])

    def test_failed_trash_swaps_the_current_version_back(self):
        write(self.s("doc.txt"), "old")
        write(self.l("doc.txt"), "current")
        with mock.patch.object(self.trash, "put", side_effect=OSError(errno.EXDEV, "cross-device")):
            [o] = self.r.restore([], ["doc.txt"], REPLACE)
        self.assertEqual(o.status, "failed")
        self.assertEqual(read(self.l("doc.txt")), "current")
        self.assertEqual(self.leftovers(), [])

    def test_undo_leaves_files_changed_since_restore(self):
        write(self.s("notes.md"), "old")
        [o] = self.r.restore([], ["notes.md"], KEEP_BOTH)
        write(self.l("notes.md"), "edited after restore")
        problems = self.r.undo(o.undo)
        self.assertEqual(len(problems), 1)
        self.assertEqual(read(self.l("notes.md")), "edited after restore")

    # ----- folders --------------------------------------------------------

    def test_folder_merge_keeps_unrelated_live_files(self):
        write(self.s("Docs", "missing.txt"), "restored")
        write(self.s("Docs", "both.txt"), "old")
        write(self.l("Docs", "both.txt"), "current")
        write(self.l("Docs", "unrelated.txt"), "mine")
        [o] = self.r.restore([], ["Docs"], KEEP_BOTH)
        self.assertEqual((o.status, o.restored, o.failed), ("merged", 2, 0))
        self.assertEqual(read(self.l("Docs", "unrelated.txt")), "mine")
        self.assertEqual(read(self.l("Docs", "both.txt")), "current")
        self.assertEqual(read(self.l("Docs", "missing.txt")), "restored")
        self.assertEqual(read(self.l("Docs", f"both ({STAMP}).txt")), "old")

    def test_deleted_folder_is_recreated_and_undo_trashes_it(self):
        write(self.s("Old", "a.txt"), "a")
        write(self.s("Old", "Sub", "b.txt"), "b")
        os.chmod(self.s("Old"), 0o750)
        [o] = self.r.restore([], ["Old"], KEEP_BOTH)
        self.assertEqual((o.status, o.restored), ("restored", 2))
        self.assertEqual(read(self.l("Old", "Sub", "b.txt")), "b")
        self.assertEqual(stat.S_IMODE(os.stat(self.l("Old")).st_mode), 0o750)
        self.assertEqual(self.r.undo(o.undo), [])
        self.assertFalse(os.path.exists(self.l("Old")))
        self.assertEqual(self.trashed(), ["Old"])

    def test_restoring_inside_a_deleted_folder_recreates_parents(self):
        write(self.s("Gone", "Deeper", "x.txt"), "x")
        [o] = self.r.restore(["Gone", "Deeper"], ["x.txt"], KEEP_BOTH)
        self.assertEqual(o.status, "restored")
        self.assertEqual(read(self.l("Gone", "Deeper", "x.txt")), "x")

    def test_file_over_existing_folder_is_never_replaced(self):
        write(self.s("thing"), "a file")
        os.makedirs(self.l("thing"))
        [o] = self.r.restore([], ["thing"], REPLACE)
        self.assertEqual(o.status, "failed")
        self.assertTrue(os.path.isdir(self.l("thing")))


class FsopsTests(unittest.TestCase):
    def test_copy_falls_back_when_reflink_is_unavailable(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = os.path.join(t, "a"), os.path.join(t, "b")
            write(a, "x" * 100_000)
            with open(a, "rb") as fa, open(b, "wb") as fb:
                how = fsops.copy_contents(fa.fileno(), fb.fileno())
            self.assertIn(how, ("reflink", "copy"))
            self.assertEqual(read(b), "x" * 100_000)


if __name__ == "__main__":
    unittest.main()


class OpenCopyTests(unittest.TestCase):
    def setUp(self):
        from rewind import opencopy
        self.opencopy = opencopy
        self.tmp = tempfile.TemporaryDirectory()
        self.snap = os.path.join(self.tmp.name, "snap")
        self.cache = os.path.join(self.tmp.name, "cache")
        write(os.path.join(self.snap, "budget.ods"), "old budget", mtime=1_700_000_000)
        self.fd = os.open(self.snap, os.O_RDONLY | os.O_DIRECTORY)

    def tearDown(self):
        os.close(self.fd)
        self.tmp.cleanup()

    def test_copy_is_read_only_and_named_with_its_time(self):
        path = self.opencopy.make_copy(self.fd, "budget.ods", 374, STAMP, root=self.cache)
        self.assertEqual(os.path.basename(path), f"budget ({STAMP}).ods")
        self.assertEqual(read(path), "old budget")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o444)
        self.assertEqual(int(os.stat(path).st_mtime), 1_700_000_000)

    def test_copy_is_reused(self):
        a = self.opencopy.make_copy(self.fd, "budget.ods", 374, STAMP, root=self.cache)
        ino = os.stat(a).st_ino
        b = self.opencopy.make_copy(self.fd, "budget.ods", 374, STAMP, root=self.cache)
        self.assertEqual((a, os.stat(b).st_ino), (b, ino))

    def test_old_copies_expire_by_copy_age_not_file_age(self):
        import time
        path = self.opencopy.make_copy(self.fd, "budget.ods", 374, STAMP, root=self.cache)
        self.opencopy.clean_old(self.cache, now=time.time())  # file is old, copy is new
        self.assertTrue(os.path.exists(path))
        self.opencopy.clean_old(self.cache, now=time.time() + 8 * 24 * 3600)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(os.listdir(self.cache), [])

    def test_folders_cannot_be_opened_as_copies(self):
        os.makedirs(os.path.join(self.snap, "Folder"))
        with self.assertRaises(OSError):
            self.opencopy.make_copy(self.fd, "Folder", 374, STAMP, root=self.cache)


class SecurityReviewRegressionTests(unittest.TestCase):
    """Fixes from the 2026-12-01 security review."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.snap, self.live = os.path.join(t, "snap"), os.path.join(t, "live")
        os.makedirs(self.snap)
        os.makedirs(self.live)
        self.trash = Trash(os.path.join(t, "Trash"))
        self.snap_fd = os.open(self.snap, os.O_RDONLY | os.O_DIRECTORY)
        self.live_fd = os.open(self.live, os.O_RDONLY | os.O_DIRECTORY)
        self.r = Restorer(self.snap_fd, self.live_fd, self.live, self.trash, STAMP)

    def tearDown(self):
        os.close(self.snap_fd)
        os.close(self.live_fd)
        self.trash.close()
        self.tmp.cleanup()

    def test_replace_never_swaps_a_live_folder_for_an_old_symlink(self):
        os.symlink("/tmp/elsewhere", os.path.join(self.snap, "Docs"))
        os.makedirs(os.path.join(self.live, "Docs"))
        write(os.path.join(self.live, "Docs", "keep.txt"), "mine")
        [o] = self.r.restore([], ["Docs"], REPLACE)
        self.assertEqual(o.status, "failed")
        self.assertTrue(os.path.isdir(os.path.join(self.live, "Docs")))
        self.assertEqual(os.listdir(os.path.join(self.trash.root, "files")), [])

    def test_replace_does_not_reach_inside_folders(self):
        write(os.path.join(self.snap, "Proj", "a.txt"), "old")
        write(os.path.join(self.live, "Proj", "a.txt"), "current")
        [o] = self.r.restore([], ["Proj"], REPLACE)
        self.assertEqual(read(os.path.join(self.live, "Proj", "a.txt")), "current")
        self.assertEqual(read(os.path.join(self.live, "Proj", f"a ({STAMP}).txt")), "old")
        self.assertEqual(os.listdir(os.path.join(self.trash.root, "files")), [])

    def test_folders_keep_the_sticky_bit(self):
        os.makedirs(os.path.join(self.snap, "Shared"))
        os.chmod(os.path.join(self.snap, "Shared"), 0o1777)
        self.r.restore([], ["Shared"], KEEP_BOTH)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.live, "Shared")).st_mode), 0o1777)

    def test_fifo_cannot_hang_opening(self):
        from rewind import opencopy, safeopen
        os.mkfifo(os.path.join(self.snap, "pipe"))
        with self.assertRaises(OSError):
            safeopen.open_file(self.snap_fd, "pipe")   # returns at once instead of blocking
        with self.assertRaises(OSError):
            opencopy.make_copy(self.snap_fd, "pipe", 1, STAMP, root=os.path.join(self.tmp.name, "c"))
        [o] = self.r.restore([], ["pipe"], KEEP_BOTH)
        self.assertEqual(o.status, "skipped")

    def test_pathological_diffs_finish_quickly(self):
        import time
        from rewind import diffing
        cases = [("word " * 200_000, "word " * 199_999 + "other"),            # one 1 MB line
                 ("same\n" * 2999 + "a\n", "same\n" * 2999 + "b\n"),         # many identical lines
                 ("x\n" * 15000, "y\n" * 15000)]                              # all lines differ
        for a, b in cases:
            start = time.monotonic()
            diffing.text_diff(a, b)
            self.assertLess(time.monotonic() - start, 5, a[:20])

    def test_every_qml_label_is_plain_text(self):
        import glob
        import re
        here = os.path.join(os.path.dirname(__file__), "..", "src", "rewind", "qml")
        for path in glob.glob(os.path.join(here, "*.qml")):
            with open(path) as f:
                lines = f.read().split("\n")
            for i, line in enumerate(lines):
                if re.search(r"(^|\s|:\s)Label \{\s*$", line):
                    window = "\n".join(lines[i + 1:i + 3])
                    self.assertIn("Text.PlainText", window, f"{os.path.basename(path)}:{i + 1}")
