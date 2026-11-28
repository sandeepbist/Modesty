pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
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
    property bool threadView: false
    property bool expanded: false
    property bool showEmail: false
    readonly property string title: (showEmail && account.email) || account.label || account.email || "Codex"
    readonly property bool inUse: threadView ? !!selectedThread && selectedThread.accountId === account.id : controller.activeAccountId === account.id
    readonly property var windows: account.windows || []
    readonly property bool exhausted: windows.some(window => Number.isFinite(window.usedPercent) && window.usedPercent >= 100)
    readonly property bool switchingAllowed: !controller.busy && !inUse && (threadView
        ? !!selectedThread && !selectedThread.busy && !!account.canSwitch : !!account.canSelect)
    readonly property string statusLabel: ({ready: exhausted ? "Quota exhausted" : "Ready", stale: "Stale data", "signed-out": "Signed out", unavailable: "Unavailable", loading: "Loading"})[account.status] || "Unknown status"
    readonly property string reason: inUse ? (threadView ? "Current thread account" : "Default account")
        : controller.busy ? "An account operation is in progress."
        : !threadView ? account.selectReason || (switchingAllowed ? "Switch T3 Code to this account" : "Account unavailable")
        : !selectedThread ? "Choose a thread first."
        : selectedThread.busy ? "Wait for this thread to finish its current turn."
        : account.switchReason || (switchingAllowed ? "Use for this thread" : "Account unavailable")
    readonly property color stateColor: account.status === "ready" && !exhausted ? Theme.green : Theme.yellow
    readonly property string quotaSummary: account.status !== "ready" ? statusLabel : windows.length ? windows.slice(0, 2).map(window => (window.label || "Usage") + " "
        + (Number.isFinite(window.usedPercent) ? Math.round(Math.max(0, 100 - window.usedPercent)) + "% left" : "unknown")).join(" · ")
        : account.quotaHint || statusLabel
    implicitHeight: body.implicitHeight + 16
    radius: Tokens.fieldRadius
    color: Theme.withAlpha(Theme.text, hover.hovered ? .055 : inUse ? .035 : .015)
    border.width: switchButton.activeFocus || detailsButton.activeFocus ? 1 : 0
    border.color: Theme.accent
    Behavior on color { ColorAnimation { duration: Tokens.animFast } }
    HoverHandler { id: hover }
    SurfaceLighting { anchors.fill: parent; radius: card.radius; focused: switchButton.activeFocus || detailsButton.activeFocus; working: false }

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
        return Qt.formatDateTime(new Date(epoch * 1000), Preferences.use24Hour ? "yyyy, d MMM, HH:mm:ss t" : "yyyy, d MMM, h:mm:ss AP t");
    }

    ColumnLayout {
        id: body
        x: 10; y: 8; width: parent.width - 20
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Rectangle {
                width: 28; height: 28; radius: 14
                color: Theme.accentLow
                PanelText { anchors.centerIn: parent; text: card.title.charAt(0).toUpperCase(); font.pixelSize: Tokens.textSize(12); font.weight: Font.Medium; color: Theme.accent }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 3
                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    PanelText { Layout.fillWidth: true; text: card.title; font.pixelSize: Tokens.textSize(13); font.weight: Font.Medium }
                    PanelText { visible: card.inUse; text: card.threadView ? "In use" : "Default"; color: Theme.accent; font.pixelSize: Tokens.captionSize }
                }
                PanelText { Layout.fillWidth: true; text: card.quotaSummary; color: card.exhausted ? Theme.yellow : Theme.subtext; font.pixelSize: Tokens.captionSize }
                Rectangle {
                    Layout.fillWidth: true; height: 2; radius: 1
                    visible: card.windows.some(window => Number.isFinite(window.usedPercent))
                    color: Theme.withAlpha(Theme.text, .07)
                    readonly property real used: Math.max(0, Math.min(100, ...card.windows.map(window => Number.isFinite(window.usedPercent) ? window.usedPercent : 0)))
                    Rectangle { width: parent.width * (100 - parent.used) / 100; height: 2; radius: 1; color: card.exhausted ? Theme.yellow : Theme.accent }
                }
            }
            IconButton {
                id: switchButton
                objectName: "account-switch-" + card.account.id
                icon: card.inUse ? "check" : "swap_horiz"
                label: card.reason + " · " + card.title
                color: card.inUse ? Theme.accent : Theme.text
                enabled: card.switchingAllowed
                onClicked: {
                    if (!card.switchingAllowed) return;
                    if (card.threadView) card.controller.switchAccount(card.account.id);
                    else card.controller.switchGlobal(card.account.id);
                }
            }
            IconButton {
                id: detailsButton
                objectName: "account-details-" + card.account.id
                icon: card.expanded ? "expand_less" : "expand_more"
                label: (card.expanded ? "Hide details for " : "Show details for ") + card.title
                onClicked: card.expanded = !card.expanded
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: card.expanded
            spacing: 10
            PanelText { Layout.fillWidth: true; text: card.account.email || "Email not reported"; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: Tokens.textSize(12) }
            PanelText { Layout.fillWidth: true; text: (card.account.plan || "Plan unknown") + " · " + card.statusLabel; wrapMode: Text.Wrap; elide: Text.ElideNone; color: card.stateColor; font.pixelSize: Tokens.captionSize }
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
                        color: Theme.subtext; font.pixelSize: Tokens.textSize(11); wrapMode: Text.Wrap; elide: Text.ElideNone
                    }
                }
            }
            PanelText { visible: card.windows.length === 0; Layout.fillWidth: true; text: card.account.quotaHint || "Quota not reported"; wrapMode: Text.Wrap; elide: Text.ElideNone; color: Theme.subtext; font.pixelSize: Tokens.textSize(12) }
            PanelText {
                Layout.fillWidth: true
                visible: card.account.resetCredits !== null && card.account.resetCredits !== undefined
                text: "Reset credits  " + card.account.resetCredits + (Number.isFinite(card.account.resetCreditExpiresAt)
                    ? " · Next expires " + card.resetTime(card.account.resetCreditExpiresAt) : "")
                wrapMode: Text.Wrap; elide: Text.ElideNone
                color: Theme.subtext
                font.pixelSize: Tokens.textSize(11)
            }
            PanelText { Layout.fillWidth: true; text: card.age(card.account.updatedAt); color: Theme.subtext; font.pixelSize: Tokens.captionSize }
            PanelText { Layout.fillWidth: true; visible: !card.inUse && !card.switchingAllowed; text: card.reason; color: Theme.subtext; font.pixelSize: Tokens.captionSize; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
    }
}
