// Anything that can be pressed: with the mouse, Space, Enter or a screen reader.
import QtQuick

Item {
    id: press
    property string says: ""
    property real corner: height / 2
    property alias hovered: area.containsMouse
    property bool down: area.pressed
    signal clicked()

    activeFocusOnTab: enabled && visible
    Accessible.role: Accessible.Button
    Accessible.name: says
    Accessible.onPressAction: clicked()
    Keys.onPressed: event => {
        if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(event.key)) { event.accepted = true; press.clicked(); }
    }
    scale: down ? 0.94 : 1
    Behavior on scale { enabled: root.motion; NumberAnimation { duration: 160; easing.type: Easing.OutBack; easing.overshoot: 3 } }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: press.clicked()
    }
    Rectangle { // the keyboard's ring
        anchors { fill: parent; margins: -5 }
        visible: press.activeFocus && root.keys
        color: "transparent"
        radius: press.corner + 5
        border { width: 3; color: root.ring }
    }
}
