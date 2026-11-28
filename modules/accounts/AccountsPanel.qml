import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import qs.components
import qs.theme

PanelWindow {
    id: panel
    required property var controller
    function threadTitle(thread): string {
        return (thread.title || "Untitled thread") + (thread.project ? " · " + thread.project : "");
    }
    readonly property var selectedThread: (controller.threads || []).find(thread => thread.id === controller.threadId) || null
    property real now: Date.now() / 1000
    readonly property int motionDuration: Tokens.animFast
    screen: Quickshell.screens.find(screen => screen.name === Hyprland.focusedMonitor?.name) || Quickshell.screens[0]
    anchors { top: true; bottom: true; left: true; right: true }
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    visible: controller.opened || surface.opacity > 0
    WlrLayershell.namespace: "modesty-ai-accounts"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: controller.opened ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    HyprlandFocusGrab {
        active: panel.controller.opened
        windows: [panel]
        onCleared: if (panel.controller.opened) panel.controller.close()
    }
    function focusEntry(): void {
        if (threadPicker.enabled) threadPicker.forceActiveFocus();
        else surface.forceActiveFocus();
    }
    Timer { interval: 1000; running: panel.visible; repeat: true; onTriggered: panel.now = Date.now() / 1000 }
    Connections {
        target: panel.controller
        function onOpenedChanged() {
            if (panel.controller.opened) {
                panel.now = Date.now() / 1000;
                Qt.callLater(panel.focusEntry);
            } else threadPicker.popup.close();
        }
    }
    Component.onCompleted: if (controller.opened) Qt.callLater(panel.focusEntry)

    Rectangle {
        anchors.fill: parent
        color: Theme.withAlpha("#000000", .32)
        opacity: surface.opacity
        MouseArea { anchors.fill: parent; enabled: panel.controller.opened; onClicked: panel.controller.close() }
    }
    Rectangle {
        id: surface
        objectName: "accounts-surface"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: panel.controller.opened ? 0 : 9
        Behavior on anchors.verticalCenterOffset { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        width: Math.min(900, Math.max(0, panel.width - 32))
        height: Math.min(820, Math.max(0, panel.height - 48))
        radius: Tokens.surfaceRadius + 8
        color: Theme.bgSolid
        border.width: 1; border.color: Theme.withAlpha(Theme.text, .12)
        opacity: panel.controller.opened ? 1 : 0
        scale: panel.controller.opened ? 1 : .98
        enabled: panel.controller.opened
        Behavior on opacity { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        MouseArea { anchors.fill: parent }
        Keys.onEscapePressed: event => { panel.controller.close(); event.accepted = true; }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_R && (event.modifiers & Qt.ControlModifier)) {
                panel.controller.refresh();
                event.accepted = true;
            }
        }
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 24; spacing: 18
            RowLayout {
                Layout.fillWidth: true; spacing: 14
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 5
                    PanelText { text: "AI Accounts"; font.pixelSize: Tokens.textSize(24); font.weight: Font.DemiBold; font.letterSpacing: -.5 }
                    PanelText { Layout.fillWidth: true; text: "Codex accounts · T3 Code"; color: Theme.subtext; font.pixelSize: Tokens.textSize(12) }
                }
                ActionButton { objectName: "accounts-close"; text: "Close"; focusPolicy: Qt.StrongFocus; Accessible.name: "Close AI Accounts"; onClicked: panel.controller.close() }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.withAlpha(Theme.text, .08) }
            Flickable {
                id: scroll
                objectName: "accounts-scroll"
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; contentHeight: content.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: content
                    width: scroll.width - 12; spacing: 16
                    PanelText { text: "TARGET THREAD"; color: Theme.subtext; font.pixelSize: Tokens.textSize(10); font.weight: Font.DemiBold; font.letterSpacing: 1.2 }
                    ComboBox {
                        id: threadPicker
                        objectName: "accounts-thread-selector"
                        Layout.fillWidth: true
                        implicitHeight: 46
                        model: panel.controller.threads || []
                        textRole: "title"; valueRole: "id"
                        currentIndex: (panel.controller.threads || []).findIndex(thread => thread.id === panel.controller.threadId)
                        displayText: panel.selectedThread ? panel.threadTitle(panel.selectedThread) : "Choose a recent Codex thread"
                        enabled: !panel.controller.busy && count > 0
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: "Target T3 Code thread"
                        onActivated: panel.controller.selectThread(currentValue)
                        contentItem: PanelText { text: threadPicker.displayText; verticalAlignment: Text.AlignVCenter; leftPadding: 14; rightPadding: 32; font.pixelSize: Tokens.textSize(13) }
                        background: Rectangle { radius: Tokens.fieldRadius; color: Theme.surfaceSolid; border.width: 1; border.color: threadPicker.activeFocus ? Theme.accent : Theme.withAlpha(Theme.text, .1) }
                        indicator: PanelText { x: threadPicker.width - width - 14; anchors.verticalCenter: parent.verticalCenter; text: "⌄"; color: Theme.subtext }
                        popup: Popup {
                            y: threadPicker.height + 5; width: threadPicker.width
                            padding: 5
                            implicitHeight: Math.min(240, threadList.contentHeight + 10)
                            background: Rectangle { radius: Tokens.fieldRadius; color: Theme.surfaceSolid; border.width: 1; border.color: Theme.withAlpha(Theme.text, .15) }
                            contentItem: ListView {
                                id: threadList
                                clip: true
                                model: threadPicker.popup.visible ? threadPicker.delegateModel : null
                                currentIndex: threadPicker.highlightedIndex
                                ScrollBar.vertical: ScrollBar {}
                            }
                        }
                        delegate: ItemDelegate {
                            required property var modelData
                            required property int index
                            width: threadPicker.width - 10
                            implicitHeight: 44
                            highlighted: threadPicker.highlightedIndex === index
                            contentItem: PanelText { text: panel.threadTitle(modelData) + (modelData.busy ? " · Busy" : ""); verticalAlignment: Text.AlignVCenter }
                            background: Rectangle { radius: 8; color: parent.highlighted ? Theme.accentLow : "transparent" }
                        }
                    }
                    PanelText {
                        Layout.fillWidth: true
                        text: !(panel.controller.threads || []).length ? "No recent Codex threads. Open T3 Code to start a thread, then refresh." : panel.selectedThread ? "Switching applies to this thread. Other threads keep their account." : "Select the thread that should use your chosen account."
                        color: Theme.subtext; font.pixelSize: Tokens.textSize(12); wrapMode: Text.Wrap
                    }
                    PanelText { Layout.fillWidth: true; visible: !!panel.controller.error; text: panel.controller.error || ""; color: Theme.red; wrapMode: Text.Wrap; Accessible.role: Accessible.AlertMessage }
                    PanelText { Layout.fillWidth: true; visible: !!panel.controller.notice; text: panel.controller.notice || ""; color: Theme.accent; wrapMode: Text.Wrap; Accessible.role: Accessible.StatusBar }
                    RowLayout {
                        Layout.fillWidth: true
                        PanelText { text: "YOUR ACCOUNTS"; color: Theme.subtext; font.pixelSize: Tokens.textSize(10); font.weight: Font.DemiBold; font.letterSpacing: 1.2 }
                        Item { Layout.fillWidth: true }
                        PanelText { text: panel.controller.accounts.length + (panel.controller.accounts.length === 1 ? " account" : " accounts"); font.pixelSize: Tokens.textSize(11); color: Theme.subtext }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: width >= 720 ? 2 : 1
                        rowSpacing: 12
                        columnSpacing: 12
                        Repeater {
                            model: panel.controller.accounts
                            AccountCard {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.alignment: Qt.AlignTop
                                account: modelData
                                controller: panel.controller
                                selectedThread: panel.selectedThread
                                now: panel.now
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        visible: !(panel.controller.accounts || []).length
                        implicitHeight: emptyBody.implicitHeight + 48; radius: Tokens.surfaceRadius; color: Theme.surfaceSolid
                        ColumnLayout {
                            id: emptyBody
                            x: 24; y: 24; width: parent.width - 48; spacing: 10
                            PanelText { text: panel.controller.busy ? "Loading accounts…" : "No Codex accounts"; font.pixelSize: Tokens.textSize(17); font.weight: Font.DemiBold }
                            PanelText { Layout.fillWidth: true; text: "Add your Codex accounts in T3 Code. Refresh here to see usage and choose an account for a thread."; wrapMode: Text.Wrap; color: Theme.subtext }
                        }
                    }
                }
                Connections {
                    target: panel.contentItem.Window.window
                    function onActiveFocusItemChanged() {
                        const item = panel.contentItem.Window.window.activeFocusItem;
                        if (!item) return;
                        let ancestor = item.parent;
                        while (ancestor && ancestor !== content) ancestor = ancestor.parent;
                        if (!ancestor) return;
                        const top = item.mapToItem(content, 0, 0).y;
                        if (top < scroll.contentY) scroll.contentY = top;
                        else if (top + item.height > scroll.contentY + scroll.height)
                            scroll.contentY = Math.min(scroll.contentHeight - scroll.height, top + item.height - scroll.height);
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                ActionButton { objectName: "accounts-refresh"; text: panel.controller.busy ? "Refreshing…" : "Refresh"; enabled: !panel.controller.busy; focusPolicy: Qt.StrongFocus; onClicked: panel.controller.refresh() }
                Item { Layout.fillWidth: true }
                ActionButton { objectName: "accounts-setup"; text: "Add accounts"; primary: true; enabled: !panel.controller.busy; focusPolicy: Qt.StrongFocus; onClicked: panel.controller.setup() }
            }
        }
    }
}
