# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Find files by name across every snapshot.

The index is a SQLite file in the user's cache, readable only by them. Each
folder path is stored once; each item is a name in a folder, flagged if it
exists now, with one *span* for each stretch of consecutive snapshots in
which it existed with the same size and modification time. So the index
grows with changes, not with snapshots times files. Snapshots never change,
so each is indexed once, oldest first; the live home folder is listed again
whenever a search starts, so current files are found at once.

Hidden folders (.cache, .local, ...) are not entered: they hold nearly all
of a typical home folder's entries and almost never what someone is looking
for. Snapshots that Snapper has removed are forgotten, along with any item
seen only in them.
"""

from __future__ import annotations

import bisect
import os
import sqlite3
import threading
from datetime import datetime

SCHEMA = 3
BATCH = 5000
OPEN = 1 << 62       # stands in for "still there" when comparing span ends

# Folders full of other people's files: matches inside them rank lower.
NOISY = ("node_modules", "site-packages", "__pycache__", "pkg/mod", "vendor")

_TABLES = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshots(number INTEGER NOT NULL, time INTEGER NOT NULL,
                                     PRIMARY KEY(number, time)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dirs(id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, dir INTEGER NOT NULL, name TEXT NOT NULL,
                                 fold TEXT NOT NULL, is_dir INTEGER NOT NULL,
                                 now INTEGER NOT NULL DEFAULT 0, now_size INTEGER, now_mtime INTEGER,
                                 UNIQUE(dir, name));
-- last NULL: still there, unchanged, in the newest indexed snapshot.
CREATE TABLE IF NOT EXISTS spans(item INTEGER NOT NULL, size INTEGER, mtime INTEGER,
                                 first INTEGER NOT NULL, last INTEGER);
CREATE INDEX IF NOT EXISTS spans_item ON spans(item, last);
CREATE INDEX IF NOT EXISTS spans_last ON spans(last);
"""

_TEMP = """
CREATE TEMP TABLE IF NOT EXISTS cur(dir TEXT, name TEXT, fold TEXT, is_dir INTEGER,
                                    size INTEGER, mtime INTEGER, PRIMARY KEY(dir, name)) WITHOUT ROWID;
CREATE TEMP TABLE IF NOT EXISTS curid(id INTEGER PRIMARY KEY, size INTEGER, mtime INTEGER);
"""


def default_path() -> str:
    from rewind.cachedir import cache_dir
    return os.path.join(cache_dir(), f"search-v{SCHEMA}.sqlite")


def remove_old_versions(path: str) -> None:
    """Delete index files left by earlier versions of the format."""
    import glob
    folder = os.path.dirname(path)
    for old in glob.glob(os.path.join(folder, "search-v*.sqlite*")):
        if not os.path.basename(old).startswith(f"search-v{SCHEMA}."):
            try:
                os.remove(old)
            except OSError:
                pass


class Index:
    """The search index. Each thread gets its own connection, so a long
    indexing transaction never blocks searches (WAL mode)."""

    def __init__(self, path: str, home: str) -> None:
        self.path = path
        self.home = home
        self._local = threading.local()
        # It lists file names: a private folder, and the file created private
        # before SQLite opens it (its -wal and -shm files follow its mode).
        from rewind.cachedir import private_dir
        private_dir(os.path.dirname(path))
        os.close(os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600))
        os.chmod(path, 0o600)
        db = self._db()
        stale = db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA
        if not stale:
            row = db.execute("SELECT value FROM meta WHERE key = 'home'").fetchone()
            stale = row is not None and row[0] != home
        if stale:
            db.executescript("DROP TABLE IF EXISTS meta; DROP TABLE IF EXISTS snapshots;"
                             "DROP TABLE IF EXISTS dirs; DROP TABLE IF EXISTS items;"
                             "DROP TABLE IF EXISTS spans; DROP TABLE IF EXISTS now_items;")
            db.executescript(_TABLES)
            db.execute(f"PRAGMA user_version = {SCHEMA}")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('home', ?)", (home,))
        db.commit()

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(self.path, timeout=30)
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = NORMAL")
            db.executescript(_TABLES)
            self._local.db = db
        return db

    def close(self) -> None:
        """Close this thread's connection."""
        db = getattr(self._local, "db", None)
        if db is not None:
            db.close()
            self._local.db = None

    # ----- building -----------------------------------------------------------

    def indexed(self) -> list[tuple[int, int]]:
        """(number, time) of the indexed snapshots, oldest first."""
        return self._db().execute("SELECT number, time FROM snapshots ORDER BY time").fetchall()

    def update(self, source, progress=None, stop=None) -> None:
        """Bring the index up to date: the live folder first, then any
        snapshots not indexed yet (oldest first). ``progress(done, total)``
        is called before the first snapshot and after each one; ``stop()``
        returning true ends the work between snapshots."""
        self.index_now(source)
        try:
            snaps = [(n, int(t.timestamp())) for n, t in source.snapshots()]
        except Exception:  # noqa: BLE001 - no history: current files are still searchable
            snaps = []
        snaps.sort(key=lambda s: s[1])
        have = self.indexed()
        current, had = set(snaps), set(have)
        newest = have[-1] if have else None
        if newest is not None and (newest not in current
                                   or any(s not in had and s[1] < newest[1] for s in snaps)):
            # The newest indexed snapshot is gone (Snapper reused its number) or
            # an older one appeared: the spans no longer line up, so start over.
            self._reset()
            have, newest = [], None
        gone = [s for s in have if s not in current]
        if gone:
            self._forget(gone)
        todo = [s for s in snaps if newest is None or s[1] > newest[1]]
        if progress:
            progress(0, len(todo))
        for k, (number, t) in enumerate(todo):
            if stop and stop():
                break
            self._add_snapshot(source, number, t, newest[1] if newest else None)
            newest = (number, t)
            if progress:
                progress(k + 1, len(todo))
        self._db().execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _load(self, db, rows) -> None:
        """Fill the temporary tables with one listing (see Source.walk)."""
        db.executescript(_TEMP)
        db.execute("DELETE FROM cur")
        batch = []
        for path, is_dir, size, mtime in rows:
            folder, _, name = path.rpartition("/")
            batch.append((folder, name, name.casefold(), int(is_dir), size, mtime))
            if len(batch) >= BATCH:
                db.executemany("INSERT OR REPLACE INTO cur VALUES (?, ?, ?, ?, ?, ?)", batch)
                batch.clear()
        if batch:
            db.executemany("INSERT OR REPLACE INTO cur VALUES (?, ?, ?, ?, ?, ?)", batch)
        db.execute("INSERT OR IGNORE INTO dirs(path) SELECT DISTINCT dir FROM cur")
        db.execute("""INSERT INTO items(dir, name, fold, is_dir)
                      SELECT d.id, c.name, c.fold, c.is_dir FROM cur c JOIN dirs d ON d.path = c.dir
                      WHERE true ON CONFLICT(dir, name) DO UPDATE SET is_dir = excluded.is_dir""")
        db.execute("DELETE FROM curid")
        db.execute("""INSERT INTO curid SELECT i.id, c.size, c.mtime
                      FROM cur c JOIN dirs d ON d.path = c.dir
                      JOIN items i ON i.dir = d.id AND i.name = c.name""")

    def index_now(self, source) -> None:
        db = self._db()
        with db:
            self._load(db, source.walk(None))
            db.execute("UPDATE items SET now = 0, now_size = NULL, now_mtime = NULL WHERE now = 1")
            db.execute("""UPDATE items SET now = 1,
                              now_size = (SELECT size FROM curid WHERE curid.id = items.id),
                              now_mtime = (SELECT mtime FROM curid WHERE curid.id = items.id)
                          WHERE id IN (SELECT id FROM curid)""")
            self._drop_unused(db)

    def _add_snapshot(self, source, number: int, t: int, prev: int | None) -> None:
        db = self._db()
        with db:
            # Folders only appear and disappear; their dates change with their contents.
            self._load(db, ((p, d, None if d else s, None if d else m)
                            for p, d, s, m in source.walk(number)))
            if prev is not None:
                # Close the spans of items that are gone or changed.
                db.execute("""UPDATE spans SET last = ? WHERE last IS NULL AND NOT EXISTS (
                                  SELECT 1 FROM curid WHERE curid.id = spans.item
                                  AND curid.size IS spans.size AND curid.mtime IS spans.mtime)""",
                           (prev,))
            # Open spans for items that are new or changed.
            db.execute("""INSERT INTO spans(item, size, mtime, first, last)
                          SELECT id, size, mtime, ?, NULL FROM curid
                          WHERE NOT EXISTS (SELECT 1 FROM spans s
                                            WHERE s.item = curid.id AND s.last IS NULL)""", (t,))
            db.execute("INSERT INTO snapshots VALUES (?, ?)", (number, t))

    @staticmethod
    def _drop_unused(db) -> None:
        db.execute("""DELETE FROM items WHERE now = 0
                      AND NOT EXISTS (SELECT 1 FROM spans WHERE spans.item = items.id)""")
        db.execute("DELETE FROM dirs WHERE NOT EXISTS (SELECT 1 FROM items WHERE items.dir = dirs.id)")

    def _forget(self, gone: list[tuple[int, int]]) -> None:
        db = self._db()
        with db:
            db.executemany("DELETE FROM snapshots WHERE number = ? AND time = ?", gone)
            db.execute("""DELETE FROM spans WHERE last IS NOT NULL AND NOT EXISTS (
                              SELECT 1 FROM snapshots WHERE time BETWEEN spans.first AND spans.last)""")
            self._drop_unused(db)

    def _reset(self) -> None:
        db = self._db()
        with db:
            db.execute("DELETE FROM spans")
            db.execute("DELETE FROM snapshots")
            self._drop_unused(db)

    # ----- searching ----------------------------------------------------------

    # same_now: the current file matches the newest snapshot's version.
    _SELECT = f"""SELECT d.path, i.name, i.is_dir, i.now, i.now_mtime,
                         MIN(s.first), MAX(COALESCE(s.last, {OPEN})), COUNT(s.item),
                         MAX(s.last IS NULL AND s.size IS i.now_size AND s.mtime IS i.now_mtime)
                  FROM items i JOIN dirs d ON d.id = i.dir LEFT JOIN spans s ON s.item = i.id"""

    @staticmethod
    def _scope(base: str) -> tuple[str, list]:
        if not base:
            return "", []
        # "0" sorts right after "/", so this is everything below base.
        return " AND (d.path = ? OR (d.path > ? AND d.path < ?))", [base, base + "/", base + "0"]

    def search(self, text: str, base: str = "", *, show_hidden: bool = False,
               limit: int = 200) -> list[dict]:
        """Items whose name contains every word of ``text`` (any order, any
        case), under folder ``base`` ("" = everywhere). Best matches first."""
        query = text.casefold().strip()
        terms = query.split()
        if not terms:
            return []
        scope, scope_args = self._scope(base)
        rows = self._db().execute(
            f"{self._SELECT} WHERE {' AND '.join('instr(i.fold, ?) > 0' for _ in terms)}{scope}"
            " GROUP BY i.id LIMIT 5000", terms + scope_args).fetchall()
        out = self._rows(rows, show_hidden)

        def rank(r):
            name = os.path.basename(r["path"]).casefold()
            stem = name.rsplit(".", 1)[0] if "." in name[1:] else name
            quality = 0 if query in (name, stem) else 1 if name.startswith(terms[0]) else 2
            noisy = any(f"/{n}/" in f"/{r['path']}/" for n in NOISY)
            return (noisy, quality, -r["recent"], len(r["path"]), r["path"])
        out.sort(key=rank)
        return out[:limit]

    def recently_deleted(self, base: str = "", *, show_hidden: bool = False,
                         limit: int = 12) -> list[dict]:
        """What disappeared most recently and is still in a snapshot; a deleted
        folder stands in for everything that was inside it."""
        scope, scope_args = self._scope(base)
        rows = self._db().execute(
            f"{self._SELECT} WHERE i.now = 0{scope} GROUP BY i.id"
            f" ORDER BY MAX(COALESCE(s.last, {OPEN})) DESC LIMIT 2000", scope_args).fetchall()
        out = self._rows(rows, show_hidden)
        paths = {r["path"] for r in out}
        top = [r for r in out if not any(a in paths for a in _ancestors(r["path"]))]
        top.sort(key=lambda r: -r["recent"])
        return top[:limit]

    def _rows(self, rows, show_hidden: bool) -> list[dict]:
        times = [t for _, t in self.indexed()]
        newest = times[-1] if times else 0
        out = []
        for folder, name, is_dir, now, now_mtime, first, last, spans, same_now in rows:
            if not show_hidden and name.startswith("."):
                continue
            seen = None
            if spans:
                seen = _at_or_before(times, newest if last >= OPEN else last)
                if seen is None and not now:
                    continue     # only in snapshots that are gone
            out.append({"path": f"{folder}/{name}" if folder else name, "isDir": bool(is_dir),
                        "existsNow": bool(now), "lastSeen": seen,
                        "firstSeen": _at_or_after(times, first) if spans else None,
                        # Edited since the newest snapshot: that is one more version.
                        "versions": spans + (1 if spans and now and not is_dir and not same_now else 0),
                        # Current items rank by when they were last modified.
                        "recent": (now_mtime or 0) // 1_000_000_000 if now else (seen or 0)})
        return out


def _ancestors(path: str):
    parts = path.split("/")
    for i in range(1, len(parts)):
        yield "/".join(parts[:i])


def _at_or_before(times: list[int], t: int) -> int | None:
    i = bisect.bisect_right(times, t)
    return times[i - 1] if i else None


def _at_or_after(times: list[int], t: int) -> int | None:
    i = bisect.bisect_left(times, t)
    return times[i] if i < len(times) else None


def describe(row: dict, now: datetime, *, icon) -> dict:
    """A search result as the interface shows it."""
    from rewind import timefmt
    path = row["path"]
    parent = path.rpartition("/")[0]
    name = os.path.basename(path)

    def when(t):
        return timefmt.short_caption(datetime.fromtimestamp(t).astimezone(), now)

    if not row["existsNow"]:
        meta = f"Deleted · last seen {when(row['lastSeen'])}"
    elif row["isDir"]:
        meta = "Folder"
    elif not row["versions"]:
        meta = "New since the last snapshot"
    else:
        changes = row["versions"] - 1
        meta = "Unchanged" if changes == 0 else "Changed once" if changes == 1 \
            else f"Changed {changes} times"
    return {"path": path, "name": name, "parent": parent,
            "where": " › ".join(["Home"] + (parent.split("/") if parent else [])),
            "isDir": row["isDir"], "existsNow": row["existsNow"],
            "section": "now" if row["existsNow"] else "deleted",
            "meta": meta, "lastSeen": row["lastSeen"] or 0,
            "icon": "folder" if row["isDir"] else icon(name)}
