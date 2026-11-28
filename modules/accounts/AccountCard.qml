import QtQuick
import QtQuick.Layouts
import qs.components
import qs.services
import qs.theme

Rectangle {
    id: card
    objectName: "account-card-" + account.id
    required property var account
    required property var controller
    required property var selectedThread
    required property real now
    readonly property bool inUse: !!selectedThread && selectedThread.accountId === account.id
    readonly property var windows: account.windows || []
    readonly property bool exhausted: windows.some(window => window.usedPercent !== null && window.usedPercent >= 100)
    readonly property bool switchingAllowed: !!selectedThread && !controller.busy && !selectedThread.busy && account.canSwitch && !inUse
    readonly property string statusLabel: ({ready: exhausted ? "Quota exhausted" : "Ready", stale: "Stale data", "signed-out": "Signed out", unavailable: "Unavailable", loading: "Loading"})[account.status] || "Unknown status"
    readonly property color stateColor: account.status === "ready" && !exhausted ? Theme.green : account.status === "loading" ? Theme.subtext : Theme.yellow
    implicitHeight: body.implicitHeight + 32
    radius: Tokens.surfaceRadius
    color: Theme.surfaceSolid
    border.width: 1
    border.color: switchButton.activeFocus ? Theme.accent : Theme.withAlpha(Theme.text, hover.hovered ? .17 : .08)
    Behavior on border.color { ColorAnimation { duration: Tokens.reducedMotion ? 0 : 120 } }
    HoverHandler { id: hover }

    function countdown(epoch): string {
        if (epoch === null || epoch === undefined || !Number.isFinite(epoch)) return "Reset time unknown";
        const seconds = Math.max(0, Math.ceil(epoch - now));
        if (!seconds) return "Reset due · refresh to confirm";
        const days = Math.floor(seconds / 86400);
        const hours = Math.floor(seconds % 86400 / 3600);
        const minutes = Math.floor(seconds % 3600 / 60);
        return "Resets in " + (days ? days + "d " : "") + (hours ? hours + "h " : "") + (minutes ? minutes + "m " : "") + seconds % 60 + "s";
    }
    function age(epoch): string {
        if (!Number.isFinite(epoch) || epoch <= 0) return "Not refreshed yet";
        const minutes = Math.max(0, Math.floor((now - epoch) / 60));
        if (!minutes) return "Updated just now";
        if (minutes < 60) return "Updated " + minutes + "m ago";
        return "Updated " + resetTime(epoch);
    }
    function resetTime(epoch): string {
        return Qt.formatDateTime(new Date(epoch * 1000), Preferences.use24Hour ? "ddd, d MMM, HH:mm" : "ddd, d MMM, h:mm AP");
    }

    ColumnLayout {
        id: body
        x: 16; y: 16; width: parent.width - 32
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Rectangle {
                width: 42; height: 42; radius: 14
                color: Theme.accentLow
                PanelText { anchors.centerIn: parent; text: (card.account.label || card.account.email || "A").charAt(0).toUpperCase(); font.pixelSize: 19; font.weight: Font.DemiBold; color: Theme.accent }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                PanelText { Layout.fillWidth: true; text: card.account.label || card.account.email || "AI account"; font.pixelSize: Tokens.textSize(15); font.weight: Font.DemiBold }
                PanelText { Layout.fillWidth: true; text: card.account.email || "Email not reported"; color: Theme.subtext; font.pixelSize: Tokens.textSize(12) }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Rectangle { width: 6; height: 6; radius: 3; color: card.stateColor }
            PanelText { text: card.statusLabel; color: card.stateColor; font.pixelSize: Tokens.textSize(12) }
            Item { Layout.fillWidth: true }
            PanelText { Layout.maximumWidth: body.width * .4; text: card.account.plan || "Plan unknown"; color: Theme.subtext; font.pixelSize: Tokens.textSize(12) }
        }
        Repeater {
            model: card.windows
            ColumnLayout {
                id: quota
                required property var modelData
                readonly property bool known: modelData.usedPercent !== null && modelData.usedPercent !== undefined && Number.isFinite(modelData.usedPercent)
                readonly property real remaining: known ? 100 - Math.max(0, Math.min(100, modelData.usedPercent)) : 0
                Layout.fillWidth: true; spacing: 7
                RowLayout {
                    Layout.fillWidth: true
                    PanelText { Layout.fillWidth: true; text: quota.modelData.label || "Usage window"; font.pixelSize: Tokens.textSize(12) }
                    PanelText { text: quota.known ? Math.round(quota.remaining) + "% left" : "Unknown"; color: quota.remaining <= 0 ? Theme.yellow : Theme.subtext; font.pixelSize: Tokens.textSize(12) }
                }
                Rectangle {
                    Layout.fillWidth: true; height: 5; radius: 3
                    color: Theme.withAlpha(Theme.text, .08)
                    Accessible.role: Accessible.ProgressBar
                    Accessible.name: (quota.modelData.label || "Usage window") + (quota.known ? ", " + Math.round(quota.remaining) + " percent remaining" : ", usage unknown")
                    Rectangle {
                        width: parent.width * quota.remaining / 100; height: parent.height; radius: 3
                        color: quota.remaining <= 10 ? Theme.yellow : Theme.accent
                        Behavior on width { NumberAnimation { duration: Tokens.reducedMotion ? 0 : 180; easing.type: Easing.OutCubic } }
                    }
                }
                PanelText {
                    Layout.fillWidth: true
                    text: card.countdown(quota.modelData.resetsAt) + (Number.isFinite(quota.modelData.resetsAt) && quota.modelData.resetsAt > 0
                        ? " · " + card.resetTime(quota.modelData.resetsAt) : "")
                    color: Theme.subtext; font.pixelSize: Tokens.textSize(11); wrapMode: Text.Wrap
                }
            }
        }
        PanelText { visible: card.windows.length === 0; Layout.fillWidth: true; text: card.account.quotaHint || "Quota not reported"; wrapMode: Text.Wrap; color: Theme.subtext; font.pixelSize: Tokens.textSize(12) }
        PanelText {
            Layout.fillWidth: true
            visible: card.account.resetCredits !== null && card.account.resetCredits !== undefined
            text: "Reset credits  " + card.account.resetCredits + (Number.isFinite(card.account.resetCreditExpiresAt)
                ? " · Next expires " + card.resetTime(card.account.resetCreditExpiresAt) : "")
            wrapMode: Text.Wrap
            color: Theme.subtext
            font.pixelSize: Tokens.textSize(11)
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.withAlpha(Theme.text, .06) }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            PanelText {
                Layout.fillWidth: true
                text: card.age(card.account.updatedAt)
                font.pixelSize: Tokens.textSize(11); color: Theme.subtext; wrapMode: Text.Wrap
            }
            ActionButton {
                id: switchButton
                objectName: "account-switch-" + card.account.id
                text: card.inUse ? "In use" : "Switch account"
                primary: !card.inUse
                enabled: card.switchingAllowed
                opacity: card.inUse || enabled ? 1 : .4
                focusPolicy: Qt.StrongFocus
                Accessible.name: "Switch to " + (card.account.label || card.account.email || "account")
                onClicked: if (card.switchingAllowed) card.controller.switchAccount(card.account.id)
            }
        }
        PanelText {
            Layout.fillWidth: true
            visible: !card.inUse && !card.switchingAllowed
            text: !card.selectedThread ? "Choose a target thread to switch this account." : card.selectedThread.busy ? "Wait for this thread to finish its current turn." : card.account.switchReason || (card.controller.busy ? "An account operation is in progress." : "This account cannot switch right now.")
            color: Theme.subtext; font.pixelSize: Tokens.textSize(11); wrapMode: Text.Wrap
        }
    }
}
