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
    title: plan.conflicts.length === 1
           ? qsTr("“%1” already exists").arg(plan.conflicts[0])
           : qsTr("%1 items already exist").arg(plan.conflicts.length)

    onOpened: keepBoth.forceActiveFocus()

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("A current version is in %1. The version you are restoring is from %2.")
                  .arg(dlg.plan.folder).arg(dlg.plan.when)
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.subtle
            text: (dlg.plan.keepBothName
                   ? qsTr("Keep Both saves the restored copy as “%1”.").arg(dlg.plan.keepBothName) + " "
                   : "")
                  + qsTr("Replace moves the current version to the Trash.")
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
