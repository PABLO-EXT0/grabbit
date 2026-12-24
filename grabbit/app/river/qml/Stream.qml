// One stream of the river, or the dry bed one would run in. world.js sets every number.
import QtQuick

ShaderEffect {
    property bool dotted: false
    property matrix4x4 turns
    property matrix4x4 phases
    property matrix4x4 bodies
    property matrix4x4 ends
    property matrix4x4 torn
    property matrix4x4 live
    property vector4d spring
    property vector4d neck
    property vector4d mouth
    property vector4d body
    property vector4d reach
    property vector4d motion
    property vector4d swell
    property vector4d banks
    property vector4d fine
    property vector4d finger
    property vector4d pull
    property vector4d ring0
    property vector4d ring1
    property vector4d ring2
    property color pencil
    property color tone0
    property color tone1
    property color tone2
    property color tone3

    width: 16 // the mesh ignores it: the shader puts every point in its place
    height: 16
    mesh: GridMesh { resolution: Qt.size(8 * 82 - 1, 1) }
    vertexShader: Qt.resolvedUrl("../shaders/water.vert.qsb")
    fragmentShader: Qt.resolvedUrl("../shaders/water.frag.qsb")
    onStatusChanged: if (status === ShaderEffect.Error) river.broken(log)
}
