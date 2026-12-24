// Where a site's streams spring up: a disc of its ink with its name.
import QtQuick

Item {
    id: spring
    property string site
    property int ink: 0
    property real r: 0
    property real clock: 0
    property bool aside: false
    property bool beat: false
    property real rest: 0 // seconds until the site may be asked again
    readonly property var tones: river.tones[ink]
    readonly property real most: 30 // the longest break its ring can show whole

    Loader {
        anchors.centerIn: parent
        width: 2 * (spring.r + 14 * root.unit)
        height: width
        sourceComponent: root.gpu ? alive : plain
    }
    Component {
        id: alive
        ShaderEffect {
            property real clock: spring.clock
            property real beat: spring.beat && root.motion ? 1 : 0
            property real rest: Math.min(1, spring.rest / spring.most)
            property real radius: spring.r
            property real extent: width / 2
            property real unit: root.unit
            property real px: root.pixel
            property color full: spring.tones[root.world.online ? 2 : 1]
            property color pale: spring.tones[0]
            property color dark: root.look.text
            vertexShader: Qt.resolvedUrl("../shaders/plain.vert.qsb")
            fragmentShader: Qt.resolvedUrl("../shaders/disc.frag.qsb")
        }
    }
    Component {
        id: plain
        Item {
            Rectangle {
                anchors.centerIn: parent; width: 2 * spring.r; height: width; radius: width / 2
                color: spring.tones[spring.rest > 0 ? 0 : 2]; border { width: spring.rest > 0 ? 5 : 0; color: spring.tones[2] }
            }
        }
    }
    Label {
        readonly property string whole: spring.site + (spring.rest > 0 ? "\nback in " + Math.ceil(spring.rest) + " s" : "")
        text: whole
        horizontalAlignment: spring.aside ? Text.AlignLeft : Text.AlignHCenter
        width: Math.min(implicitWidth, spring.aside ? 130 * root.unit : root.compact ? 2 * spring.x - 4 : 2 * spring.x - 12)
        elide: Text.ElideRight
        font { weight: Font.DemiBold; pixelSize: root.compact ? 12 : Math.max(13, 15.5 * root.unit) }
        x: spring.aside ? spring.r + 9 * root.unit : -width / 2
        y: spring.aside ? -height / 2 : spring.r + (spring.rest > 0 ? 15 : 6) * root.unit
        opacity: Math.min(1, spring.r / 6)
        Rectangle { z: -1; anchors { fill: parent; margins: -2 } color: root.look.bg; opacity: 0.72; radius: 5 }
    }
}
