// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

pragma Singleton
import QtQuick

// Every colour derives from the system palette so light and dark schemes,
// and the user's accent colour, carry through without separate themes.
QtObject {
    id: theme

    readonly property SystemPalette pal: SystemPalette { colorGroup: SystemPalette.Active }

    function luma(c) { return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b }
    function mix(a, b, t) {
        return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t,
                       a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t)
    }

    readonly property bool dark: luma(pal.window) < 0.5

    // Fixed colours used in mixes. They must be real color values: a string
    // such as black has no .r/.g/.b, and mix() would produce garbage.
    readonly property color black: "#000000"
    readonly property color white: "#ffffff"
    readonly property color breezeOrange: "#f67400"   // Breeze "neutral"
    readonly property color breezePurple: "#9b59b6"   // Breeze "visited"
    readonly property color breezeGreen: "#27ae60"    // Breeze "positive"

    // KDE animation speed (0 = animations off); 1 when unknown.
    readonly property real motion: (typeof app !== "undefined" && app) ? app.motionFactor : 1
    function ms(duration) { return Math.round(duration * motion) }

    readonly property real radius: 14

    readonly property color window: pal.window
    readonly property color text: pal.windowText
    readonly property color subtle: mix(pal.windowText, pal.window, 0.42)
    readonly property color hairline: mix(pal.windowText, pal.window, dark ? 0.84 : 0.87)
    readonly property color accent: pal.highlight

    // In dark schemes the base colour is darker than the window; lift the
    // card instead so it reads as in front of the stage, not sunk into it.
    readonly property color surface: dark ? Qt.lighter(pal.window, 1.12) : pal.base
    readonly property color surfaceText: pal.text
    readonly property color surfaceSubtle: mix(pal.text, surface, 0.45)
    readonly property color cardBorder: mix(pal.text, surface, dark ? 0.82 : 0.88)

    readonly property color stageTop: dark ? mix(mix(pal.window, black, 0.30), pal.highlight, 0.12)
                                           : mix(pal.window, pal.highlight, 0.14)
    readonly property color stageBottom: dark ? mix(pal.window, black, 0.50)
                                              : mix(pal.window, white, 0.45)
    function ghost(depth) { return mix(surface, stageTop, 0.18 + 0.2 * depth) }
    function ghostBorder(depth) { return mix(mix(pal.text, surface, dark ? 0.75 : 0.80), stageTop, 0.18 * depth) }

    readonly property color hoverFill: mix(surface, pal.highlight, dark ? 0.12 : 0.07)
    readonly property color selectionFill: mix(surface, pal.highlight, dark ? 0.30 : 0.17)
    readonly property color selectionBorder: mix(surface, pal.highlight, 0.65)

    readonly property color timelineLine: mix(pal.windowText, pal.window, 0.80)
    readonly property color timelineDot: mix(pal.windowText, pal.window, 0.55)
    readonly property color timelineHover: mix(pal.window, pal.highlight, dark ? 0.12 : 0.08)
    readonly property color timelineSelected: mix(pal.window, pal.highlight, dark ? 0.26 : 0.17)

    // "Deleted since" badge: Breeze neutral orange, tinted to the surface.
    readonly property color badgeFill: mix(surface, breezeOrange, dark ? 0.24 : 0.13)
    readonly property color badgeText: dark ? "#ffb877" : "#8f4300"

    // "Changed since" badge: Breeze's purple, tinted to the surface.
    readonly property color changedFill: mix(surface, breezePurple, dark ? 0.26 : 0.13)
    readonly property color changedText: dark ? "#d7b0ec" : "#6c2f8a"

    // Compare sheet verdicts.
    readonly property color sameFill: mix(surface, breezeGreen, dark ? 0.24 : 0.13)
    readonly property color sameText: dark ? "#8fe0ad" : "#1d6e3f"

    // Text differences: Breeze negative red and positive green, tinted.
    readonly property color breezeRed: "#da4453"
    readonly property color diffRemovedFill: mix(surface, breezeRed, dark ? 0.16 : 0.08)
    readonly property color diffAddedFill: mix(surface, breezeGreen, dark ? 0.16 : 0.08)
    readonly property color diffRemovedWord: mix(surface, breezeRed, dark ? 0.42 : 0.26)
    readonly property color diffAddedWord: mix(surface, breezeGreen, dark ? 0.42 : 0.26)
    readonly property color diffGutter: mix(surface, pal.windowText, dark ? 0.04 : 0.03)
    readonly property color diffEmpty: mix(surface, pal.windowText, dark ? 0.06 : 0.035)

    // Inverted toast.
    readonly property color toastFill: dark ? "#eceff1" : "#2a2e33"
    readonly property color toastText: dark ? "#1b1e20" : "#fcfcfc"
    readonly property color toastSubtle: dark ? "#5a5f66" : "#b4b9be"
    readonly property color toastAction: dark ? "#1b6ea8" : "#7cc8f2"
}
