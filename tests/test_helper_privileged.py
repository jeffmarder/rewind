# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""The helper's root path (fork, setfsuid, openat2, fd handoff) in a user namespace."""

import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "support", "root_path_check.py")


def _can_unshare() -> bool:
    if not shutil.which("unshare"):
        return False
    r = subprocess.run(["unshare", "--map-auto", "--map-root-user", "true"],
                       capture_output=True)
    return r.returncode == 0


@unittest.skipUnless(_can_unshare(), "needs unprivileged user namespaces with sub-IDs")
class RootPathTests(unittest.TestCase):
    def test_root_path_opens_own_home_and_refuses_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(["unshare", "--map-auto", "--map-root-user", "python3", "-I", SCRIPT],
                               capture_output=True, text=True, timeout=30,
                               env={**os.environ, "TMPROOT": tmp})
        self.assertEqual(r.stdout.strip().splitlines()[-1:], ["OK"], r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
