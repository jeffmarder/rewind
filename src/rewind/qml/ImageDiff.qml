// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Two versions of an image, side by side or overlaid with a swipe divider.
ColumnLayout {
    id: view

    property string oldSource
    property string currentSource
    property string leftTitle
    property string rightTitle
    property bool swipe: false

    spacing: 8

    function dims(img) {
        return img.status === Image.Ready ? img.implicitWidth + " × " + img.implicitHeight : ""
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: 22
        Layout.rightMargin: 22
        Layout.topMargin: 10
        spacing: 6

        ButtonGroup { id: modes }
        Button {
            text: qsTr("Side by Side")
            checkable: true
            checked: !view.swipe
            ButtonGroup.group: modes
            onClicked: view.swipe = false
        }
        Button {
            text: qsTr("Swipe")
            checkable: true
            checked: view.swipe
            ButtonGroup.group: modes
            onClicked: view.swipe = true
        }
        Item { Layout.fillWidth: true }
        Label {
            textFormat: Text.PlainText  // names are never markup
            visible: view.swipe
            text: qsTr("Drag to compare")
            color: Theme.surfaceSubtle
        }
    }

    // Side by side
    RowLayout {
        visible: !view.swipe
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.margins: 22
        Layout.topMargin: 4
        spacing: 18

        Repeater {
            model: [{ src: view.oldSource, title: view.leftTitle },
                    { src: view.currentSource, title: view.rightTitle }]
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                spacing: 6

                Label {
                    textFormat: Text.PlainText  // names are never markup
                    text: modelData.title
                    font.weight: Font.DemiBold
                    color: Theme.surfaceText
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: Theme.diffEmpty
                    radius: 8
                    Image {
                        id: img
                        anchors.fill: parent
                        anchors.margins: 8
                        source: modelData.src
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        smooth: true
                        mipmap: true
                    }
                    BusyIndicator { anchors.centerIn: parent; running: img.status === Image.Loading }
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    text: view.dims(img)
                    color: Theme.surfaceSubtle
                }
            }
        }
    }

    // Swipe: the current version is revealed to the right of the divider.
    Item {
        id: swipeArea
        visible: view.swipe
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.margins: 22
        Layout.topMargin: 4

        property real split: 0.5

        Rectangle { anchors.fill: parent; color: Theme.diffEmpty; radius: 8 }
        Image {
            id: oldImg
            anchors.fill: parent
            anchors.margins: 8
            source: view.swipe ? view.oldSource : ""
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            mipmap: true
        }
        Item {
            x: swipeArea.width * swipeArea.split
            width: swipeArea.width - x
            height: parent.height
            clip: true
            Image {
                x: -parent.x + 8
                y: 8
                width: swipeArea.width - 16
                height: swipeArea.height - 16
                source: view.swipe ? view.currentSource : ""
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                mipmap: true
            }
        }
        Rectangle {
            x: swipeArea.width * swipeArea.split - 1
            width: 2
            height: parent.height
            color: Theme.accent
            Rectangle {
                anchors.centerIn: parent
                width: 22; height: 22; radius: 11
                color: Theme.accent
                border.color: Theme.surface
                border.width: 2
            }
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            anchors { left: parent.left; top: parent.top; margins: 14 }
            text: view.leftTitle
            color: Theme.surfaceText
            padding: 4
            background: Rectangle { color: Theme.surface; opacity: 0.85; radius: 4 }
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            anchors { right: parent.right; top: parent.top; margins: 14 }
            text: view.rightTitle
            color: Theme.surfaceText
            padding: 4
            background: Rectangle { color: Theme.surface; opacity: 0.85; radius: 4 }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.SplitHCursor
            onPressed: mouse => swipeArea.split = Math.max(0, Math.min(1, mouse.x / width))
            onPositionChanged: mouse => swipeArea.split = Math.max(0, Math.min(1, mouse.x / width))
        }
        Keys.onLeftPressed: split = Math.max(0, split - 0.05)
        Keys.onRightPressed: split = Math.min(1, split + 0.05)
        activeFocusOnTab: true
        Accessible.role: Accessible.Slider
        Accessible.name: qsTr("Swipe between versions")
    }
}
