# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later

"""Qt application setup for the Rewind window."""

from __future__ import annotations

import configparser
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QLibraryInfo, QSize, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtWidgets import QApplication

from rewind import sample
from rewind.controller import Controller
from rewind.loader import Loader
from rewind.source import HomeSource, SampleSource

QML_DIR = Path(__file__).resolve().parent / "qml"


class ThemeIconProvider(QQuickImageProvider):
    """Serves ``image://theme/<name>[|fallback...]`` from the desktop icon theme."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id: str, size: QSize, requested: QSize) -> QPixmap:  # noqa: A002, N802
        names = unquote(id.split("?", 1)[0]).split("|")
        icon = next((QIcon.fromTheme(n) for n in names if QIcon.hasThemeIcon(n)),
                    QIcon.fromTheme("unknown"))
        w = requested.width() if requested.width() > 0 else 64
        h = requested.height() if requested.height() > 0 else w
        return icon.pixmap(QSize(w, h))


def _process_age_ms() -> float | None:
    """Milliseconds since this process started, from /proc."""
    try:
        with open("/proc/self/stat") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        with open("/proc/uptime") as f:
            uptime = float(f.read().split()[0])
        return (uptime - int(fields[19]) / os.sysconf("SC_CLK_TCK")) * 1000
    except (OSError, ValueError, IndexError):
        return None


def _motion_factor() -> float:
    """KDE's animation speed setting; 0 means animations are off."""
    if os.environ.get("REWIND_REDUCED_MOTION") == "1":
        return 0.0
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        cfg.read(os.path.join(base, "kdeglobals"), encoding="utf-8")
        return max(0.0, float(cfg.get("KDE", "AnimationDurationFactor", fallback="1")))
    except (configparser.Error, ValueError, UnicodeDecodeError):
        return 1.0


def resolve_start(path: str | None, source, *, sample_mode: bool = False
                  ) -> tuple[list[str], str | None, str]:
    """Map a command-line path to (folder parts, selected name, notice).

    A path that no longer exists opens its nearest existing parent with the
    missing item selected, ready to be found further back in time.
    """
    home = Path(source.home)
    if not path:
        return [], None, ""
    p = Path(os.path.abspath(os.path.expanduser(path)))
    try:
        parts = list(p.relative_to(home).parts)
    except ValueError:
        return [], None, "Rewind only shows files in your home folder."

    walked: list[str] = []
    for i, name in enumerate(parts):
        if source.is_live_dir(walked + [name]):
            walked.append(name)
            continue
        rest = parts[i:]
        if sample_mode:
            if len(rest) == 1 and _sample_has(source, walked, name):
                return walked, name, ""
            shown = "/".join(parts)
            return walked, None, (f"Prototype: “{shown}” isn’t in the sample data, "
                                  "so Rewind opened the nearest sample folder.")
        if len(rest) == 1 and os.path.lexists(p):
            return walked, name, ""  # an existing file: select it
        return walked, name, f"“{'/'.join(rest)}” isn’t in your home folder now. " \
                             "Look for it at an earlier time."
    return walked, None, ""


def _sample_has(source, parts: list[str], name: str) -> bool:
    try:
        return any(e.name == name for e in source.listdir(None, parts))
    except OSError:
        return False


def _special_icons(home: str) -> dict:
    """Icons for the XDG user folders (Documents, Pictures, ...) wherever they are."""
    from PySide6.QtCore import QStandardPaths as SP
    icons = {}
    for loc, icon in ((SP.StandardLocation.DocumentsLocation, "folder-documents"),
                      (SP.StandardLocation.PicturesLocation, "folder-pictures"),
                      (SP.StandardLocation.MusicLocation, "folder-music"),
                      (SP.StandardLocation.MoviesLocation, "folder-videos"),
                      (SP.StandardLocation.DownloadLocation, "folder-download"),
                      (SP.StandardLocation.DesktopLocation, "user-desktop"),
                      (SP.StandardLocation.TemplatesLocation, "folder-templates"),
                      (SP.StandardLocation.PublicShareLocation, "folder-publicshare")):
        path = SP.writableLocation(loc)
        if path and os.path.normpath(path) != os.path.normpath(home):
            try:
                icons[tuple(Path(path).relative_to(home).parts)] = icon
            except ValueError:
                pass
    return icons


def _log_launch(argv: list[str], age_ms: float | None) -> None:
    try:
        from rewind.cachedir import cache_dir
        log = Path(cache_dir())
        with open(log / "launch.log", "a") as f:
            age = f"{age_ms:.0f} ms" if age_ms is not None else "unknown"
            f.write(f"{datetime.now().isoformat(timespec='seconds')} "
                    f"argv={argv!r} process-start-to-first-frame={age}\n")
    except OSError:
        pass


def call_window(window, function: str, arg=None) -> None:
    """Call a function of Main.qml (development aids)."""
    from PySide6.QtCore import Q_ARG, QMetaObject
    if arg is None or arg == "":
        QMetaObject.invokeMethod(window, function)
    else:
        QMetaObject.invokeMethod(window, function, Q_ARG("QVariant", arg))


def _choose_style() -> None:
    # Set through the environment rather than QQuickStyle.setStyle: some
    # PySide6 builds (Gentoo's before 6.12) leave out QtQuickControls2. Qt
    # reads the variable when the QML engine first loads QtQuick.Controls.
    if os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        return
    qml_root = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath))
    kde = (qml_root / "org/kde/desktop").is_dir()
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "org.kde.desktop" if kde else "Fusion"


APP_ID = "io.github.jeffmarder.Rewind"


def _app_icon() -> QIcon:
    """The installed app icon, else the checkout's copy, else a generic one."""
    checkout = Path(__file__).resolve().parents[2] / "data" / f"{APP_ID}.svg"
    fallback = QIcon(str(checkout)) if checkout.is_file() else QIcon.fromTheme("document-revert")
    return QIcon.fromTheme(APP_ID, fallback)


def run(path: str | None, *, sample_mode: bool = False) -> int:
    QGuiApplication.setApplicationName("Rewind")
    QGuiApplication.setApplicationDisplayName("Rewind")
    QGuiApplication.setDesktopFileName(APP_ID)
    _choose_style()
    # QApplication rather than QGuiApplication: the KDE desktop style paints
    # controls through QStyle, which needs the widgets application object.
    qapp = QApplication(sys.argv[:1])
    if not QIcon.themeName():
        QIcon.setThemeName("breeze")
    qapp.setWindowIcon(_app_icon())

    sample_mode = sample_mode or os.environ.get("REWIND_SAMPLE") == "1"
    if sample_mode:
        data = sample.build()
        src = SampleSource(data)
        now = data.now
        special = {(n,): i for n, i in (("Documents", "folder-documents"),
                                        ("Pictures", "folder-pictures"),
                                        ("Downloads", "folder-download"),
                                        ("Music", "folder-music"),
                                        ("Projects", "folder-development"))}
    else:
        from rewind.helperclient import Client
        src = HomeSource(str(Path.home()), Client)
        now = None
        special = _special_icons(src.home)

    if not sample_mode:
        from rewind import opencopy
        threading.Thread(target=opencopy.clean_old, name="rewind-clean", daemon=True).start()

    parts, select, notice = resolve_start(path, src, sample_mode=sample_mode)
    opened_on_file = bool(select)
    # Development aids for screenshots: REWIND_SELECT=name preselects an item
    # without opening its history; REWIND_NO_BADGE=1 hides the sample badge.
    select = os.environ.get("REWIND_SELECT") or select
    controller = Controller(src, Loader(), now=now, parts=parts, select=select, notice=notice,
                            special_icons=special, motion_factor=_motion_factor(),
                            sample_mode=sample_mode,
                            sample_badge=sample_mode and os.environ.get("REWIND_NO_BADGE") != "1")
    qapp.aboutToQuit.connect(controller.shutdown)

    # Opened on a file (Dolphin's "View Previous Versions", or `rewind FILE`):
    # start in its versions; they load once the timeline is known.
    if opened_on_file and not os.environ.get("REWIND_SELECT"):
        controller.openVersions(select)

    # Development aids: REWIND_AT=-4 starts that many points back from Now;
    # REWIND_COMPARE=name then opens the compare sheet for that file;
    # REWIND_ONLY_CHANGES=1 turns the filter on.
    if (at := os.environ.get("REWIND_AT")) is not None:
        def jump() -> None:
            controller.snapshotsChanged.disconnect(jump)
            i = int(at)
            controller.timeIndex = i if i >= 0 else len(controller.snapshots) + i
            controller.onlyChanges = os.environ.get("REWIND_ONLY_CHANGES") == "1"
            if name := os.environ.get("REWIND_COMPARE"):
                QTimer.singleShot(400, lambda: controller.compare(name))
        controller.snapshotsChanged.connect(jump)

    engine = QQmlApplicationEngine()
    engine.warnings.connect(
        lambda warnings: [print(f"rewind: {w.toString()}", file=sys.stderr) for w in warnings])
    engine.addImageProvider("theme", ThemeIconProvider())
    engine.rootContext().setContextProperty("app", controller)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    if not engine.rootObjects():
        print("rewind: failed to load the interface", file=sys.stderr)
        return 1
    window = engine.rootObjects()[0]

    logged = []

    def first_frame() -> None:
        # A flag rather than disconnecting: frames can arrive back to back.
        if not logged:
            logged.append(True)
            _log_launch(sys.argv[1:], _process_age_ms())

    window.frameSwapped.connect(first_frame)

    # Development aid for screenshots: REWIND_SEARCH=text opens the search
    # with that text; REWIND_SEARCH_MOVE=n then highlights the n-th result.
    if (query := os.environ.get("REWIND_SEARCH")) is not None:
        def search() -> None:
            call_window(window, "startSearch", query)
            if move := os.environ.get("REWIND_SEARCH_MOVE"):
                QTimer.singleShot(700, lambda: call_window(window, "moveSearch", int(move)))
        QTimer.singleShot(900, search)

    # Development aid: REWIND_RECORD_FLIP=dir performs REWIND_RECORD_STEPS and
    # saves timestamped frames for an animated demo (see tools/make-gif.py).
    # A step is a controller slot ("earlier") or a window function with an
    # argument ("win.startSearch:n"), optionally followed by "@seconds" to
    # record after it (default 0.62) and "/ms" to pause before the next (700).
    if rec := os.environ.get("REWIND_RECORD_FLIP"):
        import json
        import time
        steps = os.environ.get("REWIND_RECORD_STEPS", "earlier,earlier,later").split(",")
        frames: list = []

        def timing(step: str) -> tuple[str, float, int]:
            action, _, when = step.partition("@")
            span, _, pause = when.partition("/")
            return action, float(span or 0.62), int(pause or 700)

        def record(step: int, until: float) -> None:
            t = time.monotonic()
            path = os.path.join(rec, f"frame-{len(frames):03d}.png")
            window.grabWindow().save(path)
            frames.append({"file": os.path.basename(path), "t": t})
            pause = timing(steps[step])[2]
            if t < until:
                QTimer.singleShot(25, lambda: record(step, until))
            elif step + 1 < len(steps):
                QTimer.singleShot(pause, lambda: run_step(step + 1))
            else:
                QTimer.singleShot(pause, finish)

        def run_step(step: int) -> None:
            action, span, _ = timing(steps[step])
            name, _, arg = action.partition(":")
            if name.startswith("win."):
                call_window(window, name[4:], arg)
            else:
                getattr(controller, name)()
            record(step, time.monotonic() + span)

        def finish() -> None:
            window.grabWindow().save(os.path.join(rec, f"frame-{len(frames):03d}.png"))
            frames.append({"file": f"frame-{len(frames):03d}.png", "t": time.monotonic()})
            with open(os.path.join(rec, "frames.json"), "w") as f:
                json.dump(frames, f)
            qapp.quit()
        QTimer.singleShot(int(os.environ.get("REWIND_SCREENSHOT_DELAY", "2000")), lambda: run_step(0))

    # Development aid: REWIND_SCREENSHOT=out.png grabs the window and exits.
    if shot := os.environ.get("REWIND_SCREENSHOT"):
        def grab() -> None:
            window.grabWindow().save(shot)
            qapp.quit()
        QTimer.singleShot(int(os.environ.get("REWIND_SCREENSHOT_DELAY", "1200")), grab)

    code = qapp.exec()
    # Tear the interface down while the controller still exists, so bindings
    # never evaluate against a destroyed `app` during shutdown.
    del window
    del engine
    return code
