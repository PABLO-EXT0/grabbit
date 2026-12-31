// A quiet switch in the waiting list's toolbar: one site, or one kind of download.
import QtQuick

Press {
    id: chip
    property string text
    property bool on: false
    property color tone: "transparent" // the site's own colour, shown as a drop
    says: text
    implicitHeight: 30
    implicitWidth: row.width + 24
    Accessible.checkable: true
    Accessible.checked: on
    Rectangle {
        anchors.fill: parent; radius: height / 2; color: root.look.text
        opacity: chip.on ? 1 : chip.hovered ? 0.14 : 0.07
        Behavior on opacity { enabled: root.motion; NumberAnimation { duration: 160 } }
    }
    Row {
        id: row
        x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 7
        Rectangle { visible: chip.tone.a > 0; width: 8; height: 8; radius: 4; color: chip.tone; anchors.verticalCenter: parent.verticalCenter }
        Label { text: chip.text; font.pixelSize: 13; color: chip.on ? root.look.bg : root.look.text }
    }
}
