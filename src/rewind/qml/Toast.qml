import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Brief confirmation after a restore (and prototype notices).
Rectangle {
    id: toast

    function show(message, detail, withActions) {
        msg.text = message
        det.text = detail
        actions.visible = withActions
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

    Timer { id: timer; interval: 7000; onTriggered: toast.hide() }

    RowLayout {
        id: row
        anchors.centerIn: parent
        width: Math.min(implicitWidth, 640 - 36)
        spacing: 16

        ColumnLayout {
            spacing: 1
            Label {
                id: msg
                Layout.maximumWidth: 420
                color: Theme.toastText
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Label {
                id: det
                visible: text !== ""
                color: Theme.toastSubtle
                font.pointSize: Qt.application.font.pointSize * 0.9
            }
        }

        RowLayout {
            id: actions
            spacing: 14
            Repeater {
                model: [qsTr("Show in Dolphin"), qsTr("Undo")]
                delegate: Label {
                    required property string modelData
                    text: modelData
                    color: Theme.toastAction
                    font.weight: Font.DemiBold
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: toast.hide()
                    }
                }
            }
        }
    }
}
