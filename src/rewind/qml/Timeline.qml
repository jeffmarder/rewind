// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// Vertical timeline: the past at the top, Now at the bottom. One tick per
// snapshot under date headings, so irregular Snapper intervals stay legible.
Rectangle {
    id: root
    color: Theme.window

    Rectangle {
        anchors.left: parent.left
        width: 1
        height: parent.height
        color: Theme.hairline
    }

    ListModel { id: rows }

    function rebuild() {
        rows.clear()
        for (const s of app.snapshots)
            rows.append(s)
        list.positionViewAtIndex(app.timeIndex, ListView.Contain)
    }

    // Shown when history can't be read; current files stay browsable.
    Column {
        id: problem
        visible: app.historyProblem !== ""
        anchors { left: parent.left; right: parent.right; top: parent.top }
        anchors.margins: 18
        anchors.leftMargin: 22
        spacing: 8

        ThemeIcon { name: "view-history"; size: 32; opacity: 0.55 }
        Label {
            textFormat: Text.PlainText  // names are never markup
            width: parent.width
            text: app.historyProblemTitle
            color: Theme.text
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            width: parent.width
            visible: text !== ""
            text: app.historyProblemDetail
            color: Theme.subtle
            wrapMode: Text.Wrap
        }
    }

    ListView {
        id: list
        objectName: "timeline"
        anchors.fill: parent
        anchors.topMargin: problem.visible ? problem.height + 36 : 18
        anchors.bottomMargin: 18
        anchors.leftMargin: 14
        anchors.rightMargin: 12
        clip: true
        model: rows
        currentIndex: app.timeIndex
        highlightFollowsCurrentItem: false
        keyNavigationEnabled: false
        activeFocusOnTab: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { id: bar; policy: ScrollBar.AsNeeded }
        readonly property real rowWidth: width - (bar.visible ? bar.width + 4 : 0)

        Accessible.role: Accessible.List
        Accessible.name: qsTr("Timeline")

        Keys.onUpPressed: app.earlier()
        Keys.onDownPressed: app.later()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_End) {
                app.goNow()
                event.accepted = true
            } else if (event.key === Qt.Key_Home) {
                app.timeIndex = 0
                event.accepted = true
            }
        }

        section.property: "group"
        section.delegate: Item {
            required property string section
            width: list.rowWidth
            height: 34

            Rectangle {   // the line continues through headings, except above the first
                x: 9
                width: 2
                height: parent.height
                color: Theme.timelineLine
                visible: rows.count > 0 && parent.section !== rows.get(0).group
            }
            Label {
                textFormat: Text.PlainText  // names are never markup
                x: 30
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 6
                text: parent.section
                color: Theme.subtle
                font.pointSize: Qt.application.font.pointSize * 0.85
                font.weight: Font.DemiBold
                font.capitalization: Font.AllUppercase
                font.letterSpacing: 0.6
            }
        }

        delegate: Item {
            id: row
            required property int index
            required property string label
            required property bool isNow
            readonly property bool selected: index === app.timeIndex

            width: list.rowWidth
            height: 32

            Accessible.role: Accessible.ListItem
            Accessible.name: label
            Accessible.selected: selected

            Rectangle {
                x: 9
                width: 2
                y: row.index === 0 ? row.height / 2 : 0
                height: (row.index === 0 || row.isNow) ? row.height / 2 : row.height
                color: Theme.timelineLine
            }

            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: 20
                radius: 8
                color: row.selected ? Theme.timelineSelected
                                    : hover.containsMouse ? Theme.timelineHover : "transparent"
                border.width: row.selected && list.activeFocus ? 2 : 0
                border.color: Theme.accent
            }

            Rectangle {
                property real d: row.selected ? 13 : row.isNow ? 11 : 7
                width: d
                height: d
                radius: d / 2
                x: 10 - d / 2
                anchors.verticalCenter: parent.verticalCenter
                color: row.selected ? Theme.accent : row.isNow ? Theme.window : Theme.timelineDot
                border.width: row.isNow && !row.selected ? 2 : 0
                border.color: Theme.accent
                Behavior on d { NumberAnimation { duration: Theme.ms(140); easing.type: Easing.OutCubic } }
            }

            Label {
                textFormat: Text.PlainText  // names are never markup
                anchors.left: parent.left
                anchors.leftMargin: 32
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: row.label
                color: Theme.text
                font.weight: row.selected || row.isNow ? Font.DemiBold : Font.Normal
                elide: Text.ElideRight
            }

            MouseArea {
                id: hover
                anchors.fill: parent
                hoverEnabled: true
                onClicked: {
                    list.forceActiveFocus()
                    app.timeIndex = row.index
                }
            }
        }
    }

    Connections {
        target: app
        function onTimeChanged() { list.positionViewAtIndex(app.timeIndex, ListView.Contain) }
    }

    Connections {
        target: app
        function onSnapshotsChanged() { root.rebuild() }
    }

    Component.onCompleted: rebuild()
}
