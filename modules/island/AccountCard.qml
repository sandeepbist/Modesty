pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import qs.components
import qs.services
import qs.theme

Rectangle {
    id: row
    objectName: "account-card-" + account.id
    required property var account
    required property var controller
    required property var selectedThread
    required property real now
    required property bool compact
    required property int quotaColumnWidth
    property bool threadView: false
    signal switchRequested()
    signal switchBlocked(string reason)
    readonly property string identity: account.email || (account.label || "").replace(/^codex\b\s*[-–:]?\s*/i, "") || "Account"
    readonly property bool inUse: threadView ? selectedThread?.accountId === account.id : controller.activeAccountId === account.id
    readonly property bool switchingAllowed: !controller.busy && !inUse && (threadView
        ? !!selectedThread && !!account.canSwitch : !!account.canSelect)
    readonly property string switchReason: threadView ? account.switchReason || "Switch this thread to " + identity
        : account.selectReason || "Switch to " + identity
    readonly property string plan: account.status === "signed-out" ? "Signed out" : account.plan || ""
    readonly property bool creditsKnown: Number.isFinite(account.resetCredits)
    readonly property bool creditsStale: account.status === "stale"
        || (Number.isFinite(account.resetCreditExpiresAt) && account.resetCreditExpiresAt <= now)
    readonly property bool showCredits: account.status !== "signed-out"
    readonly property var windows: account.windows || []
    readonly property var sessionWindow: windows.find(window => window.period === "session") || null
    readonly property var weeklyWindow: windows.find(window => window.period === "weekly") || null

    implicitHeight: cells.implicitHeight + 2 * cells.anchors.margins
    radius: Tokens.fieldRadius
    color: Theme.withAlpha(Theme.text, inUse ? .065 : hover.hovered ? .035 : 0)
    Behavior on color { ColorAnimation { duration: Tokens.animFast } }
    HoverHandler { id: hover }

    function resetTime(epoch: real, includeDate: bool): string {
        const time = Preferences.use24Hour ? "HH:mm" : "h:mm AP";
        return Qt.formatDateTime(new Date(epoch * 1000), (includeDate ? "d MMM · " : "") + time);
    }
    function timeLeft(seconds: real): string {
        const minutes = Math.floor(seconds / 60);
        if (minutes === 0) return Math.ceil(seconds) + "s";
        if (minutes < 60) return minutes + "m";
        return Math.floor(minutes / 60) + "h " + String(minutes % 60).padStart(2, "0") + "m";
    }
    function requestSwitch(): void {
        if (!switchingAllowed) {
            if (threadView && !controller.switchingThread && !inUse) switchBlocked(controller.busy ? "Wait for T3 Code to finish checking accounts."
                : !selectedThread ? "Choose a recent thread first." : switchReason);
            return;
        }
        switchRequested();
        if (threadView) controller.switchAccount(account.id);
        else controller.switchGlobal(account.id);
    }

    MouseArea {
        anchors.fill: parent
        enabled: row.threadView && !row.inUse
        cursorShape: row.switchingAllowed ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: row.requestSwitch()
    }

    GridLayout {
        id: cells
        anchors.fill: parent
        anchors.margins: 8
        columns: 3
        columnSpacing: 10
        rowSpacing: 6
        RowLayout {
            Layout.column: 0
            Layout.row: 0
            Layout.columnSpan: row.compact ? 2 : 1
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 7
            Rectangle {
                objectName: "account-active-dot-" + row.account.id
                width: 7; height: 7; radius: 3.5
                color: Theme.text
                border.color: Theme.withAlpha(Theme.bgSolid, .7)
                border.width: 1
                opacity: row.inUse ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Tokens.animFast } }
                Accessible.role: Accessible.StaticText
                Accessible.name: "Active account"
                Accessible.ignored: !row.inUse
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2
                PanelText {
                    id: email
                    objectName: "account-name-" + row.account.id
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: row.identity
                    font.pixelSize: Tokens.textSize(13)
                    font.weight: row.inUse ? Font.DemiBold : Font.Medium
                    HoverHandler {
                        onHoveredChanged: {
                            if (hovered && email.truncated) Hints.show(email, row.identity);
                            else Hints.hide(email);
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: !!row.plan || row.showCredits
                    spacing: 7
                    PanelText {
                        objectName: "account-plan-" + row.account.id
                        Layout.minimumWidth: 0
                        visible: !!row.plan
                        text: row.plan
                        color: Theme.subtext
                        font.pixelSize: Tokens.captionSize
                    }
                    Rectangle {
                        id: credits
                        objectName: "account-credits-" + row.account.id
                        readonly property bool available: row.creditsKnown && row.account.resetCredits > 0 && !row.creditsStale
                        visible: row.showCredits
                        implicitWidth: badge.implicitWidth + 10
                        Layout.minimumWidth: implicitWidth
                        implicitHeight: badge.implicitHeight + 4
                        radius: height / 2
                        color: available ? Theme.accentLow : Theme.withAlpha(Theme.text, .055)
                        Behavior on color { ColorAnimation { duration: Tokens.animFast } }
                        Accessible.role: Accessible.StaticText
                        Accessible.name: !row.creditsKnown ? "Reset credits unavailable"
                            : (row.creditsStale ? "Last reported: " : "") + row.account.resetCredits
                                + (row.account.resetCredits === 1 ? " reset credit available" : " reset credits available")
                        Accessible.description: Number.isFinite(row.account.resetCreditExpiresAt)
                            ? "Next expiry " + row.resetTime(row.account.resetCreditExpiresAt, true) : ""
                        HoverHandler {
                            onHoveredChanged: {
                                if (hovered) Hints.show(credits, credits.Accessible.name + (credits.Accessible.description
                                    ? " · " + credits.Accessible.description : ""));
                                else Hints.hide(credits);
                            }
                        }
                        RowLayout {
                            id: badge
                            anchors.centerIn: parent
                            spacing: 3
                            Icon { icon: "restart_alt"; size: 12; color: credits.available ? Theme.accent : Theme.subtext }
                            PanelText {
                                objectName: "account-credit-count-" + row.account.id
                                text: row.creditsKnown ? row.account.resetCredits + (row.account.resetCredits === 1 ? " reset" : " resets") : "— resets"
                                color: credits.available ? Theme.text : Theme.subtext
                                font.pixelSize: Tokens.captionSize
                                font.weight: credits.available ? Font.Medium : Font.Normal
                                font.features: ({tnum: 1})
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.column: row.compact ? 0 : 1
            Layout.row: row.compact ? 1 : 0
            Layout.columnSpan: row.compact ? 3 : 1
            Layout.fillWidth: row.compact
            Layout.preferredWidth: 2 * row.quotaColumnWidth + spacing
            spacing: 10
            QuotaMeter {
                objectName: "account-5h-" + row.account.id
                title: "5-hour"
                countdown: true
                reading: row.sessionWindow
            }
            QuotaMeter {
                objectName: "account-weekly-" + row.account.id
                title: "Weekly"
                reading: row.weeklyWindow
            }
        }
        Item {
            Layout.column: 2
            Layout.row: 0
            Layout.preferredWidth: 32
            Layout.preferredHeight: 32
            IconButton {
                objectName: "account-switch-" + row.account.id
                anchors.centerIn: parent
                visible: !row.inUse && row.account.status !== "signed-out"
                enabled: row.switchingAllowed
                icon: "swap_horiz"
                label: row.switchReason
                background: Theme.surfaceSolid
                onClicked: row.requestSwitch()
            }
        }
    }

    component QuotaMeter: ColumnLayout {
        id: meter
        required property string title
        required property var reading
        property bool countdown: false
        readonly property bool known: Number.isFinite(reading?.usedPercent)
        readonly property real remaining: known ? 100 - reading.usedPercent : 0
        readonly property string valueText: known ? Math.round(remaining) + "%" : "—"
        readonly property bool resetKnown: Number.isFinite(reading?.resetsAt)
        readonly property real resetIn: resetKnown ? reading.resetsAt - row.now : 0
        readonly property bool resetDue: resetKnown && resetIn <= 0
        readonly property bool stale: row.account.status === "stale" || resetDue
        readonly property string resetClock: resetKnown ? row.resetTime(reading.resetsAt, !countdown) : ""
        readonly property string resetText: !resetKnown ? "—" : resetDue ? "Reset due"
            : countdown ? row.timeLeft(resetIn) + " · " + resetClock : resetClock
        readonly property string status: !known ? row.account.quotaHint || "Quota unavailable"
            : Math.round(remaining) + "% left" + (stale ? " · Last reported" : "")
                + (!resetKnown ? " · Reset time unavailable" : resetDue ? " · Waiting for updated quota"
                    : countdown ? " · Resets in " + row.timeLeft(resetIn) + " at " + resetClock : " · Resets " + resetClock)

        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
        Layout.preferredWidth: row.quotaColumnWidth
        Layout.minimumWidth: 0
        spacing: 4
        Accessible.role: Accessible.ProgressBar
        Accessible.name: title + " quota"
        Accessible.description: status
        HoverHandler {
            onHoveredChanged: {
                if (hovered) Hints.show(meter, meter.title + " · " + meter.status);
                else Hints.hide(meter);
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            PanelText {
                Layout.fillWidth: true
                visible: row.compact
                text: meter.title
                font.pixelSize: Tokens.captionSize
                color: Theme.subtext
            }
            PanelText {
                Layout.fillWidth: !row.compact
                text: meter.valueText
                color: meter.stale ? Theme.subtext : meter.known && meter.remaining <= 10 ? Theme.yellow : Theme.text
                font.pixelSize: Tokens.textSize(12)
                font.features: ({tnum: 1})
            }
        }
        Rectangle {
            Layout.fillWidth: true
            height: 3
            radius: 1.5
            color: Theme.withAlpha(Theme.text, .12)
            Rectangle {
                width: parent.width * meter.remaining / 100
                height: parent.height
                radius: parent.radius
                color: meter.stale ? Theme.subtext : meter.remaining <= 10 ? Theme.yellow : Theme.accent
                Behavior on width { NumberAnimation { duration: Tokens.animMedium; easing.type: Easing.OutCubic } }
            }
        }
        TextMetrics {
            id: resetMeasure
            font: resetLabel.font
            text: row.compact ? meter.resetText : ""
        }
        PanelText {
            id: resetLabel
            objectName: meter.objectName + "-reset"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            opacity: meter.known ? 1 : 0
            text: resetMeasure.advanceWidth > width ? meter.resetText.replace(" · ", "\n") : meter.resetText
            color: Theme.subtext
            font.pixelSize: Tokens.captionSize
            font.features: ({tnum: 1})
            Accessible.ignored: true
        }
    }
}
