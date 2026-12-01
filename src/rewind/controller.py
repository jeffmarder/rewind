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
    fileHistoryReady = Signal("QVariantMap")
    versionCompareReady = Signal("QVariantMap")
    checksumsReady = Signal("QVariantMap")
    message = Signal("QVariantMap")          # a brief notice for the toast
    onlyChangesChanged = Signal()

    def __init__(self, source, loader, *, now: datetime | None = None,
                 parts: list[str] | None = None, select: str | None = None,
                 notice: str = "", special_icons: dict | None = None,
                 motion_factor: float = 1.0, sample_mode: bool = False,
                 sample_badge: bool | None = None) -> None:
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

        self._busy_timer = QTimer(self, singleShot=True, interval=250)
        self._busy_timer.timeout.connect(self._show_busy)
        loader.finished.connect(self._on_result)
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
        elif kind == "history":
            self._emit_or_report(result, self.fileHistoryReady, "Couldn’t load this file’s history")
        elif kind == "versioncompare":
            self._emit_or_report(result, self.versionCompareReady, "Couldn’t compare these versions")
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
        if isinstance(result, SourceProblem):
            self._problem = result.kind
            self._problem_detail = str(result)
            self.historyChanged.emit()
            return
        if isinstance(result, Exception):
            self._problem, self._problem_detail = "unavailable", str(result)
            self.historyChanged.emit()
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
        self._set_time_index(self._index - 1)

    @Slot()
    def later(self) -> None:
        self._set_time_index(self._index + 1)

    @Slot()
    def goNow(self) -> None:  # noqa: N802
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
        entry = next((e for e in self._view["entries"] if e["name"] == name), None)
        if entry is None:
            return
        if entry["isDir"]:
            self._set_parts(self._parts + [name])
        else:
            self.selectOnly(name)
            self.openFile(name)

    @Slot()
    def goUp(self) -> None:  # noqa: N802
        if self._parts:
            self._set_parts(self._parts[:-1], [self._parts[-1]])

    @Slot(int)
    def goToDepth(self, depth: int) -> None:  # noqa: N802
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

    def _emit_or_report(self, result, signal, title: str) -> None:
        if isinstance(result, Exception):
            self.message.emit({"title": title, "detail": str(result)})
        else:
            signal.emit(result)

    @Slot(str)
    def fileHistory(self, name: str) -> None:  # noqa: N802
        """All distinct versions of ``name`` (in the current folder) across the timeline."""
        points, parts, source, now = list(self._points), list(self._parts), self._source, self._now

        def job():
            from rewind import history
            vps = []
            for i, p in enumerate(points):
                st, sha = source.version_info(p.number, parts, name, history.HASH_EXACT)
                vps.append(history.VersionPoint(i, p.number, p.time, st, sha))
            return _format_history(name, history.group_versions(vps), now)
        self._loader.submit("history", 0, job)

    @Slot(str, int, int)
    def compareVersions(self, name: str, number: int, other: int) -> None:  # noqa: N802
        """Compare two versions of ``name``: snapshot numbers, 0 meaning now."""
        a, b = self._point(number), self._point(other)
        if a is None or b is None:
            return
        parts, source, now = list(self._parts), self._source, self._now
        when_a, when_b = self._when(a), self._when(b)
        stamp_a, stamp_b = timefmt.short_stamp(a.time), timefmt.short_stamp(b.time)

        def job():
            from rewind import diffing
            raw = source.compare(a.number, parts, name, text_limit=diffing.TEXT_LIMIT,
                                 hash_limit=HASH_LIMIT, other=b.number)
            return _format_compare(name, when_a, raw, now, source, a.number, parts, stamp_a,
                                   other=b.number, other_stamp=stamp_b, other_when=when_b)
        self._loader.submit("versioncompare", 0, job)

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
        self._loader.stop(then=source.close)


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


def _format_history(name: str, versions, now: datetime) -> dict:
    """Rows for the File History sheet, oldest first; the current version last."""
    def when(p) -> str:
        return "Now" if p.number is None else timefmt.caption(p.time, now)

    def span(v) -> str:
        if len(v.points) == 1:
            return when(v.first)
        first, last = v.first, v.last
        if last.number is None:
            return f"Since {when(first)}"
        if first.time.date() == last.time.date():
            return f"{when(first)} – {timefmt.time_text(last.time)}"
        return f"{when(first)} – {when(last)}"

    rows, previous = [], None
    for v in versions:
        n = len([p for p in v.points if p.number is not None])
        if not v.present:
            label = "Not present" if v.last.number is not None else "Deleted"
            rows.append({"present": False, "title": label, "span": span(v), "detail": "",
                         "number": v.last.number or 0, "previous": -1, "isCurrent": v.is_current,
                         "exact": True})
            continue
        st = v.first.stat
        detail = [_size_text(st.st_size)]
        if n:
            detail.append("1 snapshot" if n == 1 else f"{n} snapshots")
        detail.append("modified " + timefmt.caption(datetime.fromtimestamp(st.st_mtime).astimezone(), now))
        rows.append({"present": True,
                     "title": "Current version" if v.is_current else ("First version" if previous is None
                                                                       else "Changed"),
                     "span": span(v), "detail": " · ".join(detail),
                     "number": v.representative or 0,
                     "previous": (previous.representative or 0) if previous is not None else -1,
                     "isCurrent": v.is_current, "exact": v.exact})
        previous = v
    present = [r for r in rows if r["present"]]
    return {"name": name, "icon": _file_icon(name), "rows": rows,
            "versionCount": len(present), "exact": all(r["exact"] for r in present),
            "exists": bool(versions) and versions[-1].present and versions[-1].is_current}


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
