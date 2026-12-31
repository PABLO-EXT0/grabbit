// One button of the waiting list's toolbar. Dim and still while it has nothing to act on.
import QtQuick

Press {
    id: act
    property string text
    says: text
    implicitHeight: 30
    implicitWidth: label.implicitWidth + 24
    opacity: enabled ? 1 : 0.34
    Behavior on opacity { enabled: root.motion; NumberAnimation { duration: 160 } }
    Rectangle {
        anchors.fill: parent; radius: height / 2
        color: act.hovered && act.enabled ? Qt.alpha(root.look.text, 0.14) : "transparent"
        border { width: 1; color: Qt.alpha(root.look.text, 0.28) }
    }
    Label { id: label; anchors.centerIn: parent; text: act.text; font.pixelSize: 13 }
}
