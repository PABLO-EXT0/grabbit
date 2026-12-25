// A download at Now: its vessel, its words, the pebble on its stream and its loose end.
import QtQuick

Item {
    id: file
    property var it
    property var job
    property string role: ""
    property real w: 96
    property real h: 54
    property real lift: 0
    property real textX: 0
    property real room: 200
    property real rowH: 100
    property bool pebbleOn: false
    property real pebbleX
    property real pebbleY
    property bool looseOn: false
    property real looseX
    property real looseY
    property alias vessel: vessel
    readonly property bool running: job.status === "running"
    readonly property bool finished: job.status === "done"
    readonly property bool failed: job.status === "failed"
    readonly property bool beside: role === "held" || role === "mini"
    readonly property bool small: role === "tight"
    readonly property real u: root.unit
    readonly property string act: running || finished ? "Pause" : job.status === "queued" ? "Go first" : failed ? "Try again" : "Resume"
    readonly property string actIcon: running || finished ? "pause" : failed ? "again" : "play"

    visible: role !== "hide"

    function act_() {
        if (job.status === "queued") river.first(job.id); else river.toggle(job.id);
    }

    Rectangle { // the shadow of a file that is held up
        visible: file.lift > 0.02
        x: 7 * file.u * file.lift; y: 12 * file.u * file.lift; width: file.w; height: file.h
        radius: 12 * file.u; color: root.look.night ? "black" : root.look.text; opacity: 0.16 * file.lift
    }
    Vessel {
        id: vessel
        job: file.job
        large: file.role === "focus" || file.w * root.ratio > 400
        width: file.w * (1 + file.lift * 0.05); height: file.h * (1 + file.lift * 0.05)
        x: -file.w * file.lift * 0.025; y: -file.h * file.lift * 0.025
        opacity: file.role === "shelf" ? root.shelfShow : 1
    }
    Press {
        id: grip
        width: file.w; height: file.h; corner: 12
        says: file.job.title + ", look closer"
        scale: 1
        onClicked: root.closer(file.job.id)
        Keys.onUpPressed: root.stepFile(file.it, -1)
        Keys.onDownPressed: root.stepFile(file.it, 1)
        DragHandler {
            target: null
            enabled: file.role !== "focus" && file.role !== "off"
            dragThreshold: 7
            onActiveChanged: active ? root.liftFile(file.it, centroid.scenePosition) : root.dropFile(file.it)
            onCentroidChanged: if (active) root.carryFile(file.it, centroid.scenePosition)
        }
        TapHandler { acceptedButtons: Qt.RightButton; onTapped: point => river.menu(file.job.id) }
    }

    Item {
        id: words
        x: file.textX
        width: file.room
        height: file.beside ? file.h : implicit.height
        visible: !["focus", "hide", "off", ""].includes(file.role)
        opacity: file.role === "shelf" ? root.shelfShow : 1
        Column { id: implicit; visible: false }

        // running, with room for everything
        Column {
            visible: file.role === "run" || file.small
            y: file.small ? -3 : -2 * file.u
            width: parent.width
            Label {
                width: parent.width; text: file.job.title; wrapMode: Text.Wrap; maximumLineCount: file.small && file.rowH < 96 ? 1 : 2; elide: Text.ElideRight
                font { weight: Font.DemiBold; pixelSize: file.small ? 14.5 : Math.max(14.5, 17.5 * file.u); letterSpacing: -0.2 }
                lineHeight: 1.0
            }
            Item { width: 1; height: file.small ? 1 : 5 * file.u }
            Row {
                spacing: file.small ? 8 : 12 * file.u
                Row {
                    id: share
                    visible: file.job.share !== null
                    width: file.small ? 62 * Math.max(1, file.u) : 71 * file.u
                    Repeater { // each figure in a slot of its own, so that nothing jitters
                        model: file.job.percent.split("")
                        Label {
                            required property string modelData
                            text: modelData; horizontalAlignment: Text.AlignHCenter; width: pct.advanceWidth("0") * (modelData === "1" ? 0.86 : 0.98)
                            font { weight: Font.Bold; pixelSize: file.small ? 27 : 37 * file.u } lineHeight: 0.9
                        }
                    }
                    FontMetrics { id: pct; font { family: root.look.font; weight: Font.Bold; pixelSize: file.small ? 27 : 37 * file.u } }
                    Label { text: "%"; anchors.baseline: parent.children[0] ? undefined : undefined; y: (file.small ? 27 : 37 * file.u) * 0.42; font { weight: Font.Bold; pixelSize: file.small ? 15 : 20.7 * file.u } }
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    Label { text: file.job.speedText; font.pixelSize: file.small ? 13 : Math.max(13, 14.5 * file.u) }
                    Label { text: file.job.leftText; font.pixelSize: file.small ? 13 : Math.max(13, 14.5 * file.u); visible: text }
                    Label { text: file.job.swarm || ""; font.pixelSize: file.small ? 13 : Math.max(13, 14.5 * file.u); visible: text }
                }
                Pill { visible: file.small && !file.finished && file.room > 190; implicitHeight: 32; icon: file.actIcon; says: file.act + ", " + file.job.title; onClicked: file.act_() }
                Round { visible: file.small && file.room > 230; implicitHeight: 32; implicitWidth: 32; size: 18; icon: "more"; says: "Look closer at " + file.job.title; onClicked: root.closer(file.job.id) }
            }
            Item { width: 1; height: 8 * file.u; visible: !file.small }
            Row {
                visible: !file.small && !file.finished
                spacing: 4
                Pill { text: file.act; icon: file.actIcon; says: file.act + ", " + file.job.title; onClicked: file.act_() }
                Round { icon: "more"; says: "Look closer at " + file.job.title; onClicked: root.closer(file.job.id) }
            }
        }

        // paused or failed, or one of the others while one is looked at closely
        Item {
            visible: file.beside
            anchors.fill: parent
            Column {
                anchors { left: parent.left; right: doIt.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                Label {
                    width: parent.width; text: file.job.title; wrapMode: Text.Wrap; elide: Text.ElideRight
                    maximumLineCount: file.role === "mini" || (root.compact ? file.rowH < 66 : file.failed && file.rowH < 100 * file.u) ? 1 : 2
                    font { weight: Font.DemiBold; pixelSize: Math.max(14, 16 * file.u); letterSpacing: -0.15 }
                }
                Label {
                    width: parent.width; text: file.job.why; wrapMode: Text.Wrap; elide: Text.ElideRight; maximumLineCount: file.role === "mini" || root.compact ? 1 : 2
                    color: file.failed ? root.look.bad : root.look.text
                    font { pixelSize: Math.max(13, 14.5 * file.u); weight: file.failed ? Font.DemiBold : Font.Medium }
                }
            }
            Pill {
                id: doIt
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                visible: !file.finished
                text: file.room < 250 ? "" : file.act; icon: file.actIcon; says: file.act + ", " + file.job.title
                implicitHeight: file.role === "mini" || root.compact ? 32 : 38
                onClicked: file.act_()
            }
        }

        // waiting on the bank
        Column {
            visible: file.role === "shelf"
            width: parent.width
            Label {
                width: parent.width; text: file.job.title; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                font { weight: Font.DemiBold; pixelSize: Math.max(13.5, 15 * file.u); letterSpacing: -0.15 }
            }
            Label { width: parent.width; elide: Text.ElideRight; text: file.job.why; color: root.look.soft; font.pixelSize: Math.max(13, 13.5 * file.u) }
            TextLink { visible: file.job.status === "queued" && !file.job.rests; text: "Go first"; says: "Go first, " + file.job.title; font.pixelSize: Math.max(13, 14 * file.u); onClicked: file.act_() }
        }
    }

    Item { // how wide the stream may run
        id: pebble
        visible: file.pebbleOn && !root.sheetOpen
        x: file.pebbleX - file.x - 22; y: file.pebbleY - file.y - 22; width: 44; height: 44
        activeFocusOnTab: visible
        Accessible.role: Accessible.Slider
        Accessible.name: "Speed limit for " + file.job.title + ", " + (file.job.cap ? file.job.capText : "none")
        Keys.onPressed: event => {
            const d = { [Qt.Key_Up]: 1, [Qt.Key_Right]: 1, [Qt.Key_Down]: -1, [Qt.Key_Left]: -1 }[event.key];
            if (d) { event.accepted = true; root.share(file.it, d); }
        }
        Rectangle {
            anchors.centerIn: parent; width: 28 * Math.max(0.86, file.u); height: width; radius: width / 2; color: root.look.text
            scale: drag.active ? 1.35 : over.hovered ? 1.2 : 1
            Behavior on scale { enabled: root.motion; NumberAnimation { duration: 240; easing.type: Easing.OutBack; easing.overshoot: 3 } }
            Icon { anchors.centerIn: parent; name: "updown"; size: 18; ink: root.look.bg }
            border { width: pebble.activeFocus && root.keys ? 3 : 0; color: root.look.bg }
        }
        Rectangle {
            visible: cap.text; anchors.centerIn: cap; width: cap.width + 18; height: cap.height + 8; radius: height / 2; color: root.look.text
        }
        Label {
            id: cap
            text: drag.active || over.hovered || file.job.cap ? root.capText(file.it) : ""
            anchors { top: parent.bottom; topMargin: 2; horizontalCenter: parent.horizontalCenter }
            color: root.look.bg; font { pixelSize: 13; weight: Font.DemiBold }
        }
        HoverHandler { id: over; cursorShape: Qt.SizeVerCursor }
        DragHandler {
            id: drag
            target: null; dragThreshold: 2; xAxis.enabled: false
            onActiveChanged: active ? root.grabPebble(file.it) : root.letPebble(file.it)
            onCentroidChanged: if (active) root.pullPebble(file.it, centroid.scenePosition)
        }
        TapHandler { onDoubleTapped: river.cap(file.job.id, 0) }
    }
    Item { // the end of a stream that was cut
        visible: file.looseOn && !root.sheetOpen
        x: file.looseX - file.x - 24; y: file.looseY - file.y - 24; width: 48; height: 48
        activeFocusOnTab: visible
        Accessible.role: Accessible.Button
        Accessible.name: "Join it up again: " + file.job.title
        Accessible.onPressAction: river.toggle(file.job.id)
        Keys.onReturnPressed: river.toggle(file.job.id)
        Keys.onSpacePressed: river.toggle(file.job.id)
        Rectangle {
            anchors.centerIn: parent; width: 28; height: 28; radius: 14; color: root.look.bg; border { width: 4; color: root.look.text }
            scale: end.active ? 1.4 : hang.hovered || (parent.activeFocus && root.keys) ? 1.3 : 1
            Behavior on scale { enabled: root.motion; NumberAnimation { duration: 240; easing.type: Easing.OutBack; easing.overshoot: 3 } }
        }
        HoverHandler { id: hang; cursorShape: Qt.OpenHandCursor }
        TapHandler { onTapped: river.toggle(file.job.id) }
        DragHandler {
            id: end
            target: null; dragThreshold: 3
            onActiveChanged: active ? root.takeEnd(file.it) : root.letEnd(file.it)
            onCentroidChanged: if (active) root.moveEnd(file.it, centroid.scenePosition)
        }
    }
}
