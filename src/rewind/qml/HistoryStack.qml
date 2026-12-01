// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// The stage: a deck with one card per snapshot. Older snapshots stack behind
// the current card, smaller, higher and tilted back in perspective; newer
// ones have flipped down out of view toward the viewer. Moving earlier flips
// the front card down and brings the next one forward; moving later flips a
// card back up into place.
//
// Every card's pose comes from one animated value, `position`, so scrubbing
// quickly flows through the deck instead of queueing separate animations.
// Only cards near the front are visible, and only snapshots whose contents
// have been loaded show them; the rest are plain card faces.
Item {
    id: root

    readonly property real layerStep: 20          // vertical offset per card behind
    readonly property int visibleBehind: 3
    readonly property real cardWidth: Math.min(width - 112, 900)
    readonly property real cardTop: 40 + visibleBehind * layerStep
    readonly property real captionSpace: 84

    // Deck position in timeline indexes; follows app.timeIndex with easing.
    property bool animate: false
    property real position: app.timeIndex
    Behavior on position {
        enabled: root.animate && Theme.motion > 0
        // Eases in and out, and keeps its speed when retargeted, so holding
        // a key flows through the deck rather than restarting each step.
        // Base pace at KDE's default animation speed; Theme.ms() scales it by
        // the global Animation speed setting (and 0 turns it off).
        SmoothedAnimation { duration: Theme.ms(420); velocity: -1; reversingMode: SmoothedAnimation.Eased }
    }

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
        return deck.itemAt(app.timeIndex)
    }
    function focusContent() {
        const card = frontCard()
        if (card)
            card.focusGrid()
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.stageTop }
            GradientStop { position: 1; color: Theme.stageBottom }
        }
    }

    Item {
        id: cardArea
        x: (root.width - root.cardWidth) / 2
        y: root.cardTop
        width: root.cardWidth
        height: root.height - root.cardTop - root.captionSpace
    }

    Repeater {
        id: deck
        model: app.snapshots

        delegate: Item {
            id: card
            required property int index
            required property var modelData

            // > 0: behind the front card; 0: front; < 0: flipped toward the viewer.
            readonly property real depth: root.position - index
            readonly property real behind: Math.max(0, depth)
            readonly property real ahead: Math.min(1, Math.max(0, -depth))
            readonly property bool isFront: index === app.timeIndex
            readonly property var content: root.contents[modelData.number]

            function focusGrid() { page.focusGrid() }

            visible: depth > -1 && depth < root.visibleBehind + 1
            x: cardArea.x
            width: cardArea.width
            height: cardArea.height
            y: cardArea.y - root.layerStep * Math.min(behind, root.visibleBehind + 1) + ahead * 70
            z: 1000 - depth * 10
            opacity: depth > root.visibleBehind ? root.visibleBehind + 1 - depth : 1 - ahead
            scale: 1 - 0.055 * Math.min(behind, root.visibleBehind + 1)
            transformOrigin: Item.Top

            // Behind: tilted back around the top edge, so each card's visible
            // strip stays put while its body recedes. Ahead: flipping down
            // toward the viewer around the bottom edge. Both angles are 0 at
            // the front, so switching pivots never jumps. Rotation around X
            // is drawn with perspective.
            transform: Rotation {
                origin.x: card.width / 2
                origin.y: card.ahead > 0 ? card.height : 0
                axis { x: 1; y: 0; z: 0 }
                angle: card.ahead > 0 ? -75 * card.ahead : -10 * Math.min(card.behind, 1)
            }

            FolderPage {
                id: page
                anchors.fill: parent
                enabled: card.isFront
                isFront: card.isFront && Math.abs(card.depth) < 0.5
                shadowStrength: 1 - Math.min(card.behind, 2) * 0.35
                faceOpacity: 1 - Math.min(card.behind * 1.6, 1)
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

            // Depth haze: cards further back recede into the stage colour.
            Rectangle {
                anchors.fill: parent
                radius: Theme.radius
                color: Theme.stageTop
                opacity: Math.min(card.behind, root.visibleBehind) * (Theme.dark ? 0.22 : 0.17)
                visible: opacity > 0
            }
        }
    }

    Row {
        anchors.horizontalCenter: cardArea.horizontalCenter
        y: cardArea.y + cardArea.height + 26
        spacing: 10

        Label {
            id: caption
            textFormat: Text.PlainText  // names are never markup
            text: app.caption
            color: Theme.text
            font.pointSize: Qt.application.font.pointSize * 1.6
            font.weight: Font.DemiBold
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Showing %1, %2").arg(app.caption).arg(app.captionDetail)
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            anchors.baseline: caption.baseline
            text: "·  " + app.captionDetail
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 1.1
        }
    }

    Connections {
        target: app
        function onTimeChanged() {
            root.keepFocus = !root.inTimeline(root.Window.activeFocusItem)
        }
        function onSnapshotsChanged() {
            // The timeline was replaced (startup): jump, don't fly through it.
            root.animate = false
            Qt.callLater(() => { root.animate = true })
        }
        function onContentChanged() {
            if (app.folderKey !== root.contentsKey) {
                root.contents = ({})
                root.recent = []
                root.contentsKey = app.folderKey
            }
            root.capture()
            if (root.keepFocus)
                Qt.callLater(root.focusContent)
        }
    }

    Component.onCompleted: {
        capture()
        Qt.callLater(() => { root.animate = true; root.focusContent() })
    }
}
