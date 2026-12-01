// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: footer

    signal restoreRequested()
    signal doneRequested()

    implicitHeight: 60
    color: Theme.window

    readonly property int count: app.selectionCount
    readonly property string selectionText:
        count === 0 ? "" : count === 1 ? qsTr("1 item selected") : qsTr("%1 items selected").arg(count)

    Rectangle {
        width: parent.width
        height: 1
        color: Theme.hairline
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 10

        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            color: Theme.subtle
            elide: Text.ElideRight
            text: [app.isNow ? qsTr("Current files") : qsTr("Read-only snapshot"), footer.selectionText]
                  .filter(s => s !== "").join("  ·  ")
        }

        Button {
            readonly property var entry: app.selectionCount === 1
                ? app.entries.find(e => e.name === app.selection[0]) : undefined
            visible: !app.isNow && entry !== undefined && !entry.isDir
            text: qsTr("Compare…")
            icon.name: "view-split-left-right"
            onClicked: app.compare(app.selection[0])
        }
        Button {
            visible: !app.isNow
            text: qsTr("Back to Now")
            icon.name: "go-bottom"
            onClicked: app.goNow()
        }
        Button {
            visible: app.isNow
            text: qsTr("Done")
            onClicked: footer.doneRequested()
        }
        Button {
            // The style's standard "default button": Breeze draws it with
            // the user's accent colour. (`highlighted` would instead draw a
            // fake focus frame in this style.)
            Accessible.defaultButton: true
            enabled: !app.isNow && footer.count > 0 && !app.restoring
            icon.name: "document-revert"
            text: app.restoring ? qsTr("Restoring…")
                  : footer.count === 0 ? qsTr("Restore…")
                  : footer.count === 1 ? qsTr("Restore 1 Item…")
                  : qsTr("Restore %1 Items…").arg(footer.count)
            onClicked: footer.restoreRequested()
            ToolTip.visible: hovered && !enabled
            ToolTip.delay: 500
            ToolTip.text: app.isNow ? qsTr("Choose an earlier time in the timeline")
                                    : qsTr("Select the items to restore")
        }
    }
}
