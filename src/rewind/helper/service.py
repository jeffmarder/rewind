# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""System D-Bus front end for the helper.

Methods (interface ``io.github.jeffmarder.Rewind.Helper1``):

  ListSnapshots() -> (s config, a(ux) snapshots)
      Snapshots of the Snapper config covering the caller's home:
      (number, unix time UTC), oldest first.
  OpenHome(u number) -> (h home)
      A read-only directory descriptor for the caller's home inside
      snapshot ``number``.

Every call is authorised with polkit (action ``io.github.jeffmarder.Rewind.browse-home-history``)
against the caller's bus name, the caller's uid comes from the bus, not from
arguments, and callers that look sandboxed are refused (core.check_caller_process). The service exits after a short idle period; the bus starts it
again on the next call.
"""

from __future__ import annotations

import os
import sys
import time

from jeepney import (DBusAddress, HeaderFields, MatchRule, MessageType, new_error,
                     new_method_call, new_method_return)
from jeepney.bus_messages import message_bus
from jeepney.io.blocking import open_dbus_connection

from rewind.helper import BUS_NAME, ERROR_PREFIX, INTERFACE, OBJECT_PATH, POLKIT_ACTION, core

IDLE_EXIT_SECONDS = 30
POLKIT = DBusAddress("/org/freedesktop/PolicyKit1/Authority",
                     bus_name="org.freedesktop.PolicyKit1",
                     interface="org.freedesktop.PolicyKit1.Authority")
# Never ask polkit to prompt: the helper is single-threaded, and an
# authentication dialog nobody answers would block every other user.
# Sessions that would need a password are simply refused.
NO_INTERACTION = 0


def log(text: str) -> None:
    print(f"rewind-helper: {text}", file=sys.stderr, flush=True)


class Service:
    def __init__(self, bus: str = "SYSTEM") -> None:
        self.inbox = open_dbus_connection(bus=bus, enable_fds=True)
        # A separate connection for our own outgoing calls, so replies to them
        # never get mixed up with incoming requests.
        self.outbox = open_dbus_connection(bus=bus, enable_fds=True)

    def caller_credentials(self, sender: str) -> tuple[int, int, int | None]:
        """(uid, pid, pidfd or None) of a bus peer, as the bus itself knows them."""
        reply = self.outbox.send_and_get_reply(message_bus.GetConnectionCredentials(sender))
        creds = reply.body[0]
        pidfd = creds["ProcessFD"][1].to_raw_fd() if "ProcessFD" in creds else None
        return int(creds["UnixUserID"][1]), int(creds.get("ProcessID", ("u", 0))[1]), pidfd

    def caller_uid(self, sender: str) -> int:
        uid, _, pidfd = self.caller_credentials(sender)
        if pidfd is not None:
            os.close(pidfd)
        return uid

    def check_process(self, sender: str, caller) -> None:
        _, pid, pidfd = self.caller_credentials(sender)
        try:
            core.check_caller_process(pid, pidfd, caller)
        finally:
            if pidfd is not None:
                os.close(pidfd)

    def authorised(self, sender: str) -> bool:
        subject = ("system-bus-name", {"name": ("s", sender)})
        msg = new_method_call(POLKIT, "CheckAuthorization", "(sa{sv})sa{ss}us",
                              (subject, POLKIT_ACTION, {}, NO_INTERACTION, ""))
        reply = self.outbox.send_and_get_reply(msg, timeout=10)
        if reply.header.message_type == MessageType.error:
            log(f"polkit error: {reply.body}")
            return False
        is_authorised, _challenge, _details = reply.body[0]
        return bool(is_authorised)

    def handle(self, msg) -> None:
        fields = msg.header.fields
        member = fields.get(HeaderFields.member)
        sender = fields.get(HeaderFields.sender)
        if fields.get(HeaderFields.interface) not in (INTERFACE, None) \
                or fields.get(HeaderFields.path) != OBJECT_PATH \
                or member not in ("ListSnapshots", "OpenHome"):
            self.inbox.send(new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod",
                                      "s", (f"unknown method {member}",)))
            return

        fd = -1
        try:
            if not self.authorised(sender):
                raise core.HelperError("NotAuthorized", "not authorised to browse home history")
            caller = core.Caller.from_uid(self.caller_uid(sender))
            self.check_process(sender, caller)
            config = core.config_for_home(caller.home, core.read_configs())
            if member == "ListSnapshots":
                reply = new_method_return(msg, "sa(ux)",
                                          (config.name, core.list_snapshots(config)))
            else:
                if msg.header.fields.get(HeaderFields.signature) != "u":
                    raise core.HelperError("InvalidArgs", "OpenHome takes one snapshot number")
                fd = core.open_home(config, int(msg.body[0]), caller)
                reply = new_method_return(msg, "h", (fd,))
            log(f"{member} for uid {caller.uid}: ok")
        except core.HelperError as e:
            log(f"{member} from {sender}: {e.name}: {e}")
            reply = new_error(msg, ERROR_PREFIX + e.name, "s", (str(e),))
        except Exception as e:  # noqa: BLE001 - never crash on one bad request
            log(f"{member} from {sender}: internal error: {e!r}")
            reply = new_error(msg, ERROR_PREFIX + "Internal", "s", ("internal error",))
        try:
            self.inbox.send(reply)
        finally:
            if fd >= 0:
                os.close(fd)

    def run(self) -> int:
        try:
            return self._serve()
        finally:
            self.inbox.close()
            self.outbox.close()

    def _serve(self) -> int:
        # When the bus starts us for a call, it delivers that call as soon as
        # we own the name, possibly before the RequestName reply. A blocking
        # send_and_get_reply discards other messages while it waits, so catch
        # method calls in a filter meanwhile and handle them first.
        with self.inbox.filter(MatchRule(type="method_call"), bufsize=64) as early:
            code = self.inbox.send_and_get_reply(message_bus.RequestName(BUS_NAME, 4)).body[0]
        if code != 1:  # 1 = primary owner
            log(f"could not own {BUS_NAME} (reply {code})")
            return 1
        log(f"started; {len(early)} queued request(s)")
        for msg in list(early):
            self.handle(msg)
        last = time.monotonic()
        while True:
            try:
                msg = self.inbox.receive(timeout=IDLE_EXIT_SECONDS)
            except TimeoutError:
                if time.monotonic() - last >= IDLE_EXIT_SECONDS:
                    return 0
                continue
            if msg.header.message_type == MessageType.method_call:
                last = time.monotonic()
                self.handle(msg)


def main() -> int:
    if os.geteuid() != 0:
        log("must run as root (started by the system bus)")
        return 1
    return Service().run()
