import QtQuick

Press {
    id: link
    property alias text: label.text
    property alias font: label.font
    property color ink: root.look.text
    says: text
    corner: 6
    implicitWidth: label.implicitWidth
    implicitHeight: Math.max(24, label.implicitHeight + 6)
    Label { id: label; anchors.verticalCenter: parent.verticalCenter; font.weight: Font.DemiBold; color: link.ink }
    Rectangle { x: 0; width: label.width; height: 2; y: label.y + label.height - 1; color: link.ink; opacity: link.hovered ? 0.45 : 1 }
}
