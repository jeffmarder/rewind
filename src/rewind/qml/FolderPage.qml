// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// One folder at one point in time: the face of a card in the history deck.
// "loading" shows a plain card face until that snapshot's contents arrive.
FocusScope {
    id: page

    property var entries: []
    property string folderState: "ok"     // ok, empty, nochanges, absent or loading
    property string title
    property string titleIcon: "folder"
    property string itemCountText
    property string absentTitle
    property string absentDetail
    property string absentAction
    property string absentIcon: "view-history"
    property bool isNow: true
    property bool isFront: true            // the card facing the viewer
    property real shadowStrength: 1
    property real faceOpacity: 1           // content fades as the card moves back

    // Later, not now: the grid resets its current item when its model changes,
    // which happens after this handler; syncing first lets the focus ring
    // drift away from the selection.
    onEntriesChanged: Qt.callLater(syncCurrent)

    function focusGrid() { grid.forceActiveFocus() }

    function syncCurrent() {
        const i = entries.findIndex(e => app.selection.indexOf(e.name) >= 0)
        grid.syncing = true
        grid.currentIndex = i
        if (i >= 0)
            grid.positionViewAtIndex(i, GridView.Contain)
        grid.syncing = false
    }

    Rectangle {
        id: card
        anchors.fill: parent
        radius: Theme.radius
        color: Theme.surface
        border.color: Theme.cardBorder
        layer.enabled: true
        layer.effect: MultiEffect {
            shadowEnabled: true
            shadowColor: "black"
            shadowOpacity: (Theme.dark ? 0.55 : 0.16) * page.shadowStrength
            shadowBlur: 1.0
            blurMax: 48
            shadowVerticalOffset: 10
        }
    }

    RowLayout {
        id: header
        opacity: page.faceOpacity
        anchors { left: parent.left; right: parent.right; top: parent.top }
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        height: 52
        spacing: 10

        ThemeIcon { name: page.titleIcon; size: 22 }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            text: page.title
            color: Theme.surfaceText
            font.weight: Font.DemiBold
            font.pointSize: Qt.application.font.pointSize * 1.1
            elide: Text.ElideRight
        }
        BusyIndicator {
            visible: running
            running: (app.busy && page.isFront) || page.folderState === "loading" && page.isFront
            implicitWidth: 22
            implicitHeight: 22
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            text: page.itemCountText
            color: Theme.surfaceSubtle
        }
    }

    Rectangle {
        id: rule
        anchors.top: header.bottom
        x: 1
        width: parent.width - 2
        height: 1
        color: Theme.cardBorder
    }

    GridView {
        id: grid
        property bool syncing: false

        anchors { top: rule.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        anchors.margins: 12
        visible: page.folderState === "ok" && opacity > 0
        opacity: page.faceOpacity
        clip: true
        focus: true
        activeFocusOnTab: true
        keyNavigationEnabled: true
        boundsBehavior: Flickable.StopAtBounds
        currentIndex: -1
        cellWidth: Math.floor(width / Math.max(1, Math.floor(width / 124)))
        cellHeight: 150
        model: page.entries
        ScrollBar.vertical: ScrollBar {}

        Accessible.role: Accessible.List
        Accessible.name: qsTr("Contents of %1").arg(page.title)

        onCurrentIndexChanged: {
            // Keyboard movement selects the current item, as in Dolphin.
            if (!syncing && activeFocus && currentIndex >= 0)
                app.selectOnly(page.entries[currentIndex].name)
        }

        Keys.onReturnPressed: if (currentIndex >= 0) app.openEntry(page.entries[currentIndex].name)
        Keys.onEnterPressed: if (currentIndex >= 0) app.openEntry(page.entries[currentIndex].name)
        Keys.onSpacePressed: if (currentIndex >= 0) app.toggle(page.entries[currentIndex].name)
        Keys.onPressed: event => win.typeToSearch(event)

        delegate: Item {
            id: tile
            required property var modelData
            required property int index
            readonly property bool selected: app.selection.indexOf(modelData.name) >= 0
            readonly property bool focused: GridView.isCurrentItem && grid.activeFocus

            width: grid.cellWidth
            height: grid.cellHeight

            Accessible.role: Accessible.ListItem
            Accessible.name: modelData.name
                             + (modelData.deletedSince ? ", " + qsTr("deleted since") : "")
                             + (modelData.changedSince ? ", " + qsTr("changed since") : "")
            Accessible.selected: selected

            Rectangle {
                anchors.fill: parent
                anchors.margins: 4
                radius: 10
                color: tile.selected ? Theme.selectionFill
                                     : mouse.containsMouse ? Theme.hoverFill : "transparent"
                border.width: tile.focused ? 2 : 1
                border.color: tile.focused ? Theme.accent
                                           : tile.selected ? Theme.selectionBorder : "transparent"
            }

            Column {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 14
                width: parent.width - 16
                spacing: 6

                ThemeIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: tile.modelData.icon
                    size: 52
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    width: parent.width
                    text: tile.modelData.name
                    color: Theme.surfaceText
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Badge {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: tile.modelData.deletedSince
                    text: qsTr("Deleted since")
                    textColor: Theme.badgeText
                    fill: Theme.badgeFill
                }
                Badge {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: tile.modelData.changedSince
                    text: qsTr("Changed since")
                    textColor: Theme.changedText
                    fill: Theme.changedFill
                }
            }

            MouseArea {
                id: mouse
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onPressed: grid.forceActiveFocus()
                onClicked: mouseEvent => {
                    grid.syncing = true
                    grid.currentIndex = tile.index
                    grid.syncing = false
                    if (mouseEvent.button === Qt.RightButton) {
                        if (!tile.selected)
                            app.selectOnly(tile.modelData.name)
                        itemMenu.popup()
                    } else if (mouseEvent.modifiers & Qt.ControlModifier) {
                        app.toggle(tile.modelData.name)
                    } else {
                        app.selectOnly(tile.modelData.name)
                    }
                }
                onDoubleClicked: mouseEvent => {
                    if (mouseEvent.button === Qt.LeftButton)
                        app.openEntry(tile.modelData.name)
                }
            }

            Menu {
                id: itemMenu
                MenuItem {
                    visible: !tile.modelData.isDir
                    height: visible ? implicitHeight : 0
                    text: qsTr("Show All Versions")
                    icon.name: "view-history"
                    onTriggered: app.openVersions(tile.modelData.name)
                }
                MenuItem {
                    text: tile.modelData.isDir ? qsTr("Open Folder")
                          : page.isNow ? qsTr("Open") : qsTr("Open This Version")
                    icon.name: tile.modelData.isDir ? "folder-open" : "document-open"
                    onTriggered: tile.modelData.isDir ? app.openEntry(tile.modelData.name)
                                                      : app.openFile(tile.modelData.name)
                }
                MenuItem {
                    visible: !page.isNow && !tile.modelData.isDir
                    height: visible ? implicitHeight : 0
                    text: qsTr("Compare with Current…")
                    icon.name: "view-split-left-right"
                    onTriggered: app.compare(tile.modelData.name)
                }
                MenuSeparator { visible: !page.isNow; height: visible ? implicitHeight : 0 }
                MenuItem {
                    visible: !page.isNow
                    height: visible ? implicitHeight : 0
                    text: app.selectionCount > 1 ? qsTr("Restore %1 Items…").arg(app.selectionCount)
                                                 : qsTr("Restore…")
                    icon.name: "document-revert"
                    onTriggered: win.requestRestore()
                }
            }

            // A tooltip of our own: the style's shared tooltip renders rich text.
            ToolTip {
                visible: mouse.containsMouse && !mouse.pressed && !itemMenu.visible
                delay: 700
                contentItem: Text {
                    textFormat: Text.PlainText
                    color: Theme.text
                    text: tile.modelData.name + "\n" + tile.modelData.detail
                          + (tile.modelData.changedSince
                             ? "\n" + qsTr("Size or modification time differs from the current version") : "")
                }
            }
        }

        Component.onCompleted: page.syncCurrent()
    }

    // Empty and absent states. A missing folder never falls back to live contents.
    ColumnLayout {
        anchors.centerIn: grid
        width: Math.min(420, grid.width - 32)
        visible: page.folderState !== "ok" && page.folderState !== "loading"
        spacing: 10

        ThemeIcon {
            Layout.alignment: Qt.AlignHCenter
            name: page.folderState === "empty" ? "folder|inode-directory"
                  : page.folderState === "nochanges" ? "dialog-ok-apply" : page.absentIcon
            size: 64
            opacity: 0.55
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: Theme.surfaceText
            font.pointSize: Qt.application.font.pointSize * 1.15
            font.weight: Font.DemiBold
            text: page.folderState === "empty"
                  ? (page.isNow ? qsTr("This folder is empty") : qsTr("This folder was empty at this time"))
                  : page.folderState === "nochanges"
                  ? qsTr("No files here have changed since this time")
                  : page.absentTitle
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            visible: text !== ""
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: Theme.surfaceSubtle
            text: page.folderState === "absent" ? page.absentDetail : ""
        }
        Button {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 6
            visible: page.folderState === "absent" && page.absentAction !== ""
            text: page.absentAction
            onClicked: app.followAbsentAction()
        }
    }

    Connections {
        target: app
        function onSelectionChanged() {
            if (!grid.activeFocus)
                page.syncCurrent()
        }
    }
}
