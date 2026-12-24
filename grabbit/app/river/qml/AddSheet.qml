// What the links in the field are: a pool of the site's ink, with the qualities as drops.
import QtQuick

Item {
    id: sheet
    property var found: ({ links: 0, qualities: [], title: "", sub: "", why: "", site: "" })
    property bool open: false
    property real grown: 0
    property real clock: 0
    readonly property color ink: found.pool || root.look.text
    readonly property color on: found.on || root.look.bg
    readonly property real wide: Math.min(root.compact ? root.width - 16 : 740 * root.unit, root.width - 16)
    readonly property bool tightly: wide < 600 || root.height < 560
    readonly property real most: tightly ? 26 : 50 * Math.max(0.8, root.unit) // the biggest drop's radius
    readonly property real margin: 14

    function show() { open = true; grown = 1; }
    function hide() { open = false; grown = 0; }
    // the picked drop leaves the sheet and falls into its spring
    function pour(site, id) {
        let from = null;
        for (let i = 0; i < drops.count; i++) { const d = drops.itemAt(i); if (d && d.on) from = d; }
        const p = from ? from.mapToItem(root, from.width / 2, most) : Qt.point(x + 60, y + height - 40), r = from ? from.r : 20;
        root.flow.pour(id, { x: p.x - 48, y: p.y - 27, w: 96, h: 54 });
        if (!root.motion || !root.gpu) return;
        const to = root.flow.spring(site); fall.site = site; fall.color = (found.tones || ["", "", ink])[2]; fall.r = r; fallX.from = p.x; fallX.to = to[0]; fallUp.from = p.y; fallUp.to = p.y - 40; fallDown.from = p.y - 40; fallDown.to = to[1]; falling.restart();
    }

    x: root.compact ? 8 : Math.min(26 * root.unit, (root.width - wide) / 2)
    y: Math.min(river.top + 4, Math.max(river.top - 30, root.height - height - 10))
    width: wide
    height: content.height + 2 * content.y
    visible: grown > 0.01
    z: 20
    Behavior on grown { enabled: root.motion && root.gpu; SpringAnimation { spring: 3.4; damping: 0.32; epsilon: 0.004 } }
    onGrownChanged: root.wake()
    Accessible.role: Accessible.Dialog
    Accessible.name: "Found: " + found.title

    Loader {
        x: -sheet.margin; y: -sheet.margin; width: parent.width + 2 * sheet.margin; height: parent.height + 2 * sheet.margin
        sourceComponent: root.gpu ? alive : plain
    }
    Component {
        id: alive
        ShaderEffect {
            property real clock: root.flow.now() + sheet.grown * 0
            property real grown: sheet.grown
            property real px: root.pixel
            property vector4d size: Qt.vector4d(width, height, sheet.margin, root.motion ? 1 : 0)
            property vector4d from: Qt.vector4d(60, 6, 0, 0)
            property color ink: sheet.ink
            vertexShader: Qt.resolvedUrl("../shaders/plain.vert.qsb")
            fragmentShader: Qt.resolvedUrl("../shaders/blob.frag.qsb")
            onStatusChanged: if (status === ShaderEffect.Error) river.broken(log)
        }
    }
    Component { id: plain; Item { Rectangle { anchors { fill: parent; margins: sheet.margin } radius: 44; color: sheet.ink } } }
    MouseArea { anchors.fill: parent; enabled: sheet.open; hoverEnabled: true; onWheel: wheel => wheel.accepted = true }

    Column {
        id: content
        x: root.compact ? 22 : 38 * root.unit; y: root.compact ? 16 : 28 * root.unit
        width: parent.width - 2 * x
        spacing: sheet.tightly ? 8 : 16 * root.unit
        opacity: Math.max(0, Math.min(1, (sheet.grown - 0.55) / 0.4))
        enabled: sheet.open
        Row {
            width: parent.width; spacing: 18
            Image {
                id: film
                visible: !!sheet.found.picture && !sheet.tightly; width: visible ? 200 * root.unit : 0; height: width * 9 / 16
                source: sheet.found.picture || ""; fillMode: Image.PreserveAspectCrop; cache: false
            }
            Column {
                width: parent.width - 44 - (film.visible ? film.width + 18 : 0); spacing: 4
                Label { width: parent.width; text: sheet.found.title; color: sheet.on; wrapMode: Text.Wrap; maximumLineCount: sheet.tightly ? 1 : 2; elide: Text.ElideRight; font { weight: Font.Bold; pixelSize: sheet.tightly ? 19 : 28 * root.unit; letterSpacing: -0.5 } lineHeight: 1.02 }
                Label { width: parent.width; text: sheet.found.sub; visible: text; color: sheet.on; elide: Text.ElideRight; maximumLineCount: 1; font { weight: Font.DemiBold; pixelSize: 15 } }
                Label { width: parent.width; text: sheet.found.why; visible: text; color: sheet.on; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; font.pixelSize: 14 }
            }
        }
        Item {
            width: parent.width; height: 2 * sheet.most + 52; visible: sheet.found.qualities.length > 0
            Row {
                id: row
                Repeater {
                    id: drops
                    model: sheet.found.qualities
                    Press {
                        id: drop
                        required property var modelData
                        required property int index
                        readonly property bool on: sheet.found.chosen === modelData.value
                        readonly property real r: Math.max(5, sheet.most * modelData.share)
                        width: content.width / Math.max(1, sheet.found.qualities.length); height: 2 * sheet.most + 50; corner: 18
                        says: modelData.label + (modelData.amount ? ", " + modelData.amount : "") + (on ? ", chosen" : "")
                        Accessible.role: Accessible.RadioButton; Accessible.checked: on
                        onClicked: { river.pick(modelData.value); bounce.restart(); }
                        Keys.onLeftPressed: if (index > 0) { const d = drops.itemAt(index - 1); river.pick(d.modelData.value); d.forceActiveFocus(); }
                        Keys.onRightPressed: if (index + 1 < drops.count) { const d = drops.itemAt(index + 1); river.pick(d.modelData.value); d.forceActiveFocus(); }
                        Rectangle {
                            id: bead
                            property real squash: 0
                            width: 2 * drop.r; height: width; radius: drop.r; x: (drop.width - width) / 2; y: sheet.most - drop.r
                            color: drop.on ? sheet.on : drop.hovered ? Qt.tint(sheet.ink, Qt.alpha(sheet.on, 0.45)) : Qt.tint(sheet.ink, Qt.alpha(sheet.on, 0.28))
                            transform: Scale { origin { x: bead.width / 2; y: bead.height } xScale: 1 + bead.squash; yScale: 1 - bead.squash }
                            SequentialAnimation { id: bounce; NumberAnimation { target: bead; property: "squash"; to: root.motion ? 0.16 : 0; duration: 80 } NumberAnimation { target: bead; property: "squash"; to: 0; duration: 420; easing.type: Easing.OutElastic } }
                        }
                        Column {
                            y: 2 * sheet.most + 6; width: parent.width
                            Label { anchors.horizontalCenter: parent.horizontalCenter; text: drop.modelData.label; color: sheet.on; font { weight: Font.Bold; pixelSize: sheet.tightly ? 13.5 : 16; underline: drop.on } }
                            Label { anchors.horizontalCenter: parent.horizontalCenter; text: drop.modelData.amount || ""; color: sheet.on; font.pixelSize: 13 }
                        }
                    }
                }
            }
        }
        Flow {
            width: parent.width; spacing: 8
            Pill { text: sheet.found.label || "Download"; ink: sheet.on; paper: sheet.ink; implicitHeight: sheet.tightly ? 36 : 46; visible: sheet.found.links > 0; onClicked: river.take() }
            Pill { visible: sheet.found.links === 1; plain: true; text: sheet.found.isList ? "Choose from the playlist" : "List as a playlist"; ink: sheet.on; paper: sheet.ink; implicitHeight: sheet.tightly ? 36 : 46; onClicked: river.playlist() }
            Pill { visible: sheet.found.links > 0; plain: true; text: "More options"; ink: sheet.on; paper: sheet.ink; implicitHeight: sheet.tightly ? 36 : 46; onClicked: river.options() }
        }
    }
    Round { anchors { right: parent.right; top: parent.top; margins: root.compact ? 8 : 16 } icon: "close"; ink: sheet.on; paper: sheet.ink; says: "Not this one"; visible: sheet.open; opacity: content.opacity; onClicked: river.forget() }
    Keys.onEscapePressed: river.forget()

    Rectangle {
        id: fall
        property real r: 20
        property string site: ""
        parent: root; z: 25; width: 2 * r; height: width; radius: r; visible: falling.running
        property real cx; property real cy
        x: cx - r; y: cy - r
        ParallelAnimation {
            id: falling
            NumberAnimation { id: fallX; target: fall; property: "cx"; duration: 520 }
            SequentialAnimation { NumberAnimation { id: fallUp; target: fall; property: "cy"; duration: 130; easing.type: Easing.OutQuad } NumberAnimation { id: fallDown; target: fall; property: "cy"; duration: 390; easing.type: Easing.InQuad } }
            onFinished: { root.flow.splash(fall.site, 1); root.wake(); }
        }
    }
}
