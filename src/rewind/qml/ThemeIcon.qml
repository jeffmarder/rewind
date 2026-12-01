// SPDX-FileCopyrightText: 2026 Jeff Marder
// SPDX-License-Identifier: GPL-3.0-or-later

import QtQuick

// An icon from the desktop icon theme. `name` may list fallbacks: "a|b|c".
//
// The wrapper fixes the implicit size at `size` logical pixels. A bare Image
// takes its implicit size from the loaded pixmap, which is in physical pixels
// on scaled displays, so layouts would draw it several times too large.
Item {
    id: root

    property string name
    property int size: 32

    implicitWidth: size
    implicitHeight: size

    Image {
        anchors.fill: parent
        sourceSize: Qt.size(root.size * Screen.devicePixelRatio, root.size * Screen.devicePixelRatio)
        // The query part only busts the image cache when the scheme changes.
        source: root.name ? "image://theme/" + root.name + "?" + (Theme.dark ? "d" : "l") : ""
        fillMode: Image.PreserveAspectFit
        smooth: true
    }
}
