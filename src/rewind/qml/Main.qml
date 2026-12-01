// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win

    width: 1120
    height: 760
    minimumWidth: 760
    minimumHeight: 540
    visible: true
    title: app.folderTitle + " — Rewind"
    color: Theme.window

    function requestRestore() {
        const plan = app.restorePlan()
        if (plan.count === 0)
            return
        if (plan.conflicts.length > 0) {
            restoreDialog.plan = plan
            restoreDialog.open()
        } else {
            finishRestore(plan, "")
        }
    }

    function finishRestore(plan, policy) {
        if (plan.number)   // a specific version picked in File History
            app.restoreVersion(plan.names[0], plan.number, policy || "keep-both")
        else
            app.restore(policy || "keep-both")
    }

    function restoreWithPlan(plan) {
        if (!plan || plan.count === 0)
            return
        if (plan.conflicts.length > 0) {
            restoreDialog.plan = plan
            restoreDialog.open()
        } else {
            finishRestore(plan, "")
        }
    }

    Connections {
        target: app
        function onRestoreFinished(summary) {
            toast.show(summary.title, summary.detail, summary.canShow, summary.canUndo)
        }
        function onUndoFinished(summary) {
            toast.show(summary.title, summary.detail, false, false)
        }
        function onMessage(note) {
            toast.show(note.title, note.detail, false, false)
        }
        function onCompareReady(data) {
            compareSheet.show(data)
        }
        function onFileHistoryReady(data) {
            historySheet.show(data)
        }
        function onChecksumsReady(result) {
            compareSheet.setChecksums(result)
        }
    }

    CompareSheet {
        id: compareSheet
        onRestoreRequested: win.requestRestore()
    }

    FileHistorySheet {
        id: historySheet
        onRestoreRequested: plan => win.restoreWithPlan(plan)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        TopBar {
            Layout.fillWidth: true
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            HistoryStack {
                id: stage
                Layout.fillWidth: true
                Layout.fillHeight: true
            }

            Timeline {
                id: timeline
                Layout.preferredWidth: 200
                Layout.fillHeight: true
            }
        }

        Footer {
            Layout.fillWidth: true
            onRestoreRequested: win.requestRestore()
            onDoneRequested: win.close()
        }
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: -timeline.width / 2
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 84
    }

    RestoreDialog {
        id: restoreDialog
        onChosen: policy => win.finishRestore(plan, policy)
    }

    Shortcut { sequence: "Ctrl+Up"; onActivated: app.earlier() }
    Shortcut { sequence: "Ctrl+Down"; onActivated: app.later() }
    Shortcut { sequence: "Ctrl+End"; onActivated: app.goNow() }
    Shortcut { sequences: ["Alt+Up", "Backspace"]; onActivated: app.goUp() }
    Shortcut { sequence: "Escape"; enabled: !app.isNow; onActivated: app.goNow() }
    Shortcut { sequence: StandardKey.SelectAll; onActivated: app.selectAll() }
    Shortcut { sequences: ["Ctrl+H", "Alt+."]; onActivated: app.showHidden = !app.showHidden }
    Shortcut { sequence: StandardKey.Quit; onActivated: win.close() }
    Shortcut { sequence: "Ctrl+W"; onActivated: win.close() }

    Component.onCompleted: {
        if (app.notice)
            toast.show(app.notice, "", false, false)
        stage.focusContent()
    }
}
