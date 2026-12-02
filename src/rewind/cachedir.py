# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Rewind's cache folder, ~/.cache/rewind, kept private to the user.

It holds copies of old versions opened in other apps and the search index
of file names, so nobody else may open it, even where ~/.cache itself is
readable by others.
"""

from __future__ import annotations

import os
import stat


def private_dir(path: str) -> str:
    """Create ``path`` (mode 0700) or make an existing one of ours 0700."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise PermissionError(f"{path} is not a folder of yours")
    if stat.S_IMODE(st.st_mode) != 0o700:
        os.chmod(path, 0o700)
    return path


def cache_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return private_dir(os.path.join(base, "rewind"))
