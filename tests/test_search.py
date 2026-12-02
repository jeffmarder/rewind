# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from rewind import sample, search
from rewind.controller import Controller
from rewind.loader import SyncLoader
from rewind.source import HomeSource, SampleSource
from test_controller import NOW, FakeClient, index_of, make
from test_helper_core import Fixture

TOP = NOW.replace(minute=0)


class IndexTests(unittest.TestCase):
    """The index against real (fixture) snapshots read through HomeSource."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.times = {}
        layouts = {1: {"Reports/q3.txt": "draft", "old.txt": "x", ".config/secret": "s"},
                   2: {"Reports/q3.txt": "final!", "old.txt": "x"},
                   3: {"Reports/q3.txt": "final!"}}
        for n, files in layouts.items():
            home = self.fx.snapshot(n, f"2026-12-01 0{n}:00:00", files=())
            for rel, text in files.items():
                os.makedirs(os.path.dirname(os.path.join(home, rel)), exist_ok=True)
                with open(os.path.join(home, rel), "w") as f:
                    f.write(text)
                os.utime(os.path.join(home, rel), (1_700_000_000 + len(text),) * 2)
            self.times[n] = datetime(2026, 12, 1, n, tzinfo=timezone.utc).astimezone()
        os.makedirs(os.path.join(self.fx.home, "Reports"))
        for rel in ("Reports/q3.txt", "Reports/q4 Report.txt"):
            with open(os.path.join(self.fx.home, rel), "w") as f:
                f.write("now")
        self.source = HomeSource(self.fx.home, lambda: FakeClient(self.fx, self.times))
        self.path = os.path.join(self.tmp.name, "cache", "rewind", "search.sqlite")
        self.index = search.Index(self.path, self.fx.home)
        self.steps = []
        self.index.update(self.source, progress=lambda d, t: self.steps.append((d, t)))

    def tearDown(self):
        self.index.close()
        self.source.close()
        self.tmp.cleanup()

    def by_path(self, rows):
        return {r["path"]: r for r in rows}

    def test_index_is_private(self):
        folder = os.path.dirname(self.path)
        self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)
        for name in os.listdir(folder):    # the index and SQLite's -wal/-shm files
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(folder, name)).st_mode), 0o600, name)

    def test_an_existing_shared_cache_folder_is_made_private(self):
        cache = os.path.join(self.tmp.name, "xdg-cache")
        os.makedirs(os.path.join(cache, "rewind"), mode=0o755)
        os.chmod(os.path.join(cache, "rewind"), 0o755)
        from unittest import mock
        from rewind import opencopy
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache}):
            path = search.default_path()
            search.Index(path, self.fx.home).close()
            opened = opencopy.cache_root()
        for folder in (os.path.dirname(path), opened):
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700, folder)

    def test_versions_and_deletions_across_snapshots(self):
        self.assertEqual(self.steps[0], (0, 3))
        self.assertEqual(self.steps[-1], (3, 3))
        rows = self.by_path(self.index.search("q3"))
        q3 = rows["Reports/q3.txt"]
        self.assertTrue(q3["existsNow"])
        # draft; final (unchanged in 3); then edited since the last snapshot
        self.assertEqual(q3["versions"], 3)
        old = self.by_path(self.index.search("OLD"))["old.txt"]
        self.assertFalse(old["existsNow"])
        self.assertEqual(old["lastSeen"], int(self.times[2].timestamp()))

    def test_words_match_in_any_order_and_new_files_are_found(self):
        rows = self.by_path(self.index.search("report q4"))
        self.assertEqual(list(rows), ["Reports/q4 Report.txt"])
        self.assertEqual(rows["Reports/q4 Report.txt"]["versions"], 0)   # not in a snapshot yet

    def test_hidden_folders_are_not_entered(self):
        self.assertEqual(self.index.search("secret"), [])

    def test_scope_limits_to_a_folder(self):
        self.assertEqual({r["path"] for r in self.index.search("t", "Reports")},
                         {"Reports/q3.txt", "Reports/q4 Report.txt"})

    def test_recently_deleted(self):
        self.assertEqual([r["path"] for r in self.index.recently_deleted()], ["old.txt"])

    def test_updates_add_only_new_snapshots_and_forget_removed_ones(self):
        home = self.fx.snapshot(4, "2026-12-01 04:00:00", files=())
        self.times[4] = datetime(2026, 12, 1, 4, tzinfo=timezone.utc).astimezone()
        del self.times[1], self.times[2]          # Snapper cleaned up the old ones
        steps = []
        self.index.update(self.source, progress=lambda d, t: steps.append((d, t)))
        self.assertEqual(steps, [(0, 1), (1, 1)])
        self.assertEqual([n for n, _ in self.index.indexed()], [3, 4])
        # old.txt existed only in removed snapshots: forgotten.
        self.assertEqual(self.index.search("old"), [])
        self.assertTrue(os.path.isdir(home))

    def test_reused_snapshot_number_rebuilds(self):
        self.times[3] = datetime(2026, 12, 1, 5, tzinfo=timezone.utc).astimezone()  # same number, new time
        self.index.update(self.source)
        self.assertEqual(self.index.indexed()[-1], (3, int(self.times[3].timestamp())))


class SampleSearchTests(unittest.TestCase):
    def test_controller_search_and_open(self):
        c, _ = make(["Documents"])
        got = []
        c.searchChanged.connect(lambda: got.append(list(c.searchResults)))
        c.startSearch()
        c.setSearch("", False)                     # nothing typed: recently deleted
        self.assertEqual(c.searchResults[0]["path"], "Documents/meeting-notes.md")
        c.setSearch("notes", False)
        paths = [r["path"] for r in c.searchResults]
        self.assertEqual(paths[0], "notes.md")
        meeting = next(r for r in c.searchResults if r["path"] == "Documents/meeting-notes.md")
        self.assertEqual((meeting["section"], meeting["where"]), ("deleted", "Home › Documents"))
        self.assertTrue(meeting["meta"].startswith("Deleted · last seen"))

        c.previewLifeline("Documents/meeting-notes.md")
        self.assertEqual(c.lifeline["name"], "meeting-notes.md")
        c.openSearchResult("Documents/meeting-notes.md")
        self.assertTrue(c.fileMode)
        self.assertEqual(c.pathSegments, ["Home", "Documents"])
        self.assertFalse(c.isNow)                  # at its last snapshot
        c.closeVersions()
        self.assertIn("meeting-notes.md", [e["name"] for e in c.entries])

    def test_here_scope_and_folders(self):
        c, _ = make(["Pictures"])
        c.startSearch()
        c.setSearch("img", True)
        self.assertTrue(all(r["path"].startswith("Pictures/") for r in c.searchResults))
        c.setSearch("screenshots", False)
        c.openSearchResult("Pictures/Screenshots")
        self.assertEqual(c.pathSegments, ["Home", "Pictures", "Screenshots"])
        self.assertFalse(c.fileMode)
        self.assertTrue(c.isNow)


if __name__ == "__main__":
    unittest.main()
