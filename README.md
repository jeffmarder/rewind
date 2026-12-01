# Rewind

*Your files. Back in time.*

Rewind lets you browse earlier versions of the files in your home folder and
put back the ones you need, using the Btrfs snapshots Snapper already takes.
It is aimed at KDE Plasma first.

## Status

**Early development.** Rewind browses your real home snapshots through its
privileged helper (see `helper/`), or built-in sample data with `--sample`.
Restore does not write files yet; it only shows what would happen.

## Running

Requires Linux 5.12+, Python 3.11+, your distribution's PySide6 and jeepney
(Arch: `pacman -S pyside6 python-jeepney`).
Do not use the PyPI wheel: it bundles its own Qt and cannot use the KDE
platform theme, so Breeze colours, fonts and dark mode would not apply.

```sh
sudo helper/install.sh                         # once: the snapshot helper
PYTHONPATH=src python3 -m rewind snapshots     # check it: lists snapshots
PYTHONPATH=src python3 -m rewind              # opens at Home
PYTHONPATH=src python3 -m rewind --sample     # sample history, no helper needed
PYTHONPATH=src python3 -m rewind ~/Documents  # opens a folder
PYTHONPATH=src python3 -m rewind ~/Documents/meeting-notes.md
```

Keyboard: arrow keys and Enter in the folder view; Backspace or Alt+Up goes
up a folder; Ctrl+Up / Ctrl+Down move through time (or Up/Down with the
timeline focused); Escape or Ctrl+End returns to Now; Ctrl+H shows hidden files.

Set `REWIND_REDUCED_MOTION=1` to preview the experience with animations off;
otherwise Rewind follows KDE's animation speed setting.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, what the privileged
helper guarantees, and how to report problems.

## Tests

```sh
PYTHONPATH=src:tests QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests
```

## License

Rewind is free software, released under the GNU General Public License,
version 3 or (at your option) any later version. See [LICENSE](LICENSE).
