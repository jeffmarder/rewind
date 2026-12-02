// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    implicitHeight: 52
    color: Theme.window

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
