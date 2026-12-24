import QtQuick

Image {
    property string name
    property color ink: root.look.text
    property int size: 20
    width: size
    height: size
    sourceSize: Qt.size(size * root.ratio, size * root.ratio)
    source: name ? "image://river/icon/" + name + "/" + String(ink).replace("#", "") : ""
}
