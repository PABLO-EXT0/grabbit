// A bank of the narrows: a stone the water has worn. Push the two together to hold the river back.
import QtQuick

Item {
    id: stone
    property bool upper: true
    property string said: ""
    readonly property var size: { root.sizes; root.unit; root.width; root.height; return root.at; }

    width: size.stoneL + size.stoneR
    height: size.stoneT
    activeFocusOnTab: upper
    Accessible.ignored: !upper
    Accessible.role: Accessible.Slider
    Accessible.name: "Speed limit, " + (root.world.limitText || "none")

    Image {
        anchors { fill: parent; margins: -6 }
        sourceSize: Qt.size(width * root.ratio, height * root.ratio)
        source: "image://river/stone/" + (stone.upper ? "top" : "low") + "/" + String(root.look.text).replace("#", "") + "/" + stone.size.stoneL.toFixed(1) + "/" + stone.size.stoneR.toFixed(1) + "/" + root.unit.toFixed(3)
    }
    Icon {
        name: stone.upper ? "squeezeDown" : "squeezeUp"; ink: root.look.bg; size: Math.min(34 * root.unit, stone.height * 0.62)
        x: stone.size.stoneL - width / 2
        y: (stone.height - height) / 2 + (over.hovered ? (stone.upper ? 4 : -4) : 0)
        Behavior on y { enabled: root.motion; NumberAnimation { duration: 260; easing.type: Easing.OutBack; easing.overshoot: 3 } }
    }
    Rectangle { visible: stone.activeFocus && root.keys; anchors { fill: parent; margins: -8 } radius: 22; color: "transparent"; border { width: 3; color: root.ring } }

    HoverHandler { id: over; cursorShape: Qt.SizeVerCursor }
    MouseArea {
        anchors.fill: parent
        property real from
        property real y0
        property bool moved: false
        preventStealing: true
        cursorShape: Qt.SizeVerCursor
        onPressed: mouse => { root.keys = false; stone.forceActiveFocus(); y0 = mapToItem(root, mouse.x, mouse.y).y; from = root.flow.holdBanks(true); moved = false; root.wake(); }
        onPositionChanged: mouse => {
            const dy = mapToItem(root, mouse.x, mouse.y).y - y0; if (!moved && Math.abs(dy) < 2) return; moved = true;
            const to = root.flow.setGap(from + dy / (stone.upper ? -0.62 : 0.38)); stoneTop.said = to.limit ? "No faster than " + river.speedText(to.limit) : "No limit"; river.limit(to.limit, to.pace, false); root.wake();
        }
        onReleased: { root.flow.holdBanks(false); if (moved) river.limitDone(); else root.flow.knock(); stoneTop.said = ""; root.wake(); }
        onCanceled: { root.flow.holdBanks(false); river.limitDone(); stoneTop.said = ""; }
        onDoubleClicked: river.pace("full")
    }
    Keys.onPressed: event => {
        const now = root.world.limit || root.world.full, up = [Qt.Key_Up, Qt.Key_Right].includes(event.key), down = [Qt.Key_Down, Qt.Key_Left].includes(event.key);
        if (up || down) { const to = now * (up ? 1.25 : 0.8); if (to >= root.world.full) river.pace("full"); else river.limit(Math.max(65536, to), "", true); }
        else if (event.key === Qt.Key_Home) river.pace("quiet"); else if (event.key === Qt.Key_End) river.pace("full"); else return;
        event.accepted = true;
    }
}
