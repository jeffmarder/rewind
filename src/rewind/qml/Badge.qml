// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// Small status pill under a file name. Its text carries the meaning; the
// colour only reinforces it.
Label {
    id: badge
    textFormat: Text.PlainText  // names are never markup
    property color textColor: Theme.subtle
    property color fill: "transparent"

    color: textColor
    font.pointSize: Qt.application.font.pointSize * 0.82
    font.weight: Font.DemiBold
    topPadding: 2
    bottomPadding: 2
    leftPadding: 8
    rightPadding: 8
    background: Rectangle { radius: height / 2; color: badge.fill }
}
