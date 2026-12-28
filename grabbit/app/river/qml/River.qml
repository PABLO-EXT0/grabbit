// The Now page as a living river, with Waiting upstream. Python (river/bridge.py) hands over what
// is true; world.js moves the water; the hands are here.
import QtQuick
import Grabbit 1.0
import "world.js" as World

Rectangle {
    id: root

    required property var river // the bridge to Python
    readonly property var look: river.look
    readonly property real ratio: river.ratio
    readonly property bool gpu: river.gpu
    readonly property bool motion: river.motion
    readonly property bool embedded: river.embedded
    readonly property real pixel: 1 / (ratio * sharpness)
    property real sharpness: 1 // of the water, lower on a slow graphics card
    property var world: ({ run: [], held: [], shelf: [], sites: [], breaks: {}, left: {}, online: true })
    property real unit: 1
    property var at: World.size() // where things stand; new whenever they are laid out again
    property bool compact: false
    readonly property var flow: World.reach // world.js, for the other files
    property real camera: 0
    property int place: 1 // 0 Waiting, 1 Now
    property bool keys: false // the keyboard was used last: show where it is
    property bool sheetOpen: addSheet.open
    readonly property color ring: look.text
    readonly property real shelfShow: Math.max(0, Math.min(1, 1 + camera / (0.45 * (width || 1))))
    property real closerHeight: closerPanel.height
    readonly property bool awake: river.awake && motion

    color: look.bg
    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: "Now"

    function sheet(i) { return sheets.itemAt(i).paper; }
    property alias bedLayer: beds
    property alias filesLayer: files
    property alias springsLayer: springs

    // --- what Python says

    Connections {
        target: river
        function onStateChanged() { root.read(); }
        function onLookChanged() { World.relook(root.look.night); root.nudge(); }
        function onAwakeChanged() { root.nudge(); }
        function onPlaceAsked(place) { root.go(place); }
        function onCloserAsked(id) { root.openCloser(id); }
        function onNoteAsked(text, act, key) { notes.say(text, act, key); }
        function onFoundChanged() { const f = JSON.parse(river.found); if (f.links) { addSheet.found = f; if (!addSheet.open) addSheet.show(); } else addSheet.hide(); }
        function onPourAsked(site, id) { addSheet.pour(site, id); }
        function onHidden() { root.letGoOfAll(); }
    }
    function read() {
        const next = JSON.parse(river.state);
        if (!next.run) return; // nothing has been told yet
        world = next;
        World.take(next);
        nudge();
    }
    // when no frames run (hidden, still water), one step shows what is new
    function nudge() { if (!opened && width >= 10 && world.waiting !== undefined) { opened = true; rest(); } if (!frames.running) settle.restart(); idleFor = 0; }
    property bool opened: false // the first picture is whole from the start
    function rest() { if (width >= 10) World.still(); if (!gpu) still.draw(World.drawing()); }
    Timer { id: settle; interval: 0; onTriggered: if (!frames.running) root.rest() }

    function measure() {
        if (width < 10 || height < 10) return;
        World.measure(width, height, river.top);
        unit = World.size().s; compact = World.size().compact; at = World.size();
        nudge();
    }
    onWidthChanged: measure()
    onHeightChanged: measure()
    Connections { target: river; function onTopChanged() { root.measure(); } }
    onMotionChanged: { World.setMotion(motion && gpu); nudge(); }
    onGpuChanged: { World.setMotion(motion && gpu); World.undress(); if (gpu) sharpness = 1; slow = 0.016; quick = 0; tuned = World.now(); nudge(); }
    Component.onCompleted: { World.setMotion(motion && gpu); World.relook(look.night); measure(); read(); }

    // --- one frame, only while somebody looks and something moves

    property real idleFor: 0
    property real slow: 0
    FrameAnimation {
        id: frames
        running: root.awake && root.gpu && root.idleFor < 0.4
        onTriggered: {
            const dt = Math.min(0.05, frameTime);
            World.frame(dt);
            root.idleFor = World.resting() ? root.idleFor + dt : 0;
            root.pace_(frameTime);
        }
    }
    Timer { // without a graphics card: a new drawing now and then, sooner while a hand is at work
        property int beat: 0
        readonly property bool busy: root.idleFor < 0.6
        interval: busy ? 40 : 600; repeat: true
        running: root.awake && !root.gpu && (busy || root.world.run.length > 0 && root.world.online)
        onTriggered: {
            World.frame(interval / 1000); if (busy) root.idleFor += interval / 1000;
            if (!busy || ++beat % 4 === 0) still.draw(World.drawing());
        }
    }
    // A graphics card that cannot keep up gets fewer pixels to fill, then fewer frames. Once it
    // keeps up again it gets the pixels back. A single long stop counts for no more than a slow
    // frame: it is a busy moment or a sleeping screen, and says nothing about the card.
    function pace_(t) {
        if (!river.judged) { slow = 0.016; quick = 0; return; }
        const step = Math.min(t, 0.05);
        slow = slow * 0.96 + step * 0.04;
        quick = slow < 0.035 ? quick + step : 0;
        if (slow > 0.04 && World.now() - tuned > 2 && World.now() > 1.5) {
            // too soon after the last step up: wait longer before trying that again
            patience = World.now() - raised < 30 ? Math.min(300, patience * 2) : 10;
            tuned = World.now(); slow = 0.016; quick = 0;
            if (sharpness > 0.5) sharpness -= 0.25; else river.tooSlow();
        } else if (sharpness < 1 && quick > patience) {
            sharpness += 0.25; tuned = raised = World.now(); quick = 0;
        }
    }
    property real tuned: 0
    property real quick: 0 // seconds of smooth running in a row
    property real patience: 10 // how many of them a step up takes
    property real raised: -1000

    // --- the water

    Item {
        id: water
        anchors.fill: parent
        visible: root.gpu
        Repeater {
            id: sheets
            model: root.gpu ? 8 : 0
            Item {
                required property int index
                readonly property alias paper: paper
                readonly property alias pressed: pressed
                Item { id: paper; width: root.width; height: root.height }
                ShaderEffectSource {
                    id: pressed
                    readonly property bool used: paper.children.length > 0
                    sourceItem: paper; hideSource: true; live: used; visible: false
                    width: root.width; height: root.height; smooth: true
                    textureSize: used ? Qt.size(Math.ceil(root.width / root.pixel), Math.ceil(root.height / root.pixel)) : Qt.size(4, 4)
                }
            }
        }
        Loader {
            anchors.fill: parent
            active: root.gpu && sheets.count === 8
            sourceComponent: ShaderEffect {
                function of(i) { return sheets.itemAt(i).pressed; }
                property var sheet0: of(0)
                property var sheet1: of(1)
                property var sheet2: of(2)
                property var sheet3: of(3)
                property var sheet4: of(4)
                property var sheet5: of(5)
                property var sheet6: of(6)
                property var sheet7: of(7)
                property vector4d showA: Qt.vector4d(sheet0.used ? 1 : 0, sheet1.used ? 1 : 0, sheet2.used ? 1 : 0, sheet3.used ? 1 : 0)
                property vector4d showB: Qt.vector4d(sheet4.used ? 1 : 0, sheet5.used ? 1 : 0, sheet6.used ? 1 : 0, sheet7.used ? 1 : 0)
                property real night: root.look.night ? 1 : 0
                property color ground: root.look.bg
                blending: false
                vertexShader: Qt.resolvedUrl("../shaders/print.vert.qsb")
                fragmentShader: Qt.resolvedUrl("../shaders/print.frag.qsb")
                onStatusChanged: if (status === ShaderEffect.Error) river.broken(log)
            }
        }
    }
    StillWater { id: still; anchors.fill: parent; visible: !root.gpu; night: root.look.night; ground: root.look.bg; lead: root.look.text }

    // --- the hands

    HoverHandler {
        id: hand
        property point last: Qt.point(-1, -1)
        onPointChanged: { const p = point.position; if (p.x === last.x && p.y === last.y) return; last = Qt.point(p.x, p.y); const t = root.childAt(p.x, p.y); World.feel(p.x + root.camera, p.y, hovered && !root.sheetOpen && root.place === 1 ? 1 : 0); root.wake(); }
        onHoveredChanged: if (!hovered) { last = Qt.point(-1, -1); World.away(); root.wake(); }
    }
    function wake() { idleFor = 0; }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Left) { root.go(root.place - 1); event.accepted = true; }
        else if (event.key === Qt.Key_Right) { root.go(root.place + 1); event.accepted = true; }
        else if (event.key === Qt.Key_Escape && root.world.closer) { root.leaveCloser(); event.accepted = true; }
        else if (event.key === Qt.Key_Slash) { river.toLink(); event.accepted = true; }
    }

    MouseArea { // open ground: cut across a stream, stroke the water, or travel
        id: ground
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        property point from
        property point last
        property string mode: ""
        property bool wet: false
        property real cam0: 0
        property var speeds: []
        onPressed: mouse => {
            root.keys = false; root.forceActiveFocus(); wake();
            from = last = Qt.point(mouse.x, mouse.y); mode = ""; cam0 = root.camera; speeds = []; wet = World.onWater(mouse.x + root.camera, mouse.y);
            World.ringAt(mouse.x + root.camera, mouse.y, wet ? 9 : 5);
        }
        onPositionChanged: mouse => {
            const dx = mouse.x - from.x, dy = mouse.y - from.y; wake();
            if (!mode) { if (Math.hypot(dx, dy) < 7) return; mode = Math.abs(dx) > Math.abs(dy) * 1.15 ? "travel" : root.place === 1 && !wet ? "cut" : "stroke"; }
            if (mode === "travel") { World.drift(cam0 - dx); speeds.push([Date.now(), mouse.x]); if (speeds.length > 6) speeds.shift(); }
            else if (mode === "cut") {
                knife.add(mouse.x, mouse.y);
                const hit = World.crossing(last.x + root.camera, last.y, mouse.x + root.camera, mouse.y);
                if (hit) { World.cutAt(hit); river.toggle(hit.id); notes.say("Paused " + hit.title, "Resume", "cut" + hit.id, () => river.toggle(hit.id)); }
            }
            last = Qt.point(mouse.x, mouse.y);
        }
        onReleased: { if (mode === "travel") { const a = speeds[0], b = speeds[speeds.length - 1]; root.settleAt(cam0, a && b && b[0] > a[0] ? (b[1] - a[1]) / (b[0] - a[0]) * 1000 : 0); } else if (!mode && root.world.closer) root.leaveCloser(); mode = ""; }
        onCanceled: { if (mode === "travel") root.settleAt(cam0, 0); mode = ""; }
        onWheel: wheel => { if (Math.abs(wheel.angleDelta.x) > Math.abs(wheel.angleDelta.y) && Math.abs(wheel.angleDelta.x) > 60) root.go(root.place + (wheel.angleDelta.x < 0 ? 1 : -1)); else wheel.accepted = false; }
    }

    // --- what stands on the ground

    Item {
        id: scenery
        anchors.fill: parent
        Item { id: beds; anchors.fill: parent }

        Item {
            id: course
            x: -root.camera; width: root.width; height: root.height
            visible: root.camera > -root.width && root.camera < root.width

            // The adjacent Waiting table already contains every file. Keep the
            // stream animation and speed controls, without overlapping duplicate cards.
            Item { id: files; anchors.fill: parent; visible: !root.embedded }

            Stone { id: stoneTop; upper: true }
            Stone { id: stoneLow; upper: false }

            Item { // the speed, the one big piece of type
                id: speedText
                height: at.numeral * 0.74; width: number.width
                Accessible.role: Accessible.StaticText
                Accessible.name: "Speed " + root.world.number + " " + root.world.numberUnit
                Row {
                    id: number
                    y: -(big.ascent - big.capitalHeight_)
                    Repeater {
                        model: (root.world.number || "0").split("")
                        Label {
                            required property string modelData
                            text: modelData; horizontalAlignment: Text.AlignHCenter
                            width: font.pixelSize * (modelData === "." ? 0.24 : 0.515)
                            font { weight: Font.Bold; pixelSize: speedText.height / 0.74 }
                        }
                    }
                }
                FontMetrics { id: big; readonly property real capitalHeight_: speedText.height * 0.945; font { family: root.look.font; weight: Font.Bold; pixelSize: Math.max(10, speedText.height / 0.74) } }
                Rectangle {
                    x: number.width + 0.022 * speedText.height / 0.74; y: -6 * root.unit; width: unitName.width + 10 * root.unit; height: unitName.height + 4; radius: 8; color: root.look.bg
                    Label { id: unitName; anchors.centerIn: parent; text: root.world.numberUnit || ""; font { weight: Font.DemiBold; pixelSize: root.compact ? 17 : 27 * root.unit } }
                }
            }

            Column { // full, half, quiet
                id: pace
                width: at.stoneL + at.stoneR
                spacing: 4
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 2
                    Repeater {
                        model: [["full", "Full"], ["half", "Half"], ["quiet", "Quiet"]]
                        Press {
                            required property var modelData
                            readonly property bool on: root.world.pace === modelData[0]
                            says: modelData[1] + " speed" + (on ? ", chosen" : "")
                            implicitWidth: name.implicitWidth + (root.compact ? 18 : 28); implicitHeight: root.compact ? 30 : 36
                            onClicked: river.pace(modelData[0])
                            Rectangle { anchors.fill: parent; radius: height / 2; color: parent.on ? root.look.text : root.look.bg; opacity: parent.on ? 1 : 0.7 }
                            Label { id: name; anchors.centerIn: parent; text: parent.modelData[1]; color: parent.on ? root.look.bg : root.look.text; font { weight: Font.DemiBold; pixelSize: root.compact ? 14 : 15.5 } }
                        }
                    }
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    readonly property string said: stoneTop.said || root.world.limitText || ""
                    visible: said; text: said; horizontalAlignment: Text.AlignHCenter; width: Math.min(implicitWidth, parent.width + 40 * root.unit); wrapMode: Text.Wrap
                    font { weight: Font.DemiBold; pixelSize: root.compact ? 13 : 14.5 }
                    Rectangle { z: -1; anchors { fill: parent; margins: -4 } color: root.look.bg; opacity: 0.8; radius: 6 }
                }
            }

            Item { id: springs; anchors.fill: parent }

            Row { // the waiting ones
                id: shelfHead
                x: at.bankX; y: at.bankY - (root.compact ? 26 : 34 * root.unit)
                spacing: 12
                visible: !root.embedded && root.world.waiting > 0 && !(root.compact && root.world.closer && root.height < 480)
                opacity: root.shelfShow
                Label { text: root.world.waitingText || ""; font { weight: Font.Bold; pixelSize: root.compact ? 15 : 18 * root.unit } }
                TextLink { text: "See all"; says: "See everything that waits"; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: root.compact ? 14 : Math.max(14, 15 * root.unit); onClicked: root.go(0) }
            }
            TextLink { // the ones there is no room for
                visible: !root.embedded && at.moreHeld + at.moreRun > 0 && !root.world.closer
                text: [at.moreRun ? at.moreRun + " more running" : "", at.moreHeld ? at.moreHeld + " more stopped" : ""].filter(t => t).join(", ")
                x: at.colX; y: Math.min(at.below, root.height - 30)
                onClicked: at.moreRun ? river.openList() : root.go(0)
            }
            Label {
                id: blank
                visible: !!root.world.nothing
                x: root.compact ? root.width * 0.5 : at.colX; y: root.compact ? root.height * 0.24 : root.height * 0.2
                width: root.compact ? root.width * 0.46 : 330 * root.unit; wrapMode: Text.Wrap
                text: root.world.nothing || ""
                font { weight: Font.Bold; pixelSize: root.compact ? 19 : 30 * root.unit; letterSpacing: -0.6 * root.unit }
                lineHeight: 1.02
            }
            Closer { id: closerPanel; visible: !root.embedded && opacity > 0 }
        }

        Repeater { // the knife's trail: a slit that closes at once
            id: knife
            property int next: 0
            property point was
            property real at: 0
            function add(x, y) {
                const now = Date.now(); if (now - at > 120) { was = Qt.point(x, y); at = now; return; }
                const bit = itemAt(next++ % 20), dx = x - was.x, dy = y - was.y; bit.lay(was.x, was.y, Math.hypot(dx, dy), Math.atan2(dy, dx) * 180 / Math.PI); was = Qt.point(x, y); at = now;
            }
            model: 20
            Rectangle {
                id: bit
                function lay(px, py, l, a) { x = px; y = py - height / 2; width = l + 3; rotation = a; fade.restart(); }
                height: 5; radius: 2.5; opacity: 0; transformOrigin: Item.Left; color: root.look.text
                border { width: 1; color: root.look.bg }
                NumberAnimation on opacity { id: fade; running: false; from: 1; to: 0; duration: 210 }
            }
        }
    }

    WaitingPlace {
        id: waiting
        x: -root.camera - at.spanLeft
        width: root.width; height: root.height
        visible: root.camera < -2
    }

    AddSheet { id: addSheet }
    Notes { id: notes }

    // --- what world.js calls back

    function arranged() { sizes++; at = World.size(); river.shown(World.shown()); }
    property int sizes: 0
    function told(dt) { if (waiting.visible) waiting.step(dt); const a = World.along(); if (a !== alongWas) { alongWas = a; river.travelled(a); } }
    property real alongWas: -1
    function landed() { river.landed(); }

    // --- moving about

    function go(to) {
        to = Math.max(0, Math.min(2, to));
        if (embedded && to === 0) to = 1;
        if (to !== place && addSheet.open) river.forget();
        if (to === 2) { World.travel(1); river.openLibrary(); return; }
        place = to; World.travel(to); river.place = to; wake(); nudge();
        if (to === 0) waiting.arrive();
    }
    function settleAt(from, v) { go(World.settle(from, v, place)); }
    function letGoOfAll() { World.away(); World.dropAll(); }

    function closer(id) { if (world.closer && world.closer.id === id) leaveCloser(); else openCloser(id); }
    function openCloser(id) { if (place !== 1) go(1); if (addSheet.open) river.forget(); World.focusOn(id); river.closer(id); closerPanel.arrive(); wake(); }
    function leaveCloser() { World.focusOn(0); river.closer(0); wake(); }

    // --- files in the hand

    function liftFile(it, p) { World.lift(it, p.x + camera, p.y); wake(); }
    function carryFile(it, p) { World.carry(it, p.x + camera, p.y); wake(); }
    function dropFile(it) { const t = World.drop(it); if (t.kind === "first") river.first(it.job.id); else if (t.kind === "place") river.move(it.job.id, t.place); wake(); }
    function stepFile(it, d) { if (it.job.status === "running") World.stepRun(it, d); else if (it.job.status === "queued") river.move(it.job.id, Math.max(0, World.shelfPlace(it) + d)); wake(); nudge(); }

    // --- a stream in the hand: how wide it may run is that download's own speed limit

    function grabPebble(it) { World.grab(it); wake(); }
    function pullPebble(it, p) { const v = World.pullTo(it, p.y); it.wanted = v; river.cap(it.job.id, v); wake(); sizes++; }
    function letPebble(it) { river.cap(it.job.id, it.wanted || 0); it.wanted = undefined; World.ungrab(it); sizes++; }
    function capText(it) { sizes; if (!it) return ""; const v = it.wanted !== undefined ? it.wanted : it.job.cap; return v ? "max " + river.speedText(v) : it.wanted !== undefined ? "no limit" : ""; }
    function share(it, d) { const now = it.job.cap || it.job.speed; if (d > 0 && !it.job.cap) return; const v = Math.max(65536, now * (d > 0 ? 1.4 : 1 / 1.4)); river.cap(it.job.id, d > 0 && v > world.best ? 0 : v); World.plunk(it); wake(); }

    function shareOf(id, d) { const it = World.item(id); if (it) share(it, d); }
    function springsAt(shift) { return World.springsAt(shift); }
    function closerGrew() { if (world.closer) World.again(); wake(); nudge(); }

    function takeEnd(it) { World.takeEnd(it); wake(); }
    function moveEnd(it, p) { World.moveEnd(it, p.x + camera, p.y); wake(); }
    function letEnd(it) { if (World.letEnd(it)) river.toggle(it.job.id); wake(); }

    Component { id: streamView; Stream {} }
    Component { id: fileView; FileItem {} }
    Component { id: springView; Spring {} }
}
