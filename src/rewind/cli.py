"""Command-line entry point: ``rewind [PATH]``."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv

    if argv[:1] == ["snapshots"]:
        print("rewind snapshots: not available in the prototype yet", file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(
        prog="rewind",
        description="Browse earlier versions of the files in your home folder.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="file or folder to open (default: your home folder)",
    )
    args = parser.parse_args(argv)

    from rewind.app import run

    return run(args.path)
