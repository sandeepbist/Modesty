pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import qs.components
import qs.services
import qs.theme
import "../../services/ModelDiff.js" as ModelDiff

FocusScope {
    id: panel
    objectName: "accounts-surface"
    property var controller: AiAccounts
    property bool threadView: false
    property bool choosingThread: false
    property string switchFeedback: ""
    property real now: Date.now() / 1000
    readonly property var threads: controller.threads || []
    readonly property string selectedThreadId: controller.threadId || ""
    readonly property var selectedThread: threads.find(thread => thread.id === selectedThreadId) || null
    readonly property var accounts: controller.accounts || []
    readonly property int quotaColumnWidth: Math.max(120, 10 * Tokens.captionSize)
    readonly property bool compact: width < 2 * quotaColumnWidth + 230
    readonly property real viewportHeight: Math.min(height, parent?.viewportHeight ?? height)

    readonly property string automationStatus: controller.autopilotState === "Watching quota" ? "" : controller.autopilotState
    Accessible.role: Accessible.Pane
    Accessible.name: threadView ? "Thread account" : "Accounts"
    Accessible.description: controller.notice || ""
    implicitHeight: content.implicitHeight + 8

    ListModel { id: accountRows }
    function arrangeAccounts(): void {
        const upcomingReset = window => Number.isFinite(window.resetsAt) && window.resetsAt > now ? window.resetsAt : Infinity;
        const ordered = accounts.map(account => {
            const windows = (account.windows || []).filter(window => window.period === "session" || window.period === "weekly");
            const exhausted = windows.filter(window => window.usedPercent >= 100);
            const reset = exhausted.length ? Math.max(...exhausted.map(upcomingReset)) : Math.min(...windows.map(upcomingReset));
            return {key: account.id, exhausted: exhausted.length > 0, reset};
        });
        ordered.sort((a, b) => Number(a.exhausted) - Number(b.exhausted) || a.reset - b.reset);
        ModelDiff.reconcile(accountRows, ordered.map(account => ({key: account.key})), "key");
    }
    function threadTitle(thread): string {
        return (thread.title || "Untitled thread") + (thread.project ? " · " + thread.project : "");
    }
    function setThreadPicker(open: bool): void {
        choosingThread = open;
        if (open) {
            scroll.contentY = 0;
            threadList.currentIndex = Math.max(0, threads.findIndex(thread => thread.id === selectedThreadId));
            threadList.positionViewAtIndex(threadList.currentIndex, ListView.Contain);
            threadList.forceActiveFocus();
        } else if (threadView) threadPicker.forceActiveFocus();
    }
    function chooseThread(id: string): void {
        controller.selectThread(id);
        setThreadPicker(false);
    }
    function measure(): void {
        if (controller.opened) IslandState.measurePanel("aiaccounts", implicitHeight);
    }
    onAccountsChanged: arrangeAccounts()
    onNowChanged: arrangeAccounts()
    onSelectedThreadIdChanged: switchFeedback = ""
    onImplicitHeightChanged: Qt.callLater(measure)
    onEnabledChanged: if (!enabled) choosingThread = false
    Component.onCompleted: {
        arrangeAccounts();
        Qt.callLater(measure);
    }
    Connections {
        target: panel.controller
        function onOpenedChanged() {
            if (panel.controller.opened) {
                panel.threadView = false;
                panel.switchFeedback = "";
                panel.now = Date.now() / 1000;
                scroll.contentY = 0;
                Qt.callLater(panel.measure);
            } else panel.choosingThread = false;
        }
    }
    Timer { interval: 1000; running: panel.controller.opened; repeat: true; onTriggered: panel.now = Date.now() / 1000 }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape && panel.choosingThread) {
            panel.setThreadPicker(false);
            event.accepted = true;
        } else if (event.key === Qt.Key_R && (event.modifiers & Qt.ControlModifier)) {
            if (!panel.controller.busy) panel.controller.refresh();
            event.accepted = true;
        }
    }

    Flickable {
        id: scroll
        objectName: "accounts-scroll"
        y: 4
        width: panel.width
        height: Math.max(0, panel.viewportHeight - 8)
        clip: true
        contentHeight: content.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        ColumnLayout {
            id: content
            width: scroll.width
            spacing: 8
            ItemDelegate {
                id: threadPicker
                visible: panel.threadView
                objectName: "accounts-thread-selector"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                implicitHeight: 36
                leftPadding: 12
                rightPadding: 10
                text: panel.selectedThread ? panel.threadTitle(panel.selectedThread)
                    : panel.controller.standalone ? "Open T3 Code to switch threads"
                    : panel.threads.length ? "Choose a recent thread" : "No recent Codex threads"
                enabled: panel.threads.length > 0 && (!panel.controller.busy || panel.controller.refreshing)
                Accessible.description: "Target T3 Code thread"
                onClicked: panel.setThreadPicker(!panel.choosingThread)
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                contentItem: RowLayout {
                    spacing: 8
                    PanelText { Layout.fillWidth: true; text: threadPicker.text; font.pixelSize: Tokens.textSize(13) }
                    Icon {
                        icon: "expand_more"; size: 16; color: Theme.subtext
                        rotation: panel.choosingThread ? 180 : 0
                        Behavior on rotation { NumberAnimation { duration: Tokens.animFast; easing.type: Easing.OutCubic } }
                    }
                }
                background: Rectangle {
                    radius: Tokens.fieldRadius
                    color: threadPicker.pressed ? Theme.accentLow : Theme.surfaceSolid
                    border.width: 1
                    border.color: threadPicker.activeFocus ? Theme.accent : Theme.withAlpha(Theme.text, .1)
                    Behavior on color { ColorAnimation { duration: Tokens.animFast } }
                }
            }
            ListView {
                id: threadList
                objectName: "accounts-thread-list"
                visible: panel.threadView && panel.choosingThread
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(5, count) * 34
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                keyNavigationEnabled: true
                model: visible ? panel.threads : []
                ScrollBar.vertical: ScrollBar {}
                Keys.onReturnPressed: if (currentItem) panel.chooseThread(currentItem.modelData.id)
                Keys.onEnterPressed: if (currentItem) panel.chooseThread(currentItem.modelData.id)
                Keys.onSpacePressed: if (currentItem) panel.chooseThread(currentItem.modelData.id)
                delegate: ItemDelegate {
                    id: threadOption
                    required property var modelData
                    required property int index
                    objectName: "accounts-thread-" + modelData.id
                    width: threadList.width - (threadList.contentHeight > threadList.height ? 8 : 0)
                    height: 34
                    text: panel.threadTitle(modelData)
                    highlighted: threadList.currentIndex === index
                    onClicked: panel.chooseThread(modelData.id)
                    contentItem: RowLayout {
                        spacing: 8
                        PanelText { Layout.fillWidth: true; text: threadOption.text; font.pixelSize: Tokens.textSize(13) }
                        PanelText { visible: threadOption.modelData.busy; text: "Busy"; color: Theme.subtext; font.pixelSize: Tokens.captionSize }
                    }
                    background: Rectangle {
                        radius: Tokens.fieldRadius
                        color: threadOption.highlighted || threadOption.pressed ? Theme.accentLow
                            : threadOption.hovered ? Theme.withAlpha(Theme.text, .055) : "transparent"
                        Behavior on color { ColorAnimation { duration: Tokens.animFast } }
                    }
                }
            }

            PanelText {
                visible: !!panel.controller.error
                Layout.fillWidth: true
                Layout.margins: 8
                text: panel.controller.error || ""
                color: Theme.red
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.AlertMessage
            }
            PanelText {
                visible: !!panel.controller.warning
                Layout.fillWidth: true
                Layout.leftMargin: 12; Layout.rightMargin: 12
                text: panel.controller.warning || ""
                color: Theme.yellow
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.StatusBar
            }
            PanelText {
                objectName: "accounts-switch-feedback"
                Layout.fillWidth: true
                Layout.leftMargin: 12; Layout.rightMargin: 12
                visible: !panel.choosingThread && !panel.controller.error && !!text
                text: panel.controller.switchingThread ? "Switching thread…"
                    : panel.controller.switchingGlobal ? "Switching accounts…"
                    : panel.switchFeedback || panel.controller.notice
                        || (panel.threadView && panel.selectedThread?.busy ? "Switch available when the thread is idle." : "")
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.StatusBar
            }
            PanelText {
                objectName: "accounts-standalone"
                Layout.fillWidth: true
                Layout.leftMargin: 12; Layout.rightMargin: 12
                visible: panel.controller.standalone && !panel.threadView
                text: "Codex CLI quotas · Open T3 Code to switch accounts"
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                visible: !panel.choosingThread
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 8
                    Layout.rightMargin: 8
                    spacing: 10
                    visible: !panel.compact && panel.accounts.length > 0
                    Item { Layout.fillWidth: true }
                    PanelText { Layout.preferredWidth: panel.quotaColumnWidth; text: "5-hour left"; color: Theme.subtext; font.pixelSize: Tokens.captionSize }
                    PanelText { Layout.preferredWidth: panel.quotaColumnWidth; text: "Weekly left"; color: Theme.subtext; font.pixelSize: Tokens.captionSize }
                    Item { Layout.preferredWidth: 32 }
                }
                Repeater {
                    model: accountRows
                    AccountCard {
                        required property string key
                        Layout.fillWidth: true
                        account: panel.accounts.find(entry => entry.id === key) || {id: key}
                        compact: panel.compact
                        quotaColumnWidth: panel.quotaColumnWidth
                        controller: panel.controller
                        selectedThread: panel.selectedThread
                        threadView: panel.threadView
                        now: panel.now
                        onSwitchBlocked: reason => panel.switchFeedback = reason
                        onSwitchRequested: panel.switchFeedback = ""
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: automation.implicitHeight
                radius: Tokens.surfaceRadius
                color: Theme.surfaceSolid
                ColumnLayout {
                    id: automation
                    anchors.fill: parent
                    spacing: 0
                    RowLayout {
                        id: footer
                        readonly property bool tight: panel.width < 310
                        Layout.fillWidth: true
                        Layout.minimumHeight: 42
                        Layout.leftMargin: tight ? 4 : 12
                        Layout.rightMargin: 4
                        spacing: tight ? 2 : 4
                        ActionButton {
                            objectName: "accounts-setup"
                            Layout.preferredWidth: footer.tight ? Math.max(72, contentItem.implicitWidth + 12) : implicitWidth
                            implicitHeight: 29
                            padding: footer.tight ? 6 : 10
                            text: panel.controller.addingAccount ? "Cancel sign-in" : "Add account"
                            enabled: !panel.controller.standalone && (!panel.controller.busy || panel.controller.addingAccount)
                            Accessible.description: panel.controller.standalone ? "Open T3 Code to add an account."
                                : panel.controller.addingAccount ? "" : "Opens ChatGPT sign-in in your browser"
                            onClicked: panel.controller.setup()
                        }
                        Item { Layout.fillWidth: true }
                        PanelText {
                            visible: panel.width >= 235
                            text: footer.tight ? "Auto" : "Autopilot"
                            font.weight: Font.Medium
                            font.pixelSize: Tokens.textSize(12)
                        }
                        Toggle {
                            id: autopilot
                            objectName: "accounts-autopilot"
                            text: "Autopilot"
                            checked: panel.controller.autopilotEnabled
                            onToggled: panel.controller.setAutopilot(checked)
                            HoverHandler {
                                enabled: footer.tight
                                onHoveredChanged: {
                                    if (hovered) Hints.show(autopilot, autopilot.text);
                                    else Hints.hide(autopilot);
                                }
                            }
                        }
                        Rectangle {
                            visible: !footer.tight
                            Layout.leftMargin: 8
                            Layout.rightMargin: 4
                            width: 1; height: 18
                            color: Theme.withAlpha(Theme.text, Tokens.borderAlpha)
                        }
                        IconButton {
                            id: refreshButton
                            objectName: "accounts-refresh"
                            size: footer.tight ? 14 : 16
                            readonly property bool spinning: panel.controller.refreshing && panel.controller.opened && !Tokens.reducedMotion
                            icon: spinning ? "" : "refresh"
                            color: Theme.subtext
                            label: panel.controller.refreshing ? "Refreshing accounts" : "Refresh accounts"
                            enabled: !panel.controller.busy
                            onClicked: panel.controller.refresh()
                            Icon {
                                anchors.centerIn: parent
                                visible: refreshButton.spinning
                                icon: "progress_activity"
                                size: refreshButton.size
                                color: Theme.subtext
                                RotationAnimator on rotation { from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: refreshButton.spinning }
                            }
                        }
                        IconButton {
                            objectName: "accounts-thread-view"
                            size: footer.tight ? 14 : 16
                            icon: panel.threadView ? "groups" : "forum"
                            label: panel.threadView ? "All accounts" : "Switch one thread"
                            color: Theme.subtext
                            onClicked: {
                                panel.threadView = !panel.threadView;
                                panel.choosingThread = false;
                                panel.switchFeedback = "";
                                scroll.contentY = 0;
                            }
                        }
                    }
                    Item {
                        id: thresholdReveal
                        property real progress: panel.controller.autopilotEnabled ? 1 : 0
                        Behavior on progress { NumberAnimation { duration: Tokens.animMedium; easing.type: Easing.OutCubic } }
                        Layout.fillWidth: true
                        implicitHeight: thresholdSlider.implicitHeight * progress
                        visible: progress > 0
                        enabled: panel.controller.autopilotEnabled
                        clip: true
                        opacity: progress
                        PreferenceSlider {
                            id: thresholdSlider
                            anchors.left: parent.left
                            anchors.right: parent.right
                            height: implicitHeight
                            label: "Switch at"
                            display: Math.round(value) + "% used"
                            value: panel.controller.threshold ?? 90
                            from: 1; to: 100; stepSize: 1
                            backgroundColor: "transparent"
                            control.objectName: "accounts-threshold"
                            onMoved: value => panel.controller.setThreshold(Math.round(value))
                        }
                    }
                }
            }
            PanelText {
                objectName: "accounts-autopilot-state"
                Layout.fillWidth: true
                Layout.leftMargin: 12; Layout.rightMargin: 12
                visible: panel.controller.autopilotEnabled && !!text
                text: panel.automationStatus || ""
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.StatusBar
            }
            PanelText {
                objectName: "accounts-pending"
                Layout.fillWidth: true
                Layout.leftMargin: 12; Layout.rightMargin: 12
                visible: (panel.controller.pendingCount || 0) > 0
                text: panel.controller.pendingCount + (panel.controller.pendingCount === 1 ? " thread left to switch" : " threads left to switch")
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.StatusBar
            }
        }
        Connections {
            target: panel.Window.window
            function onActiveFocusItemChanged() {
                const item = panel.Window.window?.activeFocusItem;
                if (!item) return;
                let ancestor = item.parent;
                while (ancestor && ancestor !== content) ancestor = ancestor.parent;
                if (!ancestor) return;
                const top = item.mapToItem(content, 0, 0).y;
                if (top < scroll.contentY) scroll.contentY = top;
                else if (top + item.height > scroll.contentY + scroll.height)
                    scroll.contentY = Math.max(0, Math.min(scroll.contentHeight - scroll.height, top + item.height - scroll.height));
            }
        }
    }

}
