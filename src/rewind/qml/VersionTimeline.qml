// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The timeline in the version deck: one row per distinct version of the
// file, oldest at the top and the current one at the bottom, like the
// snapshot timeline. Gaps where the file did not exist, and a deletion at
// the end, are drawn as breaks in the line.
Rectangle {
    id: root
    color: Theme.window

    function focusList() { list.forceActiveFocus() }

    Rectangle {
        anchors.left: parent.left
        width: 1
        height: parent.height
        color: Theme.hairline
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 1
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.bottomMargin: 12
            spacing: 2
            Label {
                textFormat: Text.PlainText  // names are never markup
                Layout.fillWidth: true
                text: app.fileName
                color: Theme.text
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
            }
            Label {
                textFormat: Text.PlainText  // names are never markup
                Layout.fillWidth: true
                text: app.versionsLoading ? qsTr("Finding versions…") : app.versionsInfo.summary
                color: Theme.subtle
                font.pointSize: Qt.application.font.pointSize * 0.9
                wrapMode: Text.Wrap
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.hairline }

        BusyIndicator {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 24
            visible: running
            running: app.versionsLoading
        }

        ListView {
            id: list
            objectName: "timeline"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 14
            Layout.rightMargin: 12
            Layout.topMargin: 10
            clip: true
            model: app.versions
            currentIndex: app.versionIndex
            highlightFollowsCurrentItem: false
            keyNavigationEnabled: false
            activeFocusOnTab: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { id: bar; policy: ScrollBar.AsNeeded }
            readonly property real rowWidth: width - (bar.visible ? bar.width + 4 : 0)

            Accessible.role: Accessible.List
            Accessible.name: qsTr("Versions of %1").arg(app.fileName)

            Keys.onUpPressed: app.earlier()
            Keys.onDownPressed: app.later()
            Keys.onPressed: event => {
                if (event.key === Qt.Key_End) {
                    app.goNow()
                    event.accepted = true
                } else if (event.key === Qt.Key_Home) {
                    app.versionIndex = 0
                    event.accepted = true
                } else if (event.key === Qt.Key_P && !(event.modifiers & Qt.ShiftModifier)) {
                    app.togglePin()
                    event.accepted = true
                } else {
                    win.typeToSearch(event)
                }
            }

            delegate: Item {
                id: row
                required property int index
                required property var modelData
                readonly property bool selected: index === app.versionIndex
                readonly property bool pinned: index === app.pinIndex
                readonly property real gap: modelData.gapBefore ? 30 : 0

                width: list.rowWidth
                height: gap + body.implicitHeight + 18

                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.span + ", " + modelData.detail + (pinned ? ", " + qsTr("pinned") : "")
                Accessible.selected: selected

                // The file didn't exist between the previous version and this one.
                Repeater {
                    model: row.modelData.gapBefore ? 5 : 0
                    delegate: Rectangle {
                        required property int index
                        x: 9
                        y: 3 + index * 6
                        width: 2
                        height: 3
                        color: Theme.timelineLine
                    }
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    visible: row.modelData.gapBefore
                    x: 32
                    height: row.gap
                    verticalAlignment: Text.AlignVCenter
                    text: qsTr("Not in your snapshots")
                    color: Theme.subtle
                    font.italic: true
                    font.pointSize: Qt.application.font.pointSize * 0.85
                }

                Rectangle {   // the line connecting versions
                    x: 9
                    width: 2
                    y: row.index === 0 ? row.gap + (parent.height - row.gap) / 2 : row.gap
                    height: (row.index === 0 ? (parent.height - row.gap) / 2 : parent.height - row.gap)
                            - (row.index === list.count - 1 && app.versionsInfo.existsNow
                               ? (parent.height - row.gap) / 2 : 0)
                    color: Theme.timelineLine
                }

                Rectangle {
                    y: row.gap
                    width: parent.width - 20
                    height: parent.height - row.gap
                    x: 20
                    radius: 8
                    color: row.selected ? Theme.timelineSelected
                                        : hover.containsMouse ? Theme.timelineHover : "transparent"
                    border.width: row.selected && list.activeFocus ? 2 : 0
                    border.color: Theme.accent
                }

                Rectangle {
                    property real d: row.selected ? 13 : 9
                    width: d
                    height: d
                    radius: d / 2
                    x: 10 - d / 2
                    y: row.gap + (parent.height - row.gap - d) / 2
                    color: row.selected ? Theme.accent
                         : row.modelData.isCurrent ? Theme.window : Theme.timelineDot
                    border.width: row.modelData.isCurrent && !row.selected ? 2 : 0
                    border.color: Theme.accent
                    Behavior on d { NumberAnimation { duration: Theme.ms(140); easing.type: Easing.OutCubic } }
                }

                ColumnLayout {
                    id: body
                    x: 32
                    y: row.gap + 9
                    width: parent.width - 32 - (pin.visible ? 30 : 8)
                    spacing: 1
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        text: row.modelData.span
                        color: Theme.text
                        font.weight: row.selected || row.modelData.isCurrent ? Font.DemiBold : Font.Normal
                        elide: Text.ElideRight
                    }
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        text: row.modelData.detail
                        color: Theme.subtle
                        font.pointSize: Qt.application.font.pointSize * 0.85
                        elide: Text.ElideRight
                    }
                }

                ThemeIcon {
                    id: pin
                    visible: row.pinned
                    name: "pin"
                    size: 16
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    y: row.gap + (parent.height - row.gap - size) / 2
                }

                MouseArea {
                    id: hover
                    anchors.fill: parent
                    anchors.topMargin: row.gap
                    hoverEnabled: true
                    onClicked: {
                        list.forceActiveFocus()
                        app.versionIndex = row.index
                    }
                    onDoubleClicked: app.openSnapshotVersion(app.fileName, row.modelData.number)
                }

                ToolTip {
                    visible: hover.containsMouse && !hover.pressed
                    delay: 700
                    contentItem: Text {
                        textFormat: Text.PlainText
                        color: Theme.text
                        text: row.modelData.modified
                    }
                }
            }

            // Deleted since its last version: the line ends in an open marker.
            footer: Item {
                width: list.rowWidth
                height: visible ? Math.max(44, deletedLabel.implicitHeight + 20) : 0
                visible: list.count > 0 && !app.versionsInfo.existsNow
                Rectangle {
                    x: 9
                    width: 2
                    height: parent.height / 2
                    color: Theme.timelineLine
                }
                Rectangle {
                    width: 11
                    height: 11
                    radius: 6
                    x: 10 - width / 2
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.window
                    border.width: 2
                    border.color: Theme.badgeText
                }
                Label {
                    id: deletedLabel
                    textFormat: Text.PlainText  // names are never markup
                    x: 32
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 40
                    text: qsTr("Deleted · last seen %1").arg(app.versionsInfo.lastSeen)
                    color: Theme.badgeText
                    wrapMode: Text.Wrap
                }
            }
        }
    }

    Connections {
        target: app
        function onVersionChanged() { list.positionViewAtIndex(app.versionIndex, ListView.Contain) }
        function onVersionsChanged() { Qt.callLater(() => list.positionViewAtIndex(app.versionIndex, ListView.Contain)) }
    }
}
