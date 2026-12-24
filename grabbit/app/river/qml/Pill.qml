import QtQuick

Press {
    id: pill
    property string text
    property string icon: ""
    property bool plain: false
    property color ink: root.look.text
    property color paper: root.look.bg
    readonly property bool filled: !plain || hovered

    says: text
    implicitHeight: 38
    implicitWidth: text ? row.width + (icon ? 28 : 32) : implicitHeight
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: pill.filled ? pill.ink : "transparent"
        border { width: 2; color: pill.ink }
    }
    Row {
        id: row
        anchors.verticalCenter: parent.verticalCenter
        x: pill.text ? (pill.icon ? 12 : 16) : (parent.width - width) / 2
        spacing: 8
        Icon { visible: pill.icon; name: pill.icon; size: 17; ink: pill.filled ? pill.paper : pill.ink; anchors.verticalCenter: parent.verticalCenter }
        Label { visible: pill.text; text: pill.text; font.weight: Font.DemiBold; color: pill.filled ? pill.paper : pill.ink; anchors.verticalCenter: parent.verticalCenter }
    }
}
