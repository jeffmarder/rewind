#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Regenerate the README screenshots in docs/images/.
#
# Uses the built-in sample data (no helper, no real files) and renders inside
# a headless KWin at 2x, so nothing appears on screen and the images are
# sharp on high-DPI displays. Light and dark use stock Breeze colour schemes
# regardless of your own settings. Needs kwin_wayland, dbus-run-session (from
# dbus), Pillow and optipng.
#
# Each nested KWin gets its own session bus (dbus-run-session). On the host's
# bus it would register its window-management shortcuts with the host's
# global shortcut service and disable them when it exits, leaving Alt+Tab,
# Alt+F4 and friends dead in your real session until KWin restarts.
set -eu

# Usage: tools/readme-screenshots.sh [NAME ...]  (default: all images)
only=" $* "
wanted() { [ "$only" = "  " ] || case "$only" in *" $1 "*) true ;; *) false ;; esac; }

here=$(cd "$(dirname "$0")/.." && pwd)
out=$here/docs/images
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$out"

scheme_dir() {  # $1 = Light|Dark
    d=$work/xdg-$1
    mkdir -p "$d"
    { cat "/usr/share/color-schemes/Breeze$1.colors"
      printf '\n[General]\nColorScheme=Breeze%s\n[Icons]\nTheme=%s\n' "$1" \
          "$( [ "$1" = Dark ] && echo breeze-dark || echo breeze )"; } > "$d/kdeglobals"
    echo "$d"
}

cat > "$work/session.sh" <<SESSION
#!/bin/sh
cd "$here" && exec env QT_QPA_PLATFORM=wayland PYTHONPATH=src python3 -m rewind --sample "\$SHOT_PATH"
SESSION
chmod +x "$work/session.sh"

# shot NAME Light|Dark PATH [VAR=value ...]
shot() {
    name=$1; scheme=$2; path=$3; shift 3
    wanted "$name" || return 0
    env "$@" XDG_CONFIG_HOME="$(scheme_dir "$scheme")" QT_SCALE_FACTOR=2 SHOT_PATH="$path" \
        REWIND_NO_BADGE=1 REWIND_SCREENSHOT="$out/$name.png" \
        dbus-run-session -- kwin_wayland --virtual --width 2800 --height 1900 --socket "rewind-shot-$$" \
        --no-lockscreen --no-global-shortcuts --exit-with-session "$work/session.sh" \
        > "$work/$name.log" 2>&1 || { cat "$work/$name.log"; exit 1; }
    optipng -quiet -o2 "$out/$name.png"
    echo "wrote docs/images/$name.png"
}

# record NAME WIDTH PATH STEPS [VAR=value ...]: an animated GIF of
# REWIND_RECORD_STEPS (see src/rewind/app.py), recorded at 1x and scaled to WIDTH.
record() {
    name=$1; width=$2; path=$3; steps=$4; shift 4
    wanted "$name" || return 0
    rm -rf "$work/frames"; mkdir -p "$work/frames"
    env "$@" XDG_CONFIG_HOME="$(scheme_dir Light)" SHOT_PATH="$path" REWIND_NO_BADGE=1 \
        REWIND_RECORD_FLIP="$work/frames" REWIND_RECORD_STEPS="$steps" REWIND_SCREENSHOT_DELAY=2500 \
        dbus-run-session -- kwin_wayland --virtual --width 1400 --height 1000 --socket "rewind-shot-$$" \
        --no-lockscreen --no-global-shortcuts --exit-with-session "$work/session.sh" \
        > "$work/$name.log" 2>&1 || { cat "$work/$name.log"; exit 1; }
    GIF_WIDTH=$width python3 "$here/tools/make-gif.py" "$work/frames" "$out/$name.gif"
    echo "wrote docs/images/$name.gif"
}

H=$HOME
shot hero Light "$H/Documents" REWIND_AT=-4 REWIND_SELECT=meeting-notes.md REWIND_SCREENSHOT_DELAY=2500
shot dark Dark "$H/Documents" REWIND_AT=-4 REWIND_ONLY_CHANGES=1 REWIND_SELECT=budget.ods REWIND_SCREENSHOT_DELAY=2500
shot diff Light "$H" REWIND_AT=-6 REWIND_SELECT=notes.md REWIND_COMPARE=notes.md REWIND_SCREENSHOT_DELAY=3500
shot history Dark "$H/notes.md" REWIND_SCREENSHOT_DELAY=3500
shot search Light "$H/Documents" REWIND_SEARCH=notes REWIND_SEARCH_MOVE=3 REWIND_SCREENSHOT_DELAY=3500

# Flipping back through a folder's snapshots, then through a file's versions.
record flip 900 "$H/Documents" "earlier,earlier,later" REWIND_AT=-3
record versions 720 "$H/notes.md" "earlier,earlier@0.62/1400,later@0.62/1200"
# Typing a search, choosing the deleted file (its history lights up), opening it.
record search 900 "$H/Documents" \
    "win.startSearch:n@0.15/90,win.startSearch:o@0.15/90,win.startSearch:t@0.15/90,win.startSearch:e@0.15/90,win.startSearch:s@0.6/900,win.moveSearch:1@0.3/350,win.moveSearch:1@0.3/350,win.moveSearch:1@0.6/1400,win.acceptSearch@0.9/1600"
