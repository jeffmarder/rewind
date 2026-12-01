// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Side-by-side text differences: removed lines tinted red on the left, added
// lines green on the right, changed words highlighted within changed lines.
ColumnLayout {
    id: view

    property var diff: ({ rows: [], allRows: [], added: 0, removed: 0, changed: 0 })
    property string leftTitle
    property string rightTitle
    property bool showAll: false

    spacing: 0

    function esc(t) {
        return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }
    function rich(segments, word) {
        let out = ""
        for (const seg of segments) {
            const t = esc(seg[0])
            out += (seg[1] && word) ? '<span style="background-color:' + word + '">' + t + "</span>" : t
        }
        return '<span style="white-space:pre-wrap">' + out + "</span>"
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: 22
        Layout.rightMargin: 22
        Layout.topMargin: 10
        Layout.bottomMargin: 8
        spacing: 14

        Label {
            textFormat: Text.PlainText  // names are never markup
            text: [view.diff.changed === 1 ? qsTr("1 line changed")
                   : view.diff.changed ? qsTr("%1 lines changed").arg(view.diff.changed) : "",
                   view.diff.removed === 1 ? qsTr("1 line removed")
                   : view.diff.removed ? qsTr("%1 lines removed").arg(view.diff.removed) : "",
                   view.diff.added === 1 ? qsTr("1 line added")
                   : view.diff.added ? qsTr("%1 lines added").arg(view.diff.added) : ""]
                  .filter(s => s).join("  ·  ")
            color: Theme.surfaceSubtle
        }
        Item { Layout.fillWidth: true }
        CheckBox {
            text: qsTr("Show All Lines")
            checked: view.showAll
            onToggled: view.showAll = checked
        }
    }

    // Column headings
    RowLayout {
        Layout.fillWidth: true
        spacing: 0
        Repeater {
            model: [view.leftTitle, view.rightTitle]
            delegate: Label {
                textFormat: Text.PlainText  // names are never markup
                required property string modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                leftPadding: 22 + 48
                bottomPadding: 6
                text: modelData
                font.weight: Font.DemiBold
                color: Theme.surfaceText
                elide: Text.ElideRight
            }
        }
    }

    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.cardBorder }

    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: view.showAll ? view.diff.allRows : view.diff.rows
        ScrollBar.vertical: ScrollBar {}
        activeFocusOnTab: true
        Keys.onUpPressed: list.flick(0, 800)
        Keys.onDownPressed: list.flick(0, -800)
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Differences")

        delegate: Item {
            id: row
            required property var modelData
            readonly property string kind: modelData.kind
            width: ListView.view.width
            height: kind === "fold" ? 30 : Math.max(left.implicitHeight, right.implicitHeight) + 4

            Accessible.role: Accessible.ListItem
            Accessible.name: kind === "fold" ? qsTr("%1 unchanged lines").arg(modelData.count)
                           : kind + ": " + modelData.left.map(s => s[0]).join("") + " → "
                             + modelData.right.map(s => s[0]).join("")

            // Folded unchanged lines
            Rectangle {
                anchors.fill: parent
                visible: row.kind === "fold"
                color: Theme.diffGutter
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    anchors.centerIn: parent
                    text: row.modelData.count === 1 ? qsTr("⋯  1 unchanged line  ⋯")
                          : qsTr("⋯  %1 unchanged lines  ⋯").arg(row.modelData.count || 0)
                    color: Theme.surfaceSubtle
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: view.showAll = true
                }
            }

            RowLayout {
                anchors.fill: parent
                visible: row.kind !== "fold"
                spacing: 0

                DiffHalf {
                    id: left
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    number: row.modelData.leftNo
                    html: view.rich(row.modelData.left, row.kind === "changed" ? Theme.diffRemovedWord : "")
                    fill: row.kind === "removed" || row.kind === "changed" ? Theme.diffRemovedFill
                        : row.kind === "added" ? Theme.diffEmpty : "transparent"
                }
                Rectangle { Layout.fillHeight: true; width: 1; color: Theme.cardBorder }
                DiffHalf {
                    id: right
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    number: row.modelData.rightNo
                    html: view.rich(row.modelData.right, row.kind === "changed" ? Theme.diffAddedWord : "")
                    fill: row.kind === "added" || row.kind === "changed" ? Theme.diffAddedFill
                        : row.kind === "removed" ? Theme.diffEmpty : "transparent"
                }
            }
        }
    }
}
