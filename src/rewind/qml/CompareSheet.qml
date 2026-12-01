// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// The selected historical version side by side with the current one.
// Every file gets Details (type, size, dates, permissions, checksums, Open
// for each version). Text files and images also get Differences.
Popup {
    id: sheet

    property var data: ({ name: "", when: "", verdict: "", summary: "", rows: [], icon: "",
                          identical: false, differs: false, oldExists: false,
                          currentExists: false, isFile: false, needsChecksums: false,
                          diff: { kind: "none", reason: "" } })
    readonly property bool hasDiff: data.diff.kind === "text" || data.diff.kind === "image"
    signal restoreRequested()

    function show(d) {
        data = d
        tabs.currentIndex = 0
        open()
    }
    function setChecksums(result) {
        if (result.name !== data.name)
            return
        const d = Object.assign({}, data)
        d.rows = data.rows.map(r => r.key !== "sha" ? r : Object.assign({}, r, {
            old: result.old || r.old, current: result.current || r.current,
            differs: !!(result.old && result.current && result.old !== result.current) }))
        d.needsChecksums = false
        data = d
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: hasDiff ? Math.min(1180, parent.width - 60) : Math.min(720, parent.width - 80)
    height: hasDiff ? Math.min(860, parent.height - 60) : implicitHeight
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

    onOpened: closeButton.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 0

        // Header: what is being compared, and the verdict.
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 22
            Layout.bottomMargin: sheet.hasDiff ? 8 : 16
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
                    text: qsTr("Version from %1 compared with your current file").arg(sheet.data.when)
                          + (sheet.data.summary ? "  ·  " + sheet.data.summary : "")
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

        TabBar {
            id: tabs
            visible: sheet.hasDiff
            Layout.leftMargin: 22
            TabButton { text: qsTr("Differences"); width: implicitWidth }
            TabButton { text: qsTr("Details"); width: implicitWidth }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.cardBorder }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: sheet.hasDiff
            currentIndex: sheet.hasDiff ? tabs.currentIndex : 1

            // Differences
            Loader {
                active: sheet.hasDiff && sheet.opened
                sourceComponent: sheet.data.diff.kind === "image" ? imageDiff : textDiff
            }

            // Details
            ColumnLayout {
                spacing: 0

                RowLayout {
                    Layout.fillWidth: true
                    Layout.margins: 22
                    Layout.bottomMargin: 10
                    spacing: 18
                    Item { Layout.preferredWidth: 110 }
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        text: sheet.data.when
                        color: Theme.surfaceText
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Label {
                        textFormat: Text.PlainText  // names are never markup
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        text: sheet.data.otherWhen || qsTr("Now")
                        color: Theme.surfaceText
                        font.weight: Font.DemiBold
                    }
                }

                Repeater {
                    model: sheet.data.rows
                    delegate: RowLayout {
                        id: detailRow
                        required property var modelData
                        readonly property bool mono: modelData.key === "permissions" || modelData.key === "sha"
                        Layout.fillWidth: true
                        Layout.leftMargin: 22
                        Layout.rightMargin: 22
                        Layout.bottomMargin: 8
                        spacing: 18

                        Accessible.role: Accessible.Row
                        Accessible.name: modelData.label + ": " + modelData.old + ", now " + modelData.current
                                         + (modelData.differs ? ", " + qsTr("differs") : "")

                        Label {
                            textFormat: Text.PlainText  // names are never markup
                            Layout.preferredWidth: 110
                            text: detailRow.modelData.label
                            color: Theme.surfaceSubtle
                        }
                        Repeater {
                            model: [detailRow.modelData.old, detailRow.modelData.current]
                            delegate: Label {
                                textFormat: Text.PlainText  // names are never markup
                                required property string modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: modelData
                                color: detailRow.modelData.differs ? Theme.changedText : Theme.surfaceText
                                font.weight: detailRow.modelData.differs ? Font.DemiBold : Font.Normal
                                font.family: detailRow.mono ? "monospace" : Qt.application.font.family
                                elide: detailRow.modelData.key === "sha" ? Text.ElideMiddle : Text.ElideRight
                                ToolTip.visible: detailRow.modelData.key === "sha" && hover.hovered
                                                 && modelData.length > 20
                                ToolTip.text: modelData
                                HoverHandler { id: hover }
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 22
                    Layout.rightMargin: 22
                    Layout.topMargin: 6
                    Layout.bottomMargin: 18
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

                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    Layout.leftMargin: 22
                    Layout.rightMargin: 22
                    Layout.bottomMargin: 16
                    visible: text !== ""
                    text: sheet.data.diff.kind === "none" ? sheet.data.diff.reason : ""
                    color: Theme.surfaceSubtle
                    wrapMode: Text.Wrap
                }
                Item { Layout.fillHeight: true }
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
                text: sheet.data.identical
                      ? qsTr("Byte-for-byte identical; restoring would change nothing.")
                      : sheet.data.differs ? qsTr("Opened versions are read-only copies.")
                      : ""
                color: Theme.surfaceSubtle
                elide: Text.ElideRight
            }
            Button {
                visible: sheet.data.needsChecksums
                text: qsTr("Calculate Checksums")
                icon.name: "accessories-calculator"
                onClicked: app.computeChecksums(sheet.data.name, sheet.data.oldNumber || 0,
                                                sheet.data.otherNumber || 0)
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

    Component {
        id: textDiff
        DiffView {
            diff: sheet.data.diff
            leftTitle: sheet.data.when
            rightTitle: sheet.data.otherWhen || qsTr("Now")
        }
    }
    Component {
        id: imageDiff
        ImageDiff {
            oldSource: sheet.data.diff.old || ""
            currentSource: sheet.data.diff.current || ""
            leftTitle: sheet.data.when
            rightTitle: sheet.data.otherWhen || qsTr("Now")
        }
    }
}
