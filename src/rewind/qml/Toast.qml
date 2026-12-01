// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Brief confirmation after a restore (and prototype notices).
Rectangle {
    id: toast

    function show(message, detail, canShow, canUndo) {
        msg.text = message
        det.text = detail
        showAction.visible = canShow
        undoAction.visible = canUndo
        opacity = 1
        timer.restart()
    }
    function hide() { opacity = 0 }

    implicitWidth: Math.min(row.implicitWidth + 36, 640)
    implicitHeight: row.implicitHeight + 22
    radius: 14
    color: Theme.toastFill
    opacity: 0
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Theme.ms(180) } }

    Accessible.role: Accessible.AlertMessage
    Accessible.name: msg.text

    Timer { id: timer; interval: 9000; onTriggered: toast.hide() }

    RowLayout {
        id: row
        anchors.centerIn: parent
        width: Math.min(implicitWidth, 640 - 36)
        spacing: 16

        ColumnLayout {
            spacing: 1
            Label {
                id: msg
                textFormat: Text.PlainText  // names are never markup
                Layout.maximumWidth: 420
                color: Theme.toastText
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Label {
                id: det
                textFormat: Text.PlainText  // names are never markup
                visible: text !== ""
                color: Theme.toastSubtle
                font.pointSize: Qt.application.font.pointSize * 0.9
            }
        }

        RowLayout {
            spacing: 14
            ToastAction {
                id: showAction
                text: qsTr("Show in Dolphin")
                onActivated: { app.showRestoredInFileManager(); toast.hide() }
            }
            ToastAction {
                id: undoAction
                text: qsTr("Undo")
                onActivated: { app.undoLastRestore(); toast.hide() }
            }
        }
    }
}
