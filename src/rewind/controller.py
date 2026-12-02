# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Application state exposed to QML: selected time, folder, entries, selection.

Folder contents come from a source (rewind.source) and are loaded by a
loader (rewind.loader) off the UI thread. The previous view stays on screen
until the new one is ready, so each change animates exactly once.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Property, QMimeDatabase, QObject, QTimer, Signal, Slot

from rewind import timefmt
from rewind.source import Entry, SnapshotGone, SourceProblem

_mime = QMimeDatabase()


@dataclass(frozen=True)
class Point:
    number: int | None  # None = now
    time: datetime


def _file_icon(name: str) -> str:
    mt = _mime.mimeTypeForFile(name, QMimeDatabase.MatchMode.MatchExtension)
    return f"{mt.iconName()}|{mt.genericIconName()}|unknown"


def _size_text(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "bytes":
                return "1 byte" if int(n) == 1 else f"{int(n)} bytes"
            return f"{n:.1f} {unit}".replace(".0 ", " ")
        n /= 1024
    return ""


_PROBLEMS = {
    "nohelper": ("Rewind isn’t fully installed",
                 "Its helper for reading snapshots is missing, so only your current files "
                 "are shown."),
    "noconfig": ("Home snapshots aren’t set up",
                 "This computer doesn’t take Snapper snapshots of your home folder, so there "
                 "is no history to show yet."),
    "denied": ("History isn’t available here",
               "This session isn’t allowed to read snapshots, for example because it is "
               "a remote login."),
    "sandboxed": ("History isn’t available in a sandbox",
                  "Rewind was started from a sandboxed environment (such as a Flatpak or "
                  "firejail), which may not read your home folder’s history. Start it from "
                  "your desktop instead."),
    "unavailable": ("History couldn’t be loaded", ""),
}


class Controller(QObject):
    timeChanged = Signal()
    snapshotsChanged = Signal()
    folderChanged = Signal()
    contentChanged = Signal()
    selectionChanged = Signal()
    busyChanged = Signal()
    historyChanged = Signal()
    hiddenChanged = Signal()
    restoringChanged = Signal()
    restoreFinished = Signal("QVariantMap")
    undoFinished = Signal("QVariantMap")
    compareReady = Signal("QVariantMap")
    checksumsReady = Signal("QVariantMap")
    fileModeChanged = Signal()
    versionsChanged = Signal()
    versionChanged = Signal()                # selected or pinned version
    versionFaceReady = Signal("QVariantMap")  # one version's card contents
    lifelineChanged = Signal()
    searchChanged = Signal()                  # results or status
    _indexProgress = Signal(int, int)         # from the indexing thread
    message = Signal("QVariantMap")          # a brief notice for the toast
    onlyChangesChanged = Signal()

    def __init__(self, source, loader, *, now: datetime | None = None,
                 parts: list[str] | None = None, select: str | None = None,
                 notice: str = "", special_icons: dict | None = None,
                 motion_factor: float = 1.0, sample_mode: bool = False,
                 sample_badge: bool | None = None, index_path: str | None = None) -> None:
        super().__init__()
        self._source = source
        self._loader = loader
        self._now = now or datetime.now().astimezone()
        self._points = [Point(None, self._now)]
        self._index = 0
        self._parts: list[str] = list(parts or [])
        self._selection: list[str] = [select] if select else []
        self._notice = notice
        self._special = special_icons or {}
        self._motion = motion_factor
        self._sample = sample_mode
        self._sample_badge = sample_mode if sample_badge is None else sample_badge
        self._show_hidden = False
        self._only_changes = False
        self._problem = ""
        self._problem_detail = ""
        self._generation = 0
        self._busy = False
        self._view = {"state": "ok", "entries": [], "absent": _no_absent()}
        self._restoring = 0
        self._last_restore: dict | None = None   # {"steps", "parts", "dests"}
        self._rows = self._build_rows()
        self._snapshots_known = False
        # File mode: one file's versions in the deck instead of the folder.
        self._file: str | None = None
        self._file_gen = 0
        self._versions: list[dict] = []
        self._versions_info: dict = _no_versions()
        self._versions_loading = False
        self._vindex = 0
        self._pin = -1
        # The selected item's life across the timeline, drawn on it.
        self._lifeline: dict = {}
        self._life_key: tuple | None = None
        self._life_gen = 0
        # Search: built on first use (see rewind.search).
        self._index_path = index_path
        self._search_index = None
        self._index_loader = self._query_loader = None
        self._index_source = None
        self._index_tmp = None
        self._indexing = False
        self._search_stopping = False
        self._search_text = ""
        self._search_base = ""
        self._search_gen = 0
        self._search_results: list[dict] = []
        self._search_status = ""
        self._search_ready = False
        self._indexProgress.connect(self._on_index_progress)

        self._busy_timer = QTimer(self, singleShot=True, interval=250)
        self._busy_timer.timeout.connect(self._show_busy)
        loader.finished.connect(self._on_result)
        self.selectionChanged.connect(self._request_lifeline)
        self.snapshotsChanged.connect(self._request_lifeline)
        loader.submit("snapshots", 0, source.snapshots)
        self._request_view()

    # ----- loading ----------------------------------------------------------

    def _request_view(self) -> None:
        self._generation += 1
        points, index, parts = list(self._points), self._index, list(self._parts)
        source, special = self._source, self._special
        self._busy_timer.start()
        self._loader.submit("view", self._generation,
                            lambda: _load_view(source, points, index, parts, special, self._now))

    def _show_busy(self) -> None:
        if not self._busy:
            self._busy = True
            self.busyChanged.emit()

    @Slot(str, int, object)
    def _on_result(self, kind: str, generation: int, result) -> None:
        if kind == "snapshots":
            self._on_snapshots(result)
        elif kind == "restore":
            self._on_restored(*result) if isinstance(result, tuple) else self._on_restored(None, result)
        elif kind == "undo":
            self._on_undone(result)
        elif kind == "open":
            self._on_opened(result)
        elif kind == "compare":
            self._on_compared(result)
        elif kind == "checksums":
            self._on_checksums(result)
        elif kind == "versions":
            self._on_versions(generation, result)
        elif kind == "index":
            self._on_indexed(result)
        elif kind == "search":
            if generation == self._search_gen:
                if isinstance(result, Exception):
                    self._search_results = []
                    self._search_status = f"Search failed: {result}"
                else:
                    self._search_results = result
                self._search_ready = True
                self.searchChanged.emit()
        elif kind == "lifeline":
            if generation == self._life_gen:
                self._lifeline = {} if isinstance(result, Exception) else result
                self.lifelineChanged.emit()
        elif kind.startswith("face:"):
            if generation == self._file_gen and self._file is not None:
                self.versionFaceReady.emit(result)
        elif generation == self._generation:
            self._busy_timer.stop()
            if self._busy:
                self._busy = False
                self.busyChanged.emit()
            if isinstance(result, Exception):
                result = {"state": "absent", "entries": [],
                          "absent": {**_no_absent(), "title": "This folder couldn’t be read",
                                     "detail": str(result)}}
            self._view = result
            visible = {e["name"] for e in self._visible_entries()}
            kept = [n for n in self._selection if n in visible]
            self.contentChanged.emit()
            if kept != self._selection:
                self._selection = kept
                self.selectionChanged.emit()

    def _on_snapshots(self, result) -> None:
        self._snapshots_known = True
        if isinstance(result, SourceProblem):
            self._problem = result.kind
            self._problem_detail = str(result)
            self.historyChanged.emit()
            self._load_versions()
            return
        if isinstance(result, Exception):
            self._problem, self._problem_detail = "unavailable", str(result)
            self.historyChanged.emit()
            self._load_versions()
            return
        at_now = self._points[self._index].number is None
        self._points = [Point(n, t) for n, t in result] + [Point(None, self._now)]
        if at_now:
            self._index = len(self._points) - 1
        self._rows = self._build_rows()
        self.snapshotsChanged.emit()
        self.timeChanged.emit()
        if not result:
            self._problem, self._problem_detail = "noconfig", ""
            self.historyChanged.emit()
        self._load_versions()

    # ----- time -------------------------------------------------------------

    def _build_rows(self) -> list[dict]:
        rows = []
        for p in self._points[:-1]:
            rows.append({"label": timefmt.item_label(p.time, self._now),
                         "group": timefmt.group_label(p.time, self._now),
                         "isNow": False, "number": p.number})
        rows.append({"label": "Now", "group": "Today", "isNow": True, "number": 0})
        return rows

    def _set_time_index(self, i: int) -> None:
        i = max(0, min(int(i), len(self._points) - 1))
        if i == self._index:
            return
        self._index = i
        self.timeChanged.emit()
        self._request_view()

    def _is_now(self) -> bool:
        return self._points[self._index].number is None

    def _caption(self) -> str:
        return "Now" if self._is_now() else timefmt.caption(self._points[self._index].time, self._now)

    def _caption_detail(self) -> str:
        if self._is_now():
            return "Your current files"
        return timefmt.relative(self._points[self._index].time, self._now)

    snapshots = Property("QVariantList", lambda self: self._rows, notify=snapshotsChanged)
    timeIndex = Property(int, lambda self: self._index, _set_time_index, notify=timeChanged)
    isNow = Property(bool, _is_now, notify=timeChanged)
    caption = Property(str, _caption, notify=timeChanged)
    captionDetail = Property(str, _caption_detail, notify=timeChanged)

    @Slot()
    def earlier(self) -> None:
        if self._file is not None:
            self._set_version(self._vindex - 1)
        else:
            self._set_time_index(self._index - 1)

    @Slot()
    def later(self) -> None:
        if self._file is not None:
            self._set_version(self._vindex + 1)
        else:
            self._set_time_index(self._index + 1)

    @Slot()
    def goNow(self) -> None:  # noqa: N802
        if self._file is not None:
            self._set_version(len(self._versions) - 1)
        else:
            self._set_time_index(len(self._points) - 1)

    # ----- history availability ----------------------------------------------

    historyProblem = Property(str, lambda self: self._problem, notify=historyChanged)
    historyProblemTitle = Property(
        str, lambda self: _PROBLEMS.get(self._problem, ("", ""))[0], notify=historyChanged)
    historyProblemDetail = Property(
        str, lambda self: _PROBLEMS.get(self._problem, ("", ""))[1] or self._problem_detail,
        notify=historyChanged)

    # ----- folder -----------------------------------------------------------

    def _visible_entries(self) -> list[dict]:
        entries = self._view["entries"]
        if not self._show_hidden:
            entries = [e for e in entries if not e["name"].startswith(".")]
        if self._only_changes and not self._is_now():
            # Folders stay: they may contain changes further down.
            entries = [e for e in entries if e["isDir"] or e["deletedSince"] or e["changedSince"]]
        return entries

    def _state(self) -> str:
        state = self._view["state"]
        if state == "ok" and not self._visible_entries():
            return "nochanges" if self._only_changes and self._view["entries"] \
                and not self._is_now() else "empty"
        return state

    def _item_count(self) -> str:
        if self._state() != "ok":
            return ""
        n = len(self._visible_entries())
        return "1 item" if n == 1 else f"{n} items"

    def _folder_title(self) -> str:
        return self._parts[-1] if self._parts else "Home"

    def _folder_icon(self) -> str:
        if not self._parts:
            return "user-home"
        return (self._special.get(tuple(self._parts)) or "folder") + "|folder"

    def _absent(self, key: str):
        return self._view["absent"][key]

    entries = Property("QVariantList", _visible_entries, notify=contentChanged)
    folderState = Property(str, _state, notify=contentChanged)
    absentTitle = Property(str, lambda self: self._absent("title"), notify=contentChanged)
    absentDetail = Property(str, lambda self: self._absent("detail"), notify=contentChanged)
    absentAction = Property(str, lambda self: self._absent("action"), notify=contentChanged)
    absentIcon = Property(str, lambda self: self._absent("icon"), notify=contentChanged)
    itemCountText = Property(str, _item_count, notify=contentChanged)
    pathSegments = Property("QVariantList", lambda self: ["Home"] + self._parts, notify=folderChanged)
    folderTitle = Property(str, _folder_title, notify=folderChanged)
    folderIcon = Property(str, _folder_icon, notify=folderChanged)
    folderKey = Property(str, lambda self: "/".join(self._parts), notify=folderChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)

    def _set_parts(self, parts: list[str], select: list[str] | None = None) -> None:
        self._parts = parts
        self._selection = select or []
        self.folderChanged.emit()
        self.selectionChanged.emit()
        self._request_view()

    @Slot(str)
    def openEntry(self, name: str) -> None:  # noqa: N802
        """Double-click or Enter: folders open, files show all their versions."""
        entry = next((e for e in self._view["entries"] if e["name"] == name), None)
        if entry is None:
            return
        if entry["isDir"]:
            self._set_parts(self._parts + [name])
        else:
            self.openVersions(name)

    @Slot()
    def goUp(self) -> None:  # noqa: N802
        if self._file is not None:
            self.closeVersions()
        elif self._parts:
            self._set_parts(self._parts[:-1], [self._parts[-1]])

    @Slot(int)
    def goToDepth(self, depth: int) -> None:  # noqa: N802
        if self._file is not None:
            self.closeVersions()
        if 0 <= depth < len(self._parts):
            self._set_parts(self._parts[:depth], [self._parts[depth]])

    @Slot()
    def followAbsentAction(self) -> None:  # noqa: N802
        target = self._absent("target")
        if target >= 0:
            self._set_time_index(target)

    def _set_show_hidden(self, value: bool) -> None:
        if value != self._show_hidden:
            self._show_hidden = bool(value)
            self.hiddenChanged.emit()
            self.contentChanged.emit()

    showHidden = Property(bool, lambda self: self._show_hidden, _set_show_hidden,
                          notify=hiddenChanged)

    def _set_only_changes(self, value: bool) -> None:
        if value != self._only_changes:
            self._only_changes = bool(value)
            self.onlyChangesChanged.emit()
            self.contentChanged.emit()

    onlyChanges = Property(bool, lambda self: self._only_changes, _set_only_changes,
                           notify=onlyChangesChanged)

    # ----- opening and comparing ---------------------------------------------

    @Slot(str)
    def openFile(self, name: str) -> None:  # noqa: N802
        """Open the version on screen with the user's default application."""
        self.openVersion(name, "current" if self._is_now() else "old")

    @Slot()
    def openShown(self) -> None:  # noqa: N802
        """Ctrl+O: open the version on screen in its application."""
        if self._file is not None:
            if self._versions:
                self.openSnapshotVersion(self._file, self._versions[self._vindex]["number"])
            return
        entries = [e for e in self._visible_entries() if e["name"] in self._selection]
        if len(entries) == 1 and not entries[0]["isDir"]:
            self.openFile(entries[0]["name"])

    @Slot(str, str)
    def openVersion(self, name: str, which: str) -> None:  # noqa: N802
        if which == "current":
            _open_path(self._source.live_path(self._parts, name))
            return
        point, parts, source = self._points[self._index], list(self._parts), self._source
        if point.number is None:
            _open_path(source.live_path(parts, name))
            return
        stamp = timefmt.short_stamp(point.time)
        self._loader.submit("open", 0, lambda: source.open_copy(point.number, parts, name, stamp),
                            replace=False)

    def _on_opened(self, result) -> None:
        if isinstance(result, Exception):
            title = "Couldn’t open this version"
            if isinstance(result, IsADirectoryError):
                title = "Folders open inside Rewind"
            self.message.emit({"title": title, "detail": str(result)})
        else:
            _open_path(result)

    @Slot(str)
    def compare(self, name: str) -> None:
        point, parts, source = self._points[self._index], list(self._parts), self._source
        if point.number is None:
            return
        when, now = self._caption(), self._now
        stamp = timefmt.short_stamp(point.time)

        def job():
            from rewind import diffing
            raw = source.compare(point.number, parts, name,
                                 text_limit=diffing.TEXT_LIMIT, hash_limit=HASH_LIMIT)
            return _format_compare(name, when, raw, now, source, point.number, parts, stamp)
        self._loader.submit("compare", 0, job, replace=False)

    @Slot(str, int, int)
    def computeChecksums(self, name: str, number: int, other: int) -> None:  # noqa: N802
        """Checksums of two versions (snapshot numbers; 0 means now)."""
        parts, source = list(self._parts), self._source
        a, b = number or None, other or None
        self._loader.submit("checksums", 0,
                            lambda: {"name": name, **source.checksums(a, parts, name, other=b)},
                            replace=False)

    # ----- file history ------------------------------------------------------

    def _point(self, number: int) -> Point | None:
        """The timeline point for a snapshot number (0 = now)."""
        return next((p for p in self._points if (p.number or 0) == number), None)

    def _when(self, point: Point) -> str:
        return "Now" if point.number is None else timefmt.caption(point.time, self._now)

    # ----- the selected item's lifeline -------------------------------------

    def _request_lifeline(self, *, force: bool = False, target: tuple | None = None) -> None:
        """When one item is selected (or a search result is hovered: ``target``
        = (parts, name)), find where it existed and changed across the timeline
        (one lookup per snapshot, by size and modification time)."""
        if target is not None:
            parts, name = list(target[0]), target[1]
        else:
            parts = list(self._parts)
            name = self._selection[0] if len(self._selection) == 1 else None
        key = (tuple(parts), name, len(self._points)) if name else None
        if key == self._life_key and not force:
            return
        self._life_key = key
        self._life_gen += 1
        if name is None:
            if self._lifeline:
                self._lifeline = {}
                self.lifelineChanged.emit()
            return
        points, source, now = list(self._points), self._source, self._now

        def job():
            return _lifeline(name, [source.entry(p.number, parts, name) for p in points],
                             points, now)
        self._loader.submit("lifeline", self._life_gen, job)

    lifeline = Property("QVariantMap", lambda self: self._lifeline, notify=lifelineChanged)

    # ----- search ------------------------------------------------------------

    @Slot()
    def startSearch(self) -> None:  # noqa: N802
        """The search field opened: make sure the index exists and is up to date
        (current files first, then any new snapshots, in the background)."""
        if self._search_index is None:
            from rewind import search
            path = self._index_path
            if path is None and self._sample:
                import tempfile
                self._index_tmp = tempfile.TemporaryDirectory(prefix="rewind-search-")
                path = os.path.join(self._index_tmp.name, "sample.sqlite")
            try:
                if path is None:
                    path = search.default_path()
                    search.remove_old_versions(path)
                self._search_index = search.Index(path, self._source.home)
            except Exception as e:  # noqa: BLE001 - unwritable cache, corrupt file, ...
                self._search_status = f"Search isn’t available: {e}"
                self.searchChanged.emit()
                return
            self._index_loader, self._query_loader = type(self._loader)(), type(self._loader)()
            self._index_loader.finished.connect(self._on_result)
            self._query_loader.finished.connect(self._on_result)
        if self._indexing:
            return
        self._indexing = True
        index, progress = self._search_index, self._indexProgress

        def job():
            if self._index_source is None:
                self._index_source = self._source.fork()   # this thread's own connection
            index.update(self._index_source, progress=progress.emit,
                         stop=lambda: self._search_stopping)
            return True
        self._index_loader.submit("index", 0, job)

    def _on_index_progress(self, done: int, total: int) -> None:
        self._search_status = f"Searching your snapshots… {done} of {total}" if done < total else ""
        self.searchChanged.emit()
        self._run_search()      # results improve as history is added

    def _on_indexed(self, result) -> None:
        self._indexing = False
        self._search_status = f"Search isn’t complete: {result}" if isinstance(result, Exception) else ""
        self.searchChanged.emit()
        self._run_search()

    @Slot(str, bool)
    def setSearch(self, text: str, here: bool) -> None:  # noqa: N802
        """Find as you type: names containing every word of ``text``, everywhere
        or (``here``) in the current folder. With no text: recently deleted."""
        self._search_text = text
        self._search_base = "/".join(self._parts) if here else ""
        self._run_search()

    def _run_search(self) -> None:
        if self._search_index is None or self._query_loader is None:
            return
        from rewind import search
        self._search_gen += 1
        index, text, base, hidden, now = (self._search_index, self._search_text, self._search_base,
                                          self._show_hidden, self._now)

        def job():
            rows = index.search(text, base, show_hidden=hidden) if text.strip() \
                else index.recently_deleted(base, show_hidden=hidden)
            rows = [search.describe(r, now, icon=_file_icon) for r in rows]
            rows.sort(key=lambda r: r["section"] != "now")   # stable: rank order within each
            return rows
        self._query_loader.submit("search", self._search_gen, job)

    @Slot(str)
    def previewLifeline(self, path: str) -> None:  # noqa: N802
        """Light up the timeline for a search result (a path from the home folder)."""
        parts = path.split("/")
        self._request_lifeline(target=(parts[:-1], parts[-1]))

    @Slot()
    def endSearch(self) -> None:  # noqa: N802
        self._request_lifeline(force=True)   # back to the selection's lifeline

    def _point_index_at(self, t: int) -> int:
        """The timeline index of the snapshot taken at epoch ``t`` (else the latest before)."""
        best = 0
        for i, p in enumerate(self._points[:-1]):
            if int(p.time.timestamp()) <= t:
                best = i
        return best

    def _go_to_item(self, path: str, index: int | None) -> tuple[list[str], str]:
        parts = path.split("/")
        name = parts.pop()
        if self._file is not None:
            self._leave_file_mode()
        if index is not None:
            self._index = max(0, min(index, len(self._points) - 1))
            self.timeChanged.emit()
        self._set_parts(parts, [name])
        return parts, name

    @Slot(str)
    def openSearchResult(self, path: str) -> None:  # noqa: N802
        """Enter on a result: a folder opens (at its last snapshot if it's gone);
        a file shows its versions (a deleted one from its last snapshot)."""
        row = next((r for r in self._search_results if r["path"] == path), None)
        gone = row is not None and not row["existsNow"] and row["lastSeen"]
        index = self._point_index_at(row["lastSeen"]) if gone else None
        if row is not None and row["isDir"]:
            parts, name = self._go_to_item(path, index if gone else len(self._points) - 1)
            self._set_parts(parts + [name])
        else:
            _, name = self._go_to_item(path, index)
            self.openVersions(name)

    @Slot(str, int)
    def showSearchItemAt(self, path: str, index: int) -> None:  # noqa: N802
        """A click on the lit timeline while searching: that item's folder at that time."""
        self._go_to_item(path, index)

    searchResults = Property("QVariantList", lambda self: self._search_results, notify=searchChanged)
    searchStatus = Property(str, lambda self: self._search_status, notify=searchChanged)
    searchReady = Property(bool, lambda self: self._search_ready, notify=searchChanged)

    # ----- file mode: one file's versions -------------------------------------

    @Slot(str)
    def openVersions(self, name: str) -> None:  # noqa: N802
        """Show every distinct version of ``name`` (in the current folder) in the deck."""
        if not name:
            return
        self._file = name
        self._versions, self._versions_info = [], _no_versions(name)
        self._vindex, self._pin = 0, -1
        self._versions_loading = True
        self._selection = [name]
        self.selectionChanged.emit()
        self.fileModeChanged.emit()
        self.versionsChanged.emit()
        self.versionChanged.emit()
        self._load_versions()

    def _load_versions(self, *, select_current: bool = False) -> None:
        if self._file is None or not self._snapshots_known:
            return  # loads when the timeline is known
        self._file_gen += 1
        name, points, parts = self._file, list(self._points), list(self._parts)
        source, now, at = self._source, self._now, self._index

        def job():
            from rewind import history
            vps = []
            for i, p in enumerate(points):
                st, sha = source.version_info(p.number, parts, name, history.HASH_EXACT)
                vps.append(history.VersionPoint(i, p.number, p.time, st, sha))
            return _format_versions(name, history.group_versions(vps), now,
                                    len(points) - 1 if select_current else at)
        self._loader.submit("versions", self._file_gen, job)

    def _on_versions(self, generation: int, result) -> None:
        if generation != self._file_gen or self._file is None:
            return
        self._versions_loading = False
        if isinstance(result, Exception) or not result["rows"]:
            name = self._file
            self._leave_file_mode()
            detail = str(result) if isinstance(result, Exception) else \
                "It may have existed only between snapshots."
            title = "Couldn’t load this file’s versions" if isinstance(result, Exception) \
                else f"“{name}” isn’t in any snapshot"
            self.message.emit({"title": title, "detail": detail})
            return
        self._versions = result["rows"]
        self._versions_info = result["info"]
        self._vindex = result["start"]
        self._pin = -1
        self.versionsChanged.emit()
        self.versionChanged.emit()

    def _leave_file_mode(self) -> int:
        """Back to the folder; returns the timeline index of the version on screen."""
        target = self._index
        if self._versions:
            target = self._versions[self._vindex]["lastIndex"]
        name = self._file
        self._file = None
        self._file_gen += 1      # drop results still on their way
        self._versions, self._versions_info = [], _no_versions()
        self._vindex, self._pin = 0, -1
        self._versions_loading = False
        self.fileModeChanged.emit()
        self.versionsChanged.emit()
        self.versionChanged.emit()
        if name:
            self._selection = [name]
            self.selectionChanged.emit()
        return target

    @Slot()
    def closeVersions(self) -> None:  # noqa: N802
        """Back to the folder, at the time of the version on screen, with the file selected."""
        if self._file is not None:
            self._set_time_index(self._leave_file_mode())

    def _set_version(self, i: int) -> None:
        i = max(0, min(int(i), len(self._versions) - 1))
        if i != self._vindex and self._versions:
            self._vindex = i
            self.versionChanged.emit()

    @Slot()
    def togglePin(self) -> None:  # noqa: N802
        """Pin the version on screen: every other version is then compared with it."""
        if self._versions:
            self._pin = -1 if self._pin == self._vindex else self._vindex
            self.versionChanged.emit()

    @Slot()
    def clearPin(self) -> None:  # noqa: N802
        if self._pin >= 0:
            self._pin = -1
            self.versionChanged.emit()

    def _face_base(self, k: int) -> int:
        if 0 <= self._pin != k:
            return self._pin
        return k - 1

    @Slot(int)
    def requestVersionFace(self, k: int) -> None:  # noqa: N802
        """Load what card ``k`` shows: its contents, marked against the previous
        version or the pinned one. Answers with versionFaceReady."""
        if self._file is None or not 0 <= k < len(self._versions):
            return
        base = self._face_base(k)
        row = self._versions[k]
        base_row = self._versions[base] if base >= 0 else None
        if base_row is None:
            label = "First version in your snapshots"
        elif base == self._pin:
            label = f"Compared with {base_row['short']}"
        else:
            label = f"Changes since {base_row['short']}"
        key, name, parts, source, now = f"{k}:{base}", self._file, list(self._parts), self._source, self._now
        number = row["number"]
        base_number = base_row["number"] if base_row else None
        point = self._point(number)
        stamp = timefmt.short_stamp(point.time) if point is not None else ""

        def job():
            try:
                face = _version_face(source, parts, name, number, base_number, now, stamp)
            except Exception as e:  # noqa: BLE001 - shown on the card
                face = {"kind": "message", "message": f"This version couldn’t be read: {e}",
                        "summary": ""}
            return {**face, "key": key, "label": label}
        self._loader.submit(f"face:{key}", self._file_gen, job)

    def _version_caption(self) -> str:
        if not self._versions:
            return ""
        row = self._versions[self._vindex]
        return row["when"]

    def _version_caption_detail(self) -> str:
        if not self._versions:
            return ""
        n = len(self._versions)
        return f"version {self._vindex + 1} of {n}"

    fileMode = Property(bool, lambda self: self._file is not None, notify=fileModeChanged)
    fileName = Property(str, lambda self: self._file or "", notify=fileModeChanged)
    fileIcon = Property(str, lambda self: _file_icon(self._file) if self._file else "",
                        notify=fileModeChanged)
    versions = Property("QVariantList", lambda self: self._versions, notify=versionsChanged)
    versionsInfo = Property("QVariantMap", lambda self: self._versions_info, notify=versionsChanged)
    versionsLoading = Property(bool, lambda self: self._versions_loading, notify=versionsChanged)
    versionIndex = Property(int, lambda self: self._vindex, _set_version, notify=versionChanged)
    pinIndex = Property(int, lambda self: self._pin, notify=versionChanged)
    versionCaption = Property(str, _version_caption, notify=versionChanged)
    versionCaptionDetail = Property(str, _version_caption_detail, notify=versionChanged)

    @Slot(str, int)
    def openSnapshotVersion(self, name: str, number: int) -> None:  # noqa: N802
        point, parts, source = self._point(number), list(self._parts), self._source
        if point is None:
            return
        if point.number is None:
            _open_path(source.live_path(parts, name))
            return
        stamp = timefmt.short_stamp(point.time)
        self._loader.submit("open", 0, lambda: source.open_copy(point.number, parts, name, stamp),
                            replace=False)

    @Slot(str, int, result="QVariantMap")
    def versionRestorePlan(self, name: str, number: int) -> dict:  # noqa: N802
        """Like restorePlan, for one version picked in file history."""
        point = self._point(number)
        if point is None or point.number is None:
            return {"count": 0, "names": [], "conflicts": []}
        exists = os.path.lexists(self._source.live_path(self._parts, name))
        stem, ext = os.path.splitext(name)
        return {"names": [name], "count": 1, "conflicts": [name] if exists else [],
                "keepBothName": f"{stem} ({timefmt.short_stamp(point.time)}){ext}" if exists else "",
                "folder": self._folder_title(), "when": self._when(point), "number": number}

    @Slot(str, int, str)
    def restoreVersion(self, name: str, number: int, policy: str) -> None:  # noqa: N802
        point = self._point(number)
        if point is None or point.number is None:
            return
        parts, source = list(self._parts), self._source
        stamp = timefmt.short_stamp(point.time)
        self._restoring += 1
        self.restoringChanged.emit()
        self._loader.submit(
            "restore", 0,
            lambda: (parts, source.restore(point.number, parts, [name], policy, stamp)),
            replace=False)

    def _on_checksums(self, result) -> None:
        if isinstance(result, Exception):
            self.message.emit({"title": "Couldn’t calculate checksums", "detail": str(result)})
        else:
            self.checksumsReady.emit(result)

    def _on_compared(self, result) -> None:
        if isinstance(result, Exception):
            self.message.emit({"title": "Couldn’t compare", "detail": str(result)})
        else:
            self.compareReady.emit(result)

    # ----- selection --------------------------------------------------------

    selection = Property("QVariantList", lambda self: self._selection, notify=selectionChanged)
    selectionCount = Property(int, lambda self: len(self._selection), notify=selectionChanged)

    @Slot(str)
    def selectOnly(self, name: str) -> None:  # noqa: N802
        self._selection = [name]
        self.selectionChanged.emit()

    @Slot(str)
    def toggle(self, name: str) -> None:
        if name in self._selection:
            self._selection = [n for n in self._selection if n != name]
        else:
            self._selection = self._selection + [name]
        self.selectionChanged.emit()

    @Slot()
    def selectAll(self) -> None:  # noqa: N802
        self._selection = [e["name"] for e in self._visible_entries()]
        self.selectionChanged.emit()

    @Slot()
    def clearSelection(self) -> None:  # noqa: N802
        if self._selection:
            self._selection = []
            self.selectionChanged.emit()

    @Slot(result="QVariantMap")
    def restorePlan(self) -> dict:  # noqa: N802
        """Describe what Restore would do, so the UI can ask about conflicts first."""
        chosen = [e for e in self._visible_entries() if e["name"] in self._selection]
        conflicts = [e["name"] for e in chosen if e["existsNow"] and not e["isDir"]]
        keep_both = ""
        if len(conflicts) == 1:
            stem, ext = os.path.splitext(conflicts[0])
            keep_both = f"{stem} ({timefmt.short_stamp(self._points[self._index].time)}){ext}"
        return {"names": [e["name"] for e in chosen], "count": len(chosen),
                "conflicts": conflicts, "keepBothName": keep_both,
                "folder": self._folder_title(), "when": self._caption()}

    # ----- restoring --------------------------------------------------------

    restoring = Property(bool, lambda self: self._restoring > 0, notify=restoringChanged)

    @Slot(str)
    def restore(self, policy: str) -> None:
        point = self._points[self._index]
        names = [e["name"] for e in self._visible_entries() if e["name"] in self._selection]
        if point.number is None or not names:
            return
        parts, source = list(self._parts), self._source
        stamp = timefmt.short_stamp(point.time)
        self._restoring += 1
        self.restoringChanged.emit()
        self._loader.submit(
            "restore", 0,
            lambda: (parts, source.restore(point.number, parts, names, policy, stamp)),
            replace=False)

    def _on_restored(self, parts, result) -> None:
        self._restoring -= 1
        self.restoringChanged.emit()
        if isinstance(result, Exception):
            self.restoreFinished.emit({"title": "Couldn’t restore", "detail": str(result),
                                       "canUndo": False, "ok": False})
            return
        outcomes, simulated = result["outcomes"], result["simulated"]
        steps = [step for o in outcomes for step in o.undo]
        dests = [o.dest for o in outcomes if o.dest and o.status not in ("failed", "skipped")]
        self._last_restore = {"steps": steps, "parts": parts, "dests": dests} if steps else None
        summary = _summarise(outcomes)
        if simulated:
            summary["detail"] = "Sample data: no files were changed."
        summary["canUndo"] = bool(steps) and not simulated
        summary["canShow"] = bool(dests) and not simulated
        self.restoreFinished.emit(summary)
        self._request_view()  # badges and "exists now" have changed
        self._load_versions(select_current=True)   # file mode: the current version changed
        self._request_lifeline(force=True)

    @Slot()
    def undoLastRestore(self) -> None:  # noqa: N802
        if not self._last_restore:
            return
        steps, source = self._last_restore["steps"], self._source
        self._last_restore = None
        self._loader.submit("undo", 0, lambda: source.undo(steps), replace=False)

    def _on_undone(self, result) -> None:
        if isinstance(result, Exception):
            self.undoFinished.emit({"title": "Couldn’t undo the restore", "detail": str(result)})
        elif result:
            self.undoFinished.emit({"title": "Partly undone", "detail": result[0]})
        else:
            self.undoFinished.emit({"title": "Restore undone",
                                    "detail": "Replaced versions are back; restored copies "
                                              "are in the Trash."})
        self._request_view()
        self._load_versions(select_current=True)
        self._request_lifeline(force=True)

    @Slot()
    def showRestoredInFileManager(self) -> None:  # noqa: N802
        if not self._last_restore:
            return
        folder = os.path.join(self._source.home, *self._last_restore["parts"])
        _show_in_file_manager([os.path.join(folder, d) for d in self._last_restore["dests"]],
                              folder)

    # ----- misc -------------------------------------------------------------

    notice = Property(str, lambda self: self._notice, constant=True)
    motionFactor = Property(float, lambda self: self._motion, constant=True)
    sampleMode = Property(bool, lambda self: self._sample, constant=True)
    showSampleBadge = Property(bool, lambda self: self._sample_badge, constant=True)

    def shutdown(self) -> None:
        source = self._source
        self._search_stopping = True
        index = self._search_index
        if self._query_loader is not None:
            self._query_loader.stop(then=index.close)
        if self._index_loader is not None:
            def close_index() -> None:
                index.close()
                if self._index_source is not None and self._index_source is not source:
                    self._index_source.close()
            self._index_loader.stop(then=close_index)
        self._loader.stop(then=source.close)
        if self._index_tmp is not None:
            self._index_tmp.cleanup()


def _summarise(outcomes) -> dict:
    ok = [o for o in outcomes if o.status not in ("failed", "skipped")]
    bad = [o for o in outcomes if o.status in ("failed", "skipped")]
    partial = [o for o in ok if o.failed]
    if len(outcomes) == 1:
        o = outcomes[0]
        title = {"restored": f"Restored “{o.name}”",
                 "merged": f"Restored “{o.name}”",
                 "kept-both": f"Restored a copy of “{o.name}”",
                 "replaced": f"Restored “{o.name}”",
                 "unchanged": f"“{o.name}” is already identical",
                 "failed": f"Couldn’t restore “{o.name}”",
                 "skipped": f"Couldn’t restore “{o.name}”"}[o.status]
        detail = {"kept-both": f"Saved as “{o.dest}”.",
                  "replaced": "The previous version is in the Trash.",
                  "merged": "Merged into the existing folder; nothing was removed."}.get(o.status, "")
        if o.status in ("failed", "skipped") or o.failed:
            detail = o.message
    else:
        title = (f"Restored {len(ok)} items" if not bad
                 else f"Restored {len(ok)} of {len(outcomes)} items")
        notes = []
        if n := sum(o.status == "kept-both" for o in ok):
            notes.append(f"{n} kept alongside the current version")
        if n := sum(o.status == "replaced" for o in ok):
            notes.append(f"{n} replaced (previous versions in the Trash)")
        if bad:
            notes.append(f"“{bad[0].name}”: {bad[0].message}")
        elif partial:
            notes.append(partial[0].message)
        detail = " · ".join(notes)
    return {"title": title, "detail": detail, "ok": not bad and not partial}


def _open_path(path: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


HASH_LIMIT = 512 * 1024 * 1024   # checksums beyond this are calculated on request
IMAGE_LIMIT = 64 * 1024 * 1024


def _sniff_type(name: str, head: bytes):
    from PySide6.QtCore import QByteArray
    return _mime.mimeTypeForFileNameAndData(name, QByteArray(head))


def _image_types() -> set:
    from PySide6.QtGui import QImageReader
    return {bytes(m).decode() for m in QImageReader.supportedMimeTypes()}


def _signed_size(delta: int) -> str:
    if delta == 0:
        return "Same size"
    return f"{_size_text(abs(delta))} {'larger' if delta > 0 else 'smaller'}"


def _format_compare(name: str, when: str, raw: dict, now: datetime, source, number: int,
                    parts: list[str], stamp: str, *, other: int | None = None,
                    other_stamp: str = "", other_when: str = "Now") -> dict:
    import stat as st_mod
    from rewind import diffing

    def side(s):
        st = s["stat"]
        if st is None:
            return {"exists": False, "size": "", "modified": "", "permissions": "",
                    "kind": "", "type": "", "mime": "", "sha": ""}
        kind = "Folder" if st_mod.S_ISDIR(st.st_mode) else \
            "Link" if st_mod.S_ISLNK(st.st_mode) else "File"
        mt = _sniff_type(name, s["head"]) if kind == "File" else None
        return {"exists": True, "kind": kind,
                "size": "" if kind == "Folder" else f"{_size_text(st.st_size)} ({st.st_size:,} bytes)",
                "modified": timefmt.caption(datetime.fromtimestamp(st.st_mtime).astimezone(), now),
                "permissions": st_mod.filemode(st.st_mode),
                "type": mt.comment() if mt else kind, "mime": mt.name() if mt else "",
                "sha": s["sha"] or ("" if kind != "File" else "not calculated")}

    old, cur = side(raw["old"]), side(raw["current"])
    identical = raw["identical"]
    both = old["exists"] and cur["exists"]
    if not old["exists"]:
        verdict = "Not in this snapshot"
    elif not cur["exists"]:
        verdict = "Deleted since this snapshot"
    elif identical is True:
        verdict = "Identical contents"
    elif identical is False:
        verdict = "Contents differ"
    else:
        verdict = "Contents not compared"

    rows = []
    for key, label in (("size", "Size"), ("modified", "Modified"), ("type", "Type"),
                       ("permissions", "Permissions"), ("sha", "SHA-256")):
        rows.append({"key": key, "label": label, "old": old[key] or "—", "current": cur[key] or "—",
                     "differs": both and old[key] != cur[key] and key != "sha" or
                                (key == "sha" and both and identical is False
                                 and "not calculated" not in (old[key], cur[key]))})

    summary = ""
    if both and old["kind"] == cur["kind"] == "File":
        summary = _signed_size(raw["current"]["stat"].st_size - raw["old"]["stat"].st_size)

    diff = {"kind": "none", "reason": ""}
    if identical is False and old["kind"] == cur["kind"] == "File":
        a, b = diffing.decode_text(raw["old"]["data"]), diffing.decode_text(raw["current"]["data"])
        images = _image_types()
        if a is not None and b is not None:
            diff = diffing.text_diff(a, b)
        elif old["mime"] in images and cur["mime"] in images \
                and max(raw["old"]["stat"].st_size, raw["current"]["stat"].st_size) <= IMAGE_LIMIT:
            try:
                from PySide6.QtCore import QUrl
                right = raw["current_path"] if other is None else \
                    source.open_copy(other, parts, name, other_stamp)
                diff = {"kind": "image",
                        "old": QUrl.fromLocalFile(source.open_copy(number, parts, name, stamp)).toString(),
                        "current": QUrl.fromLocalFile(right).toString()}
            except Exception as e:  # noqa: BLE001
                diff = {"kind": "none", "reason": f"The images couldn’t be prepared: {e}"}
        else:
            diff = {"kind": "none", "reason": "Rewind compares text and images itself. "
                                              "Open both versions to compare this file in its own "
                                              "application."}

    if other is not None:
        verdict = {"Deleted since this snapshot": "Not in the later version",
                   "Not in this snapshot": "Not in the earlier version"}.get(verdict, verdict)
    return {"name": name, "when": when, "otherWhen": other_when,
            "oldNumber": number or 0, "otherNumber": other or 0,
            "verdict": verdict, "summary": summary,
            "icon": _file_icon(name), "identical": identical is True, "differs": identical is False,
            "oldExists": old["exists"], "currentExists": cur["exists"],
            "isFile": old["kind"] == "File", "rows": rows, "diff": diff,
            "needsChecksums": "not calculated" in (old["sha"], cur["sha"])}


def _lifeline(name: str, entries: list, points: list[Point], now: datetime) -> dict:
    """Per timeline point: "absent", "same", "changed", "created" or "deleted"
    (absent again after being present). Files count as changed when their size
    or modification time differs; folders only appear and disappear."""
    def key(e):
        if e is None:
            return None
        return ("dir",) if e.is_dir else ("file", e.size, int(e.mtime))

    keys = [key(e) for e in entries]
    states = []
    for i, k in enumerate(keys):
        prev = keys[i - 1] if i else None
        if k is None:
            states.append("deleted" if prev is not None else "absent")
        elif i == 0:
            states.append("same")
        elif prev is None:
            states.append("created")
        elif k != prev:
            states.append("changed")
        else:
            states.append("same")

    present = [i for i, k in enumerate(keys) if k is not None]
    is_dir = bool(present) and keys[present[-1]] == ("dir",)
    parts = []
    if not present:
        parts.append("Not in any snapshot")
    elif is_dir:
        parts.append("Folder")
    else:
        n = states.count("changed")
        parts.append("Unchanged" if n == 0 else "Changed once" if n == 1 else f"Changed {n} times")
    if present and present[0] > 0:
        p = points[present[0]]
        parts.append("appeared " + ("now" if p.number is None else timefmt.short_caption(p.time, now)))
    if present and keys[-1] is None:
        parts.append("deleted")
    return {"name": name, "isDir": is_dir, "states": states, "summary": " · ".join(parts)}


def _no_versions(name: str = "") -> dict:
    return {"name": name, "count": 0, "exact": True, "existsNow": True, "summary": "",
            "lastSeen": ""}


def _format_versions(name: str, versions, now: datetime, at: int) -> dict:
    """The version deck and its timeline: present versions oldest first, the
    current one last. ``start`` is the version shown at timeline index ``at``
    (or the newest one if the file did not exist then)."""
    def when(p) -> str:
        return "Now" if p.number is None else timefmt.caption(p.time, now)

    def short(p) -> str:
        return "Now" if p.number is None else timefmt.short_caption(p.time, now)

    def span(v) -> str:
        first, last = v.first, v.last
        if first is last:
            return short(first)
        if last.number is None:
            return f"{short(first)} – Now"
        if first.time.date() == last.time.date():
            return f"{short(first)} – {timefmt.time_text(last.time)}"
        return f"{short(first)} – {short(last)}"

    rows, gap, start = [], False, -1
    for v in versions:
        if not v.present:
            gap = bool(rows)
            continue
        snaps = sum(p.number is not None for p in v.points)
        st = v.last.stat
        detail = [_size_text(st.st_size)]
        detail.append("not in a snapshot yet" if not snaps else
                      "1 snapshot" if snaps == 1 else f"{snaps} snapshots")
        if v.first.index <= at <= v.last.index:
            start = len(rows)
        rows.append({"number": v.representative or 0, "isCurrent": v.is_current,
                     "firstIndex": v.first.index, "lastIndex": v.last.index,
                     "span": span(v), "detail": " · ".join(detail),
                     "modified": "Modified " + timefmt.caption(
                         datetime.fromtimestamp(st.st_mtime).astimezone(), now),
                     # The current version is "Now" wherever it is named.
                     "when": "Now" if v.is_current else when(v.first),
                     "short": "Now" if v.is_current else short(v.first),
                     "gapBefore": gap, "exact": v.exact})
        gap = False
    exists_now = bool(versions) and versions[-1].present and versions[-1].is_current
    last_seen = ""
    if rows and not exists_now:
        last = next(v for v in reversed(versions) if v.present).last
        last_seen = short(last)
    n = len(rows)
    parts = ["1 version" if n == 1 else f"{n} versions"]
    if rows and not all(r["exact"] for r in rows):
        parts.append("large file: grouped by size and date")
    if rows and not exists_now:
        parts.append("deleted")
    return {"rows": rows, "start": start if start >= 0 else max(0, n - 1),
            "info": {"name": name, "count": n, "exact": all(r["exact"] for r in rows),
                     "existsNow": exists_now, "summary": " · ".join(parts),
                     "lastSeen": last_seen}}


def _inline_lines(rows: list) -> tuple[list, int]:
    """Side-by-side diff rows as one page: each run of changes shows the removed
    lines, then the added ones, like tracked changes. Returns (lines, first change)."""
    out, dels, adds, first = [], [], [], -1

    def flush():
        out.extend(dels)
        out.extend(adds)
        dels.clear()
        adds.clear()

    for r in rows:
        kind = r["kind"]
        if kind == "same":
            flush()
            out.append({"kind": "same", "no": r["rightNo"], "segs": r["right"]})
            continue
        if first < 0:
            first = len(out)
        # Whole-line additions and removals need no word marks: the line's tint says it.
        if kind in ("changed", "removed"):
            segs = r["left"] if kind == "changed" else [[t, False] for t, _ in r["left"]]
            dels.append({"kind": "del", "no": 0, "segs": segs})
        if kind in ("changed", "added"):
            segs = r["right"] if kind == "changed" else [[t, False] for t, _ in r["right"]]
            adds.append({"kind": "add", "no": r["rightNo"], "segs": segs})
    flush()
    return out, first


def _plain_lines(text: str) -> list:
    from rewind import diffing
    lines = text.splitlines()
    out = [{"kind": "same", "no": i + 1, "segs": diffing._segments(line, False)}
           for i, line in enumerate(lines[:diffing.LINE_LIMIT])]
    if len(lines) > diffing.LINE_LIMIT:
        out.append({"kind": "note", "no": 0,
                    "segs": [[f"{len(lines) - diffing.LINE_LIMIT:,} more lines", False]]})
    return out


def _version_face(source, parts: list[str], name: str, number: int, base: int | None,
                  now: datetime, stamp: str) -> dict:
    """What one card of the version deck shows (worker thread). ``number`` and
    ``base`` are snapshot numbers, 0 meaning now; ``base`` None means nothing
    to compare with."""
    import stat as st_mod
    from rewind import diffing
    a = number or None
    if base is None:
        raw = source.compare(a, parts, name, text_limit=diffing.TEXT_LIMIT, hash_limit=0, other=a)
        mine, theirs = raw["old"], None
    else:
        raw = source.compare(base or None, parts, name, text_limit=diffing.TEXT_LIMIT,
                             hash_limit=0, other=a)
        theirs, mine = raw["old"], raw["current"]
    st = mine["stat"]
    if st is None or not st_mod.S_ISREG(st.st_mode):
        return {"kind": "message", "message": "This version can’t be read any more.", "summary": ""}

    size_change = ""
    if theirs is not None and theirs["stat"] is not None:
        size_change = _signed_size(st.st_size - theirs["stat"].st_size)

    text = diffing.decode_text(mine["data"])
    if text is not None:
        old = diffing.decode_text(theirs["data"]) if theirs is not None else None
        if old is not None:
            d = diffing.text_diff(old, text)
            if d["kind"] == "text":
                lines, first = _inline_lines(d["allRows"])
                bits = []
                for n, word in ((d["changed"], "changed"), (d["added"], "added"),
                                (d["removed"], "removed")):
                    if n:
                        bits.append(f"{n} {word}" if bits else
                                    f"{n} line{'' if n == 1 else 's'} {word}")
                summary = " · ".join(bits)
                return {"kind": "text", "lines": lines, "firstChange": first, "summary": summary}
            return {"kind": "text", "lines": _plain_lines(text), "firstChange": -1,
                    "summary": d["reason"]}
        summary = "" if theirs is None else \
            "The other version isn’t text" if theirs["stat"] is not None else ""
        return {"kind": "text", "lines": _plain_lines(text), "firstChange": -1, "summary": summary}

    mt = _sniff_type(name, mine["head"])
    details = [{"label": "Size", "value": f"{_size_text(st.st_size)} ({st.st_size:,} bytes)"},
               {"label": "Modified", "value": timefmt.caption(
                   datetime.fromtimestamp(st.st_mtime).astimezone(), now)},
               {"label": "Type", "value": mt.comment() or mt.name()}]
    if mt.name() in _image_types() and st.st_size <= IMAGE_LIMIT:
        try:
            from PySide6.QtCore import QUrl
            path = source.live_path(parts, name) if a is None else \
                source.open_copy(a, parts, name, stamp)
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
            return {"kind": "image", "image": QUrl.fromLocalFile(path).toString(),
                    "details": details, "summary": size_change}
        except Exception:  # noqa: BLE001 - fall back to the summary card
            pass
    return {"kind": "file", "details": details, "summary": size_change}


def _show_in_file_manager(paths: list[str], folder: str) -> None:
    """Ask the file manager to show and select items (Dolphin, Nautilus, ...)."""
    from urllib.parse import quote
    try:
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        with open_dbus_connection(bus="SESSION") as conn:
            addr = DBusAddress("/org/freedesktop/FileManager1", bus_name="org.freedesktop.FileManager1",
                               interface="org.freedesktop.FileManager1")
            conn.send(new_method_call(addr, "ShowItems", "ass",
                                      ([f"file://{quote(p)}" for p in paths], "")))
        return
    except Exception:  # noqa: BLE001 - fall back to just opening the folder
        pass
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


# ----- worker-side view computation (runs on the loader thread) ---------------

def _no_absent() -> dict:
    return {"title": "", "detail": "", "action": "", "target": -1, "icon": "view-history"}


def _load_view(source, points: list[Point], index: int, parts: list[str],
               special: dict, now: datetime) -> dict:
    point = points[index]
    try:
        historical = source.listdir(point.number, parts)
    except SnapshotGone:
        return {"state": "absent", "entries": [], "absent": {
            **_no_absent(), "icon": "dialog-warning",
            "title": "This snapshot is no longer available",
            "detail": "Snapper may have removed it during its regular cleanup.",
            "action": "Back to Now", "target": len(points) - 1}}
    except PermissionError:
        return {"state": "absent", "entries": [], "absent": {
            **_no_absent(), "icon": "object-locked",
            "title": "You couldn’t open this folder at this time",
            "detail": "Its permissions at the time didn’t allow it."}}
    except (FileNotFoundError, NotADirectoryError):
        return {"state": "absent", "entries": [],
                "absent": _describe_absent(source, points, index, parts, now)}

    try:
        live = {e.name: e for e in source.listdir(None, parts)} if point.number is not None else None
    except (OSError, SnapshotGone):
        live = {}
    entries = [_entry_dict(e, live, special, parts) for e in historical]
    entries.sort(key=lambda e: (not e["isDir"], e["name"].casefold()))
    return {"state": "ok", "entries": entries, "absent": _no_absent()}


def _entry_dict(e: Entry, live: dict | None, special: dict, parts: list[str]) -> dict:
    now_entry = None if live is None else live.get(e.name)
    exists_now = live is None or (now_entry is not None and now_entry.is_dir == e.is_dir)
    changed = (live is not None and exists_now and not e.is_dir
               and (now_entry.size != e.size or int(now_entry.mtime) != int(e.mtime)))
    if e.is_dir:
        icon = (special.get(tuple(parts) + (e.name,)) or "folder") + "|folder"
        detail = "Folder"
    elif e.is_link:
        icon, detail = "inode-symlink|" + _file_icon(e.name), "Link"
    else:
        icon, detail = _file_icon(e.name), _size_text(e.size)
    return {"name": e.name, "isDir": e.is_dir, "isLink": e.is_link, "icon": icon,
            "existsNow": exists_now, "deletedSince": live is not None and not exists_now,
            "changedSince": bool(changed), "detail": detail}


def _describe_absent(source, points: list[Point], index: int, parts: list[str],
                     now: datetime) -> dict:
    name = parts[-1] if parts else "Home"
    is_now = points[index].number is None
    earlier = next((i for i in range(index - 1, -1, -1) if source.has_dir(points[i].number, parts)), -1)
    if earlier >= 0:
        title = f"“{name}” no longer exists" if is_now else f"“{name}” had been deleted by this time"
        detail = f"The last snapshot that contains it is from {timefmt.caption(points[earlier].time, now)}."
        return {**_no_absent(), "title": title, "detail": detail,
                "action": "Show Last Version", "target": earlier}
    later = next((i for i in range(index + 1, len(points)) if source.has_dir(points[i].number, parts)), -1)
    if later >= 0:
        when = "now" if points[later].number is None else \
            f"in the snapshot from {timefmt.caption(points[later].time, now)}"
        return {**_no_absent(), "title": f"“{name}” didn’t exist yet",
                "detail": f"It first appears {when}.",
                "action": "Go to First Version" if points[later].number is not None else "Back to Now",
                "target": later}
    return {**_no_absent(), "title": f"“{name}” isn’t in any snapshot",
            "detail": "It may have existed only between snapshots."}
