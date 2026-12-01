// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// One file's distinct versions across the timeline (oldest at the top, the
// current version at the bottom, like the timeline), with what changed in
// the selected version, or how it differs from the current file.
Popup {
    id: sheet

    property var data: ({ name: "", icon: "", rows: [], versionCount: 0, exact: true, exists: false })
    property int selected: -1
    property bool againstCurrent: false
    property var diffData: null
    property var expected: null          // the version pair we are waiting for
    signal restoreRequested(var plan)

    readonly property var row: selected >= 0 && selected < data.rows.length ? data.rows[selected] : null

    function show(d) {
        data = d
        againstCurrent = false
        // Start at the newest version, so the most recent change is on screen.
        let i = d.rows.length - 1
        while (i > 0 && !d.rows[i].present)
            i--
        selected = i
        open()
        refresh()
    }

    // Which comparison the right-hand side should show, or a message instead.
    function plan() {
        const r = row
        if (!r)
            return { message: "" }
        if (!r.present)
            return { message: r.title === "Deleted" ? qsTr("The file was deleted at these times.")
                                                    : qsTr("The file didn’t exist at these times.") }
        if (againstCurrent) {
            if (r.isCurrent)
                return { message: qsTr("This is your current version.") }
            if (!data.exists)
                return { message: qsTr("The file doesn’t exist now, so there is nothing to compare with.") }
            return { a: r.number, b: 0 }
        }
        if (r.previous < 0)
            return { message: qsTr("This is the earliest version in your snapshots.") }
        return { a: r.previous, b: r.number }
    }

    function refresh() {
        diffData = null
        const p = plan()
        expected = p.message === undefined ? p : null
        if (expected)
            app.compareVersions(data.name, p.a, p.b)
    }

    onSelectedChanged: if (opened) refresh()
    onAgainstCurrentChanged: if (opened) refresh()

    Connections {
        target: app
        function onVersionCompareReady(d) {
            if (sheet.expected && d.name === sheet.data.name
                    && d.oldNumber === sheet.expected.a && d.otherNumber === sheet.expected.b)
                sheet.diffData = d
        }
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(1180, parent.width - 60)
    height: Math.min(860, parent.height - 60)
    modal: true
    focus: true
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    Overlay.modal: Rectangle { color: Theme.dark ? "#99000000" : "#55000000" }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.ms(160) }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.ms(200); easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.ms(120) }
    }

    background: Rectangle {
        radius: Theme.radius
        color: Theme.surface
        border.color: Theme.cardBorder
        layer.enabled: true
        layer.effect: MultiEffect {
            shadowEnabled: true
            shadowColor: "black"
            shadowOpacity: Theme.dark ? 0.6 : 0.22
            shadowBlur: 1.0
            blurMax: 56
            shadowVerticalOffset: 12
        }
    }

    onOpened: versions.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 22
            Layout.bottomMargin: 14
            spacing: 14

            ThemeIcon { name: sheet.data.icon || "unknown"; size: 48 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    text: sheet.data.name
                    color: Theme.surfaceText
                    font.pointSize: Qt.application.font.pointSize * 1.25
                    font.weight: Font.DemiBold
                    elide: Text.ElideMiddle
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    text: (sheet.data.versionCount === 1 ? qsTr("1 version in your snapshots")
                           : qsTr("%1 versions in your snapshots").arg(sheet.data.versionCount))
                          + (sheet.data.exact ? "" : "  ·  " + qsTr("large file: grouped by size and date"))
                    color: Theme.surfaceSubtle
                    elide: Text.ElideRight
                }
            }
            ButtonGroup { id: modes }
            Button {
                text: qsTr("Changes in This Version")
                checkable: true
                checked: !sheet.againstCurrent
                ButtonGroup.group: modes
                onClicked: sheet.againstCurrent = false
            }
            Button {
                text: qsTr("Compared with Current")
                checkable: true
                checked: sheet.againstCurrent
                ButtonGroup.group: modes
                onClicked: sheet.againstCurrent = true
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.cardBorder }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Versions, oldest first.
            ListView {
                id: versions
                Layout.preferredWidth: 300
                Layout.fillHeight: true
                clip: true
                model: sheet.data.rows
                currentIndex: sheet.selected
                activeFocusOnTab: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                Keys.onUpPressed: sheet.selected = Math.max(0, sheet.selected - 1)
                Keys.onDownPressed: sheet.selected = Math.min(sheet.data.rows.length - 1, sheet.selected + 1)
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Versions of %1").arg(sheet.data.name)
                Component.onCompleted: positionViewAtEnd()

                delegate: Item {
                    id: v
                    required property var modelData
                    required property int index
                    readonly property bool isSelected: index === sheet.selected
                    width: ListView.view.width
                    height: col.implicitHeight + 20

                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.title + ", " + modelData.span
                    Accessible.selected: isSelected

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: 4
                        anchors.leftMargin: 26
                        radius: 8
                        color: v.isSelected ? Theme.timelineSelected
                             : hover.containsMouse ? Theme.timelineHover : "transparent"
                        border.width: v.isSelected && versions.activeFocus ? 2 : 0
                        border.color: Theme.accent
                    }
                    Rectangle {   // the thread connecting versions
                        x: 15
                        width: 2
                        y: v.index === 0 ? parent.height / 2 : 0
                        height: v.index === 0 || v.index === sheet.data.rows.length - 1
                                ? parent.height / 2 : parent.height
                        color: Theme.timelineLine
                    }
                    Rectangle {
                        width: v.modelData.present ? 11 : 7
                        height: width
                        radius: width / 2
                        x: 16 - width / 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: !v.modelData.present ? Theme.surface
                             : v.isSelected ? Theme.accent : Theme.timelineDot
                        border.width: v.modelData.present ? 0 : 2
                        border.color: Theme.timelineDot
                    }
                    ColumnLayout {
                        id: col
                        anchors.left: parent.left
                        anchors.leftMargin: 38
                        anchors.right: parent.right
                        anchors.rightMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 1
                        opacity: v.modelData.present ? 1 : 0.6
                        Label {
                            textFormat: Text.PlainText  // names are never markup
                            Layout.fillWidth: true
                            text: v.modelData.title
                            font.weight: Font.DemiBold
                            font.italic: !v.modelData.present
                            color: Theme.surfaceText
                        }
                        Label {
                            textFormat: Text.PlainText  // names are never markup
                            Layout.fillWidth: true
                            text: v.modelData.span
                            color: Theme.surfaceText
                            elide: Text.ElideRight
                        }
                        Label {
                            textFormat: Text.PlainText  // names are never markup
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: v.modelData.detail
                            color: Theme.surfaceSubtle
                            font.pointSize: Qt.application.font.pointSize * 0.9
                            elide: Text.ElideRight
                        }
                    }
                    MouseArea {
                        id: hover
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: { sheet.selected = v.index; versions.forceActiveFocus() }
                        onDoubleClicked: if (v.modelData.present) app.openSnapshotVersion(sheet.data.name, v.modelData.number)
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; width: 1; color: Theme.cardBorder }

            // What changed.
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                readonly property var p: sheet.plan()

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(420, parent.width - 40)
                    visible: !sheet.diffData || sheet.diffData.diff.kind === "none"
                    spacing: 10
                    BusyIndicator {
                        Layout.alignment: Qt.AlignHCenter
                        running: visible
                        visible: sheet.expected !== null && !sheet.diffData
                    }
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: text !== ""
                        color: Theme.surfaceText
                        font.weight: Font.DemiBold
                        text: parent.parent.p.message !== undefined ? parent.parent.p.message
                              : sheet.diffData ? sheet.diffData.verdict : ""
                    }
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        visible: text !== ""
                        color: Theme.surfaceSubtle
                        text: sheet.diffData && sheet.diffData.diff.kind === "none"
                              ? [sheet.diffData.summary, sheet.diffData.diff.reason].filter(s => s).join(". ")
                              : ""
                    }
                }

                Loader {
                    anchors.fill: parent
                    active: sheet.diffData !== null && sheet.diffData.diff.kind !== "none"
                    sourceComponent: sheet.diffData && sheet.diffData.diff.kind === "image" ? imageDiff : textDiff
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.cardBorder }

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            Layout.leftMargin: 22
            spacing: 10

            Label {
                textFormat: Text.PlainText  // names are never markup
                Layout.fillWidth: true
                text: sheet.diffData && sheet.diffData.summary ? sheet.diffData.summary : ""
                color: Theme.surfaceSubtle
                elide: Text.ElideRight
            }
            Button {
                enabled: sheet.row !== null && sheet.row.present
                text: qsTr("Open This Version")
                icon.name: "document-open"
                onClicked: app.openSnapshotVersion(sheet.data.name, sheet.row.number)
            }
            Button {
                enabled: sheet.row !== null && sheet.row.present && !sheet.row.isCurrent && !app.restoring
                text: qsTr("Restore This Version…")
                icon.name: "document-revert"
                Accessible.defaultButton: true
                onClicked: {
                    const plan = app.versionRestorePlan(sheet.data.name, sheet.row.number)
                    sheet.close()
                    sheet.restoreRequested(plan)
                }
            }
            Button {
                text: qsTr("Close")
                onClicked: sheet.close()
            }
        }
    }

    Component {
        id: textDiff
        DiffView {
            diff: sheet.diffData.diff
            leftTitle: sheet.diffData.when
            rightTitle: sheet.diffData.otherWhen
        }
    }
    Component {
        id: imageDiff
        ImageDiff {
            oldSource: sheet.diffData.diff.old || ""
            currentSource: sheet.diffData.diff.current || ""
            leftTitle: sheet.diffData.when
            rightTitle: sheet.diffData.otherWhen
        }
    }
}
