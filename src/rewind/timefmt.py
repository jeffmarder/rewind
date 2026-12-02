# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Human-readable timestamps for the timeline and caption.

All inputs are timezone-aware local datetimes. Snapper records UTC; convert
before calling these. Month and day names come from the system locale; the
surrounding English phrasing still needs proper translation support.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDate, QLocale, QTime


def _loc() -> QLocale:
    return QLocale.system()


def time_text(dt: datetime) -> str:
    return _loc().toString(QTime(dt.hour, dt.minute), QLocale.FormatType.ShortFormat)


def day_delta(dt: datetime, now: datetime) -> int:
    return (now.date() - dt.date()).days


def group_label(dt: datetime, now: datetime) -> str:
    """Section heading in the timeline: Today, Yesterday, then month names."""
    d = day_delta(dt, now)
    if d <= 0:
        return "Today"
    if d == 1:
        return "Yesterday"
    month = _loc().standaloneMonthName(dt.month, QLocale.FormatType.LongFormat)
    return month if dt.year == now.year else f"{month} {dt.year}"


def item_label(dt: datetime, now: datetime) -> str:
    """Tick label in the timeline: a time for recent days, otherwise a day."""
    if day_delta(dt, now) <= 1:
        return time_text(dt)
    day = _loc().dayName(dt.isoweekday(), QLocale.FormatType.ShortFormat)
    return f"{day} {dt.day}"


def caption(dt: datetime, now: datetime) -> str:
    """The single prominent statement of the selected time."""
    d = day_delta(dt, now)
    if d <= 0:
        return f"Today, {time_text(dt)}"
    if d == 1:
        return f"Yesterday, {time_text(dt)}"
    fmt = "dddd, MMMM d" if dt.year == now.year else "dddd, MMMM d, yyyy"
    date = _loc().toString(QDate(dt.year, dt.month, dt.day), fmt)
    return f"{date}, {time_text(dt)}"


def short_caption(dt: datetime, now: datetime) -> str:
    """A compact time for lists: 'Today, 9:00 AM', 'Sun 29' (daily snapshots
    at midnight), 'Sun 29, 3:00 PM', or with the year when it differs."""
    if day_delta(dt, now) <= 1:
        return caption(dt, now)
    day = item_label(dt, now)
    if dt.year != now.year:
        day += f" {dt.year}"
    if dt.hour == 0 and dt.minute == 0:
        return day
    return f"{day}, {time_text(dt)}"


def relative(dt: datetime, now: datetime) -> str:
    seconds = (now - dt).total_seconds()
    if seconds < 90:
        return "just now"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} minutes ago"
    hours = round(seconds / 3600)
    if hours < 24:
        return "1 hour ago" if hours == 1 else f"{hours} hours ago"
    days = day_delta(dt, now)
    if days <= 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def short_stamp(dt: datetime) -> str:
    """Compact stamp for keep-both file names, e.g. 'Nov 30, 9 PM'."""
    loc = _loc()
    date = loc.toString(QDate(dt.year, dt.month, dt.day), "MMM d")
    hour = loc.toString(QTime(dt.hour, dt.minute), "h AP" if dt.minute == 0 else "h.mm AP")
    return f"{date}, {hour}"
