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

    def test_versions_skip_gaps_and_end_with_the_current_one(self):
        self.c.openVersions("notes.txt")
        rows = self.c.versions
        self.assertTrue(self.c.fileMode)
        self.assertEqual([r["number"] for r in rows], [2, 3, 0])
        self.assertEqual([r["gapBefore"] for r in rows], [False, False, True])
        self.assertIn("2 snapshots", rows[0]["detail"])
        self.assertTrue(rows[-1]["isCurrent"])
        self.assertEqual(self.c.versionsInfo["summary"], "3 versions")
        # Opened at Now, so the current version is on screen.
        self.assertEqual(self.c.versionIndex, 2)
        self.assertEqual(self.c.versionCaption, "Now")

    def test_opens_at_the_version_shown_at_the_selected_time(self):
        self.c.timeIndex = 1            # snapshot 2: the first version
        self.c.openVersions("notes.txt")
        self.assertEqual(self.c.versionIndex, 0)
        self.c.later()
        self.c.closeVersions()          # back to the folder at that version's time
        self.assertFalse(self.c.fileMode)
        self.assertEqual(self.c.timeIndex, 2)
        self.assertEqual(self.c.selection, ["notes.txt"])

    def faces(self):
        got = []
        self.c.versionFaceReady.connect(got.append)
        return got

    def test_card_marks_changes_since_the_previous_version(self):
        self.c.openVersions("notes.txt")
        got = self.faces()
        self.c.requestVersionFace(1)    # snapshot 3 added "three"
        face = got[0]
        self.assertEqual((face["key"], face["kind"]), ("1:0", "text"))
        self.assertTrue(face["label"].startswith("Changes since"))
        self.assertEqual(face["summary"], "1 line added")
        kinds = [(l["kind"], "".join(t for t, _ in l["segs"])) for l in face["lines"]]
        self.assertEqual(kinds, [("same", "one"), ("same", "two"), ("add", "three")])
        self.assertEqual(face["firstChange"], 2)
        self.c.requestVersionFace(0)    # nothing earlier to compare with
        self.assertEqual(got[1]["label"], "First version in your snapshots")
        self.assertEqual(got[1]["summary"], "")

    def test_pinned_version_is_the_base_for_every_other_card(self):
        self.c.openVersions("notes.txt")
        self.c.togglePin()              # pin the current version
        self.assertEqual(self.c.pinIndex, 2)
        got = self.faces()
        self.c.requestVersionFace(0)
        self.assertEqual(got[0]["key"], "0:2")
        self.assertEqual(got[0]["label"], "Compared with Now")
        removed = [l for l in got[0]["lines"] if l["kind"] == "del"]
        self.assertEqual(len(removed), 2)   # "three" and "four" are only in the pinned one
        self.c.requestVersionFace(2)    # the pinned card itself: changes since the previous
        self.assertEqual(got[1]["key"], "2:1")
        self.c.togglePin()
        self.assertEqual(self.c.pinIndex, -1)

    def test_folder_double_click_on_a_file_opens_its_versions(self):
        self.c.openEntry("notes.txt")
        self.assertTrue(self.c.fileMode)
        self.assertEqual(self.c.fileName, "notes.txt")
        self.c.goUp()                   # Backspace leaves the versions first
        self.assertFalse(self.c.fileMode)

    def test_a_file_in_no_snapshot_falls_back_to_the_folder(self):
        notes = self.capture(self.c.message)
        self.c.openVersions("never-existed.txt")
        self.assertFalse(self.c.fileMode)
        self.assertIn("isn’t in any snapshot", notes[0]["title"])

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
