// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// One side of a diff row: line number gutter and the line itself.
Rectangle {
    id: half
    property int number: 0
    property string html
    property color fill: "transparent"

    color: fill
    implicitHeight: text.implicitHeight

    Rectangle {
        id: gutter
        width: 48
        height: parent.height
        color: Theme.diffGutter
        Label {
            textFormat: Text.PlainText  // names are never markup
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.top: parent.top
            anchors.topMargin: 2
            text: half.number > 0 ? half.number : ""
            color: Theme.surfaceSubtle
            font.family: "monospace"
            font.pointSize: Qt.application.font.pointSize * 0.85
        }
    }
    Text {
        id: text
        anchors.left: gutter.right
        anchors.right: parent.right
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        y: 2
        text: half.html
        textFormat: Text.RichText
        wrapMode: Text.Wrap
        color: Theme.surfaceText
        font.family: "monospace"
        font.pointSize: Qt.application.font.pointSize * 0.92
    }
}
