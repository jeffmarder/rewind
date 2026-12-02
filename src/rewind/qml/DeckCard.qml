// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick

// One card of a DeckStage, posed from the stage's position. The card's face
// goes inside as children; `faceOpacity` and `shadowStrength` tell it how far
// back it sits.
Item {
    id: card

    required property int index
    property Item stack

    // > 0: behind the front card; 0: front; < 0: flipped toward the viewer.
    readonly property real depth: stack.position - index
    readonly property real behind: Math.max(0, depth)
    readonly property real ahead: Math.min(1, Math.max(0, -depth))
    readonly property bool isFront: index === stack.current
    readonly property bool settled: isFront && Math.abs(depth) < 0.5
    readonly property real faceOpacity: 1 - Math.min(behind * 1.6, 1)
    readonly property real shadowStrength: 1 - Math.min(behind, 2) * 0.35

    default property alias face: faceItem.data

    visible: depth > -1 && depth < stack.visibleBehind + 1
    x: stack.area.x
    width: stack.area.width
    height: stack.area.height
    y: stack.area.y - stack.layerStep * Math.min(behind, stack.visibleBehind + 1) + ahead * 70
    z: 1000 - depth * 10
    opacity: depth > stack.visibleBehind ? stack.visibleBehind + 1 - depth : 1 - ahead
    scale: 1 - 0.055 * Math.min(behind, stack.visibleBehind + 1)
    transformOrigin: Item.Top

    // Behind: tilted back around the top edge, so each card's visible strip
    // stays put while its body recedes. Ahead: flipping down toward the
    // viewer around the bottom edge. Both angles are 0 at the front, so
    // switching pivots never jumps. Rotation around X is drawn with perspective.
    transform: Rotation {
        origin.x: card.width / 2
        origin.y: card.ahead > 0 ? card.height : 0
        axis { x: 1; y: 0; z: 0 }
        angle: card.ahead > 0 ? -75 * card.ahead : -10 * Math.min(card.behind, 1)
    }

    Item {
        id: faceItem
        anchors.fill: parent
    }

    // Depth haze: cards further back recede into the stage colour.
    Rectangle {
        anchors.fill: parent
        radius: Theme.radius
        color: Theme.stageTop
        opacity: Math.min(card.behind, card.stack.visibleBehind) * (Theme.dark ? 0.22 : 0.17)
        visible: opacity > 0
    }
}
