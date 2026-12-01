# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Privileged helper: hands the caller a read-only view of their own home in a snapshot.

This package runs as root, activated on demand over the system D-Bus. It
must not import Qt or anything else from the GUI side.
"""

# Provisional names until the project name is settled (see design notes).
BUS_NAME = "io.github.jeffmarder.Rewind.Helper1"
OBJECT_PATH = "/io/github/jeffmarder/Rewind/Helper1"
INTERFACE = "io.github.jeffmarder.Rewind.Helper1"
POLKIT_ACTION = "io.github.jeffmarder.Rewind.browse-home-history"
ERROR_PREFIX = "io.github.jeffmarder.Rewind.Helper1.Error."
