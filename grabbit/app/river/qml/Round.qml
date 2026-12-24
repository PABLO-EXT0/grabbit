import QtQuick

Press {
    id: button
    property string icon
    property color ink: root.look.text
    property color paper: root.look.bg
    property int size: 21
    implicitWidth: 38
    implicitHeight: 38
    Rectangle { anchors.fill: parent; radius: width / 2; color: button.ink; visible: button.hovered }
    Icon { anchors.centerIn: parent; name: button.icon; size: button.size; ink: button.hovered ? button.paper : button.ink }
}
