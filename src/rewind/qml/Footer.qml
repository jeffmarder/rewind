// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Status and actions. The status text names the next useful gesture, so a
// view nobody has seen before still explains itself.
Rectangle {
    id: footer

    signal restoreRequested()
    signal versionRestoreRequested(var plan)
    signal doneRequested()

    implicitHeight: 60
    color: Theme.window

    readonly property int count: app.selectionCount
    readonly property var selectedEntry: count === 1
        ? app.entries.find(e => e.name === app.selection[0]) : undefined
    readonly property bool fileSelected: selectedEntry !== undefined && !selectedEntry.isDir
    readonly property string selectionText:
        count === 0 ? "" : count === 1 ? qsTr("1 item selected") : qsTr("%1 items selected").arg(count)

    readonly property var version: app.fileMode && app.versions.length > 0
                                   ? app.versions[app.versionIndex] : null
    readonly property var pinned: app.pinIndex >= 0 && app.pinIndex < app.versions.length
                                  ? app.versions[app.pinIndex] : null

    Rectangle {
        width: parent.width
        height: 1
        color: Theme.hairline
    }

    // ----- searching -------------------------------------------------------
    Label {
        textFormat: Text.PlainText  // names are never markup
        anchors.verticalCenter: parent.verticalCenter
        x: 18
        width: parent.width - 36
        visible: win.searching
        color: Theme.subtle
        elide: Text.ElideRight
        text: qsTr("↑ ↓ choose  ·  Enter opens it at the right time  ·  The timeline shows its history; click a moment to go there  ·  Esc closes")
    }

    // ----- folder ----------------------------------------------------------
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 10
        visible: !app.fileMode && !win.searching

        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            color: Theme.subtle
            elide: Text.ElideRight
            text: [app.isNow ? qsTr("Current files") : qsTr("Read-only snapshot"), footer.selectionText,
                   footer.fileSelected ? qsTr("Double-click to see every version") : ""]
                  .filter(s => s !== "").join("  ·  ")
        }

        Button {
            visible: !app.isNow && footer.fileSelected
            text: qsTr("Compare…")
            icon.name: "view-split-left-right"
            onClicked: app.compare(app.selection[0])
        }
        Button {
            visible: !app.isNow
            text: qsTr("Back to Now")
            icon.name: "go-bottom"
            onClicked: app.goNow()
        }
        Button {
            visible: app.isNow
            text: qsTr("Done")
            onClicked: footer.doneRequested()
        }
        Button {
            // The style's standard "default button": Breeze draws it with
            // the user's accent colour. (`highlighted` would instead draw a
            // fake focus frame in this style.)
            Accessible.defaultButton: true
            enabled: !app.isNow && footer.count > 0 && !app.restoring
            icon.name: "document-revert"
            text: app.restoring ? qsTr("Restoring…")
                  : footer.count === 0 ? qsTr("Restore…")
                  : footer.count === 1 ? qsTr("Restore 1 Item…")
                  : qsTr("Restore %1 Items…").arg(footer.count)
            onClicked: footer.restoreRequested()
            ToolTip.visible: hovered && !enabled
            ToolTip.delay: 500
            ToolTip.text: app.isNow ? qsTr("Choose an earlier time in the timeline")
                                    : qsTr("Select the items to restore")
        }
    }

    // ----- one file's versions --------------------------------------------
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 10
        visible: app.fileMode && !win.searching

        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            color: Theme.subtle
            elide: Text.ElideRight
            text: footer.pinned
                  ? qsTr("Every version is compared with %1").arg(footer.pinned.short)
                  : qsTr("Use ↑ and ↓ to flip through versions  ·  Pin one to compare it with the others")
        }

        Button {
            enabled: footer.version !== null
            // Shown pressed while a version is pinned; clicking again unpins.
            down: footer.pinned !== null || pressed
            icon.name: "pin"
            text: footer.pinned ? qsTr("Comparing with %1").arg(footer.pinned.short) : qsTr("Pin to Compare")
            onClicked: footer.pinned ? app.clearPin() : app.togglePin()
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: footer.pinned ? qsTr("Stop comparing (Ctrl+P)")
                                        : qsTr("Compare every other version with this one (Ctrl+P)")
        }
        Button {
            enabled: footer.version !== null
            text: qsTr("Open")
            icon.name: "document-open"
            onClicked: app.openSnapshotVersion(app.fileName, footer.version.number)
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: qsTr("Open this version in its application (Ctrl+O)")
        }
        Button {
            text: qsTr("Show in Folder")
            icon.name: "folder"
            onClicked: app.closeVersions()
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: qsTr("Back to the folder at this version’s time (Esc)")
        }
        Button {
            Accessible.defaultButton: true
            enabled: footer.version !== null && !footer.version.isCurrent && !app.restoring
            icon.name: "document-revert"
            text: app.restoring ? qsTr("Restoring…") : qsTr("Restore This Version…")
            onClicked: footer.versionRestoreRequested(
                           app.versionRestorePlan(app.fileName, footer.version.number))
            ToolTip.visible: hovered && !enabled && footer.version !== null && footer.version.isCurrent
            ToolTip.delay: 500
            ToolTip.text: qsTr("This is your current version")
        }
    }
}
