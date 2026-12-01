# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sample snapshot history for the visual prototype.

The schedule mirrors a default Snapper timeline (10 hourly, 7 daily and a few
weekly snapshots over about a month), and the home tree contains the cases the
design must show: a recently deleted file, a folder that did not exist yet,
a folder that was later deleted, an empty folder and ordinary edits.
Nothing here touches the real filesystem.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class Node:
    name: str
    is_dir: bool
    created: datetime
    deleted: datetime | None = None
    modified: tuple[datetime, ...] = ()
    size: int = 0
    children: dict[str, "Node"] = field(default_factory=dict)

    def exists_at(self, t: datetime) -> bool:
        return self.created <= t and (self.deleted is None or t < self.deleted)


@dataclass(frozen=True)
class Snapshot:
    number: int
    time: datetime


@dataclass
class Sample:
    now: datetime
    snapshots: list[Snapshot]
    root: Node


def _schedule(now: datetime) -> list[datetime]:
    top = now.replace(minute=0, second=0, microsecond=0)
    times = {top - timedelta(hours=i) for i in range(10)}
    midnight = top.replace(hour=0)
    times |= {midnight - timedelta(days=i) for i in range(7)}
    monday = midnight - timedelta(days=7)
    monday -= timedelta(days=monday.weekday())
    times |= {monday - timedelta(weeks=i) for i in range(4)}
    start = now - timedelta(days=30)
    return sorted(t for t in times if start <= t <= now)


def build(now: datetime | None = None) -> Sample:
    now = now or datetime.now().astimezone()
    epoch = now - timedelta(days=90)
    # Events are placed relative to the latest hourly snapshot, so which
    # snapshots contain them does not depend on the minute the app starts.
    top = now.replace(minute=0, second=0, microsecond=0)

    def ago(days: float = 0, hours: float = 0, minutes: float = 0) -> datetime:
        return top - timedelta(days=days, hours=hours, minutes=minutes)

    def size_for(name: str, kb: int) -> int:
        return kb * 1024 + zlib.crc32(name.encode()) % 1024

    def F(name, kb=24, created=None, deleted=None, modified=()):  # noqa: N802
        return Node(name, False, created or epoch, deleted, tuple(modified), size_for(name, kb))

    def D(name, *children, created=None, deleted=None):  # noqa: N802
        return Node(name, True, created or epoch, deleted,
                    children={c.name: c for c in children})

    root = D(
        "",
        D("Documents",
          D("Taxes 2025",
            F("1099-INT.pdf", 180), F("W-2.pdf", 210), F("receipts.ods", 64)),
          D("Letters",
            F("Cover letter.odt", 40, created=ago(days=12)),
            F("Reference request.odt", 36, created=ago(days=2, hours=5)),
            created=ago(days=12)),
          F("meeting-notes.md", 6, deleted=ago(hours=1, minutes=40)),
          F("project-plan.odt", 88, modified=[ago(days=2), ago(hours=5, minutes=20)]),
          F("budget.ods", 52, modified=[ago(hours=1, minutes=30)]),
          F("draft-v1.txt", 4, deleted=ago(days=16)),
          F("reading-list.md", 3, created=ago(days=4, hours=3))),
        D("Pictures",
          D("Vacation 2026",
            *[F(f"IMG_20{n}.jpg", 3400) for n in range(41, 47) if n != 44],
            F("IMG_2044.jpg", 3600, deleted=ago(days=1, hours=1))),
          D("Screenshots",
            F("Screenshot_1124_0915.png", 410, created=ago(days=6, hours=2)),
            F("Screenshot_1130_1402.png", 380, created=ago(days=1, hours=8)),
            F("Screenshot_1201_0751.png", 395, created=ago(hours=1, minutes=10))),
          F("profile.png", 220)),
        D("Projects",
          D("rewind",
            F("pyproject.toml", 1, created=ago(days=5, hours=4)),
            F("README.md", 4, created=ago(days=4)),
            F("notes.md", 9, created=ago(hours=4, minutes=30)),
            created=ago(days=5, hours=4)),
          D("website",
            F("index.html", 12), F("style.css", 8),
            F("logo.svg", 30, deleted=ago(days=9))),
          D("old-experiments",
            F("prototype.py", 6), F("results.csv", 140),
            deleted=ago(days=3, hours=6))),
        D("Downloads",
          F("wallpaper-dusk.png", 2800, created=ago(days=20), deleted=ago(days=10)),
          F("invoice-1123.pdf", 96, created=ago(days=8)),
          F("plasma-release-notes.pdf", 540, created=ago(days=1, hours=3)),
          F("archive.zip", 18000, created=ago(hours=3, minutes=20), deleted=ago(hours=1, minutes=5))),
        D("Music"),
        F("notes.md", 7, modified=[ago(days=9), ago(days=4, hours=3), ago(days=1, hours=5),
                                    ago(hours=2, minutes=15)]),
        F("todo.txt", 2),
        F("old-resume.pdf", 150, deleted=ago(days=1, hours=2)),
    )

    snapshots = [
        Snapshot(int((t - (now - timedelta(days=31))).total_seconds() // 3600) + 1, t)
        for t in _schedule(now)
    ]
    return Sample(now=now, snapshots=snapshots, root=root)


_TEXT_SUFFIXES = (".md", ".txt", ".toml", ".html", ".css", ".csv", ".py")


def text_for(node: Node, t: datetime) -> bytes | None:
    """Deterministic sample text for a file at time ``t``; None for non-text files.

    Each recorded modification up to ``t`` revises one line and adds another,
    so the diff viewer has something realistic to show.
    """
    if node.is_dir or not node.name.endswith(_TEXT_SUFFIXES):
        return None
    seed = zlib.crc32(node.name.encode())
    topics = ["Review the quarterly numbers with Sam", "Book the venue for March",
              "Send the draft to the printer", "Renew the domain before it lapses",
              "Ask about the new backup schedule", "Water the plants on Friday",
              "Move the meeting to Thursday", "Check the invoice from October",
              "Update the README with install steps", "Call the bank about the card"]
    lines = [f"# {node.name}", ""]
    lines += [f"- {topics[(seed + i) % len(topics)]}" for i in range(7)]
    lines += ["", "Notes", "", "Everything else stays as it was last week."]
    for k, m in enumerate(sorted(m for m in node.modified if m <= t)):
        i = 2 + (seed + k) % 7
        lines[i] = lines[i] + " (done)"
        lines.insert(9 + k, f"- Follow-up {k + 1}: {topics[(seed + 3 * k + 5) % len(topics)].lower()}")
    return ("\n".join(lines) + "\n").encode()
