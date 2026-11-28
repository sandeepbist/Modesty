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
    property real now: Date.now() / 1000
    readonly property var selectedThread: (controller.threads || []).find(thread => thread.id === controller.threadId) || null
    readonly property var accounts: controller.accounts || []
    readonly property string displayedAccountId: (threadView ? selectedThread?.accountId : controller.activeAccountId) || ""
    readonly property bool hasDisplayedAccount: accounts.some(account => account.id === displayedAccountId)
    readonly property real viewportHeight: Math.min(height, parent?.viewportHeight ?? height)
    readonly property Item popupInputRegion: options.visible ? options.contentItem.parent
        : threadPicker.popup.visible ? threadPicker.popup.contentItem.parent : null

    readonly property string automationStatus: controller.autopilotState === "Watching quota" ? "" : controller.autopilotState
    Accessible.role: Accessible.Pane
    Accessible.name: threadView ? "Thread account" : "Codex accounts"
    Accessible.description: controller.notice || ""
    implicitHeight: content.implicitHeight + 8

    ListModel { id: accountRows }
    function arrangeAccounts(): void {
        const active = accounts.find(account => account.id === displayedAccountId);
        const others = accounts.filter(account => account !== active);
        const ordered = active ? [active, ...others] : others;
        ModelDiff.reconcile(accountRows, ordered.map(account => ({key: account.id})), "key");
    }
    function threadTitle(thread): string {
        return (thread.title || "Untitled thread") + (thread.project ? " · " + thread.project : "");
    }
    function closePopups(): void {
        options.close();
        threadPicker.popup.close();
    }
    function measure(): void {
        if (controller.opened) IslandState.measurePanel("aiaccounts", implicitHeight);
    }
    onAccountsChanged: arrangeAccounts()
    onDisplayedAccountIdChanged: arrangeAccounts()
    onImplicitHeightChanged: Qt.callLater(measure)
    onEnabledChanged: if (!enabled) closePopups()
    Component.onCompleted: {
        arrangeAccounts();
        Qt.callLater(measure);
    }
    Connections {
        target: panel.controller
        function onOpenedChanged() {
            if (panel.controller.opened) {
                panel.threadView = false;
                panel.now = Date.now() / 1000;
                scroll.contentY = 0;
                Qt.callLater(panel.measure);
            } else panel.closePopups();
        }
    }
    Timer { interval: 1000; running: panel.controller.opened; repeat: true; onTriggered: panel.now = Date.now() / 1000 }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_R && (event.modifiers & Qt.ControlModifier)) {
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
                    popupType: Popup.Item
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
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Repeater {
                    model: accountRows
                    ColumnLayout {
                        id: section
                        required property string key
                        required property int index
                        Layout.fillWidth: true
                        spacing: 0
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.leftMargin: 12; Layout.rightMargin: 12
                            visible: section.index > (panel.hasDisplayedAccount ? 1 : 0)
                            height: 1
                            color: Theme.withAlpha(Theme.text, Tokens.borderAlpha)
                        }
                        AccountCard {
                            Layout.fillWidth: true
                            account: panel.accounts.find(entry => entry.id === section.key) || {id: section.key}
                            showEmail: panel.accounts.filter(entry => entry.label === account.label).length > 1
                            controller: panel.controller
                            selectedThread: panel.selectedThread
                            threadView: panel.threadView
                            now: panel.now
                        }
                    }
                }
            }
            ActionButton {
                Layout.alignment: Qt.AlignHCenter
                Layout.margins: 8
                visible: !panel.accounts.length && !panel.controller.busy
                text: "Add account"
                Accessible.description: "Opens Providers in T3 Code"
                onClicked: panel.controller.setup()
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
                        Layout.fillWidth: true
                        Layout.minimumHeight: 42
                        Layout.leftMargin: 12
                        Layout.rightMargin: 4
                        spacing: 4
                        PanelText {
                            Layout.fillWidth: true
                            text: "Autopilot"
                            font.weight: Font.Medium
                            font.pixelSize: Tokens.textSize(12)
                        }
                        Toggle {
                            objectName: "accounts-autopilot"
                            text: "Autopilot"
                            checked: panel.controller.autopilotEnabled
                            onToggled: panel.controller.setAutopilot(checked)
                        }
                        Rectangle {
                            Layout.leftMargin: 8
                            Layout.rightMargin: 4
                            width: 1; height: 18
                            color: Theme.withAlpha(Theme.text, Tokens.borderAlpha)
                        }
                        IconButton {
                            id: refreshButton
                            objectName: "accounts-refresh"
                            readonly property bool spinning: panel.controller.busy && panel.controller.opened && !Tokens.reducedMotion
                            icon: spinning ? "" : "refresh"
                            color: Theme.subtext
                            label: panel.controller.busy ? "Refreshing accounts" : "Refresh accounts"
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
                            id: moreButton
                            objectName: "accounts-more"; icon: "more_horiz"; color: Theme.subtext
                            label: "Account options"
                            onClicked: options.open()
                            Menu {
                                id: options
                                objectName: "accounts-options"
                                popupType: Popup.Item
                                width: Math.max(180, threadOption.implicitContentWidth + 32, setupOption.implicitContentWidth + 32)
                                x: moreButton.width - width
                                y: -height - 4
                                padding: 4
                                enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Tokens.animFast } }
                                exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Tokens.animFast } }
                                background: Rectangle { color: Theme.surfaceSolid; radius: Tokens.fieldRadius; border.color: Theme.withAlpha(Theme.text, .1) }
                                OptionsItem {
                                    id: threadOption
                                    objectName: "accounts-thread-view"
                                    text: panel.threadView ? "All accounts" : "Switch one thread"
                                    onTriggered: {
                                        panel.threadView = !panel.threadView;
                                        scroll.contentY = 0;
                                    }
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
                text: panel.controller.pendingCount + (panel.controller.pendingCount === 1 ? " thread switch pending" : " thread switches pending")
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

    component OptionsItem: MenuItem {
        id: menuItem
        implicitHeight: 34
        leftPadding: 12
        rightPadding: 12
        contentItem: PanelText { text: menuItem.text; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { color: menuItem.highlighted ? Theme.accentLow : "transparent"; radius: Tokens.fieldRadius }
    }
}
