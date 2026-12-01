# Rewind

*Your files. Back in time.*

Rewind lets you browse earlier versions of the files in your home folder and
put back the ones you need, using the Btrfs snapshots Snapper already takes.
It is aimed at KDE Plasma first.

## Status

**Visual prototype.** The window, timeline, transitions and states run on
built-in sample data. Rewind does not yet read real snapshots or restore
anything; Restore only shows what would happen.

## Running the prototype

Requires Python 3.11+ and your distribution's PySide6 (Arch: `pacman -S pyside6`).
Do not use the PyPI wheel: it bundles its own Qt and cannot use the KDE
platform theme, so Breeze colours, fonts and dark mode would not apply.

```sh
PYTHONPATH=src python3 -m rewind              # opens at Home
PYTHONPATH=src python3 -m rewind ~/Documents  # opens a folder
PYTHONPATH=src python3 -m rewind ~/Documents/meeting-notes.md
```

Keyboard: arrow keys and Enter in the folder view; Backspace or Alt+Up goes
up a folder; Ctrl+Up / Ctrl+Down move through time (or Up/Down with the
timeline focused); Escape or Ctrl+End returns to Now.

Set `REWIND_REDUCED_MOTION=1` to preview the experience with animations off;
otherwise Rewind follows KDE's animation speed setting.

## Tests

```sh
PYTHONPATH=src QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests
```
