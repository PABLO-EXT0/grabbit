// A closer look at one download: under its picture, everything there is to know and to do.
import QtQuick

Item {
    id: closer
    readonly property var job: root.world.closer
    property var last: null // while it leaves, what it said
    readonly property var it: job || last || ({ id: 0, title: "", percent: "", stateText: "", rows: [], status: "", why: "", capText: "" })
    readonly property bool shown: !!job
    readonly property real gap: root.compact ? 5 : 8 * root.unit
    readonly property string act: ({ running: "Pause", queued: "Pause", failed: "Try again" })[it.status] || "Resume"

    onJobChanged: if (job) last = job
    function arrive() { }

    x: root.at.closeX
    y: root.at.closeY
    width: root.at.closeW
    height: body.height
    onHeightChanged: root.closerGrew()
    opacity: shown ? 1 : 0
    visible: opacity > 0
    Behavior on opacity { enabled: root.motion; NumberAnimation { duration: 180 } }
    Accessible.role: Accessible.Pane
    Accessible.name: "A closer look at " + it.title

    MouseArea { anchors.fill: parent } // reading it does not put it away

    Column {
        id: body
        width: parent.width
        spacing: closer.gap
        Item {
            width: parent.width; height: Math.max(name.height, 38)
            Label {
                id: name
                width: parent.width - 48
                anchors.verticalCenter: parent.verticalCenter
                text: closer.it.title; wrapMode: Text.Wrap; maximumLineCount: root.compact ? 1 : 2; elide: Text.ElideRight
                font { weight: Font.Bold; pixelSize: root.compact ? 17 : 24 * root.unit; letterSpacing: -0.4 }
                lineHeight: 1.02
            }
            Round { anchors.right: parent.right; icon: "close"; says: "Back to all downloads"; onClicked: root.leaveCloser() }
        }
        Row {
            spacing: 12
            Label { id: big; visible: closer.it.percent; text: closer.it.percent + "%"; font { weight: Font.Bold; pixelSize: root.compact ? 19 : 26 * root.unit } }
            Label {
                anchors.baseline: big.visible ? big.baseline : undefined
                width: Math.min(implicitWidth, closer.width - (big.visible ? big.width + 12 : 0)); elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.Wrap
                text: closer.it.stateText; color: closer.it.status === "failed" ? root.look.bad : root.look.text
                font { weight: Font.DemiBold; pixelSize: root.compact ? 14 : Math.max(14, 17 * root.unit) }
            }
        }
        Label {
            width: parent.width; text: closer.it.hint || ""; visible: text; wrapMode: Text.Wrap
            font { weight: Font.DemiBold; pixelSize: root.compact ? 13 : 14.5 }
        }
        Flow {
            width: parent.width; spacing: 0
            Repeater {
                model: closer.it.rows
                Item {
                    required property var modelData
                    readonly property bool wide: modelData[0] === "File" || modelData[0] === "Address"
                    width: wide || root.compact ? closer.width : closer.width / 2; height: value.height + 3
                    visible: !root.compact || !["Site", "File", "Address"].includes(modelData[0])
                    Label { id: key; width: 66; text: parent.modelData[0]; color: root.look.soft; font.pixelSize: 14 }
                    Label { id: value; x: 70; width: parent.width - 78; text: parent.modelData[1]; elide: Text.ElideMiddle; font.pixelSize: 14 }
                }
            }
        }
        Flow {
            width: parent.width; spacing: 6
            Pill { text: closer.act; icon: closer.act === "Pause" ? "pause" : closer.act === "Resume" ? "play" : "again"; implicitHeight: root.compact ? 32 : 38; onClicked: river.toggle(closer.it.id) }
            Pill { visible: closer.it.canFirst || false; plain: true; text: "Go first"; implicitHeight: root.compact ? 32 : 38; onClicked: river.first(closer.it.id) }
            Pill { plain: true; text: "Remove"; implicitHeight: root.compact ? 32 : 38; onClicked: river.remove(closer.it.id) }
            Round { icon: "dots"; says: "Everything else you can do with it"; implicitHeight: root.compact ? 32 : 38; onClicked: river.menu(closer.it.id) }
            Row {
                visible: !!closer.it.canLimit && closer.it.status === "running"
                height: root.compact ? 32 : 38
                Round { icon: "minus"; size: 18; says: "Slower, for this one"; implicitHeight: parent.height; onClicked: root.shareOf(closer.it.id, -1) }
                Label { anchors.verticalCenter: parent.verticalCenter; text: closer.it.capText || "No limit"; font { weight: Font.DemiBold; pixelSize: 14 } }
                Round { icon: "plus"; size: 18; says: "Faster, for this one"; enabled: !!closer.it.cap; opacity: enabled ? 1 : 0.35; implicitHeight: parent.height; onClicked: root.shareOf(closer.it.id, 1) }
            }
        }
    }
}
