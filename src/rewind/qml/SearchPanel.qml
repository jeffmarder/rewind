// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// Search results over the deck: your files first, then deleted files still
// in your snapshots. The highlighted result lights up its life on the
// timeline beside it; Enter opens it at the right time. With nothing typed,
// it lists what was deleted most recently.
Rectangle {
    id: panel

    property string query
    property bool here: false
    property int current: 0
    readonly property var results: app.searchResults
    readonly property var currentResult: current >= 0 && current < results.length ? results[current] : null
    signal scopeChanged()
    signal chosen(string path)

    color: Qt.rgba(Theme.window.r, Theme.window.g, Theme.window.b, Theme.dark ? 0.86 : 0.82)

    function move(delta) {
        if (results.length === 0)
            return
        current = Math.max(0, Math.min(results.length - 1, current + Number(delta)))
        list.positionViewAtIndex(current, ListView.Contain)
    }

    // Results refresh as more snapshots are indexed: keep the highlighted one.
    property string keepPath
    onResultsChanged: {
        const i = keepPath ? results.findIndex(r => r.path === keepPath) : -1
        current = Math.max(0, i)
        if (i < 0)
            list.positionViewAtBeginning()
    }
    onQueryChanged: keepPath = ""
    onCurrentChanged: if (currentResult) keepPath = currentResult.path
    onCurrentResultChanged: if (visible && currentResult) app.previewLifeline(currentResult.path)
    onVisibleChanged: if (visible && currentResult) app.previewLifeline(currentResult.path)

    // Highlight each typed word in a name. Names are escaped: never markup.
    function highlight(name) {
        const esc = t => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        const lower = name.toLowerCase()
        if (lower.length !== name.length)
            return esc(name)
        const marks = new Array(name.length).fill(false)
        for (const term of panel.query.toLowerCase().split(/\s+/).filter(t => t)) {
            let i = lower.indexOf(term)
            while (i >= 0) {
                for (let k = i; k < i + term.length; k++)
                    marks[k] = true
                i = lower.indexOf(term, i + term.length)
            }
        }
        let out = "", open = false
        for (let k = 0; k < name.length; k++) {
            if (marks[k] !== open) {
                out += marks[k] ? '<b><font color="' + Theme.accent + '">' : "</font></b>"
                open = marks[k]
            }
            out += esc(name[k])
        }
        return out + (open ? "</font></b>" : "")
    }

    // Clicks on the backdrop close the search.
    MouseArea {
        anchors.fill: parent
        onClicked: win.endSearch()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 28
        anchors.topMargin: 18
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            ButtonGroup { id: scope }
            Button {
                text: qsTr("Everywhere")
                checkable: true
                checked: !panel.here
                ButtonGroup.group: scope
                focusPolicy: Qt.NoFocus
                onClicked: { panel.here = false; panel.scopeChanged() }
            }
            Button {
                text: qsTr("In %1").arg(app.folderTitle)
                visible: app.pathSegments.length > 1
                checkable: true
                checked: panel.here
                ButtonGroup.group: scope
                focusPolicy: Qt.NoFocus
                onClicked: { panel.here = true; panel.scopeChanged() }
            }
            Item { Layout.fillWidth: true }
            BusyIndicator {
                visible: running
                running: app.searchStatus.startsWith(qsTr("Searching"))
                implicitWidth: 20
                implicitHeight: 20
            }
            Label {
                textFormat: Text.PlainText  // names are never markup
                color: Theme.subtle
                text: app.searchStatus !== "" ? app.searchStatus
                      : panel.query.trim() === "" ? ""
                      : panel.results.length === 1 ? qsTr("1 result")
                      : panel.results.length >= 200 ? qsTr("The best 200 results")
                      : qsTr("%1 results").arg(panel.results.length)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radius
            color: Theme.surface
            border.color: Theme.cardBorder
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowColor: "black"
                shadowOpacity: Theme.dark ? 0.5 : 0.14
                shadowBlur: 1.0
                blurMax: 40
                shadowVerticalOffset: 8
            }

            MouseArea { anchors.fill: parent }   // keep clicks inside from closing

            ListView {
                id: list
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                model: panel.results
                currentIndex: panel.current
                highlightFollowsCurrentItem: false
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Search results")

                section.property: "section"
                section.delegate: Label {
                    textFormat: Text.PlainText  // names are never markup
                    required property string section
                    width: ListView.view.width
                    topPadding: 12
                    bottomPadding: 6
                    leftPadding: 12
                    text: section === "now" ? qsTr("Your files")
                          : panel.query.trim() === "" ? qsTr("Recently deleted")
                          : qsTr("Deleted, still in your snapshots")
                    color: Theme.surfaceSubtle
                    font.pointSize: Qt.application.font.pointSize * 0.85
                    font.weight: Font.DemiBold
                    font.capitalization: Font.AllUppercase
                    font.letterSpacing: 0.6
                }

                delegate: Rectangle {
                    id: row
                    required property int index
                    required property var modelData
                    readonly property bool isCurrent: index === panel.current
                    width: ListView.view.width
                    height: 52
                    radius: 8
                    color: isCurrent ? Theme.selectionFill : "transparent"

                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.name + ", " + modelData.where + ", " + modelData.meta
                    Accessible.selected: isCurrent

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 14
                        spacing: 12

                        ThemeIcon { name: row.modelData.icon; size: 32 }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Text {
                                Layout.fillWidth: true
                                text: panel.highlight(row.modelData.name)
                                textFormat: Text.StyledText   // escaped above; only <b> and <font>
                                color: Theme.surfaceText
                                elide: Text.ElideRight
                            }
                            Label {
                                textFormat: Text.PlainText  // names are never markup
                                Layout.fillWidth: true
                                text: row.modelData.where
                                color: Theme.surfaceSubtle
                                font.pointSize: Qt.application.font.pointSize * 0.9
                                elide: Text.ElideMiddle
                            }
                        }
                        Badge {
                            visible: !row.modelData.existsNow
                            text: row.modelData.meta
                            textColor: Theme.badgeText
                            fill: Theme.badgeFill
                        }
                        Label {
                            textFormat: Text.PlainText  // names are never markup
                            visible: row.modelData.existsNow
                            text: row.modelData.meta
                            color: Theme.surfaceSubtle
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        onEntered: panel.current = row.index
                        onClicked: panel.chosen(row.modelData.path)
                    }
                }
            }

            // Nothing to list.
            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(440, parent.width - 40)
                visible: panel.results.length === 0
                spacing: 8
                ThemeIcon {
                    Layout.alignment: Qt.AlignHCenter
                    name: "search|edit-find"
                    size: 48
                    opacity: 0.45
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    color: Theme.surfaceText
                    font.weight: Font.DemiBold
                    text: panel.query.trim() === "" ? qsTr("Search the names of your files, now and in every snapshot")
                          : !app.searchReady ? qsTr("Searching…")
                          : qsTr("Nothing named “%1” in your files or snapshots").arg(panel.query.trim())
                }
                Label {
                    textFormat: Text.PlainText  // names are never markup
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    color: Theme.surfaceSubtle
                    text: panel.query.trim() === ""
                          ? qsTr("Words can be in any order. Deleted files are found too.")
                          : qsTr("Hidden folders such as .config aren’t searched.")
                }
            }
        }

    }
}
