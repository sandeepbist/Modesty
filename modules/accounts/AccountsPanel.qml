pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import qs.components
import qs.theme
import "../../services/ModelDiff.js" as ModelDiff

PanelWindow {
    id: panel
    required property var controller
    function threadTitle(thread): string {
        return (thread.title || "Untitled thread") + (thread.project ? " · " + thread.project : "");
    }
    readonly property var selectedThread: (controller.threads || []).find(thread => thread.id === controller.threadId) || null
    readonly property var accounts: controller.accounts || []
    readonly property string displayedAccountId: (threadView ? selectedThread?.accountId : controller.activeAccountId) || ""
    readonly property bool hasDisplayedAccount: accounts.some(account => account.id === displayedAccountId)
    property bool threadView: false
    property real now: Date.now() / 1000
    readonly property int motionDuration: Tokens.animFast
    ListModel { id: accountRows }
    function arrangeAccounts(): void {
        const active = accounts.find(account => account.id === displayedAccountId);
        const others = accounts.filter(account => account !== active);
        const ordered = active ? [active, ...others] : others;
        ModelDiff.reconcile(accountRows, ordered.map(account => ({key: account.id})), "key");
    }
    onAccountsChanged: arrangeAccounts()
    onDisplayedAccountIdChanged: arrangeAccounts()
    component OptionsItem: MenuItem {
        id: menuItem
        implicitHeight: 34
        leftPadding: 12
        rightPadding: 12
        contentItem: PanelText { text: menuItem.text; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { color: menuItem.highlighted ? Theme.accentLow : "transparent"; radius: Tokens.fieldRadius }
    }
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
        surface.forceActiveFocus();
    }
    Timer { interval: 1000; running: panel.visible; repeat: true; onTriggered: panel.now = Date.now() / 1000 }
    Connections {
        target: panel.controller
        function onOpenedChanged() {
            if (panel.controller.opened) {
                panel.threadView = false;
                panel.now = Date.now() / 1000;
                scroll.contentY = 0;
                Qt.callLater(panel.focusEntry);
            } else {
                options.close();
                threadPicker.popup.close();
            }
        }
    }
    Component.onCompleted: {
        arrangeAccounts();
        if (controller.opened) Qt.callLater(panel.focusEntry);
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.withAlpha("#000000", .18)
        opacity: surface.opacity
        MouseArea { anchors.fill: parent; enabled: panel.controller.opened; onClicked: panel.controller.close() }
    }
    Rectangle {
        id: surface
        objectName: "accounts-surface"
        anchors.centerIn: parent
        anchors.verticalCenterOffset: panel.controller.opened ? 0 : 9
        Behavior on anchors.verticalCenterOffset { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        width: Math.min(548, Math.max(0, panel.width - 32))
        height: Math.min(body.implicitHeight + 2 * body.anchors.margins, Math.max(0, panel.height - 48))
        Behavior on height { NumberAnimation { duration: Tokens.animFast; easing.type: Easing.OutCubic } }
        radius: Tokens.surfaceRadius + 8
        antialiasing: true
        color: Theme.bgSolid
        border.width: 1; border.color: Theme.withAlpha(Theme.text, .08)
        opacity: panel.controller.opened ? 1 : 0
        scale: panel.controller.opened ? 1 : .98
        enabled: panel.controller.opened
        Behavior on opacity { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: panel.motionDuration; easing.type: Easing.OutCubic } }
        MouseArea { anchors.fill: parent }
        Keys.onEscapePressed: event => { panel.controller.close(); event.accepted = true; }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_R && (event.modifiers & Qt.ControlModifier)) {
                if (!panel.controller.busy) panel.controller.refresh();
                event.accepted = true;
            }
        }
        SurfaceLighting { anchors.fill: parent; radius: surface.radius; working: panel.controller.busy }
        ColumnLayout {
            id: body
            anchors.fill: parent; anchors.margins: surface.width < 380 ? 12 : 20; spacing: 12
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                PanelText {
                    Layout.fillWidth: true
                    text: panel.threadView ? "Thread account" : "Codex accounts"
                    font.family: Tokens.clockFont
                    font.pixelSize: Tokens.textSize(23)
                    font.weight: Font.DemiBold
                    font.letterSpacing: Tokens.titleTracking
                }
                Rectangle {
                    implicitWidth: tools.implicitWidth + 4
                    implicitHeight: tools.implicitHeight + 4
                    radius: height / 2
                    color: Theme.surfaceSolid
                    RowLayout {
                        id: tools
                        anchors.centerIn: parent
                        spacing: 0
                        IconButton {
                            objectName: "accounts-refresh"; icon: "refresh"; color: Theme.subtext
                            label: panel.controller.busy ? "Refreshing accounts" : "Refresh accounts"
                            enabled: !panel.controller.busy
                            onClicked: panel.controller.refresh()
                        }
                        IconButton {
                            id: moreButton
                            objectName: "accounts-more"; icon: "more_horiz"; color: Theme.subtext
                            label: "Account options"
                            onClicked: options.open()
                            Menu {
                                id: options
                                objectName: "accounts-options"
                                popupType: Popup.Item
                                width: Math.max(180, threadOption.implicitContentWidth + 32, setupOption.implicitContentWidth + 32)
                                y: moreButton.height + 4
                                x: moreButton.width - width
                                padding: 4
                                background: Rectangle { color: Theme.surfaceSolid; radius: Tokens.fieldRadius; border.color: Theme.withAlpha(Theme.text, .1) }
                                OptionsItem {
                                    id: threadOption
                                    objectName: "accounts-thread-view"
                                    text: panel.threadView ? "All accounts" : "Switch one thread"
                                    onTriggered: panel.threadView = !panel.threadView
                                }
                                OptionsItem {
                                    id: setupOption
                                    objectName: "accounts-setup"
                                    text: "Add account in T3 Code"
                                    enabled: !panel.controller.busy
                                    onTriggered: panel.controller.setup()
                                }
                            }
                        }
                    }
                }
                IconButton { objectName: "accounts-close"; icon: "close"; color: Theme.subtext; label: "Close Codex accounts"; onClicked: panel.controller.close() }
            }
            Flickable {
                id: scroll
                objectName: "accounts-scroll"
                Layout.fillWidth: true; Layout.fillHeight: true
                Layout.minimumHeight: 0; implicitHeight: content.implicitHeight
                clip: true; contentHeight: content.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { id: rowScrollBar; policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: content
                    width: scroll.width - (rowScrollBar.size < 1 ? rowScrollBar.width + 4 : 0); spacing: 12
                    ComboBox {
                        id: threadPicker
                        visible: panel.threadView
                        objectName: "accounts-thread-selector"
                        Layout.fillWidth: true
                        implicitHeight: 36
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
                        Layout.fillWidth: true; visible: panel.threadView && !threadPicker.count
                        text: "No recent Codex threads. Open T3 Code, then refresh."
                        color: Theme.subtext; font.pixelSize: Tokens.captionSize; wrapMode: Text.Wrap; elide: Text.ElideNone
                    }
                    PanelText { Layout.fillWidth: true; visible: !!panel.controller.error; text: panel.controller.error || ""; color: Theme.red; wrapMode: Text.Wrap; Accessible.role: Accessible.AlertMessage }
                    PanelText { Layout.fillWidth: true; visible: !!panel.controller.notice; text: panel.controller.notice || ""; color: Theme.accent; wrapMode: Text.Wrap; Accessible.role: Accessible.StatusBar }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Repeater {
                            model: accountRows
                            ColumnLayout {
                                id: accountSection
                                required property string key
                                required property int index
                                Layout.fillWidth: true
                                spacing: 0
                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 10
                                    Layout.rightMargin: 10
                                    visible: accountSection.index > (panel.hasDisplayedAccount ? 1 : 0)
                                    height: 1
                                    color: Theme.withAlpha(Theme.text, Tokens.borderAlpha)
                                }
                                AccountCard {
                                    Layout.fillWidth: true
                                    account: panel.accounts.find(account => account.id === accountSection.key) || {id: accountSection.key}
                                    controller: panel.controller
                                    selectedThread: panel.selectedThread
                                    threadView: panel.threadView
                                    now: panel.now
                                }
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        visible: !panel.accounts.length
                        implicitHeight: emptyBody.implicitHeight + 24; radius: Tokens.surfaceRadius; color: Theme.surfaceSolid
                        ColumnLayout {
                            id: emptyBody
                            x: 12; y: 12; width: parent.width - 24; spacing: 10
                            PanelText { text: panel.controller.busy ? "Loading accounts…" : "No Codex accounts"; font.pixelSize: Tokens.textSize(13); font.weight: Font.DemiBold }
                            ActionButton {
                                visible: !panel.controller.busy
                                text: "Add account in T3 Code"
                                onClicked: panel.controller.setup()
                            }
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
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: automationControls.implicitHeight
                radius: Tokens.surfaceRadius
                color: Theme.surfaceSolid
                ColumnLayout {
                    id: automationControls
                    anchors.fill: parent
                    spacing: 0
                    PreferenceSwitch {
                        objectName: "accounts-autopilot-state"
                        Layout.fillWidth: true
                        label: "Autopilot"
                        description: panel.controller.autopilotEnabled ? panel.controller.autopilotState || "Watching quota" : ""
                        color: "transparent"
                        checked: panel.controller.autopilotEnabled
                        control.objectName: "accounts-autopilot"
                        onToggled: checked => panel.controller.setAutopilot(checked)
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.leftMargin: 14; Layout.rightMargin: 14
                        height: 1
                        visible: thresholdSlider.visible
                        color: Theme.withAlpha(Theme.text, Tokens.borderAlpha)
                    }
                    PreferenceSlider {
                        id: thresholdSlider
                        visible: panel.controller.autopilotEnabled
                        Layout.fillWidth: true
                        label: "Switch at"
                        display: Math.round(thresholdSlider.value) + "% used"
                        value: panel.controller.threshold ?? 90
                        from: 1; to: 100; stepSize: 1
                        backgroundColor: "transparent"
                        control.objectName: "accounts-threshold"
                        onMoved: value => panel.controller.setThreshold(Math.round(value))
                    }
                }
            }
            PanelText {
                objectName: "accounts-pending"
                Layout.fillWidth: true
                visible: (panel.controller.pendingCount || 0) > 0
                text: panel.controller.pendingCount + (panel.controller.pendingCount === 1 ? " thread switch pending" : " thread switches pending")
                color: Theme.subtext; font.pixelSize: Tokens.captionSize
                wrapMode: Text.Wrap; elide: Text.ElideNone
            }
        }
    }
}
