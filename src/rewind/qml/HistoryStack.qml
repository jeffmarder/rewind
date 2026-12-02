// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick

// The folder deck: one card per snapshot of the current folder. Only
// snapshots whose contents have been loaded show them; the rest are plain
// card faces.
DeckStage {
    id: root

    model: app.snapshots
    current: app.timeIndex
    caption: app.caption
    captionDetail: app.captionDetail

    // Loaded folder contents, keyed by snapshot number (0 = now). A few are
    // kept so cards flipping past still show what they showed.
    property var contents: ({})
    property string contentsKey: app.folderKey
    property var recent: []
    property bool keepFocus: false

    function capture() {
        const row = app.snapshots[app.timeIndex]
        if (!row)
            return
        const c = Object.assign({}, contents)
        c[row.number] = {
            entries: app.entries,
            folderState: app.folderState,
            itemCountText: app.itemCountText,
            absentTitle: app.absentTitle,
            absentDetail: app.absentDetail,
            absentAction: app.absentAction,
            absentIcon: app.absentIcon,
            isNow: app.isNow
        }
        const r = recent.filter(n => n !== row.number)
        r.push(row.number)
        while (r.length > 4)
            delete c[r.shift()]
        recent = r
        contents = c
    }

    function inTimeline(item) {
        // The timeline's list keeps focus on its current row, so check ancestors.
        for (let it = item; it; it = it.parent)
            if (it.objectName === "timeline")
                return true
        return false
    }

    function frontCard() {
        return root.itemAt(app.timeIndex)
    }
    function focusContent() {
        const card = frontCard()
        if (card)
            card.focusGrid()
    }

    delegate: DeckCard {
        id: card
        stack: root
        required property var modelData
        readonly property var content: root.contents[modelData.number]

        function focusGrid() { page.focusGrid() }

        FolderPage {
            id: page
            anchors.fill: parent
            enabled: card.isFront && !app.fileMode
            isFront: card.settled
            shadowStrength: card.shadowStrength
            faceOpacity: card.faceOpacity
            title: app.folderTitle
            titleIcon: app.folderIcon
            entries: card.content ? card.content.entries : []
            folderState: card.content ? card.content.folderState : "loading"
            itemCountText: card.content ? card.content.itemCountText : ""
            absentTitle: card.content ? card.content.absentTitle : ""
            absentDetail: card.content ? card.content.absentDetail : ""
            absentAction: card.content ? card.content.absentAction : ""
            absentIcon: card.content ? card.content.absentIcon : "view-history"
            isNow: card.modelData.isNow
        }
    }

    Connections {
        target: app
        function onTimeChanged() {
            root.keepFocus = !root.inTimeline(root.Window.activeFocusItem)
        }
        function onSnapshotsChanged() {
            // The timeline was replaced (startup): jump, don't fly through it.
            root.jump()
        }
        function onContentChanged() {
            if (app.folderKey !== root.contentsKey) {
                root.contents = ({})
                root.recent = []
                root.contentsKey = app.folderKey
            }
            root.capture()
            if (root.keepFocus && !app.fileMode)
                Qt.callLater(root.focusContent)
        }
    }

    Component.onCompleted: {
        capture()
        Qt.callLater(root.focusContent)
    }
}
