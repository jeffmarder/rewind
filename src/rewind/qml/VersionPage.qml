// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// One version of a file: the face of a card in the version deck. Text shows
// the whole page with changes marked in place (removed lines struck through,
// added lines tinted, changed words highlighted); images show the picture;
// other files show their details.
FocusScope {
    id: page

    property var face: null               // null until loaded
    property var row: ({})
    property bool isFront: true
    property real shadowStrength: 1
    property real faceOpacity: 1

    function focusContent() {
        if (body.item)
            body.item.forceActiveFocus()
    }

    Rectangle {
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

        ThemeIcon { name: app.fileIcon || "unknown"; size: 22 }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            Layout.minimumWidth: 80
            text: app.fileName
            color: Theme.surfaceText
            font.weight: Font.DemiBold
            font.pointSize: Qt.application.font.pointSize * 1.1
            elide: Text.ElideMiddle
        }
        BusyIndicator {
            visible: running
            running: page.face === null && page.isFront
            implicitWidth: 22
            implicitHeight: 22
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.maximumWidth: page.width * 0.6
            text: page.face ? [page.face.label, page.face.summary].filter(s => s).join("  ·  ") : ""
            color: Theme.surfaceSubtle
            elide: Text.ElideRight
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

    Loader {
        id: body
        anchors { top: rule.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        anchors.margins: 1
        anchors.bottomMargin: Theme.radius / 2
        opacity: page.faceOpacity
        visible: opacity > 0
        active: page.face !== null
        sourceComponent: !page.face ? null
                         : page.face.kind === "text" ? textFace
                         : page.face.kind === "image" ? imageFace
                         : page.face.kind === "file" ? fileFace : messageFace
    }

    Component {
        id: textFace
        ListView {
            id: lines
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: page.face.lines
            topMargin: 8
            bottomMargin: 8
            activeFocusOnTab: true
            ScrollBar.vertical: ScrollBar {}
            Keys.onPressed: event => {
                if (event.key === Qt.Key_PageDown) { lines.flick(0, -2500); event.accepted = true }
                else if (event.key === Qt.Key_PageUp) { lines.flick(0, 2500); event.accepted = true }
            }
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Contents of this version")

            function esc(t) {
                return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            }
            function rich(segments, word, struck) {
                let out = ""
                for (const seg of segments) {
                    const t = esc(seg[0])
                    out += seg[1] ? '<span style="background-color:' + word + '">' + t + "</span>" : t
                }
                if (struck)
                    out = "<s>" + out + "</s>"
                return '<span style="white-space:pre-wrap">' + out + "</span>"
            }

            // Open at the first change, with a little context above it.
            Component.onCompleted: {
                if (page.face.firstChange > 0)
                    positionViewAtIndex(Math.max(0, page.face.firstChange - 3), ListView.Beginning)
            }

            delegate: Rectangle {
                id: line
                required property var modelData
                readonly property string kind: modelData.kind
                width: ListView.view.width
                height: text.implicitHeight + 2
                color: kind === "add" ? Theme.diffAddedFill : kind === "del" ? Theme.diffRemovedFill : "transparent"

                Accessible.role: Accessible.ListItem
                Accessible.name: (kind === "add" ? qsTr("Added: ") : kind === "del" ? qsTr("Removed: ") : "")
                                 + modelData.segs.map(s => s[0]).join("")

                Rectangle {   // change bar, so changes stand out even without colour
                    width: 3
                    height: parent.height
                    visible: line.kind === "add" || line.kind === "del"
                    color: line.kind === "add" ? Theme.breezeGreen : Theme.breezeRed
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    width: 44
                    anchors.top: parent.top
                    anchors.topMargin: 2
                    horizontalAlignment: Text.AlignRight
                    text: line.kind === "del" ? "−" : line.modelData.no > 0 ? line.modelData.no : ""
                    color: Theme.surfaceSubtle
                    font.family: "monospace"
                    font.pointSize: Qt.application.font.pointSize * 0.85
                }
                Text {
                    id: text
                    anchors.left: parent.left
                    anchors.leftMargin: 56
                    anchors.right: parent.right
                    anchors.rightMargin: 14
                    y: 1
                    text: lines.rich(line.modelData.segs,
                                     line.kind === "add" ? Theme.diffAddedWord : Theme.diffRemovedWord,
                                     line.kind === "del")
                    textFormat: Text.RichText
                    wrapMode: Text.Wrap
                    color: line.kind === "del" ? Theme.surfaceSubtle
                         : line.kind === "note" ? Theme.surfaceSubtle : Theme.surfaceText
                    font.family: "monospace"
                    font.italic: line.kind === "note"
                    font.pointSize: Qt.application.font.pointSize * 0.92
                }
            }
        }
    }

    Component {
        id: imageFace
        ColumnLayout {
            spacing: 8
            Image {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: 16
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                source: page.face.image
                sourceSize: Qt.size(width * Screen.devicePixelRatio, height * Screen.devicePixelRatio)
                smooth: true
            }
            Label {
                textFormat: Text.PlainText  // names are never markup
                Layout.fillWidth: true
                Layout.bottomMargin: 10
                horizontalAlignment: Text.AlignHCenter
                text: page.face.details.map(d => d.value).slice(0, 2).join("  ·  ")
                color: Theme.surfaceSubtle
                elide: Text.ElideRight
            }
        }
    }

    Component {
        id: fileFace
        Item {
            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(460, parent.width - 40)
                spacing: 12
                ThemeIcon {
                    Layout.alignment: Qt.AlignHCenter
                    name: app.fileIcon || "unknown"
                    size: 96
                }
                GridLayout {
                    Layout.alignment: Qt.AlignHCenter
                    columns: 2
                    columnSpacing: 16
                    rowSpacing: 4
                    Repeater {
                        model: page.face.details
                        delegate: Label {
                            textFormat: Text.PlainText  // names are never markup
                            required property var modelData
                            required property int index
                            Layout.row: index
                            Layout.column: 0
                            Layout.alignment: Qt.AlignRight
                            text: modelData.label
                            color: Theme.surfaceSubtle
                        }
                    }
                    Repeater {
                        model: page.face.details
                        delegate: Label {
                            textFormat: Text.PlainText  // names are never markup
                            required property var modelData
                            required property int index
                            Layout.row: index
                            Layout.column: 1
                            Layout.maximumWidth: 320
                            text: modelData.value
                            color: Theme.surfaceText
                            elide: Text.ElideRight
                        }
                    }
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: qsTr("Open this version to see it in its application.")
                    color: Theme.surfaceSubtle
                }
            }
        }
    }

    Component {
        id: messageFace
        Item {
            Label {
                textFormat: Text.PlainText  // names are never markup
                anchors.centerIn: parent
                width: Math.min(420, parent.width - 40)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: page.face.message || ""
                color: Theme.surfaceText
            }
        }
    }
}
