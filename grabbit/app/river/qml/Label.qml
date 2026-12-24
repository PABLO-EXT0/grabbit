import QtQuick

Text {
    color: root.look.text
    font.family: root.look.font
    font.weight: Font.Medium
    font.pixelSize: 15
    textFormat: Text.PlainText
    renderType: font.pixelSize < 40 ? Text.NativeRendering : Text.CurveRendering
}
