# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command-line entry point: ``rewind [PATH]``."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv

    if argv[:1] == ["snapshots"]:
        return snapshots(argv[1:])

    parser = argparse.ArgumentParser(
        prog="rewind",
        description="Browse earlier versions of the files in your home folder.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="file or folder to open (default: your home folder)",
    )
    parser.add_argument("--sample", action="store_true",
                        help="show built-in sample history instead of your snapshots")
    args = parser.parse_args(argv)

    from rewind.app import run

    return run(args.path, sample_mode=args.sample)


def snapshots(argv: list[str]) -> int:
    """Diagnostics: list home snapshots through the helper and open the newest."""
    import json
    import os

    parser = argparse.ArgumentParser(prog="rewind snapshots",
                                     description="List your home folder's snapshots (no GUI).")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    from rewind.helperclient import Client, HelperError

    try:
        with Client() as client:
            config, snaps = client.list_snapshots()
            check = None
            if snaps:
                fd = client.open_home(snaps[-1][0])
                try:
                    check = {"snapshot": snaps[-1][0], "entries": len(os.listdir(fd)),
                             "contained": _dotdot_stays_inside(fd)}
                finally:
                    os.close(fd)
    except HelperError as e:
        print(f"rewind: {e} ({e.name})", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"config": config,
                          "snapshots": [{"number": n, "time": t.isoformat()} for n, t in snaps],
                          "newest_home": check}, indent=2))
    else:
        print(f"Snapper config: {config} ({len(snaps)} snapshots)")
        for n, t in snaps:
            print(f"  #{n:<5} {t:%a %Y-%m-%d %H:%M %Z}")
        if check:
            print(f"Opened your home in snapshot #{check['snapshot']}: "
                  f"{check['entries']} entries")
            print("Isolation: '..' stays inside your home" if check["contained"]
                  else "WARNING: '..' escapes your home in the snapshot")
    return 0 if not check or check["contained"] else 3


def _dotdot_stays_inside(fd: int) -> bool:
    """True if '..' from the handed-out home resolves back to the home itself."""
    import os

    up = os.open("..", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=fd)
    try:
        a, b = os.fstat(fd), os.fstat(up)
        return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
    finally:
        os.close(up)
