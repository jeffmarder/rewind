# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise the helper's root code path inside a user namespace.

Run by tests/test_helper_privileged.py under `unshare --map-auto
--map-root-user`, where this process is root with mapped sub-IDs, so the
fork, setfsuid/setfsgid, openat2 and descriptor handoff run for real
against a throwaway fixture. Prints OK on success.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
from rewind.helper import core  # noqa: E402
t = tempfile.mkdtemp(dir=os.environ.get("TMPROOT"))
try:
    sub = os.path.join(t, "home"); home = os.path.join(sub, "alice")
    os.makedirs(home); os.chown(home, 1000, 1000); os.chmod(home, 0o710)
    snaps = os.path.join(sub, ".snapshots"); os.makedirs(snaps); os.chmod(snaps, 0o750)
    sh = os.path.join(snaps, "5", "snapshot", "alice"); os.makedirs(sh)
    with open(os.path.join(sh, "a.txt"), "w") as f:
        f.write("x")
    os.chown(sh, 1000, 1000); os.chmod(sh, 0o710)
    secret = os.path.join(snaps, "5", "snapshot", "bob"); os.makedirs(secret)
    os.chown(secret, 1001, 1001); os.chmod(secret, 0o700)
    core.BTRFS_SUBVOL_ROOT_INO = os.stat(snaps).st_ino
    core._is_read_only_subvolume = lambda fd: True
    core._detached_mount = lambda fd: os.dup(fd)   # mount isolation tested elsewhere
    caller = core.Caller(1000, 1000, (1000,), home)
    fd = core.open_home(core.Config("home", sub), 5, caller)
    assert os.listdir(fd) == ["a.txt"], os.listdir(fd)
    # Permission checks are the caller's: someone else's private home is refused.
    other = core.Caller(1000, 1000, (1000,), os.path.join(sub, "bob"))
    try:
        core.open_home(core.Config("home", sub), 5, other)
        raise AssertionError("opened another user's home")
    except core.HelperError as e:
        assert e.name == "NotOwner", e.name
    # Sandbox check through the root path: ordinary process allowed,
    # no-new-privileges process refused.
    import subprocess
    import time
    plain = subprocess.Popen(["sleep", "30"])
    jailed = subprocess.Popen(["setpriv", "--no-new-privs", "sleep", "30"])
    time.sleep(0.2)
    try:
        core.check_caller_process(plain.pid, os.pidfd_open(plain.pid), caller)
        try:
            core.check_caller_process(jailed.pid, os.pidfd_open(jailed.pid), caller)
            raise AssertionError("sandboxed caller was allowed")
        except core.HelperError as e:
            assert e.name == "Sandboxed", e.name
    finally:
        for p in (plain, jailed):
            p.kill()
            p.wait()
    print("OK")
finally:
    shutil.rmtree(t)
