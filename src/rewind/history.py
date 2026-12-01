# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""File history: one file's distinct versions across the timeline.

Consecutive points (snapshots, then now) with the same contents collapse
into one version. Contents are compared by SHA-256 when the file is small
enough to hash (HASH_EXACT); larger files are grouped by size and
modification time, and the result says so, because equal metadata does not
prove equal contents. Points where the file does not exist become gaps.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime

HASH_EXACT = 64 * 1024 * 1024


@dataclass
class VersionPoint:
    index: int                 # position in the timeline
    number: int | None         # snapshot number; None = now
    time: datetime
    stat: os.stat_result | None
    sha: str | None


@dataclass
class Version:
    present: bool
    points: list[VersionPoint] = field(default_factory=list)
    exact: bool = True         # grouping verified by checksum

    @property
    def first(self) -> VersionPoint:
        return self.points[0]

    @property
    def last(self) -> VersionPoint:
        return self.points[-1]

    @property
    def is_current(self) -> bool:
        return self.last.number is None

    @property
    def representative(self) -> int | None:
        """A snapshot number holding this version (None if it is the current one)."""
        return None if self.is_current else self.last.number


def _key(p: VersionPoint):
    if p.stat is None:
        return ("absent",)
    if p.sha is not None:
        return ("sha", p.sha)
    return ("meta", p.stat.st_size, p.stat.st_mtime_ns)


def group_versions(points: list[VersionPoint]) -> list[Version]:
    versions: list[Version] = []
    for p in points:
        key = _key(p)
        if versions and _key(versions[-1].last) == key:
            versions[-1].points.append(p)
        else:
            versions.append(Version(present=p.stat is not None, points=[p]))
        if key[0] == "meta":
            versions[-1].exact = False
    return versions
