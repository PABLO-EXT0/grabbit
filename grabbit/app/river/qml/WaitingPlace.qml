// Waiting, upstream: everything that waits as a list, and as drops lined up at their springs.
import QtQuick
import Grabbit 1.0

Item {
    id: place
    readonly property var line: river.line
    readonly property real side: root.compact ? 14 : 40 * root.unit
    readonly property real headY: river.top + (root.compact ? 6 : 16)
    readonly property real rowH: root.compact ? 52 : Math.round(47 * Math.max(root.unit, 0.94))
    readonly property real listW: root.compact ? width - 2 * side : Math.min(690 * root.unit, width - 560 * root.unit)
    property int held: 0 // the download in the hand
    property int from: -1
    property int to: -1
    property int marked: 0
    enabled: root.place === 0

    function arrive() { settle.restart(); }
    function step(dt) { }
    function lay() { if (!root.compact && width > 10) drops.lay(line, JSON.stringify(root.springsAt(root.at.spanLeft)), root.unit, side + listW + 24); }
    Timer { id: settle; interval: 30; onTriggered: place.lay() }
    onVisibleChanged: if (visible) settle.restart()
    Connections { target: place.line; function onCounted() { if (place.visible) settle.restart(); } }
    Connections { target: root; function onAtChanged() { if (place.visible) settle.restart(); } }

    Drops {
        id: drops
        anchors.fill: parent
        visible: !root.compact
        HoverHandler {
            id: over
            onPointChanged: { const hit = drops.near(point.position.x, point.position.y); tag.hit = hit ? JSON.parse(hit) : null; }
            onHoveredChanged: if (!hovered) tag.hit = null
        }
        TapHandler { onTapped: if (tag.hit) { const row = place.line.rowOf(tag.hit.id); if (row >= 0) { list.positionViewAtIndex(row, ListView.Center); place.marked = tag.hit.id; fade.restart(); } } }
        Timer { id: fade; interval: 1600; onTriggered: place.marked = 0 }
    }
    Rectangle { // round the drop under the pointer
        visible: !!tag.hit; readonly property real r: tag.hit ? Math.max(tag.hit.r, 5) + 5 : 0
        x: tag.hit ? tag.hit.x - r : 0; y: tag.hit ? tag.hit.y - r : 0; width: 2 * r; height: width; radius: r; color: "transparent"; border { width: 3; color: root.look.text }
    }
    Rectangle {
        id: tag
        property var hit: null
        visible: !!hit && list.width > 0
        width: Math.min(360, words.implicitWidth + 24); height: 32; radius: 16; color: root.look.text; z: 3
        x: hit ? Math.max(8, Math.min(place.width - width - 8, hit.x - width / 2)) : 0; y: hit ? hit.y - Math.max(hit.r, 6) - 44 : 0
        Label { id: words; x: 12; width: parent.width - 24; anchors.verticalCenter: parent.verticalCenter; text: tag.hit ? tag.hit.text : ""; color: root.look.bg; elide: Text.ElideRight; font.pixelSize: 14 }
    }

    Row {
        id: head
        x: place.side; y: place.headY; height: 34; spacing: 12
        Label { anchors.verticalCenter: parent.verticalCenter; text: place.line.summary; font { weight: Font.Bold; pixelSize: root.compact ? 17 : 20 } }
        Label { anchors.verticalCenter: parent.verticalCenter; visible: text && !root.compact; text: place.line.total; color: root.look.soft; font.pixelSize: 17 }
        TextLink { anchors.verticalCenter: parent.verticalCenter; visible: place.line.waiting > 1 && place.width > 430; text: "Remove all"; onClicked: river.clearWaiting() }
        TextLink { anchors.verticalCenter: parent.verticalCenter; visible: place.line.waiting > 1 && place.width > 520; text: "Shuffle"; onClicked: river.shuffle() }
    }
    Item {
        id: finder
        x: place.side + place.listW - width; y: place.headY; width: Math.min(210, place.width * 0.38); height: 34
        Icon { id: lens; name: "search"; size: 19; anchors.verticalCenter: parent.verticalCenter }
        TextInput {
            id: find
            objectName: "waitingSearch"
            anchors { left: lens.right; leftMargin: 9; right: parent.right; verticalCenter: parent.verticalCenter }
            clip: true; color: root.look.text; selectionColor: root.look.text; selectedTextColor: root.look.bg; activeFocusOnTab: true
            font { family: root.look.font; weight: Font.Medium; pixelSize: 15 }
            Accessible.role: Accessible.EditableText; Accessible.name: "Search what is waiting"
            onTextChanged: { river.line.find(text); list.keep = 0; }
            Keys.onEscapePressed: if (text) clear(); else root.forceActiveFocus()
            Keys.onDownPressed: list.forceActiveFocus()
            Label { visible: !find.text; text: "Search"; color: root.look.soft }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor; z: -1; onClicked: find.forceActiveFocus() }
        Rectangle { y: parent.height; width: parent.width; height: find.activeFocus ? 3 : 2; color: root.look.text }
    }

    ListView {
        id: list
        objectName: "waitingList"
        x: place.side - 8; y: place.headY + 46; width: place.listW + 16; height: place.height - y - 6
        model: place.line
        clip: true; reuseItems: true; cacheBuffer: 200
        boundsBehavior: Flickable.StopAtBounds
        interactive: !place.held
        // How far down it is, counted from the first row: Qt moves originY as rows above come and go.
        readonly property real down: contentY - originY
        readonly property real most: Math.max(0, count * place.rowH - height)
        function goDown(to) { contentY = originY + Math.max(0, Math.min(most, to)); }
        property real keep: -1 // where it was before a new order, until it is back there
        property bool atStart: true
        function putBack() { forceLayout(); goDown(keep); keep = -1; }
        Connections {
            target: place.line
            // a new order: the same place in the list, whatever now stands there. The list
            // takes the new rows in after this, so it is put back a moment later.
            function onModelAboutToBeReset() { if (list.keep < 0) list.keep = list.down; }
            function onModelReset() { Qt.callLater(list.putBack); }
            // one put in above the first row still shows to whoever is at the top
            function onRowsAboutToBeInserted() { list.atStart = list.down < 1; }
            function onRowsInserted() { if (list.atStart) list.positionViewAtBeginning(); }
        }
        delegate: Item {
            id: row
            required property int index
            required property int job
            required property string title
            required property string sub
            required property bool bad
            required property string amount
            required property string act
            required property string number
            required property bool queued
            required property color tone
            required property bool rests
            readonly property bool mine: place.held === job
            readonly property bool narrow: root.compact
            // the others make room for the one in the hand
            readonly property real aside: !place.held || mine || !queued ? 0 : index > place.from && index <= place.to ? -place.rowH : index < place.from && index >= place.to ? place.rowH : 0
            width: list.width - 12; height: place.rowH; z: mine ? 3 : 0
            Accessible.role: Accessible.ListItem; Accessible.name: title + ", " + sub

            Item {
                width: parent.width; height: parent.height
                y: row.mine ? grip.dy : row.aside
                Behavior on y { enabled: root.motion && place.held && !row.mine; NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
                Rectangle { anchors { fill: parent; topMargin: 2; bottomMargin: 2 } radius: 14; color: root.look.text; opacity: row.mine ? 0.12 : hovering.hovered || place.marked === row.job ? 0.07 : 0 }
                Rectangle { anchors { fill: parent; topMargin: 2; bottomMargin: 2 } visible: row.mine; radius: 14; color: root.look.bg; z: -1 }
                HoverHandler { id: hovering }
                Item { // take it by its drop to move it
                    id: grip
                    property real dy: 0
                    width: 40; height: parent.height; activeFocusOnTab: row.queued
                    Accessible.role: Accessible.Button; Accessible.name: "Move " + row.title + " up or down the line"
                    Rectangle { anchors.centerIn: parent; width: 14; height: 14; radius: 7; color: row.queued ? row.tone : "transparent"; border { width: row.queued ? 0 : 3; color: row.tone } }
                    Rectangle { anchors.centerIn: parent; width: 26; height: 26; radius: 13; color: "transparent"; visible: grip.activeFocus && root.keys; border { width: 3; color: root.ring } }
                    HoverHandler { enabled: row.queued; cursorShape: Qt.OpenHandCursor }
                    Keys.onPressed: event => {
                        const d = event.key === Qt.Key_Up ? -1 : event.key === Qt.Key_Down ? 1 : 0; if (!d || !row.queued) return;
                        event.accepted = true; river.move(row.job, Math.max(0, +row.number - 1 + d));
                    }
                    DragHandler {
                        id: drag
                        target: null; enabled: row.queued && !find.text; xAxis.enabled: false; dragThreshold: 4
                        onActiveChanged: {
                            if (active) { place.from = place.to = row.index; place.held = row.job; return; }
                            const to = place.to - place.from; place.held = 0; grip.dy = 0; if (to) river.move(row.job, +row.number - 1 + to);
                        }
                        onTranslationChanged: {
                            if (!active) return; const first = place.line.stopped; grip.dy = Math.max((first - row.index) * place.rowH, Math.min((place.line.count - 1 - row.index) * place.rowH, translation.y));
                            place.to = Math.max(first, Math.min(place.line.count - 1, row.index + Math.round(grip.dy / place.rowH)));
                        }
                    }
                }
                Label { x: 38; width: 34; visible: !row.narrow; anchors.verticalCenter: parent.verticalCenter; text: row.number; color: root.look.soft; font.pixelSize: 14 }
                Item {
                    id: names
                    anchors { left: parent.left; leftMargin: row.narrow ? 40 : 78; right: amount.left; rightMargin: 12; top: parent.top; bottom: parent.bottom }
                    Label { id: t; width: row.narrow ? parent.width : Math.min(implicitWidth, parent.width * (row.sub.length > 24 ? 0.55 : 0.75)); y: row.narrow ? 6 : (parent.height - height) / 2; text: row.title; elide: Text.ElideRight; maximumLineCount: 1; font { weight: Font.DemiBold; pixelSize: 15 } }
                    Label { x: row.narrow ? 0 : t.width + 12; width: parent.width - x; y: row.narrow ? 26 : (parent.height - height) / 2; text: row.sub; elide: Text.ElideRight; maximumLineCount: 1; color: row.bad ? root.look.bad : root.look.soft; font.pixelSize: 14 }
                    TapHandler { onTapped: { root.go(1); root.openCloser(row.job); } }
                    TapHandler { acceptedButtons: Qt.RightButton; onTapped: river.menu(row.job) }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
                Label { id: amount; anchors { right: doit.left; rightMargin: row.narrow ? 4 : 16; verticalCenter: parent.verticalCenter } text: place.width < 480 ? "" : row.amount; font.pixelSize: 14 }
                TextLink {
                    id: doit
                    anchors { right: bin.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
                    visible: !row.rests; text: row.act; says: row.act + ", " + row.title; font.pixelSize: 14
                    onClicked: if (row.queued) river.first(row.job); else river.toggle(row.job)
                }
                Round { id: bin; anchors { right: parent.right; verticalCenter: parent.verticalCenter } icon: "close"; size: 16; implicitWidth: 32; implicitHeight: 32; says: "Remove " + row.title; onClicked: river.remove(row.job) }
            }
        }
        Keys.onPressed: event => {
            const page = { [Qt.Key_PageDown]: 0.9, [Qt.Key_PageUp]: -0.9, [Qt.Key_Down]: 0.1, [Qt.Key_Up]: -0.1, [Qt.Key_Home]: -1e7, [Qt.Key_End]: 1e7 }[event.key]; if (page === undefined) return;
            event.accepted = true; list.goDown(list.down + page * list.height);
        }
    }
    MouseArea { // where in the line: there as long as the list can scroll, and to be taken and dragged
        id: bar
        objectName: "waitingBar"
        x: list.x + list.width - width; y: list.y; width: 14; height: list.height
        visible: list.most > 0; hoverEnabled: true; preventStealing: true; cursorShape: Qt.ArrowCursor
        readonly property real travel: height - thumb.height
        property real grab: 0
        function follow(at) { list.cancelFlick(); list.goDown((at - grab) / Math.max(1, travel) * list.most); }
        onPressed: mouse => { grab = mouse.y >= thumb.y && mouse.y <= thumb.y + thumb.height ? mouse.y - thumb.y : thumb.height / 2; follow(mouse.y); }
        onPositionChanged: mouse => { if (pressed) follow(mouse.y); }
        Rectangle { x: 4; width: 6; height: parent.height; radius: 3; color: root.look.text; opacity: 0.1 }
        Rectangle {
            id: thumb
            objectName: "waitingThumb"
            x: 4; width: 6; radius: 3; color: root.look.text; opacity: bar.pressed || bar.containsMouse ? 0.85 : 0.45
            height: Math.min(bar.height, Math.max(44, bar.height * bar.height / Math.max(1, list.count * place.rowH)))
            y: bar.travel * Math.max(0, Math.min(1, list.down / Math.max(1, list.most)))
        }
    }
    Label {
        visible: place.line.count === 0
        x: place.side; y: place.headY + 66; width: place.listW; wrapMode: Text.Wrap
        text: find.text ? "Nothing here is called that." : "Nothing is waiting. Paste a link and it starts."
        font { weight: Font.Bold; pixelSize: root.compact ? 18 : 24 }
    }
}
