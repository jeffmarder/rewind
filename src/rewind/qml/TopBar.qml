// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: bar
    implicitHeight: 52
    color: Theme.window

    readonly property string searchText: searchField.text

    function focusSearch(initial) {
        if (initial)
            searchField.text += initial
        searchField.forceActiveFocus()
        searchField.cursorPosition = searchField.text.length
    }
    function clearSearch() {
        searchField.text = ""
        searchField.focus = false
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 16
        spacing: 2

        Repeater {
            model: app.pathSegments

            delegate: RowLayout {
                id: crumb
                required property string modelData
                required property int index
                readonly property bool last: index === app.pathSegments.length - 1 && !app.fileMode
                spacing: 2

                Label {
                    textFormat: Text.PlainText  // names are never markup
                    visible: crumb.index > 0
                    text: "›"
                    color: Theme.subtle
                    font.pointSize: Qt.application.font.pointSize * 1.2
                }

                ToolButton {
                    text: crumb.modelData
                    icon.name: crumb.index === 0 ? "user-home" : ""
                    display: AbstractButton.TextBesideIcon
                    font.weight: crumb.last ? Font.DemiBold : Font.Normal
                    focusPolicy: Qt.TabFocus
                    Accessible.name: crumb.last ? qsTr("%1, current folder").arg(crumb.modelData)
                                                : qsTr("Go to %1").arg(crumb.modelData)
                    onClicked: if (!crumb.last) app.goToDepth(crumb.index)
                }
            }
        }

        // In the version deck, the file is the last crumb; the folders before
        // it lead back to the folder view.
        Label {
            textFormat: Text.PlainText  // names are never markup
            visible: app.fileMode
            text: "›"
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 1.2
        }
        RowLayout {
            visible: app.fileMode
            spacing: 6
            Layout.leftMargin: 6
            ThemeIcon { name: app.fileIcon || "unknown"; size: 18 }
            Label {
                textFormat: Text.PlainText  // names are never markup
                Layout.maximumWidth: 360
                text: app.fileName
                color: Theme.text
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
                Accessible.name: qsTr("%1, versions shown").arg(app.fileName)
            }
        }

        Item { Layout.fillWidth: true }

        // Search the names of every file, now and in every snapshot. Typing
        // anywhere in the window starts here too.
        TextField {
            id: searchField
            Layout.preferredWidth: 300
            Layout.rightMargin: 6
            placeholderText: qsTr("Search every version…")
            leftPadding: 32
            rightPadding: clear.visible ? 30 : 10
            selectByMouse: true
            Accessible.name: qsTr("Search files in every snapshot")

            onActiveFocusChanged: if (activeFocus && !win.searching) win.startSearch("")
            onTextChanged: if (win.searching) win.searchTextChanged(text)
            Keys.onUpPressed: win.moveSearch(-1)
            Keys.onDownPressed: win.moveSearch(1)
            Keys.onReturnPressed: win.acceptSearch()
            Keys.onEnterPressed: win.acceptSearch()
            Keys.onPressed: event => {
                if (event.key === Qt.Key_PageDown) { win.moveSearch(8); event.accepted = true }
                else if (event.key === Qt.Key_PageUp) { win.moveSearch(-8); event.accepted = true }
            }

            ThemeIcon {
                name: "search|edit-find"
                size: 16
                x: 10
                anchors.verticalCenter: parent.verticalCenter
                opacity: 0.7
            }
            ToolButton {
                id: clear
                visible: searchField.text !== ""
                icon.name: "edit-clear"
                icon.width: 16
                icon.height: 16
                width: 26
                height: 26
                anchors.right: parent.right
                anchors.rightMargin: 3
                anchors.verticalCenter: parent.verticalCenter
                focusPolicy: Qt.NoFocus
                Accessible.name: qsTr("Clear search")
                onClicked: { searchField.text = ""; searchField.forceActiveFocus() }
            }
        }

        ToolButton {
            visible: !app.fileMode
            icon.name: "view-filter"
            checkable: true
            checked: app.onlyChanges
            enabled: !app.isNow
            onToggled: app.onlyChanges = checked
            focusPolicy: Qt.TabFocus
            display: AbstractButton.TextBesideIcon
            text: qsTr("Only Changes")
            Accessible.name: text
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: app.isNow ? qsTr("Choose an earlier time to see what changed since")
                                    : qsTr("Show only files deleted or changed since this time")
        }

        ToolButton {
            visible: !app.fileMode
            icon.name: "view-hidden"
            checkable: true
            checked: app.showHidden
            onToggled: app.showHidden = checked
            focusPolicy: Qt.TabFocus
            display: AbstractButton.IconOnly
            text: qsTr("Show Hidden Files")
            Accessible.name: text
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: text + " (Ctrl+H)"
        }

        Label {
            textFormat: Text.PlainText  // names are never markup
            visible: app.showSampleBadge
            text: qsTr("Prototype · sample data")
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 0.9
            padding: 6
            leftPadding: 10
            rightPadding: 10
            background: Rectangle {
                radius: height / 2
                color: "transparent"
                border.color: Theme.hairline
            }
        }
    }

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Theme.hairline
    }
}
