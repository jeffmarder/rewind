import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rewind import sample
from rewind.app import _resolve_start
from rewind.controller import Controller

NOW = datetime(2026, 12, 1, 10, 30, tzinfo=timezone(timedelta(hours=-5)))
TOP = NOW.replace(minute=0)


def index_of(c: Controller, data: sample.Sample, t: datetime) -> int:
    return [s.time for s in data.snapshots].index(t)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.data = sample.build(NOW)

    def names(self, c):
        return [e["name"] for e in c.entries]

    def test_starts_at_now_with_live_contents(self):
        c = Controller(self.data, ["Documents"])
        self.assertTrue(c.isNow)
        self.assertNotIn("meeting-notes.md", self.names(c))
        self.assertFalse(any(e["deletedSince"] for e in c.entries))

    def test_deleted_file_reappears_with_badge(self):
        c = Controller(self.data, ["Documents"])
        c.timeIndex = index_of(c, self.data, TOP - timedelta(hours=2))
        entry = next(e for e in c.entries if e["name"] == "meeting-notes.md")
        self.assertTrue(entry["deletedSince"])
        self.assertFalse(entry["existsNow"])
        self.assertEqual(c.caption.split(",")[0], "Today")

    def test_folder_that_did_not_exist_yet_is_absent_not_live(self):
        c = Controller(self.data, ["Projects", "rewind"])
        c.timeIndex = 0
        self.assertEqual(c.folderState, "absent")
        self.assertEqual(c.entries, [])
        self.assertIn("didn’t exist yet", c.absentTitle)
        c.followAbsentAction()
        self.assertEqual(c.folderState, "ok")
        self.assertIn("pyproject.toml", self.names(c))

    def test_deleted_folder_offers_last_version(self):
        c = Controller(self.data, ["Projects", "old-experiments"])
        self.assertEqual(c.folderState, "absent")
        self.assertIn("no longer exists", c.absentTitle)
        c.followAbsentAction()
        self.assertEqual(c.folderState, "ok")
        self.assertTrue(all(e["deletedSince"] for e in c.entries))

    def test_empty_folder(self):
        c = Controller(self.data, ["Music"])
        self.assertEqual(c.folderState, "empty")

    def test_restore_plan_flags_conflicts_only_for_existing_files(self):
        c = Controller(self.data, ["Documents"])
        c.timeIndex = index_of(c, self.data, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")
        c.toggle("budget.ods")
        plan = c.restorePlan()
        self.assertEqual(plan["count"], 2)
        self.assertEqual(plan["conflicts"], ["budget.ods"])
        self.assertTrue(plan["keepBothName"].startswith("budget ("))
        self.assertTrue(plan["keepBothName"].endswith(").ods"))

    def test_selection_survives_time_change_only_for_visible_items(self):
        c = Controller(self.data, ["Documents"])
        c.timeIndex = index_of(c, self.data, TOP - timedelta(hours=2))
        c.selectOnly("meeting-notes.md")
        c.goNow()
        self.assertEqual(c.selection, [])

    def test_go_up_selects_the_folder_you_came_from(self):
        c = Controller(self.data, ["Documents", "Letters"])
        c.goUp()
        self.assertEqual(c.pathSegments, ["Home", "Documents"])
        self.assertEqual(c.selection, ["Letters"])

    def test_timeline_has_now_last_and_groups(self):
        c = Controller(self.data)
        rows = c.snapshots
        self.assertTrue(rows[-1]["isNow"])
        self.assertEqual(rows[-2]["group"], "Today")
        self.assertIn("Yesterday", {r["group"] for r in rows})


class StartPathTests(unittest.TestCase):
    def setUp(self):
        self.data = sample.build(NOW)
        self.home = Path.home()

    def test_file_path_opens_parent_with_file_selected(self):
        parts, select, notice = _resolve_start(str(self.home / "Documents" / "budget.ods"), self.data)
        self.assertEqual((parts, select, notice), (["Documents"], "budget.ods", ""))

    def test_path_outside_home_is_refused(self):
        parts, select, notice = _resolve_start("/etc", self.data)
        self.assertEqual(parts, [])
        self.assertIn("home folder", notice)

    def test_unknown_path_opens_nearest_sample_folder(self):
        parts, _, notice = _resolve_start(str(self.home / "Documents" / "nope" / "x"), self.data)
        self.assertEqual(parts, ["Documents"])
        self.assertIn("isn’t in the sample data", notice)


if __name__ == "__main__":
    unittest.main()
