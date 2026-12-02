# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rewind import sample
from rewind.app import resolve_start
from rewind.controller import Controller
from rewind.helper import core
from rewind.loader import SyncLoader
from rewind.source import HomeSource, SampleSource, SourceProblem
from test_helper_core import Fixture

NOW = datetime(2026, 12, 1, 10, 30, tzinfo=timezone(timedelta(hours=-5)))
TOP = NOW.replace(minute=0)


def make(parts=None, select=None):
    data = sample.build(NOW)
    c = Controller(SampleSource(data), SyncLoader(), now=NOW, parts=parts, select=select,
                   sample_mode=True)
    return c, data


def index_of(c, t):
    return [s.time for s in c._source.data.snapshots].index(t)


def names(c):
    return [e["name"] for e in c.entries]


class SampleControllerTests(unittest.TestCase):
    def test_starts_at_now_with_live_contents(self):
        c, _ = make(["Documents"])
        self.assertTrue(c.isNow)
        self.assertNotIn("meeting-notes.md", names(c))
        self.assertFalse(any(e["deletedSince"] for e in c.entries))

    def test_deleted_file_reappears_with_badge(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        entry = next(e for e in c.entries if e["name"] == "meeting-notes.md")
        self.assertTrue(entry["deletedSince"])
        self.assertFalse(entry["existsNow"])
        self.assertEqual(c.caption.split(",")[0], "Today")

    def test_changed_file_is_flagged(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        budget = next(e for e in c.entries if e["name"] == "budget.ods")
        self.assertTrue(budget["changedSince"])

    def test_folder_that_did_not_exist_yet_is_absent_not_live(self):
        c, _ = make(["Projects", "rewind"])
        c.timeIndex = 0
        self.assertEqual(c.folderState, "absent")
        self.assertEqual(c.entries, [])
        self.assertIn("didn’t exist yet", c.absentTitle)
        c.followAbsentAction()
        self.assertEqual(c.folderState, "ok")
        self.assertIn("pyproject.toml", names(c))

    def test_deleted_folder_offers_last_version(self):
        c, _ = make(["Projects", "old-experiments"])
        self.assertEqual(c.folderState, "absent")
        self.assertIn("no longer exists", c.absentTitle)
        c.followAbsentAction()
        self.assertEqual(c.folderState, "ok")
        self.assertTrue(all(e["deletedSince"] for e in c.entries))

    def test_empty_folder(self):
        c, _ = make(["Music"])
        self.assertEqual(c.folderState, "empty")

    def test_restore_plan_flags_conflicts_only_for_existing_files(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")
        c.toggle("budget.ods")
        plan = c.restorePlan()
        self.assertEqual(plan["count"], 2)
        self.assertEqual(plan["conflicts"], ["budget.ods"])
        self.assertTrue(plan["keepBothName"].startswith("budget ("))
        self.assertTrue(plan["keepBothName"].endswith(").ods"))

    def test_selection_survives_time_change_only_for_visible_items(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")
        c.goNow()
        self.assertEqual(c.selection, [])

    def test_go_up_selects_the_folder_you_came_from(self):
        c, _ = make(["Documents", "Letters"])
        c.goUp()
        self.assertEqual(c.pathSegments, ["Home", "Documents"])
        self.assertEqual(c.selection, ["Letters"])

    def test_only_changes_hides_unchanged_files_but_keeps_folders(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        c.onlyChanges = True
        self.assertEqual(sorted(names(c)), ["Letters", "Taxes 2025", "budget.ods", "meeting-notes.md"])
        c.goNow()
        self.assertIn("reading-list.md", names(c))  # no filtering at Now

    def test_sample_restore_is_simulated(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")
        got = []
        c.restoreFinished.connect(got.append)
        c.restore("keep-both")
        self.assertEqual(got[0]["title"], "Restored “meeting-notes.md”")
        self.assertIn("no files were changed", got[0]["detail"])
        self.assertFalse(got[0]["canUndo"])

    def test_selected_file_lights_up_where_it_changed(self):
        c, _ = make(["Documents"])
        c.selectOnly("budget.ods")      # modified 1.5 hours ago
        life = c.lifeline
        self.assertEqual(life["name"], "budget.ods")
        self.assertEqual(len(life["states"]), len(c.snapshots))
        changed = [i for i, s in enumerate(life["states"]) if s == "changed"]
        self.assertEqual(changed, [index_of(c, TOP - timedelta(hours=1))])
        self.assertEqual(life["summary"], "Changed once")

    def test_deleted_and_created_items_show_where_they_existed(self):
        c, _ = make(["Documents"])
        c.timeIndex = index_of(c, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")   # deleted 1 hour 40 minutes ago
        states = c.lifeline["states"]
        self.assertEqual(states[index_of(c, TOP - timedelta(hours=1))], "deleted")
        self.assertEqual(states[-1], "absent")
        self.assertTrue(c.lifeline["summary"].endswith("deleted"))
        c.goNow()
        c.selectOnly("reading-list.md")    # created about 4 days ago
        states = c.lifeline["states"]
        self.assertEqual(states[0], "absent")
        self.assertEqual(states.count("created"), 1)
        self.assertIn("appeared", c.lifeline["summary"])

    def test_lifeline_goes_out_with_the_selection(self):
        c, _ = make(["Documents"])
        c.selectOnly("Letters")
        self.assertEqual(c.lifeline["summary"].split(" · ")[0], "Folder")
        self.assertNotIn("changed", c.lifeline["states"])
        c.toggle("budget.ods")             # two items: nothing to draw
        self.assertEqual(c.lifeline, {})

    def test_timeline_has_now_last_and_groups(self):
        c, _ = make()
        rows = c.snapshots
        self.assertTrue(rows[-1]["isNow"])
        self.assertEqual(rows[-2]["group"], "Today")
        self.assertIn("Yesterday", {r["group"] for r in rows})


class FakeClient:
    """Stands in for the helper: opens fixture snapshots unprivileged."""

    def __init__(self, fx, times):
        self.fx, self.times = fx, times

    def list_snapshots(self):
        return "home", sorted(self.times.items())

    def open_home(self, number):
        return core.open_home(self.fx.config, number, self.fx.caller, require_read_only=False)

    def close(self):
        pass


class HomeSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        old = self.fx.snapshot(1, "2026-11-30 05:00:00", files=("kept.txt", "gone.txt", ".hidden"))
        os.makedirs(os.path.join(old, "Old Folder"))
        live = self.fx.home
        for name, text in (("kept.txt", "kept.txt in snapshot 1\n"), ("new.txt", "new"),
                           (".hidden", ".hidden in snapshot 1\n")):
            with open(os.path.join(live, name), "w") as f:
                f.write(text)
        with open(os.path.join(old, "kept.txt"), "a") as f:
            f.write("an older, longer version\n")  # differs from live
        self.times = {1: datetime(2026, 11, 30, 5, tzinfo=timezone.utc).astimezone()}
        self.source = HomeSource(live, lambda: FakeClient(self.fx, self.times))
        self.c = Controller(self.source, SyncLoader(), now=NOW)

    def tearDown(self):
        self.source.close()
        self.tmp.cleanup()

    def test_now_lists_live_home_without_hidden_files(self):
        self.assertTrue(self.c.isNow)
        self.assertEqual(names(self.c), ["kept.txt", "new.txt"])
        self.c.showHidden = True
        self.assertIn(".hidden", names(self.c))

    def test_snapshot_view_flags_deleted_and_changed(self):
        self.c.timeIndex = 0
        by = {e["name"]: e for e in self.c.entries}
        self.assertEqual(sorted(by), ["Old Folder", "gone.txt", "kept.txt"])
        self.assertTrue(by["gone.txt"]["deletedSince"])
        self.assertTrue(by["Old Folder"]["deletedSince"])
        self.assertTrue(by["kept.txt"]["changedSince"])
        self.assertFalse(by["kept.txt"]["deletedSince"])

    def test_lifeline_reads_real_snapshots(self):
        self.c.selectOnly("kept.txt")      # longer in snapshot 1
        self.assertEqual(self.c.lifeline["states"], ["same", "changed"])
        self.c.timeIndex = 0
        self.c.selectOnly("gone.txt")
        self.assertEqual(self.c.lifeline["states"], ["same", "deleted"])

    def test_deleted_folder_at_now_points_back_to_its_last_version(self):
        self.c.timeIndex = 0
        self.c.openEntry("Old Folder")
        self.assertEqual(self.c.folderState, "empty")
        self.c.goNow()
        self.assertEqual(self.c.folderState, "absent")
        self.assertIn("no longer exists", self.c.absentTitle)
        self.c.followAbsentAction()
        self.assertFalse(self.c.isNow)

    def _capture(self, signal):
        got = []
        signal.connect(got.append)
        return got

    def test_restore_writes_file_refreshes_view_and_undo_trashes_it(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.tmp.name, "data")}):
            self.c.timeIndex = 0
            self.c.selectOnly("gone.txt")
            done = self._capture(self.c.restoreFinished)
            self.c.restore("keep-both")
            self.assertEqual(done[0]["title"], "Restored “gone.txt”")
            self.assertTrue(done[0]["canUndo"])
            with open(os.path.join(self.fx.home, "gone.txt")) as f:
                self.assertEqual(f.read(), "gone.txt in snapshot 1\n")
            entry = next(e for e in self.c.entries if e["name"] == "gone.txt")
            self.assertFalse(entry["deletedSince"])  # view refreshed

            undone = self._capture(self.c.undoFinished)
            self.c.undoLastRestore()
            self.assertEqual(undone[0]["title"], "Restore undone")
            self.assertFalse(os.path.exists(os.path.join(self.fx.home, "gone.txt")))
            self.assertEqual(os.listdir(os.path.join(self.tmp.name, "data", "Trash", "files")),
                             ["gone.txt"])

    def test_restore_conflict_keeps_both_by_default(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.tmp.name, "data")}):
            self.c.timeIndex = 0
            self.c.selectOnly("kept.txt")
            done = self._capture(self.c.restoreFinished)
            self.c.restore("keep-both")
            self.assertEqual(done[0]["title"], "Restored a copy of “kept.txt”")
            self.assertIn("Saved as", done[0]["detail"])
            with open(os.path.join(self.fx.home, "kept.txt")) as f:
                self.assertEqual(f.read(), "kept.txt in snapshot 1\n")  # live untouched

    def test_compare_reports_metadata_and_byte_equality(self):
        self.c.timeIndex = 0
        got = self._capture(self.c.compareReady)
        self.c.compare("kept.txt")
        self.assertEqual(got[0]["verdict"], "Contents differ")
        self.assertTrue(any(r["label"] == "Size" and r["differs"] for r in got[0]["rows"]))
        self.c.compare("gone.txt")
        self.assertEqual(got[1]["verdict"], "Deleted since this snapshot")
        self.assertFalse(got[1]["currentExists"])

    def test_compare_shows_a_text_diff_for_text_files(self):
        self.c.timeIndex = 0
        got = self._capture(self.c.compareReady)
        self.c.compare("kept.txt")
        diff = got[0]["diff"]
        self.assertEqual(diff["kind"], "text")
        self.assertEqual(diff["added"], 0)
        self.assertEqual(diff["removed"], 1)  # the older version had one more line
        self.assertIn("text", next(r for r in got[0]["rows"] if r["key"] == "type")["old"].lower())

    def _put_both(self, name, old: bytes, new: bytes):
        snap = os.path.join(self.fx.subvol, ".snapshots", "1", "snapshot", self.fx.user, name)
        for path, data in ((snap, old), (os.path.join(self.fx.home, name), new)):
            with open(path, "wb") as f:
                f.write(data)

    def test_compare_images_side_by_side(self):
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QColor, QImage

        def png(color):
            img = QImage(4, 4, QImage.Format.Format_RGB32)
            img.fill(QColor(color))
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            return bytes(buf.data())
        self._put_both("photo.png", png("red"), png("blue"))
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(self.tmp.name, "cache")}):
            self.c.timeIndex = 0
            got = self._capture(self.c.compareReady)
            self.c.compare("photo.png")
        diff = got[0]["diff"]
        self.assertEqual(diff["kind"], "image")
        self.assertTrue(diff["old"].startswith("file://"))
        self.assertTrue(diff["current"].endswith("/photo.png"))

    def test_compare_binary_gets_summary_and_checksums(self):
        self._put_both("setup.bin", b"\x00\x01binary-one", b"\x00\x01binary-two!")
        self.c.timeIndex = 0
        got = self._capture(self.c.compareReady)
        self.c.compare("setup.bin")
        data = got[0]
        self.assertEqual(data["diff"]["kind"], "none")
        self.assertIn("Open both", data["diff"]["reason"])
        self.assertEqual(data["summary"], "1 byte larger")
        sha = next(r for r in data["rows"] if r["key"] == "sha")
        self.assertEqual(len(sha["old"]), 64)
        self.assertTrue(sha["differs"])
        self.assertFalse(data["needsChecksums"])

    def test_large_files_get_checksums_on_request(self):
        self._put_both("big.iso", b"\x00" * 2048, b"\x00" * 2049)
        with mock.patch("rewind.controller.HASH_LIMIT", 1024):
            self.c.timeIndex = 0
            got = self._capture(self.c.compareReady)
            self.c.compare("big.iso")
            self.assertTrue(got[0]["needsChecksums"])
            sums = self._capture(self.c.checksumsReady)
            self.c.computeChecksums("big.iso", 1, 0)
        self.assertEqual(len(sums[0]["old"]), 64)
        self.assertNotEqual(sums[0]["old"], sums[0]["current"])

    def test_compare_identical_file(self):
        same = os.path.join(self.fx.home, "same.txt")
        snap_same = os.path.join(self.fx.subvol, ".snapshots", "1", "snapshot", self.fx.user, "same.txt")
        for p in (same, snap_same):
            with open(p, "w") as f:
                f.write("identical")
        self.c.timeIndex = 0
        got = self._capture(self.c.compareReady)
        self.c.compare("same.txt")
        self.assertEqual(got[0]["verdict"], "Identical contents")

    def test_opening_an_old_version_goes_through_a_read_only_copy(self):
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(self.tmp.name, "cache")}), \
                mock.patch("rewind.controller._open_path") as opened:
            self.c.timeIndex = 0
            self.c.openFile("gone.txt")
            path = opened.call_args[0][0]
            self.assertTrue(path.startswith(os.path.join(self.tmp.name, "cache", "rewind", "open")))
            self.assertIn("gone (", os.path.basename(path))
            self.c.goNow()
            self.c.selectOnly("kept.txt")
            self.c.openShown()          # Ctrl+O
            self.assertEqual(opened.call_args[0][0], os.path.join(self.fx.home, "kept.txt"))

    def test_problems_are_reported_without_breaking_current_files(self):
        class Broken(FakeClient):
            def list_snapshots(self):
                raise SourceProblem("noconfig", "none")
        source = HomeSource(self.fx.home, lambda: Broken(self.fx, {}))
        source.snapshots = lambda: (_ for _ in ()).throw(SourceProblem("noconfig", "none"))
        c = Controller(source, SyncLoader(), now=NOW)
        self.assertEqual(c.historyProblem, "noconfig")
        self.assertIn("aren’t set up", c.historyProblemTitle)
        self.assertEqual(names(c), ["kept.txt", "new.txt"])
        source.close()


class StartPathTests(unittest.TestCase):
    def setUp(self):
        self.source = SampleSource(sample.build(NOW))
        self.home = Path(self.source.home)

    def test_file_path_opens_parent_with_file_selected(self):
        got = resolve_start(str(self.home / "Documents" / "budget.ods"), self.source, sample_mode=True)
        self.assertEqual(got, (["Documents"], "budget.ods", ""))

    def test_path_outside_home_is_refused(self):
        parts, _, notice = resolve_start("/etc", self.source, sample_mode=True)
        self.assertEqual(parts, [])
        self.assertIn("home folder", notice)

    def test_unknown_sample_path_opens_nearest_sample_folder(self):
        parts, _, notice = resolve_start(str(self.home / "Documents" / "nope" / "x"), self.source,
                                         sample_mode=True)
        self.assertEqual(parts, ["Documents"])
        self.assertIn("isn’t in the sample data", notice)

    def test_missing_real_path_selects_it_in_nearest_parent(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, "Documents"))
            source = HomeSource(home, lambda: None)
            parts, select, notice = resolve_start(os.path.join(home, "Documents", "lost.md"), source)
            self.assertEqual((parts, select), (["Documents"], "lost.md"))
            self.assertIn("earlier time", notice)
            source.close()


if __name__ == "__main__":
    unittest.main()
