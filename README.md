<div align="center">

<img src="data/io.github.jeffmarder.Rewind.svg" alt="" width="96">

# Rewind

*Your files. Back in time.*

[![License: GPL v3+](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)
![Platform: KDE Plasma](https://img.shields.io/badge/platform-KDE%20Plasma%206-1d99f3)
![Filesystem: Btrfs + Snapper](https://img.shields.io/badge/snapshots-Btrfs%20%2B%20Snapper-orange)
![Status: early development](https://img.shields.io/badge/status-early%20development-lightgrey)

<img src="docs/images/hero.png" alt="Rewind showing a Documents folder as it was earlier today, with a deleted file selected for restoring" width="860">

</div>

Rewind lets you browse earlier versions of the files in your home folder and
put back the ones you need, using the Btrfs snapshots that Snapper already
takes. It is built to feel like part of the KDE Plasma desktop: right-click a
folder or file in Dolphin, step back through time, and restore what you lost.

<p align="center">
  <img src="docs/images/flip.gif" alt="Flipping back through snapshots of a folder" width="720">
</p>

## Features

- **Step back through any folder.** Each snapshot is a card in a deck; flip
  back and forward with the timeline or the keyboard. Files that have since
  been deleted or changed are marked, and *Only Changes* hides everything else.
- **See a file's whole life at a glance.** Select anything and the timeline
  lights up: where it existed, when it was created, each change, and when it
  was deleted. Click a lit moment to go there.
- **See exactly what changed.** Compare any file with its current version:
  side-by-side text differences with word-level highlights, images side by
  side or with a swipe divider, and for every file its type, size, dates,
  permissions and SHA-256 checksums.
- **Every version of a file.** Double-click a file, or choose *View Previous
  Versions* in Dolphin, and flip through its distinct versions like a deck of
  cards. Each one shows its changes marked in place, and pinning a version
  compares every other version with it. Identical versions are grouped and
  verified.
- **Find anything, even if it's gone.** Start typing and Rewind searches the
  names of your files now and in every snapshot, with deleted files listed
  separately. The timeline shows each result's history as you move through
  them, and Enter opens a file at the right version.
- **Restore without fear.** Restores are instant on Btrfs (reflink copies)
  and never overwrite anything silently. Keep both versions, or replace the
  current one, which moves it to the Trash. Undo is one click away.
- **Open old versions in your usual apps** as read-only copies named with
  their time.
- **Native to Plasma.** Breeze icons and colours, light and dark themes, your
  accent colour, KDE's animation speed setting, and full keyboard control.
- **Private by design.** You can only ever read your own files. A small,
  hardened helper does the one thing that needs root; see [SECURITY.md](SECURITY.md).

<p align="center">
  <img src="docs/images/versions.gif" alt="Flipping back through the versions of a text file, each card marking what changed since the version before" width="720">
  <br><em>Double-click a file to flip through its versions; each card marks what changed</em>
</p>

<p align="center">
  <img src="docs/images/search.gif" alt="Typing a search, moving to a deleted file whose history lights up on the timeline, and opening it" width="720">
  <br><em>Search every snapshot as you type; deleted files are found too, and the timeline shows each result's history</em>
</p>

<table>
  <tr>
    <td><img src="docs/images/search.png" alt="Search results for notes: current files first, then a deleted file, with its history lit on the timeline"></td>
    <td><img src="docs/images/history.png" alt="The versions of a text file as a deck of cards, with the changes in the front one marked in place"></td>
  </tr>
  <tr>
    <td align="center"><em>Found, even though it was deleted</em></td>
    <td align="center"><em>Every version of a file, and what changed</em></td>
  </tr>
  <tr>
    <td><img src="docs/images/diff.png" alt="Side-by-side differences between an older and the current version of a text file"></td>
    <td><img src="docs/images/dark.png" alt="Only Changes in the dark theme, with the selected file's history lit on the timeline"></td>
  </tr>
  <tr>
    <td align="center"><em>Compare a version with your current file</em></td>
    <td align="center"><em>Only Changes, and a file's life on the timeline, in the dark theme</em></td>
  </tr>
</table>

<sub>Screenshots use Rewind's built-in sample data.</sub>

## Requirements

- Linux 5.12 or later with a **Btrfs** home folder and **Snapper** taking
  snapshots of it (a Snapper configuration for `/home` or your home subvolume)
- KDE Plasma 6 (other desktops work, with less integration)
- Python 3.11+, your distribution's **PySide6**, and **jeepney**
  (Arch: `pacman -S pyside6 python-jeepney`;
  Gentoo: `dev-python/pyside` and `dev-python/jeepney`)

Use your distribution's PySide6, not the PyPI wheel: the wheel bundles its own
Qt and cannot use the KDE platform theme, so Breeze colours, fonts and dark
mode would not apply.

## Installing

**Arch Linux:** `packaging/arch/PKGBUILD` builds the `rewind-files` package
(named so because the AUR's `rewind-bin`, an unrelated app, already installs a
`rewind` command). It installs the app, the snapshot helper, the launcher entry
and the Dolphin menu items. If you installed the helper with
`helper/install.sh` before, remove it first with
`sudo helper/install.sh uninstall`.

## Installing from source

From a checkout:

```sh
# 1. The snapshot helper (system-wide, needs root; nothing runs until used)
sudo helper/install.sh

# 2. Check that it can see your snapshots
PYTHONPATH=src python3 -m rewind snapshots

# 3. Run Rewind
PYTHONPATH=src python3 -m rewind
```

To add Rewind to Dolphin's right-click menu, install the `rewind` command
(for example `pipx install --system-site-packages .`, which uses your
distribution's PySide6) and copy the service menus:

```sh
install -Dm755 integrations/dolphin/*.desktop -t ~/.local/share/kio/servicemenus/
```

For a launcher entry with Rewind's icon, also copy the files in `data/`:

```sh
install -Dm644 data/io.github.jeffmarder.Rewind.desktop -t ~/.local/share/applications/
install -Dm644 data/io.github.jeffmarder.Rewind.svg -t ~/.local/share/icons/hicolor/scalable/apps/
```

To remove the helper: `sudo helper/install.sh uninstall`.

## Using Rewind

```sh
rewind                     # your home folder
rewind ~/Documents         # a folder: browse its history
rewind ~/Documents/a.odt   # a file: all its previous versions
rewind --sample            # explore with built-in sample data, no setup needed
```

| Keys | Action |
| --- | --- |
| Ctrl+↑ / Ctrl+↓ | Earlier / later snapshot or version (or ↑ / ↓ with the timeline focused) |
| Esc, Ctrl+End | Back to now; from a file's versions, back to its folder |
| Enter, double-click | Open a folder, or show every version of a file |
| Ctrl+O | Open the file on screen in its app (a read-only copy for old versions) |
| Ctrl+P | Pin the version on screen to compare the others with it |
| Ctrl+F, /, or just type | Search file names, now and in every snapshot |
| Backspace, Alt+↑ | Up one folder |
| Ctrl+H, Alt+. | Show hidden files |
| Ctrl+A | Select all |

Rewind follows KDE's *Animation speed* setting; *Instant* turns animations
off. `REWIND_REDUCED_MOTION=1` does the same for one run.

## How it works

Snapper snapshots are readable only by root. Rewind's privileged helper is
started on demand over D-Bus and does exactly one thing: it hands you a
read-only view of *your own* home folder inside a snapshot, isolated so it
cannot reach anything else. It refuses sandboxed callers and runs under a
strict systemd sandbox. Everything else, including restoring files, happens
in the ordinary, unprivileged app. The design, threat model and limits are
documented in [SECURITY.md](SECURITY.md).

## Development

```sh
PYTHONPATH=src:tests QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m rewind --sample      # UI work without a helper
tools/readme-screenshots.sh [name ...]         # regenerate the images above (all, or by name)
```

The tests include the helper's root code path, run inside an unprivileged
user namespace where available.

## Status

Rewind is in early development. Browsing, comparing, file history and
restoring work on real snapshots; packaging, translations and an optional
password mode for the helper are still to come.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, what the helper
guarantees, and how to report a vulnerability privately.

## License

Rewind is free software, released under the GNU General Public License,
version 3 or (at your option) any later version. See [LICENSE](LICENSE).
