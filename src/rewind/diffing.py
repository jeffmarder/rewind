# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Side-by-side text differences for the compare sheet (standard library only).

Rewind deliberately has one content diff: text. A file counts as text by its
content, not a list of formats: it must decode as UTF-8 and contain no NUL
bytes. Everything else gets the universal summary (type, size, checksums)
and is opened in the user's own applications for a visual comparison.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

TEXT_LIMIT = 2 * 1024 * 1024   # bytes per version
LINE_LIMIT = 20000             # lines per version
CONTEXT = 3                    # unchanged lines kept around each change
# difflib's matcher is quadratic in the worst case; keep pathological input
# (one enormous line, thousands of identical lines) from tying up the app.
TOKEN_LIMIT = 400              # tokens per line for word-level highlighting
EXACT_LINES = 3000             # beyond this, let difflib skip very common lines
DISPLAY_CHARS = 4000           # longer lines are shortened for display
_TOKENS = re.compile(r"\w+|\s+|[^\w\s]", re.UNICODE)


def decode_text(data: bytes | None) -> str | None:
    if data is None or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _clip(text: str) -> str:
    if len(text) <= DISPLAY_CHARS:
        return text
    return text[:DISPLAY_CHARS] + f" … ({len(text) - DISPLAY_CHARS:,} more characters)"


def _segments(text: str, changed: bool) -> list:
    text = _clip(text)
    return [[text, changed]] if text else []


def _word_diff(a: str, b: str) -> tuple[list, list]:
    """Mark changed words within a pair of changed lines."""
    ta, tb = _TOKENS.findall(a), _TOKENS.findall(b)
    if len(ta) > TOKEN_LIMIT or len(tb) > TOKEN_LIMIT:
        return _segments(_clip(a), True), _segments(_clip(b), True)
    sm = SequenceMatcher(None, ta, tb, autojunk=False)
    if sm.ratio() < 0.35:  # mostly rewritten: highlight whole lines, not confetti
        return _segments(a, True), _segments(b, True)
    left, right = [], []

    def add(out, text, changed):
        if not text:
            return
        if out and out[-1][1] == changed:
            out[-1][0] += text
        else:
            out.append([text, changed])

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        add(left, "".join(ta[i1:i2]), tag != "equal")
        add(right, "".join(tb[j1:j2]), tag != "equal")
    return left, right


def _row(kind, left_no, right_no, left, right) -> dict:
    return {"kind": kind, "leftNo": left_no, "rightNo": right_no, "left": left, "right": right}


def text_diff(a: str, b: str, context: int = CONTEXT) -> dict:
    al, bl = a.splitlines(), b.splitlines()
    if len(al) > LINE_LIMIT or len(bl) > LINE_LIMIT:
        return {"kind": "none", "reason": f"Too many lines to compare here (over {LINE_LIMIT:,})."}
    sm = SequenceMatcher(None, al, bl, autojunk=max(len(al), len(bl)) > EXACT_LINES)
    rows, added, removed, changed = [], 0, 0, 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                rows.append(_row("same", i1 + k + 1, j1 + k + 1,
                                 _segments(al[i1 + k], False), _segments(bl[j1 + k], False)))
            continue
        n, m = i2 - i1, j2 - j1
        pairs = min(n, m) if tag == "replace" else 0
        for k in range(pairs):
            left, right = _word_diff(al[i1 + k], bl[j1 + k])
            rows.append(_row("changed", i1 + k + 1, j1 + k + 1, left, right))
        changed += pairs
        for k in range(pairs, n):
            rows.append(_row("removed", i1 + k + 1, 0, _segments(al[i1 + k], True), []))
        for k in range(pairs, m):
            rows.append(_row("added", 0, j1 + k + 1, [], _segments(bl[j1 + k], True)))
        removed += n - pairs
        added += m - pairs
    if not (added or removed or changed):
        return {"kind": "none", "reason": "The text is the same; only line endings, encoding "
                                          "or invisible bytes differ."}
    return {"kind": "text", "rows": fold(rows, context), "allRows": rows,
            "added": added, "removed": removed, "changed": changed}


def fold(rows: list, context: int = CONTEXT) -> list:
    """Collapse long runs of unchanged lines, keeping ``context`` lines around changes."""
    out, run = [], []

    def flush(at_start: bool, at_end: bool):
        keep_head = 0 if at_start else context
        keep_tail = 0 if at_end else context
        if len(run) > keep_head + keep_tail + 1:
            out.extend(run[:keep_head])
            hidden = run[keep_head:len(run) - keep_tail]
            out.append({"kind": "fold", "count": len(hidden), "leftNo": hidden[0]["leftNo"],
                        "rightNo": hidden[0]["rightNo"], "left": [], "right": []})
            out.extend(run[len(run) - keep_tail:])
        else:
            out.extend(run)
        run.clear()

    started = False
    for r in rows:
        if r["kind"] == "same":
            run.append(r)
        else:
            flush(not started, False)
            started = True
            out.append(r)
    flush(not started, True)
    return out
