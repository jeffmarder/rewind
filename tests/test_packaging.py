# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Packaging files: helper staging with DESTDIR, desktop file and AppStream."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_ID = "io.github.jeffmarder.Rewind"


class HelperStagingTest(unittest.TestCase):
    def test_destdir_stages_every_helper_file_without_root(self):
        with tempfile.TemporaryDirectory() as dest:
            env = dict(os.environ, DESTDIR=dest)
            subprocess.run(["sh", str(ROOT / "helper/install.sh")], env=env, check=True,
                           capture_output=True)
            staged = {str(p.relative_to(dest)) for p in Path(dest).rglob("*") if p.is_file()}
            self.assertEqual(staged, {
                "usr/lib/rewind/rewind-helper",
                "usr/lib/rewind/python/rewind/__init__.py",
                "usr/lib/rewind/python/rewind/safeopen.py",
                "usr/lib/rewind/python/rewind/helper/__init__.py",
                "usr/lib/rewind/python/rewind/helper/core.py",
                "usr/lib/rewind/python/rewind/helper/service.py",
                "usr/lib/systemd/system/rewind-helper.service",
                f"usr/share/dbus-1/system.d/{APP_ID}.Helper1.conf",
                f"usr/share/dbus-1/system-services/{APP_ID}.Helper1.service",
                f"usr/share/polkit-1/actions/{APP_ID}.policy",
            })
            launcher = Path(dest, "usr/lib/rewind/rewind-helper").stat().st_mode
            self.assertEqual(stat.S_IMODE(launcher), 0o755)
            policy = Path(dest, f"usr/share/polkit-1/actions/{APP_ID}.policy").stat().st_mode
            self.assertEqual(stat.S_IMODE(policy), 0o644)

    def test_destdir_refuses_uninstall(self):
        with tempfile.TemporaryDirectory() as dest:
            env = dict(os.environ, DESTDIR=dest)
            result = subprocess.run(["sh", str(ROOT / "helper/install.sh"), "uninstall"],
                                    env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)


class DataFilesTest(unittest.TestCase):
    def test_desktop_file_matches_app_id_and_icon(self):
        text = (ROOT / f"data/{APP_ID}.desktop").read_text()
        self.assertIn(f"Icon={APP_ID}\n", text)
        self.assertTrue((ROOT / f"data/{APP_ID}.svg").is_file())
        app = (ROOT / "src/rewind/app.py").read_text()
        self.assertIn(f'APP_ID = "{APP_ID}"', app)

    @unittest.skipUnless(shutil.which("desktop-file-validate"), "desktop-file-validate missing")
    def test_desktop_file_validates(self):
        subprocess.run(["desktop-file-validate", str(ROOT / f"data/{APP_ID}.desktop")],
                       check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("appstreamcli"), "appstreamcli missing")
    def test_metainfo_validates(self):
        subprocess.run(["appstreamcli", "validate", "--no-net",
                        str(ROOT / f"data/{APP_ID}.metainfo.xml")],
                       check=True, capture_output=True)

    def test_versions_agree(self):
        pyproject = (ROOT / "pyproject.toml").read_text()
        pkgbuild = (ROOT / "packaging/arch/PKGBUILD").read_text()
        metainfo = (ROOT / f"data/{APP_ID}.metainfo.xml").read_text()
        version = next(line.split('"')[1] for line in pyproject.splitlines()
                       if line.startswith("version = "))
        self.assertIn(f"\npkgver={version}\n", pkgbuild)
        self.assertIn(f'<release version="{version}"', metainfo)


if __name__ == "__main__":
    unittest.main()
