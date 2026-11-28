pragma ComponentBehavior: Bound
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
    property bool threadView: false
    property bool expanded: false

    readonly property string title: account.label || account.email || "Codex"
    readonly property bool inUse: threadView ? selectedThread?.accountId === account.id : controller.activeAccountId === account.id
    readonly property bool switchingAllowed: !controller.busy && !inUse && (threadView
        ? !!selectedThread && !selectedThread.busy && !!account.canSwitch : !!account.canSelect)
    readonly property string switchReason: controller.busy ? "Account operation in progress"
        : threadView ? account.switchReason || "Switch this thread" : account.selectReason || "Switch T3 Code account"
    readonly property string status: ({stale: "Last reported", "signed-out": "Signed out", unavailable: "Quota unavailable"})[account.status] || ""
    readonly property var windows: account.windows || []
    readonly property var sessionWindow: windows.find(window => window.period === "session") || null
    readonly property var weeklyWindow: windows.find(window => window.period === "weekly") || null
    readonly property var otherWindows: windows.filter(window => window !== sessionWindow && window !== weeklyWindow)
    readonly property string metadata: [
        account.email !== title ? account.email : "",
        account.plan !== title ? account.plan : "",
        status
    ].filter(Boolean).join(" · ")

    implicitHeight: body.implicitHeight + 2 * body.anchors.margins
    radius: Tokens.surfaceRadius + 4
    color: inUse ? Theme.surfaceSolid : "transparent"
    border.width: inUse ? 1 : 0
    border.color: Theme.withAlpha(Theme.accent, .23)
    antialiasing: true
    Behavior on color { ColorAnimation { duration: Tokens.animFast } }

    Rectangle {
        anchors.fill: parent
        radius: card.radius
        visible: card.inUse
        antialiasing: true
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.withAlpha(Theme.accent, .11) }
            GradientStop { position: 1; color: Theme.withAlpha(Theme.accent, .025) }
        }
    }

    function countdown(epoch): string {
        if (!Number.isFinite(epoch)) return "Reset time unknown";
        const minutes = Math.ceil((epoch - now) / 60);
        if (epoch <= now) return "Reset due";
        if (minutes < 60) return "Resets in " + minutes + "m";
        const hours = Math.floor(minutes / 60);
        if (hours < 24) return "Resets in " + hours + "h " + minutes % 60 + "m";
        return "Resets in " + Math.floor(hours / 24) + "d " + hours % 24 + "h";
    }

    function resetTime(epoch): string {
        return Qt.formatDateTime(new Date(epoch * 1000), Preferences.use24Hour ? "ddd d MMM, HH:mm t" : "ddd d MMM, h:mm AP t");
    }

    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: card.inUse ? (card.width < 400 ? 14 : 18) : 10
        spacing: card.inUse ? 16 : 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                PanelText {
                    Layout.fillWidth: true
                    text: card.title
                    font.pixelSize: Tokens.textSize(card.inUse ? 18 : 14)
                    font.weight: Font.DemiBold
                    font.letterSpacing: Tokens.titleTracking
                }
                PanelText {
                    Layout.fillWidth: true
                    visible: !!text
                    text: card.metadata
                    font.pixelSize: Tokens.captionSize
                    color: Theme.subtext
                }
            }
            PanelText {
                visible: card.inUse
                text: card.threadView ? "This thread" : "Active account"
                color: Theme.accent
                font.pixelSize: Tokens.captionSize
                font.weight: Font.Medium
            }
            ActionButton {
                objectName: "account-switch-" + card.account.id
                visible: !card.inUse && card.account.status !== "signed-out"
                enabled: card.switchingAllowed
                implicitHeight: 30
                text: "Switch"
                Accessible.name: "Switch to " + card.title
                Accessible.description: card.switchReason
                onClicked: {
                    if (!card.switchingAllowed) return;
                    if (card.threadView) card.controller.switchAccount(card.account.id);
                    else card.controller.switchGlobal(card.account.id);
                }
            }
            IconButton {
                objectName: "account-details-" + card.account.id
                icon: card.expanded ? "expand_less" : "expand_more"
                label: (card.expanded ? "Hide details for " : "Show details for ") + card.title
                color: Theme.subtext
                onClicked: card.expanded = !card.expanded
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: width >= 340 ? 2 : 1
            columnSpacing: card.inUse ? 14 : 20
            rowSpacing: 10
            QuotaMeter {
                objectName: "account-5h-" + card.account.id
                title: "5-hour limit"
                reading: card.sessionWindow
                featured: card.inUse
            }
            QuotaMeter {
                objectName: "account-weekly-" + card.account.id
                title: "Weekly limit"
                reading: card.weeklyWindow
                featured: card.inUse
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: card.expanded
            spacing: 10
            PanelText {
                Layout.fillWidth: true
                visible: !!text
                text: card.account.quotaHint || ""
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
            }
            PanelText {
                Layout.fillWidth: true
                visible: !!text
                text: [card.sessionWindow, card.weeklyWindow].filter(window => Number.isFinite(window?.resetsAt))
                    .map(window => (window.period === "session" ? "5-hour" : "Weekly") + " resets " + card.resetTime(window.resetsAt)).join("\n")
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
            }
            Repeater {
                model: card.otherWindows
                QuotaMeter {
                    required property var modelData
                    title: modelData.label
                    reading: modelData
                }
            }
            PanelText {
                Layout.fillWidth: true
                visible: Number.isFinite(card.account.resetCredits)
                text: "Reset credits  " + (card.account.resetCredits ?? "") + (Number.isFinite(card.account.resetCreditExpiresAt)
                    ? " · Next expires " + card.resetTime(card.account.resetCreditExpiresAt) : "")
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
            }
            PanelText {
                Layout.fillWidth: true
                visible: !!text
                text: Number.isFinite(card.account.updatedAt) ? "Updated " + card.resetTime(card.account.updatedAt) : ""
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
            }
            PanelText {
                Layout.fillWidth: true
                visible: !card.inUse && !card.switchingAllowed
                text: card.switchReason
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                wrapMode: Text.WordWrap
            }
        }
    }

    component QuotaMeter: Rectangle {
        id: meter
        required property string title
        required property var reading
        property bool featured: false
        readonly property bool known: Number.isFinite(reading?.usedPercent)
        readonly property real remaining: known ? 100 - reading.usedPercent : 0
        readonly property string valueText: known ? Math.round(remaining) + "% left" : "Unknown"
        readonly property string resetText: known ? card.countdown(reading.resetsAt) : ""
        readonly property color fillColor: card.account.status === "stale" ? Theme.subtext
            : remaining <= 10 ? Theme.yellow : Theme.accent

        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.alignment: Qt.AlignTop
        implicitHeight: content.implicitHeight + 2 * content.anchors.margins
        radius: Tokens.fieldRadius
        color: featured ? Theme.withAlpha(Theme.bgSolid, .56) : "transparent"
        Accessible.role: Accessible.ProgressBar
        Accessible.name: title + ", " + valueText
        Accessible.description: resetText

        ColumnLayout {
            id: content
            anchors.fill: parent
            anchors.margins: meter.featured ? 12 : 0
            spacing: meter.featured ? 8 : 5
            RowLayout {
                Layout.fillWidth: true
                spacing: 4
                PanelText {
                    Layout.fillWidth: true
                    text: meter.title
                    font.pixelSize: Tokens.textSize(12)
                    color: meter.featured ? Theme.subtext : Theme.text
                }
                PanelText {
                    visible: !meter.featured
                    text: meter.valueText
                    font.pixelSize: Tokens.textSize(12)
                    font.features: ({tnum: 1})
                    color: meter.known && meter.remaining <= 10 ? meter.fillColor : Theme.subtext
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.minimumHeight: Tokens.textSize(35)
                visible: meter.featured
                spacing: 5
                PanelText {
                    text: meter.known ? Math.round(meter.remaining) + "%" : "Unknown"
                    font.pixelSize: Tokens.textSize(meter.known ? 28 : 17)
                    font.weight: Font.DemiBold
                    font.letterSpacing: meter.known ? -.8 : Tokens.titleTracking
                    font.features: ({tnum: 1})
                    color: meter.known && meter.remaining <= 10 ? meter.fillColor : Theme.text
                }
                PanelText {
                    visible: meter.known
                    text: "left"
                    color: Theme.subtext
                    font.pixelSize: Tokens.captionSize
                    Layout.alignment: Qt.AlignBaseline
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: meter.featured ? 7 : 4
                radius: height / 2
                color: Theme.withAlpha(Theme.text, .12)
                Rectangle {
                    width: parent.width * meter.remaining / 100
                    height: parent.height
                    radius: parent.radius
                    color: meter.fillColor
                    Behavior on width { NumberAnimation { duration: Tokens.animMedium; easing.type: Easing.OutCubic } }
                }
            }
            PanelText {
                Layout.fillWidth: true
                visible: meter.featured || !!meter.resetText
                text: meter.resetText || " "
                Accessible.ignored: !meter.resetText
                color: Theme.subtext
                font.pixelSize: Tokens.captionSize
                font.features: ({tnum: 1})
            }
        }
    }
}
