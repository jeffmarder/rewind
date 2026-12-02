// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Vertical timeline: the past at the top, Now at the bottom. One tick per
// snapshot under date headings, so irregular Snapper intervals stay legible.
//
// With one item selected, the timeline also draws that item's life: a solid
// accent line where it existed, larger dots where it was created or changed,
// a dashed line where it didn't exist, and an open orange ring where it was
// deleted. Clicking a lit dot goes to that time.
Rectangle {
    id: root
    color: Theme.window

    readonly property var states: app.lifeline.states || []
    readonly property bool lit: states.length > 0 && states.length === rows.count

    function stateAt(i) { return lit && i >= 0 && i < states.length ? states[i] : "" }
    function presentAt(i) {
        const s = stateAt(i)
        return s === "same" || s === "changed" || s === "created"
    }
    // The line between two neighbouring points is solid when the item
    // existed at both.
    function joined(i) { return presentAt(i - 1) && presentAt(i) }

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

    // What the timeline is showing: all snapshots, or one item's life.
    ColumnLayout {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        anchors.margins: 16
        anchors.leftMargin: 17
        anchors.bottomMargin: 12
        spacing: 2
        visible: app.historyProblem === ""

        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            text: root.lit ? app.lifeline.name : qsTr("Snapshots")
            color: root.lit ? Theme.accent : Theme.text
            font.weight: Font.DemiBold
            elide: Text.ElideMiddle
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            text: root.lit ? app.lifeline.summary : qsTr("Select an item to see when it changed")
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 0.9
            wrapMode: Text.Wrap
        }
    }
    Rectangle {
        id: headerRule
        visible: header.visible
        anchors.top: header.bottom
        anchors.topMargin: 12
        x: 1
        width: parent.width - 1
        height: 1
        color: Theme.hairline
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

    // A piece of the vertical line: solid, or dashed where the selected item
    // didn't exist.
    component Segment: Item {
        property bool solid: true
        property color color: Theme.timelineLine
        x: 9
        width: 2
        Rectangle {
            anchors.fill: parent
            visible: parent.solid
            color: parent.color
        }
        Repeater {
            model: parent.solid ? 0 : Math.ceil(parent.height / 6)
            delegate: Rectangle {
                required property int index
                y: index * 6 + 1
                width: 2
                height: Math.min(3, parent.height - y)
                color: Theme.timelineLine
            }
        }
    }

    ListView {
        id: list
        objectName: "timeline"
        anchors.fill: parent
        anchors.topMargin: problem.visible ? problem.height + 36 : headerRule.y + 10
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
        Accessible.name: root.lit ? qsTr("Timeline of %1").arg(app.lifeline.name) : qsTr("Timeline")

        Keys.onUpPressed: app.earlier()
        Keys.onDownPressed: app.later()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_End) {
                app.goNow()
                event.accepted = true
            } else if (event.key === Qt.Key_Home) {
                app.timeIndex = 0
                event.accepted = true
            } else {
                win.typeToSearch(event)
            }
        }

        section.property: "group"
        section.delegate: Item {
            id: heading
            required property string section
            readonly property int first: app.snapshots.findIndex(s => s.group === section)
            width: list.rowWidth
            height: 34

            Segment {   // the line continues through headings, except above the first
                height: parent.height
                visible: heading.first > 0
                solid: !root.lit || root.joined(heading.first)
                color: root.lit ? Theme.accent : Theme.timelineLine
            }
            Label {
                textFormat: Text.PlainText  // names are never markup
                x: 30
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 6
                text: heading.section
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
            readonly property string life: root.stateAt(index)
            readonly property bool marked: life === "changed" || life === "created"
            readonly property string tag: life === "changed" ? qsTr("changed")
                                        : life === "created" ? qsTr("created")
                                        : life === "deleted" ? qsTr("deleted") : ""

            width: list.rowWidth
            height: 32

            Accessible.role: Accessible.ListItem
            Accessible.name: label + (tag ? ", " + tag : "")
                             + (life === "absent" ? ", " + qsTr("not there") : "")
            Accessible.selected: selected

            Segment {   // from the point above
                y: 0
                height: row.height / 2
                visible: row.index > 0
                solid: !root.lit || root.joined(row.index)
                color: root.lit ? Theme.accent : Theme.timelineLine
            }
            Segment {   // to the point below
                y: row.height / 2
                height: row.height / 2
                visible: !row.isNow
                solid: !root.lit || root.joined(row.index + 1)
                color: root.lit ? Theme.accent : Theme.timelineLine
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

            // Halo around a lit change, so the moments that matter stand out.
            Rectangle {
                visible: row.marked
                width: 21
                height: 21
                radius: width / 2
                x: 10 - width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.timelineSelected
            }

            Rectangle {
                property real d: !root.lit ? (row.selected ? 13 : row.isNow ? 11 : 7)
                                 : row.life === "absent" ? 0
                                 : row.marked ? 13
                                 : row.life === "deleted" ? 11
                                 : row.selected ? 11 : row.isNow ? 11 : 6
                visible: d > 0
                width: d
                height: d
                radius: d / 2
                x: 10 - d / 2
                anchors.verticalCenter: parent.verticalCenter
                color: row.life === "deleted" ? Theme.window
                     : root.lit ? (row.isNow && !row.marked && !row.selected ? Theme.window : Theme.accent)
                     : row.selected ? Theme.accent : row.isNow ? Theme.window : Theme.timelineDot
                border.width: row.life === "deleted" || (row.isNow && !row.selected && !row.marked) ? 2 : 0
                border.color: row.life === "deleted" ? Theme.badgeText : Theme.accent
                Behavior on d { NumberAnimation { duration: Theme.ms(140); easing.type: Easing.OutCubic } }
            }

            Label {
                textFormat: Text.PlainText  // names are never markup
                anchors.left: parent.left
                anchors.leftMargin: 32
                anchors.right: tagLabel.left
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                text: row.label
                color: Theme.text
                opacity: row.life === "absent" || row.life === "deleted" ? 0.45 : 1
                font.weight: row.selected || row.isNow ? Font.DemiBold : Font.Normal
                elide: Text.ElideRight
                Behavior on opacity { NumberAnimation { duration: Theme.ms(140) } }
            }

            Label {
                id: tagLabel
                textFormat: Text.PlainText  // names are never markup
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                text: row.tag
                color: row.life === "deleted" ? Theme.badgeText : Theme.accent
                font.pointSize: Qt.application.font.pointSize * 0.8
                font.weight: Font.DemiBold
            }

            MouseArea {
                id: hover
                anchors.fill: parent
                hoverEnabled: true
                onClicked: {
                    if (win.searchPath !== "") {
                        // Searching: go to the highlighted result at this time.
                        app.showSearchItemAt(win.searchPath, row.index)
                        win.endSearch()
                        return
                    }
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
