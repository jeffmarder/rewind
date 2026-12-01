# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""End-to-end helper request path on the session bus, unprivileged.

Exercises D-Bus message handling, error replies and file-descriptor passing
between rewind.helper.service and rewind.helperclient against a fixture
snapshot tree. Polkit and the caller lookup are stubbed; the real system-bus
path is checked manually with `rewind snapshots` after installing the helper.
"""

import os
import threading
import unittest
from unittest import mock

from rewind.helper import core, service
from rewind.helperclient import Client, HelperError
from test_helper_core import Fixture

HAVE_SESSION_BUS = bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))


class StubService(service.Service):
    def __init__(self, caller):
        super().__init__(bus="SESSION")
        self.stub_caller = caller

    def authorised(self, sender):
        return True

    def caller_uid(self, sender):
        return self.stub_caller.uid


@unittest.skipUnless(HAVE_SESSION_BUS, "needs a D-Bus session bus")
class HelperServiceTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.fx.snapshot(2, "2026-11-30 05:00:00", files=("old.txt",))
        self.fx.snapshot(3, "2026-12-01 13:00:07", files=("a.txt", "b.txt"))

        patches = [
            mock.patch.object(service, "IDLE_EXIT_SECONDS", 1),
            mock.patch.object(core, "read_configs", return_value=[self.fx.config]),
            mock.patch.object(core.Caller, "from_uid", return_value=self.fx.caller),
            mock.patch.object(core, "_is_read_only_subvolume", return_value=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        self.service = StubService(self.fx.caller)
        self.thread = threading.Thread(target=self.service.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.client = Client(bus="SESSION")
        self.addCleanup(self.client.close)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_snapshots(self):
        config, snaps = self.client.list_snapshots()
        self.assertEqual(config, "home")
        self.assertEqual([n for n, _ in snaps], [2, 3])
        self.assertEqual(snaps[1][1].utcoffset() is not None, True)

    def test_open_home_passes_a_working_descriptor(self):
        fd = self.client.open_home(3)
        try:
            self.assertEqual(sorted(os.listdir(fd)), ["a.txt", "b.txt"])
        finally:
            os.close(fd)

    def test_errors_come_back_by_name(self):
        with self.assertRaises(HelperError) as cm:
            self.client.open_home(99)
        self.assertEqual(cm.exception.name, "NoSuchSnapshot")


if __name__ == "__main__":
    unittest.main()
