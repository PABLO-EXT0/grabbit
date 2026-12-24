// Small notes that can be answered.
import QtQuick

Item {
    id: notes
    property string text: ""
    property string act: ""
    property string key: ""
    property var then: null

    function say(what, answer, about, fn) { text = what; act = answer; key = about; then = fn || null; note.shown = true; stay.restart(); }

    anchors { bottom: parent.bottom; bottomMargin: root.compact ? 34 : root.place === 1 ? 146 * root.unit : 18 * root.unit; horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: root.place === 1 && !root.compact ? -0.106 * root.width : 0 }
    width: note.width
    height: note.height
    z: 30
    Timer { id: stay; interval: 6000; onTriggered: if (over.hovered) restart(); else note.shown = false }
    Rectangle {
        id: note
        property bool shown: false
        width: Math.min(root.width - 24, words.implicitWidth + (notes.act ? answer.width + 50 : 36)); height: 44; radius: 22
        color: root.look.text
        opacity: shown ? 1 : 0
        visible: opacity > 0
        y: shown ? 0 : 20
        Behavior on opacity { enabled: root.motion; NumberAnimation { duration: 200 } }
        Behavior on y { enabled: root.motion; NumberAnimation { duration: 320; easing.type: Easing.OutBack } }
        HoverHandler { id: over }
        Accessible.role: Accessible.AlertMessage
        Accessible.name: notes.text
        Label { id: words; x: 18; width: Math.min(implicitWidth, note.width - (notes.act ? answer.width + 50 : 36)); anchors.verticalCenter: parent.verticalCenter; text: notes.text; color: root.look.bg; elide: Text.ElideRight; font.weight: Font.DemiBold }
        TextLink { id: answer; visible: notes.act; anchors { right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter } text: notes.act; ink: root.look.bg; onClicked: { note.shown = false; if (notes.then) notes.then(); else river.answer(notes.key); } }
    }
}
