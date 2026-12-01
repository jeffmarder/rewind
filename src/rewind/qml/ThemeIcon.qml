import QtQuick

// An icon from the desktop icon theme. `name` may list fallbacks: "a|b|c".
Image {
    property string name
    property int size: 32

    width: size
    height: size
    sourceSize: Qt.size(size * Screen.devicePixelRatio, size * Screen.devicePixelRatio)
    // The query part only busts the image cache when the scheme changes.
    source: name ? "image://theme/" + name + "?" + (Theme.dark ? "d" : "l") : ""
    fillMode: Image.PreserveAspectFit
    smooth: true
}
