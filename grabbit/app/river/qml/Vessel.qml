// A file's picture, filling with colour from below.
import QtQuick

Item {
    id: vessel
    property var job
    property real clock: 0
    property real level: 0
    property real flow: 0
    property real split: 0
    property vector4d splash
    property bool large: false
    readonly property var tones: river.tones[job ? job.ink : 0]

    function table(list, tail) {
        const v = [];
        for (let i = 0; i < 16; i++) v.push(i < list.length ? list[i] : tail);
        return Qt.matrix4x4(...v);
    }

    Image {
        id: picture
        anchors.fill: parent
        source: vessel.job && vessel.job.picture ? "image://river/" + (vessel.large ? "large/" : "small/") + vessel.job.picture : ""
        visible: false
        smooth: true
        mipmap: true
        cache: false
        retainWhileLoading: true
    }
    Loader {
        anchors.fill: parent
        sourceComponent: root.gpu ? water : plain
    }
    Component {
        id: water
        ShaderEffect {
            property real clock: vessel.clock
            property real level: vessel.level
            property real flow: vessel.flow
            property real split: vessel.split
            property real columns: vessel.job && vessel.job.columns ? vessel.job.columns.length : 0
            property real night: root.look.night ? 1 : 0
            property real px: root.pixel
            property vector4d size: Qt.vector4d(width, height, root.unit, picture.status === Image.Ready ? 1 : 0)
            property vector4d splash: vessel.splash
            property matrix4x4 froms: vessel.table(vessel.job && vessel.job.columns ? vessel.job.columns.map(c => c[0]) : [], 2)
            property matrix4x4 fills: vessel.table(vessel.job && vessel.job.columns ? vessel.job.columns.map(c => c[1]) : [], 0)
            property color ground: root.look.bg
            property color tone0: vessel.tones[0]
            property color tone1: vessel.tones[1]
            property color tone2: vessel.tones[2]
            property var picture: picture
            vertexShader: Qt.resolvedUrl("../shaders/plain.vert.qsb")
            fragmentShader: Qt.resolvedUrl("../shaders/vessel.frag.qsb")
        }
    }
    Component {
        id: plain // without a graphics card: the same, with a level surface
        Item {
            Rectangle { anchors.fill: parent; color: vessel.tones[0] }
            Image { anchors.fill: parent; source: picture.source; cache: false; opacity: 0.3 }
            Item {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: Math.round(parent.height * Math.min(1, vessel.level))
                clip: true
                Image { width: vessel.width; height: vessel.height; anchors.bottom: parent.bottom; source: picture.source; cache: false }
                Rectangle { width: parent.width; height: 3; color: vessel.tones[2]; visible: vessel.level < 0.996 }
            }
        }
    }
}
