// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// A text action inside the toast; keyboard-reachable and announced as a button.
Label {
    id: action
    textFormat: Text.PlainText  // names are never markup
    signal activated()

    color: Theme.toastAction
    font.weight: Font.DemiBold
    font.underline: activeFocus || mouse.containsMouse
    activeFocusOnTab: visible
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: action.activated()
    Keys.onReturnPressed: action.activated()
    Keys.onSpacePressed: action.activated()

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: action.activated()
    }
}
