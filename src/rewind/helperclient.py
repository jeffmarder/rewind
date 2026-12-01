# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Client for the privileged helper (no Qt; safe to use from worker threads)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call
from jeepney.io.blocking import open_dbus_connection

from rewind.helper import BUS_NAME, ERROR_PREFIX, INTERFACE, OBJECT_PATH

_ADDRESS = DBusAddress(OBJECT_PATH, bus_name=BUS_NAME, interface=INTERFACE)
# Long enough for polkit to ask an administrator for a password when needed.
_TIMEOUT = 120


class HelperError(Exception):
    """The helper refused or failed; ``name`` is e.g. NoConfig, NotAuthorized, Unavailable."""

    def __init__(self, name: str, message: str) -> None:
        super().__init__(message)
        self.name = name


class Client:
    def __init__(self, bus: str = "SYSTEM") -> None:
        self._conn = open_dbus_connection(bus=bus, enable_fds=True)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _call(self, method: str, signature: str | None = None, body: tuple = ()):
        msg = new_method_call(_ADDRESS, method, signature, body)
        reply = self._conn.send_and_get_reply(msg, timeout=_TIMEOUT)
        if reply.header.message_type == MessageType.error:
            error = reply.header.fields.get(HeaderFields.error_name, "")
            text = reply.body[0] if reply.body else error
            if error == "org.freedesktop.DBus.Error.ServiceUnknown":
                raise HelperError("NotInstalled", "the Rewind helper is not installed")
            raise HelperError(error.removeprefix(ERROR_PREFIX), text)
        return reply.body

    def list_snapshots(self) -> tuple[str, list[tuple[int, datetime]]]:
        """(config name, [(number, local time)]) oldest first."""
        config, snaps = self._call("ListSnapshots")
        return config, [(n, datetime.fromtimestamp(t, timezone.utc).astimezone())
                        for n, t in snaps]

    def open_home(self, number: int) -> int:
        """A read-only directory fd for your home in snapshot ``number``. Caller closes it."""
        (handle,) = self._call("OpenHome", "u", (number,))
        raw = handle.to_raw_fd()  # root of a detached mount, opened O_PATH
        try:
            return os.open(".", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=raw)
        finally:
            os.close(raw)
