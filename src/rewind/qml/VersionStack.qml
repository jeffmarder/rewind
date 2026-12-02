// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick

// The version deck: one card per distinct version of a file, oldest at the
// back, flipped exactly like the folder deck. Each card shows that version
// with its changes marked, against the previous version or the pinned one.
// Card contents load on demand around the front card.
DeckStage {
    id: root

    model: app.versions
    current: app.versionIndex
    caption: app.versionCaption
    captionDetail: app.versionCaptionDetail

    // Loaded card contents, keyed "<version>:<base version>" (base -1: none).
    property var faces: ({})
    property var asked: ({})

    function keyFor(k) {
        const base = app.pinIndex >= 0 && app.pinIndex !== k ? app.pinIndex : k - 1
        return k + ":" + base
    }

    function request() {
        if (!app.fileMode)
            return
        const n = app.versions.length
        for (const k of [app.versionIndex, app.versionIndex - 1, app.versionIndex + 1]) {
            if (k < 0 || k >= n)
                continue
            const key = keyFor(k)
            if (faces[key] === undefined && !asked[key]) {
                asked[key] = true
                app.requestVersionFace(k)
            }
        }
    }

    function store(face) {
        const f = {}
        // Keep the cards near the front; big text files make faces heavy.
        for (const key in faces) {
            const k = parseInt(key)
            if (Math.abs(k - app.versionIndex) <= 3)
                f[key] = faces[key]
        }
        f[face.key] = face
        faces = f
    }

    function focusContent() {
        const card = root.itemAt(app.versionIndex)
        if (card)
            card.focusPage()
    }

    delegate: DeckCard {
        id: card
        stack: root
        required property var modelData

        function focusPage() { page.focusContent() }

        VersionPage {
            id: page
            anchors.fill: parent
            enabled: card.isFront
            isFront: card.settled
            shadowStrength: card.shadowStrength
            faceOpacity: card.faceOpacity
            row: card.modelData
            face: root.faces[root.keyFor(card.index)] || null
        }
    }

    Connections {
        target: app
        function onVersionFaceReady(face) { root.store(face) }
        function onVersionsChanged() {
            root.faces = ({})
            root.asked = ({})
            root.jump()
            Qt.callLater(root.request)
        }
        function onVersionChanged() { Qt.callLater(root.request) }
    }
}
