#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

# Install or remove the Rewind privileged helper system-wide.
#
#   sudo helper/install.sh            install (or update)
#   sudo helper/install.sh uninstall  remove
#   DESTDIR=pkg helper/install.sh     stage into pkg/ for a distribution
#                                     package (no root, no reloads)
#
# The helper's code is copied into a root-owned directory; the system bus
# never runs code from this source checkout.
set -eu

dest=${DESTDIR:-}
if [ -z "$dest" ]; then
    [ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
fi

here=$(cd "$(dirname "$0")" && pwd)
src=$here/../src/rewind
lib=$dest/usr/lib/rewind

files="
/usr/share/dbus-1/system.d/io.github.jeffmarder.Rewind.Helper1.conf
/usr/share/dbus-1/system-services/io.github.jeffmarder.Rewind.Helper1.service
/usr/lib/systemd/system/rewind-helper.service
/usr/share/polkit-1/actions/io.github.jeffmarder.Rewind.policy
"

reload_bus() {
    systemctl daemon-reload
    # dbus-broker and dbus-daemon both re-read policy on reload.
    systemctl reload dbus.service 2>/dev/null || busctl call org.freedesktop.DBus \
        /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig >/dev/null || true
}

if [ "${1:-install}" = uninstall ]; then
    [ -z "$dest" ] || { echo "uninstall does not take DESTDIR" >&2; exit 1; }
    systemctl stop rewind-helper.service 2>/dev/null || true
    for f in $files; do rm -f "$f"; done
    rm -rf "$lib"
    reload_bus
    echo "Rewind helper removed."
    exit 0
fi

# A package declares jeepney as a dependency instead.
[ -n "$dest" ] || python3 -I -c 'import jeepney' 2>/dev/null || {
    echo "the helper needs python jeepney (Arch: python-jeepney, Gentoo: dev-python/jeepney)" >&2
    exit 1
}

umask 022
rm -rf "$lib/python"
install -d -m 0755 "$lib/python/rewind/helper"
install -m 0644 "$src/__init__.py" "$src/safeopen.py" "$lib/python/rewind/"
install -m 0644 "$src/helper/__init__.py" "$src/helper/core.py" "$src/helper/service.py" \
    "$lib/python/rewind/helper/"
install -m 0755 "$here/rewind-helper" "$lib/rewind-helper"

for f in $files; do
    install -D -m 0644 "$here/$(basename "$f")" "$dest$f"
done

if [ -n "$dest" ]; then
    echo "Rewind helper staged in $dest."
    exit 0
fi
reload_bus
echo "Rewind helper installed. It starts on demand; nothing runs until Rewind asks."
