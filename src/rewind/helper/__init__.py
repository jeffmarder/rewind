# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Privileged helper: hands the caller a read-only view of their own home in a snapshot.

This package runs as root, activated on demand over the system D-Bus. It
must not import Qt or anything else from the GUI side.
"""

# Provisional names until the project name is settled (see design notes).
BUS_NAME = "local.rewind.Helper1"
OBJECT_PATH = "/local/rewind/Helper1"
INTERFACE = "local.rewind.Helper1"
POLKIT_ACTION = "local.rewind.browse-home-history"
ERROR_PREFIX = "local.rewind.Helper1.Error."
