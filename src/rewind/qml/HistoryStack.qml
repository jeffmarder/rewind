import QtQuick
import QtQuick.Controls

// The stage: a fixed stack of receding layers behind the active surface.
// Moving earlier, the current surface passes the viewer and the older one
// rises out of the stack; moving later, the reverse.
Item {
    id: root

    property int lastTime: app.timeIndex
    property string lastKey: app.folderKey
    property string mode: "fade"   // "back" (earlier), "forward" (later), "fade" (folder change)

    readonly property int layers: 3
    readonly property real layerStep: 16
    readonly property real cardWidth: Math.min(width - 112, 900)
    readonly property real cardTop: 40 + layers * layerStep
    readonly property real captionSpace: 84

    function focusContent() {
        if (stack.currentItem)
            stack.currentItem.focusGrid()
    }

    function rebuild(operation) {
        const props = {
            entries: app.entries,
            folderState: app.folderState,
            title: app.folderTitle,
            titleIcon: app.folderIcon,
            itemCountText: app.itemCountText,
            absentTitle: app.absentTitle,
            absentDetail: app.absentDetail,
            absentAction: app.absentAction,
            absentIcon: app.absentIcon,
            isNow: app.isNow
        }
        const hadFocus = stack.currentItem && stack.currentItem.activeFocus
        if (stack.depth === 0)
            stack.push(page, props, StackView.Immediate)
        else
            stack.replaceCurrentItem(page, props, operation)
        if (hadFocus || stack.depth === 1 && !Window.activeFocusItem)
            focusContent()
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
        model: root.layers
        delegate: Rectangle {
            required property int index
            readonly property int depth: root.layers - index    // farthest first
            width: cardArea.width * (1 - 0.055 * depth)
            height: cardArea.height
            x: cardArea.x + (cardArea.width - width) / 2
            y: cardArea.y - root.layerStep * depth
            radius: Theme.radius
            color: Theme.ghost(depth)
            border.color: Theme.ghostBorder(depth)
        }
    }

    StackView {
        id: stack
        x: cardArea.x
        y: cardArea.y
        width: cardArea.width
        height: cardArea.height

        replaceEnter: Transition {
            ParallelAnimation {
                NumberAnimation {
                    property: "opacity"; from: 0; to: 1
                    duration: Theme.ms(root.mode === "fade" ? 160 : 340); easing.type: Easing.OutCubic
                }
                NumberAnimation {
                    property: "scale"; to: 1
                    from: root.mode === "back" ? 0.94 : root.mode === "forward" ? 1.05 : 1
                    duration: Theme.ms(340); easing.type: Easing.OutCubic
                }
                NumberAnimation {
                    property: "y"; to: 0
                    from: root.mode === "back" ? -root.layerStep * 2 : root.mode === "forward" ? 22 : 0
                    duration: Theme.ms(340); easing.type: Easing.OutCubic
                }
            }
        }
        replaceExit: Transition {
            ParallelAnimation {
                NumberAnimation {
                    property: "opacity"; from: 1; to: 0
                    duration: Theme.ms(root.mode === "fade" ? 120 : 260); easing.type: Easing.InCubic
                }
                NumberAnimation {
                    property: "scale"; from: 1
                    to: root.mode === "back" ? 1.05 : root.mode === "forward" ? 0.94 : 1
                    duration: Theme.ms(260); easing.type: Easing.InCubic
                }
                NumberAnimation {
                    property: "y"; from: 0
                    to: root.mode === "back" ? 22 : root.mode === "forward" ? -root.layerStep * 2 : 0
                    duration: Theme.ms(260); easing.type: Easing.InCubic
                }
            }
        }
    }

    Component {
        id: page
        FolderPage {}
    }

    Row {
        anchors.horizontalCenter: cardArea.horizontalCenter
        y: cardArea.y + cardArea.height + 26
        spacing: 10

        Label {
            id: caption
            text: app.caption
            color: Theme.text
            font.pointSize: Qt.application.font.pointSize * 1.6
            font.weight: Font.DemiBold
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Showing %1, %2").arg(app.caption).arg(app.captionDetail)
        }
        Label {
            anchors.baseline: caption.baseline
            text: "·  " + app.captionDetail
            color: Theme.subtle
            font.pointSize: Qt.application.font.pointSize * 1.1
        }
    }

    Connections {
        target: app
        function onContentChanged() {
            if (app.folderKey !== root.lastKey || app.timeIndex === root.lastTime)
                root.mode = "fade"      // folder change, or a refresh such as hidden files
            else
                root.mode = app.timeIndex < root.lastTime ? "back" : "forward"
            root.lastKey = app.folderKey
            root.lastTime = app.timeIndex
            root.rebuild(Theme.motion > 0 ? StackView.ReplaceTransition : StackView.Immediate)
        }
    }

    Component.onCompleted: rebuild(StackView.Immediate)
}
