"""Qt application setup for the Rewind window."""

from __future__ import annotations

import configparser
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QLibraryInfo, QSize, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from rewind import sample
from rewind.controller import Controller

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


def _resolve_start(path: str | None, data: sample.Sample) -> tuple[list[str], str | None, str]:
    """Map a command-line path onto the sample tree: (folder parts, selected name, notice)."""
    home = Path.home()
    if not path:
        return [], None, ""
    p = Path(os.path.abspath(os.path.expanduser(path)))
    try:
        rel = p.relative_to(home)
    except ValueError:
        return [], None, "Rewind only shows files in your home folder."
    parts = list(rel.parts)

    node, walked = data.root, []
    for name in parts:
        child = node.children.get(name)
        if child is None:
            shown = "/".join(parts)
            return walked, None, (f"Prototype: “{shown}” isn’t in the sample data, "
                                  "so Rewind opened the nearest sample folder.")
        if not child.is_dir:
            return walked, name, ""
        node, walked = child, walked + [name]
    return walked, None, ""


def _log_launch(argv: list[str], age_ms: float | None) -> None:
    try:
        log = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "rewind"
        log.mkdir(parents=True, exist_ok=True)
        with open(log / "launch.log", "a") as f:
            age = f"{age_ms:.0f} ms" if age_ms is not None else "unknown"
            f.write(f"{datetime.now().isoformat(timespec='seconds')} "
                    f"argv={argv!r} process-start-to-first-frame={age}\n")
    except OSError:
        pass


def _choose_style() -> None:
    if os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        return
    qml_root = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath))
    if (qml_root / "org/kde/desktop").is_dir():
        QQuickStyle.setStyle("org.kde.desktop")
    else:
        QQuickStyle.setStyle("Fusion")


def run(path: str | None) -> int:
    QGuiApplication.setApplicationName("Rewind")
    QGuiApplication.setApplicationDisplayName("Rewind")
    QGuiApplication.setDesktopFileName("rewind")
    _choose_style()
    # QApplication rather than QGuiApplication: the KDE desktop style paints
    # controls through QStyle, which needs the widgets application object.
    qapp = QApplication(sys.argv[:1])
    if not QIcon.themeName():
        QIcon.setThemeName("breeze")
    qapp.setWindowIcon(QIcon.fromTheme("document-revert"))

    data = sample.build()
    parts, select, notice = _resolve_start(path, data)
    controller = Controller(data, parts, select, notice, _motion_factor())
    if (at := os.environ.get("REWIND_AT")) is not None:
        i = int(at)
        controller.timeIndex = i if i >= 0 else len(data.snapshots) + 1 + i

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

    def first_frame() -> None:
        window.frameSwapped.disconnect(first_frame)
        _log_launch(sys.argv[1:], _process_age_ms())

    window.frameSwapped.connect(first_frame)

    # Development aid: REWIND_SCREENSHOT=out.png grabs the window and exits.
    if shot := os.environ.get("REWIND_SCREENSHOT"):
        def grab() -> None:
            window.grabWindow().save(shot)
            qapp.quit()
        QTimer.singleShot(int(os.environ.get("REWIND_SCREENSHOT_DELAY", "1200")), grab)

    return qapp.exec()
