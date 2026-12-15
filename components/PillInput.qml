import QtQuick
import qs.services

MouseArea {
    id: root
    required property string shortcut
    signal tapped(real localX, real localY)
    acceptedButtons: Qt.LeftButton
    cursorShape: Qt.PointingHandCursor
    pressAndHoldInterval: 440
    property point start
    property string initialShortcut
    property bool consumed: false
    readonly property bool canAct: initialShortcut !== "" && initialShortcut === shortcut
        && !IslandState.menuOpen && !Session.secure && !Session.isLocked()
    readonly property real trackPull: pressed && canAct && shortcut === "media" && !consumed ? pullAt(mouseX,mouseY) : 0

    function pullAt(x: real, y: real): real {
        const end = mapToItem(null, x, y);
        const dx = end.x - start.x, dy = end.y - start.y;
        if (Math.abs(dx) < 1.5 * Math.abs(dy)) return 0;
        if (dx < 0 ? !Media.canGoNext : !Media.canGoPrevious) return 0;
        return Math.max(-1, Math.min(1, dx / 20));
    }

    onPressed: mouse => {
        // The pill can grow under a stationary pointer while a track changes.
        start = mapToItem(null, mouse.x, mouse.y);
        initialShortcut = shortcut;
        consumed = false;
    }
    onPressAndHold: mouse => {
        if (!canAct || Math.abs(trackPull) > .5) { mouse.accepted = false; return; }
        consumed = true;
        if (shortcut === "clock") IslandState.toggleDock();
        else if (shortcut === "sound") IslandState.openMenu("sound");
        else if (shortcut === "media") Media.togglePlaying();
    }
    onReleased: mouse => {
        if (consumed || initialShortcut !== "media") return;
        const end = mapToItem(null, mouse.x, mouse.y);
        if (Math.max(Math.abs(end.x-start.x), Math.abs(end.y-start.y)) < 20) return;
        consumed = true;
        if (!canAct) return;
        const pull = pullAt(mouse.x, mouse.y);
        if (pull === -1) Media.next();
        if (pull === 1) Media.previous();
    }
    onClicked: mouse => { if (!consumed) tapped(mouse.x, mouse.y); }
}
