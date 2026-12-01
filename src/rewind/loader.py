# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Runs source work off the UI thread; only the newest request of each kind matters.

Scrubbing quickly through the timeline submits many view requests; requests
that have not started yet are replaced rather than queued, so the worker
always moves on to what is on screen now. Results come back on the UI
thread through the ``finished`` signal, tagged with the request's generation
so the controller can ignore stale ones.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

PRIORITY = ("snapshots", "view")


class Loader(QObject):
    finished = Signal(str, int, object)  # kind, generation, result or exception

    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[str, tuple[int, object]] = {}
        self._cond = threading.Condition()
        self._stopping = False
        self._serial = 0
        self._thread = threading.Thread(target=self._run, name="rewind-loader", daemon=True)
        self._thread.start()

    def submit(self, kind: str, generation: int, fn, *, replace: bool = True) -> None:
        """Queue work. With ``replace`` (views, listings) a newer request of the same
        kind replaces one not yet started; without it (restores) every job runs."""
        with self._cond:
            if not replace:
                self._serial += 1
                kind = f"{kind}#{self._serial}"
            self._pending[kind] = (generation, fn)
            self._cond.notify()

    def stop(self, then=None) -> None:
        """Stop after the current job; ``then`` runs on the worker thread before it exits."""
        with self._cond:
            self._stopping = True
            self._pending = {"_stop": (0, then)} if then else {}
            self._cond.notify()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._pending:
                    if self._stopping:
                        return
                    self._cond.wait()
                kind = next((k for k in (*PRIORITY, "_stop") if k in self._pending),
                            next(iter(self._pending)))
                generation, fn = self._pending.pop(kind)
            if kind == "_stop":
                fn()
                return
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001 - delivered to the controller
                result = e
            if not self._stopping:
                self.finished.emit(kind.split("#")[0], generation, result)


class SyncLoader(QObject):
    """Runs work immediately on the calling thread (tests, sample screenshots)."""

    finished = Signal(str, int, object)

    def submit(self, kind: str, generation: int, fn, *, replace: bool = True) -> None:
        try:
            result = fn()
        except Exception as e:  # noqa: BLE001
            result = e
        self.finished.emit(kind, generation, result)

    def stop(self, then=None) -> None:
        if then:
            then()
