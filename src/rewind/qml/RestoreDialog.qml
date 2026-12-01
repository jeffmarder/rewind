// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Asked only when something already exists where a restored item would go.
Dialog {
    id: dlg

    property var plan: ({ conflicts: [], count: 0, folder: "", when: "", keepBothName: "" })
    signal chosen(string policy)

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(500, parent.width - 48)
    modal: true
    // The style draws the title as rich text, so it never contains a file name.
    title: plan.conflicts.length === 1 ? qsTr("This item already exists")
                                       : qsTr("%1 items already exist").arg(plan.conflicts.length)

    onOpened: keepBoth.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: (dlg.plan.conflicts.length === 1
                   ? qsTr("“%1” already exists in %2.").arg(dlg.plan.conflicts[0]).arg(dlg.plan.folder)
                   : qsTr("These already exist in %1: %2.").arg(dlg.plan.folder)
                         .arg(dlg.plan.conflicts.join(", ")))
                  + " " + qsTr("The version you are restoring is from %1.").arg(dlg.plan.when)
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.subtle
            text: (dlg.plan.keepBothName
                   ? qsTr("Keep Both saves the restored copy as “%1”.").arg(dlg.plan.keepBothName) + " "
                   : "")
                  + qsTr("Replace moves the current version to the Trash. Items inside folders "
                         + "are always kept alongside their current versions.")
        }
    }

    footer: DialogButtonBox {
        Button {
            id: keepBoth
            text: qsTr("Keep Both")
            Accessible.defaultButton: true
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            onClicked: dlg.chosen("keep-both")
        }
        Button {
            text: qsTr("Replace")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            onClicked: dlg.chosen("replace")
        }
        Button {
            text: qsTr("Cancel")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
