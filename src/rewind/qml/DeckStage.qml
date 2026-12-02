// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick
import QtQuick.Controls

// The stage: a deck with one card per point in time. Earlier cards stack
// behind the current one, smaller, higher and tilted back in perspective;
// later ones have flipped down out of view toward the viewer. Moving earlier
// flips the front card down and brings the next one forward; moving later
// flips a card back up into place.
//
// Every card's pose comes from one animated value, `position`, so scrubbing
// quickly flows through the deck instead of queueing separate animations.
// The folder deck (one card per snapshot) and the version deck (one card per
// version of a file) are both this stage with different cards; see DeckCard.
Item {
    id: root

    property alias model: deck.model
    property alias delegate: deck.delegate
    property int current: 0
    property string caption
    property string captionDetail

    readonly property real layerStep: 20          // vertical offset per card behind
    readonly property int visibleBehind: 3
    readonly property real cardWidth: Math.min(width - 112, 900)
    readonly property real cardTop: 40 + visibleBehind * layerStep
    readonly property real captionSpace: 84
    readonly property Item area: cardArea

    // Deck position in card indexes; follows `current` with easing.
    property bool animate: false
    property real position: current
    Behavior on position {
        enabled: root.animate && Theme.motion > 0
        // Eases in and out, and keeps its speed when retargeted, so holding
        // a key flows through the deck rather than restarting each step.
        // Base pace at KDE's default animation speed; Theme.ms() scales it by
        // the global Animation speed setting (and 0 turns it off).
        SmoothedAnimation { duration: Theme.ms(420); velocity: -1; reversingMode: SmoothedAnimation.Eased }
    }

    function itemAt(i) { return deck.itemAt(i) }

    // The cards were replaced: jump to the new position, don't fly through them.
    function jump() {
        animate = false
        Qt.callLater(() => { root.animate = true })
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

    Repeater { id: deck }

    Row {
        anchors.horizontalCenter: cardArea.horizontalCenter
        y: cardArea.y + cardArea.height + 26
        spacing: 10

        Label {
            id: caption
            textFormat: Text.PlainText  // names are never markup
            text: root.caption
            color: Theme.text
            font.pointSize: Qt.application.font.pointSize * 1.6
            font.weight: Font.DemiBold
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Showing %1, %2").arg(root.caption).arg(root.captionDetail)
        }
        Label {
            textFormat: Text.PlainText  // names are never markup
            anchors.baseline: caption.baseline
            visible: root.captionDetail !== ""
            text: "·  " + root.captionDetail
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 1.1
        }
    }

    Component.onCompleted: Qt.callLater(() => { root.animate = true })
}
