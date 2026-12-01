"""Application state exposed to QML: selected time, folder, entries, selection.

The prototype runs on sample data (rewind.sample); the real provider will
replace the tree walk with descriptor-relative directory listings.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Property, QMimeDatabase, QObject, Signal, Slot

from rewind import timefmt
from rewind.sample import Node, Sample

_FOLDER_ICONS = {
    ("Documents",): "folder-documents",
    ("Pictures",): "folder-pictures",
    ("Downloads",): "folder-download",
    ("Music",): "folder-music",
    ("Projects",): "folder-development",
}

_mime = QMimeDatabase()


def _icon_for(node: Node, parent_parts: tuple[str, ...]) -> str:
    if node.is_dir:
        special = _FOLDER_ICONS.get(parent_parts + (node.name,))
        return f"{special}|folder" if special else "folder"
    mt = _mime.mimeTypeForFile(node.name, QMimeDatabase.MatchMode.MatchExtension)
    return f"{mt.iconName()}|{mt.genericIconName()}|unknown"


def _size_text(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "bytes" else f"{n:.1f} {unit}".replace(".0 ", " ")
        n /= 1024
    return ""


class Controller(QObject):
    timeChanged = Signal()
    folderChanged = Signal()
    contentChanged = Signal()
    selectionChanged = Signal()

    def __init__(self, sample: Sample, parts: list[str] | None = None,
                 select: str | None = None, notice: str = "",
                 motion_factor: float = 1.0) -> None:
        super().__init__()
        self._s = sample
        self._times: list[datetime | None] = [s.time for s in sample.snapshots] + [None]
        self._index = len(self._times) - 1
        self._parts: list[str] = list(parts or [])
        self._selection: list[str] = [select] if select else []
        self._notice = notice
        self._motion = motion_factor
        self._snapshot_rows = self._build_rows()
        self._recompute()

    # ----- time -----------------------------------------------------------

    def _time(self, i: int | None = None) -> datetime:
        t = self._times[self._index if i is None else i]
        return self._s.now if t is None else t

    def _build_rows(self) -> list[dict]:
        now = self._s.now
        rows = []
        for s in self._s.snapshots:
            rows.append({
                "label": timefmt.item_label(s.time, now),
                "group": timefmt.group_label(s.time, now),
                "isNow": False,
                "number": s.number,
            })
        rows.append({"label": "Now", "group": "Today", "isNow": True, "number": 0})
        return rows

    def _get_snapshots(self) -> list:
        return self._snapshot_rows

    def _get_time_index(self) -> int:
        return self._index

    def _set_time_index(self, i: int) -> None:
        i = max(0, min(int(i), len(self._times) - 1))
        if i == self._index:
            return
        self._index = i
        self._recompute()
        visible = {e["name"] for e in self._entries}
        kept = [n for n in self._selection if n in visible]
        self.timeChanged.emit()
        self.contentChanged.emit()
        if kept != self._selection:
            self._selection = kept
            self.selectionChanged.emit()

    def _is_now(self) -> bool:
        return self._times[self._index] is None

    def _caption(self) -> str:
        return "Now" if self._is_now() else timefmt.caption(self._time(), self._s.now)

    def _caption_detail(self) -> str:
        if self._is_now():
            return "Your current files"
        return timefmt.relative(self._time(), self._s.now)

    snapshots = Property("QVariantList", _get_snapshots, constant=True)
    timeIndex = Property(int, _get_time_index, _set_time_index, notify=timeChanged)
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
        self._set_time_index(len(self._times) - 1)

    # ----- folder ---------------------------------------------------------

    def _node_path(self, parts: list[str]) -> list[Node] | None:
        nodes, node = [], self._s.root
        for name in parts:
            node = node.children.get(name)
            if node is None or not node.is_dir:
                return None
            nodes.append(node)
        return nodes

    def _path_exists_at(self, parts: list[str], t: datetime) -> bool:
        nodes = self._node_path(parts)
        return nodes is not None and all(n.exists_at(t) for n in nodes)

    def _recompute(self) -> None:
        t, now = self._time(), self._s.now
        self._entries: list[dict] = []
        self._absent = {"title": "", "detail": "", "action": "", "target": -1}
        nodes = self._node_path(self._parts) or []

        missing = next((n for n in nodes if not n.exists_at(t)), None)
        if missing is not None:
            self._state = "absent"
            self._describe_absent(missing, t)
            return

        folder = nodes[-1] if nodes else self._s.root
        folder_now = self._path_exists_at(self._parts, now)
        for child in folder.children.values():
            if not child.exists_at(t):
                continue
            exists_now = folder_now and child.exists_at(now)
            historical = not self._is_now()
            self._entries.append({
                "name": child.name,
                "isDir": child.is_dir,
                "icon": _icon_for(child, tuple(self._parts)),
                "existsNow": exists_now,
                "deletedSince": historical and not exists_now,
                "changedSince": historical and exists_now
                and any(t < m <= now for m in child.modified),
                "detail": (f"{sum(c.exists_at(t) for c in child.children.values())} items"
                           if child.is_dir else _size_text(child.size)),
            })
        self._entries.sort(key=lambda e: (not e["isDir"], e["name"].casefold()))
        self._state = "ok" if self._entries else "empty"

    def _describe_absent(self, missing: Node, t: datetime) -> None:
        here = self._index
        has = [i for i in range(len(self._times)) if self._path_exists_at(self._parts, self._time(i))]
        if missing.created > t:
            target = next((i for i in has if i > here), -1)
            title = f"“{missing.name}” didn’t exist yet"
            detail = ("It first appears in the snapshot from "
                      f"{timefmt.caption(self._time(target), self._s.now)}." if target >= 0 else "")
            action = "Go to First Version"
        else:
            target = next((i for i in reversed(has) if i < here), -1)
            title = (f"“{missing.name}” no longer exists" if self._is_now()
                     else f"“{missing.name}” had been deleted by this time")
            detail = ("The last snapshot that contains it is from "
                      f"{timefmt.caption(self._time(target), self._s.now)}." if target >= 0 else "")
            action = "Show Last Version"
        self._absent = {"title": title, "detail": detail,
                        "action": action if target >= 0 else "", "target": target}

    def _get_entries(self) -> list:
        return self._entries

    def _get_state(self) -> str:
        return self._state

    def _segments(self) -> list:
        return ["Home"] + self._parts

    def _folder_title(self) -> str:
        return self._parts[-1] if self._parts else "Home"

    def _folder_icon(self) -> str:
        if not self._parts:
            return "user-home"
        return (_FOLDER_ICONS.get(tuple(self._parts)) or "folder") + "|folder"

    def _folder_key(self) -> str:
        return "/".join(self._parts)

    def _item_count(self) -> str:
        n = len(self._entries)
        return "" if self._state != "ok" else ("1 item" if n == 1 else f"{n} items")

    entries = Property("QVariantList", _get_entries, notify=contentChanged)
    folderState = Property(str, _get_state, notify=contentChanged)
    absentTitle = Property(str, lambda self: self._absent["title"], notify=contentChanged)
    absentDetail = Property(str, lambda self: self._absent["detail"], notify=contentChanged)
    absentAction = Property(str, lambda self: self._absent["action"], notify=contentChanged)
    itemCountText = Property(str, _item_count, notify=contentChanged)
    pathSegments = Property("QVariantList", _segments, notify=folderChanged)
    folderTitle = Property(str, _folder_title, notify=folderChanged)
    folderIcon = Property(str, _folder_icon, notify=folderChanged)
    folderKey = Property(str, _folder_key, notify=folderChanged)

    def _set_parts(self, parts: list[str], select: list[str] | None = None) -> None:
        self._parts = parts
        self._selection = select or []
        self._recompute()
        self.folderChanged.emit()
        self.contentChanged.emit()
        self.selectionChanged.emit()

    @Slot(str)
    def openEntry(self, name: str) -> None:  # noqa: N802
        entry = next((e for e in self._entries if e["name"] == name), None)
        if entry is None:
            return
        if entry["isDir"]:
            self._set_parts(self._parts + [name])
        else:
            self.selectOnly(name)

    @Slot()
    def goUp(self) -> None:  # noqa: N802
        if self._parts:
            self._set_parts(self._parts[:-1], [self._parts[-1]])

    @Slot(int)
    def goToDepth(self, depth: int) -> None:  # noqa: N802
        if 0 <= depth < len(self._parts):
            came_from = self._parts[depth]
            self._set_parts(self._parts[:depth], [came_from])

    @Slot()
    def followAbsentAction(self) -> None:  # noqa: N802
        if self._absent["target"] >= 0:
            self._set_time_index(self._absent["target"])

    # ----- selection ------------------------------------------------------

    def _get_selection(self) -> list:
        return self._selection

    selection = Property("QVariantList", _get_selection, notify=selectionChanged)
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
        self._selection = [e["name"] for e in self._entries]
        self.selectionChanged.emit()

    @Slot()
    def clearSelection(self) -> None:  # noqa: N802
        if self._selection:
            self._selection = []
            self.selectionChanged.emit()

    @Slot(result="QVariantMap")
    def restorePlan(self) -> dict:  # noqa: N802
        """Describe what Restore would do. The prototype never writes files."""
        chosen = [e for e in self._entries if e["name"] in self._selection]
        conflicts = [e["name"] for e in chosen if e["existsNow"] and not e["isDir"]]
        keep_both = ""
        if len(conflicts) == 1:
            stem, ext = os.path.splitext(conflicts[0])
            keep_both = f"{stem} ({timefmt.short_stamp(self._time())}){ext}"
        return {
            "names": [e["name"] for e in chosen],
            "count": len(chosen),
            "conflicts": conflicts,
            "keepBothName": keep_both,
            "folder": self._folder_title(),
            "when": self._caption(),
        }

    # ----- misc -----------------------------------------------------------

    notice = Property(str, lambda self: self._notice, constant=True)
    motionFactor = Property(float, lambda self: self._motion, constant=True)
