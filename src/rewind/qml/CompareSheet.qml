import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// The selected historical version side by side with the current one.
// Metadata now; the diff viewer will join it here.
Popup {
    id: sheet

    property var data: ({ name: "", when: "", verdict: "", rows: [], icon: "",
                          identical: false, differs: false, oldExists: false,
                          currentExists: false, isFile: false })
    signal restoreRequested()

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(720, parent.width - 80)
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

    background: Item {
        Rectangle {
            id: bg
            anchors.fill: parent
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
    }

    onOpened: closeButton.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 0

        // Header: what is being compared, and the verdict.
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 22
            Layout.bottomMargin: 16
            spacing: 14

            ThemeIcon { name: sheet.data.icon || "unknown"; size: 48 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label {
                    Layout.fillWidth: true
                    text: sheet.data.name
                    color: Theme.surfaceText
                    font.pointSize: Qt.application.font.pointSize * 1.25
                    font.weight: Font.DemiBold
                    elide: Text.ElideMiddle
                }
                Label {
                    Layout.fillWidth: true
                    text: qsTr("Version from %1 compared with your current file").arg(sheet.data.when)
                    color: Theme.surfaceSubtle
                    elide: Text.ElideRight
                }
            }
            Badge {
                text: sheet.data.verdict
                textColor: sheet.data.identical ? Theme.sameText
                         : sheet.data.differs ? Theme.changedText
                         : !sheet.data.currentExists ? Theme.badgeText : Theme.surfaceSubtle
                fill: sheet.data.identical ? Theme.sameFill
                    : sheet.data.differs ? Theme.changedFill
                    : !sheet.data.currentExists ? Theme.badgeFill : Theme.hoverFill
                Accessible.name: qsTr("Result: %1").arg(text)
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.cardBorder }

        // Column headings, aligned with the rows below.
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 22
            Layout.bottomMargin: 10
            spacing: 18

            Item { Layout.preferredWidth: 110 }
            Label {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                text: sheet.data.when
                color: Theme.surfaceText
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Label {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                text: qsTr("Now")
                color: Theme.surfaceText
                font.weight: Font.DemiBold
            }
        }

        // One row per property; values that differ are emphasised.
        Repeater {
            model: sheet.data.rows
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                Layout.leftMargin: 22
                Layout.rightMargin: 22
                Layout.bottomMargin: 8
                spacing: 18

                Accessible.role: Accessible.Row
                Accessible.name: modelData.label + ": " + modelData.old + ", now " + modelData.current
                                 + (modelData.differs ? ", " + qsTr("differs") : "")

                Label {
                    Layout.preferredWidth: 110
                    text: modelData.label
                    color: Theme.surfaceSubtle
                }
                Label {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    text: modelData.old
                    color: modelData.differs ? Theme.changedText : Theme.surfaceText
                    font.weight: modelData.differs ? Font.DemiBold : Font.Normal
                    font.family: modelData.label === "Permissions" ? "monospace" : Qt.application.font.family
                    elide: Text.ElideRight
                }
                Label {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    text: modelData.current
                    color: modelData.differs ? Theme.changedText : Theme.surfaceText
                    font.weight: modelData.differs ? Font.DemiBold : Font.Normal
                    font.family: modelData.label === "Permissions" ? "monospace" : Qt.application.font.family
                    elide: Text.ElideRight
                }
            }
        }

        // Open either version.
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 22
            Layout.rightMargin: 22
            Layout.topMargin: 6
            Layout.bottomMargin: 20
            spacing: 18

            Item { Layout.preferredWidth: 110 }
            Item {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                implicitHeight: openOld.implicitHeight
                Button {
                    id: openOld
                    visible: sheet.data.oldExists && sheet.data.isFile
                    text: qsTr("Open This Version")
                    icon.name: "document-open"
                    onClicked: app.openVersion(sheet.data.name, "old")
                }
            }
            Item {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                implicitHeight: openCurrent.implicitHeight
                Button {
                    id: openCurrent
                    visible: sheet.data.currentExists && sheet.data.isFile
                    text: qsTr("Open Current")
                    icon.name: "document-open"
                    onClicked: app.openVersion(sheet.data.name, "current")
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
                Layout.fillWidth: true
                text: sheet.data.identical
                      ? qsTr("Byte-for-byte identical; restoring would change nothing.")
                      : sheet.data.differs ? qsTr("Opened versions are read-only copies.")
                      : ""
                color: Theme.surfaceSubtle
                elide: Text.ElideRight
            }
            Button {
                visible: sheet.data.oldExists && !sheet.data.identical
                text: qsTr("Restore This Version…")
                icon.name: "document-revert"
                Accessible.defaultButton: true
                onClicked: { sheet.close(); sheet.restoreRequested() }
            }
            Button {
                id: closeButton
                text: qsTr("Close")
                onClicked: sheet.close()
            }
        }
    }
}
