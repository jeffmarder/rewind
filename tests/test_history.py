# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from rewind import history
from rewind.controller import Controller
from rewind.loader import SyncLoader
from rewind.source import HomeSource
from test_controller import FakeClient
from test_helper_core import Fixture

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def st(size, mtime=0):
    return os.stat_result((0o100644, 0, 0, 1, 0, 0, size, mtime, mtime, mtime))


class GroupingTests(unittest.TestCase):
    def vp(self, i, number, s, sha):
        return history.VersionPoint(i, number, NOW - timedelta(hours=10 - i), s, sha)

    def test_identical_runs_and_gaps(self):
        pts = [self.vp(0, 1, st(5), "a"), self.vp(1, 2, st(5), "a"), self.vp(2, 3, None, None),
               self.vp(3, 4, st(7), "b"), self.vp(4, None, st(7), "b")]
        groups = history.group_versions(pts)
        self.assertEqual([(g.present, len(g.points)) for g in groups], [(True, 2), (False, 1), (True, 2)])
        self.assertTrue(groups[-1].is_current)
        self.assertEqual(groups[0].representative, 2)
        self.assertTrue(all(g.exact for g in groups))

    def test_same_metadata_different_contents_are_separate_when_hashed(self):
        pts = [self.vp(0, 1, st(5, 100), "a"), self.vp(1, 2, st(5, 100), "b")]
        self.assertEqual(len(history.group_versions(pts)), 2)

    def test_large_files_group_by_metadata_and_say_so(self):
        pts = [self.vp(0, 1, st(5, 100), None), self.vp(1, 2, st(5, 100), None)]
        [g] = history.group_versions(pts)
        self.assertFalse(g.exact)


class FileHistoryControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        texts = {1: "one\ntwo\n", 2: "one\ntwo\n", 3: "one\ntwo\nthree\n"}
        self.times = {}
        for n, text in texts.items():
            home = self.fx.snapshot(n, f"2026-12-01 0{n}:00:00", files=())
            with open(os.path.join(home, "notes.txt"), "w") as f:
                f.write(text)
            self.times[n] = datetime(2026, 12, 1, n, tzinfo=timezone.utc).astimezone()
        self.fx.snapshot(4, "2026-12-01 04:00:00", files=())   # file deleted for a while
        self.times[4] = datetime(2026, 12, 1, 4, tzinfo=timezone.utc).astimezone()
        with open(os.path.join(self.fx.home, "notes.txt"), "w") as f:
            f.write("one\ntwo\nthree\nfour\n")
        self.source = HomeSource(self.fx.home, lambda: FakeClient(self.fx, self.times))
        self.c = Controller(self.source, SyncLoader(), now=NOW)

    def tearDown(self):
        self.source.close()
        self.tmp.cleanup()

    def capture(self, signal):
        got = []
        signal.connect(got.append)
        return got

    def test_history_rows(self):
        got = self.capture(self.c.fileHistoryReady)
        self.c.fileHistory("notes.txt")
        rows = got[0]["rows"]
        self.assertEqual([r["title"] for r in rows],
                         ["First version", "Changed", "Not present", "Current version"])
        self.assertIn("2 snapshots", rows[0]["detail"])
        self.assertEqual((rows[1]["number"], rows[1]["previous"]), (3, 2))
        self.assertEqual(rows[3]["previous"], 3)
        self.assertTrue(rows[3]["isCurrent"])
        self.assertEqual(got[0]["versionCount"], 3)
        self.assertTrue(got[0]["exact"])

    def test_changes_between_two_versions(self):
        got = self.capture(self.c.versionCompareReady)
        self.c.compareVersions("notes.txt", 2, 3)
        diff = got[0]["diff"]
        self.assertEqual((diff["kind"], diff["added"]), ("text", 1))
        self.assertNotEqual(got[0]["otherWhen"], "Now")
        self.c.compareVersions("notes.txt", 3, 0)
        self.assertEqual(got[1]["otherWhen"], "Now")
        self.assertEqual(got[1]["diff"]["added"], 1)

    def test_restore_a_specific_version_keeps_both(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.tmp.name, "data")}):
            plan = self.c.versionRestorePlan("notes.txt", 1)
            self.assertEqual(plan["conflicts"], ["notes.txt"])
            done = self.capture(self.c.restoreFinished)
            self.c.restoreVersion("notes.txt", 1, "keep-both")
        self.assertEqual(done[0]["title"], "Restored a copy of “notes.txt”")
        copies = [n for n in os.listdir(self.fx.home) if n.startswith("notes (")]
        self.assertEqual(len(copies), 1)
        with open(os.path.join(self.fx.home, copies[0])) as f:
            self.assertEqual(f.read(), "one\ntwo\n")


if __name__ == "__main__":
    unittest.main()
