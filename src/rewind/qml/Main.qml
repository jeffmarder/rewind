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
    title: (app.fileMode ? app.fileName : app.folderTitle) + " — Rewind"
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
        if (plan.number)   // a specific version picked in the version deck
            app.restoreVersion(plan.names[0], plan.number, policy || "keep-both")
        else
            app.restore(policy || "keep-both")
    }

    // ----- search ----------------------------------------------------------
    property bool searching: false
    readonly property string searchPath: searching && searchPanel.currentResult
                                         ? searchPanel.currentResult.path : ""

    function startSearch(initial) {
        if (!searching) {
            searching = true
            app.startSearch()
            app.setSearch(topBar.searchText + (initial || ""), searchPanel.here)
        }
        topBar.focusSearch(initial)
    }
    function searchTextChanged(text) { app.setSearch(text, searchPanel.here) }
    function moveSearch(delta) { searchPanel.move(delta) }
    function acceptSearch() {
        if (searchPanel.currentResult)
            openResult(searchPanel.currentResult.path)
    }
    function openResult(path) {
        app.openSearchResult(path)
        endSearch()
    }
    function endSearch() {
        if (!searching)
            return
        searching = false
        topBar.clearSearch()
        app.endSearch()
        Qt.callLater(() => app.fileMode ? versionTimeline.focusList() : stage.focusContent())
    }
    // Typing a letter anywhere starts a search with it, as in a file manager.
    function typeToSearch(event) {
        const t = event.text
        if (t.length === 1 && t > " " && t !== "\x7f"
                && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
            startSearch(t)
            event.accepted = true
        }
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
        function onFileModeChanged() {
            // Keyboard focus follows the deck on screen: the version list, so
            // Up and Down flip through versions, or the folder's files.
            if (app.fileMode)
                Qt.callLater(versionTimeline.focusList)
            else
                Qt.callLater(stage.focusContent)
        }
        function onChecksumsReady(result) {
            compareSheet.setChecksums(result)
        }
    }

    CompareSheet {
        id: compareSheet
        onRestoreRequested: win.requestRestore()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        TopBar {
            id: topBar
            Layout.fillWidth: true
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // The folder deck, or one file's versions: the versions grow
            // into place over the folder, which recedes behind them.
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                HistoryStack {
                    id: stage
                    anchors.fill: parent
                    opacity: app.fileMode ? 0 : 1
                    scale: app.fileMode ? 0.96 : 1
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: Theme.ms(240); easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: Theme.ms(300); easing.type: Easing.OutCubic } }
                }
                VersionStack {
                    id: versionStage
                    anchors.fill: parent
                    opacity: app.fileMode ? 1 : 0
                    scale: app.fileMode ? 1 : 1.04
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: Theme.ms(240); easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: Theme.ms(300); easing.type: Easing.OutCubic } }
                }
                SearchPanel {
                    id: searchPanel
                    anchors.fill: parent
                    query: topBar.searchText
                    opacity: win.searching ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: Theme.ms(160) } }
                    onScopeChanged: app.setSearch(topBar.searchText, here)
                    onChosen: path => win.openResult(path)
                }
            }

            Item {
                id: timeline
                // One width for both, so the deck doesn't jump when switching.
                Layout.preferredWidth: 240
                Layout.fillHeight: true

                // While searching, the snapshot timeline shows the highlighted
                // result's life, even over a file's versions.
                Timeline {
                    anchors.fill: parent
                    visible: !app.fileMode || win.searching
                }
                VersionTimeline {
                    id: versionTimeline
                    anchors.fill: parent
                    visible: app.fileMode && !win.searching
                }
            }
        }

        Footer {
            Layout.fillWidth: true
            onRestoreRequested: win.requestRestore()
            onVersionRestoreRequested: plan => win.restoreWithPlan(plan)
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
    Shortcut { sequences: ["Alt+Up", "Backspace"]; enabled: !win.searching; onActivated: app.goUp() }
    Shortcut {
        sequence: "Escape"
        enabled: !win.searching && (app.fileMode || !app.isNow)
        onActivated: app.fileMode ? app.closeVersions() : app.goNow()
    }
    Shortcut { sequence: "Escape"; enabled: win.searching; onActivated: win.endSearch() }
    Shortcut { sequences: [StandardKey.Find, "/"]; enabled: !win.searching; onActivated: win.startSearch("") }
    Shortcut { sequence: "Ctrl+O"; onActivated: app.openShown() }
    Shortcut { sequence: "Ctrl+P"; enabled: app.fileMode; onActivated: app.togglePin() }
    Shortcut { sequence: StandardKey.SelectAll; enabled: !app.fileMode && !win.searching; onActivated: app.selectAll() }
    Shortcut {
        sequences: ["Ctrl+H", "Alt+."]
        enabled: !app.fileMode
        onActivated: app.showHidden = !app.showHidden
    }
    Shortcut { sequence: StandardKey.Quit; onActivated: win.close() }
    Shortcut { sequence: "Ctrl+W"; onActivated: win.close() }

    Component.onCompleted: {
        if (app.notice)
            toast.show(app.notice, "", false, false)
        if (app.fileMode)
            versionTimeline.focusList()
        else
            stage.focusContent()
    }
}
