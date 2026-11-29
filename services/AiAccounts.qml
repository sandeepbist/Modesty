pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property bool opened: IslandState.menu === "aiaccounts"
    property string threadId: ""
    property string notice: ""
    property string error: ""
    property string warning: ""
    property bool autopilotEnabled: false
    property int threshold: 90
    property bool automationEdited: false
    property var pending: null
    property var snapshot: ({threads: [], accounts: []})
    property double quotaCheckedAt: 0
    property string operation: ""
    property bool connected: false
    readonly property bool busy: operation !== ""
    readonly property bool addingAccount: operation === "add"
    readonly property bool refreshing: operation === "status" || operation === "refresh"
    readonly property bool switchingThread: operation === "switch"
    readonly property bool switchingGlobal: operation === "switch-global"
    readonly property bool standalone: snapshot.standalone === true
    readonly property string activeAccountId: snapshot.activeAccountId || ""
    readonly property int pendingCount: pending ? Object.keys(pending.threads).length : 0
    readonly property string autopilotState: {
        if (!autopilotEnabled) return "";
        if (!connected) return "Waiting for T3 Code";
        const state = snapshot.autopilotState || "Checking quota";
        const reset = snapshot.autopilotResetAt;
        return reset ? state + " · " + Qt.formatDateTime(new Date(reset * 1000), Preferences.use24Hour ? "ddd HH:mm" : "ddd h:mm AP") : state;
    }
    readonly property var threads: snapshot.threads
    readonly property var accounts: snapshot.accounts.map(account => {
        const reason = root.standalone ? "Open T3 Code to switch accounts."
            : !root.connected ? "Refresh before switching accounts."
            : !root.threadId ? "Select a T3 Code thread first."
            : account.threadSwitchReasons?.[root.threadId] ?? "Refresh before switching accounts.";
        return Object.assign({}, account, {canSwitch: !reason, switchReason: reason,
            canSelect: root.connected && account.canSelect,
            selectReason: root.connected ? account.selectReason : root.standalone ? "Open T3 Code to switch accounts." : "Refresh before switching accounts."});
    })
    readonly property string helper: decodeURIComponent(Qt.resolvedUrl("../scripts/ai-accounts.mjs").toString().replace("file://", ""))

    onOpenedChanged: {
        if (!opened) return;
        const now = Date.now();
        if (!connected || now - quotaCheckedAt >= 15000 || snapshot.accounts.some(account =>
            account.status === "unavailable" || account.windows.some(window =>
                window.resetsAt !== null && window.resetsAt * 1000 <= now))) request("status");
    }
    function selectThread(id: string): void {
        if (opened && (!busy || refreshing) && threads.some(thread => thread.id === id)) {
            threadId = id;
            notice = "";
            error = "";
        }
    }
    function refresh(): void { request("refresh"); }
    function switchAccount(id: string): void {
        if (accounts.some(account => account.id === id && account.canSwitch)) request("switch", id);
    }
    function switchGlobal(id: string): void {
        if (accounts.some(account => account.id === id && account.canSelect)) request("switch-global", id);
    }
    function setAutopilot(enabled: bool): void {
        if (!opened || Preferences.preview || Session.isLocked() || enabled === autopilotEnabled) return;
        autopilotEnabled = enabled;
        if (!enabled && pending?.automatic) pending = null;
        saveAutomation();
    }
    function setThreshold(percent: int): void {
        if (!opened || Preferences.preview || Session.isLocked() || percent < 1 || percent > 100 || percent === threshold) return;
        threshold = percent;
        saveAutomation();
    }
    function saveAutomation(): void {
        automationEdited = true;
        if (operation === "tick") stopRequest();
        saveDelay.restart();
        checkSoon.restart();
    }
    function poll(): void {
        if (opened && !connected) request("status");
        else if (autopilotEnabled || pending) request("tick");
        else if (opened) request("status");
    }
    function setup(): void {
        if (!opened || standalone || Session.isLocked() || Preferences.preview) return;
        if (addingAccount) stopRequest();
        else request("add");
    }
    function request(action: string, account = ""): void {
        const background = action === "tick" && (autopilotEnabled || pending);
        if ((!background && (!opened || Session.isLocked())) || busy || reader.running || Preferences.preview) return;
        if (!background) { notice = ""; warning = ""; }
        error = "";
        operation = action;
        reader.command = ["node", helper, action, threadId, account,
            JSON.stringify({autopilot: autopilotEnabled, threshold, pending, progress: true})];
        deadline.restart();
        reader.running = true;
    }
    function stopRequest(): void {
        operation = "";
        deadline.stop();
        reader.running = false;
    }
    function receive(line: string): void {
        let data;
        try { data = JSON.parse(line); }
        catch (exception) { finish(""); return; }
        if (data.quotaReading) {
            if (refreshing && !Session.isLocked()) {
                const account = data.quotaReading;
                const accounts = snapshot.accounts.slice();
                const index = accounts.findIndex(previous => previous.id === account.id);
                if (index === -1) {
                    if (account.email && accounts.some(previous => previous.email?.toLowerCase() === account.email.toLowerCase())) return;
                    accounts.push(account);
                } else accounts[index] = account;
                snapshot = Object.assign({}, snapshot, {accounts, activeAccountId: data.activeAccountId});
            }
            return;
        }
        if (data.signInUrl) {
            if (!addingAccount) return;
            if (Session.isLocked() || !Qt.openUrlExternally(data.signInUrl)) {
                stopRequest();
                if (!Session.isLocked()) error = "Could not open your browser for sign-in.";
            }
        } else finish(line);
    }
    function finish(text: string): void {
        if (!busy) return;
        deadline.stop();
        const background = operation === "tick";
        const wasAdding = addingAccount;
        const wasRefreshing = refreshing;
        operation = "";
        let data;
        try { data = JSON.parse(text); }
        catch (exception) { data = { error: "The quota reader did not respond. Check that Node.js 22 or newer is installed." }; }
        const received = Array.isArray(data.threads) && Array.isArray(data.accounts);
        if (received) pending = data.pending || null;
        if (Session.isLocked()) return;
        if (wasAdding && !received) { error = data.error || "Could not add the account."; return; }
        connected = received && data.standalone !== true;
        if (received) {
            snapshot = data;
            if (wasRefreshing) quotaCheckedAt = data.error || data.warning ? 0 : Date.now();
            if (!data.threads.some(thread => thread.id === threadId)) threadId = data.threadId || "";
        } else {
            snapshot = Object.assign({}, snapshot, {accounts: snapshot.accounts.map(account => Object.assign({}, account, {
                status: account.windows.length ? "stale" : account.status
            }))});
        }
        if (!background || data.notice) notice = data.notice || "";
        if (!background || data.warning) warning = data.warning || "";
        error = data.error || "";
    }

    FileView {
        id: stateFile
        path: Preferences.preview ? "" : Preferences.stateDir + "/ai-accounts.json"
        preload: true
        printErrors: false
        Component.onCompleted: if (path) stateFile.text()
        onLoaded: {
            if (root.automationEdited) return;
            try {
                const data = JSON.parse(text());
                if (Number.isInteger(data.threshold) && data.threshold >= 1 && data.threshold <= 100) root.threshold = data.threshold;
                root.autopilotEnabled = data.autopilot === true;
                if (root.autopilotEnabled) checkSoon.restart();
            } catch (exception) {
                root.error = "Could not read saved Autopilot settings.";
            }
        }
    }
    Timer {
        id: saveDelay
        interval: 250
        onTriggered: {
            if (writer.running) { restart(); return; }
            writer.command = ["python3", Qt.resolvedUrl("../scripts/preferences.py").toString().replace("file://", ""),
                JSON.stringify({autopilot: root.autopilotEnabled, threshold: root.threshold}), "--ai-accounts"];
            writer.running = true;
        }
    }
    Process { id: writer; onExited: code => { if (code !== 0) root.error = "Could not save Autopilot settings."; } }
    Timer {
        id: checkSoon
        interval: 650
        onTriggered: {
            if (root.busy || reader.running) restart();
            else root.poll();
        }
    }
    Process {
        id: reader
        stdout: SplitParser { onRead: line => root.receive(line) }
        onExited: code => { if (code !== 0) root.finish(""); }
    }
    Timer {
        interval: root.pendingCount ? 15000 : root.autopilotEnabled ? 75000 : 300000
        running: !Preferences.preview && (root.opened || root.autopilotEnabled || root.pendingCount > 0)
        repeat: true
        onTriggered: root.poll()
    }
    Timer {
        id: deadline
        interval: root.addingAccount ? 660000 : 48000
        onTriggered: {
            root.finish(JSON.stringify({error: root.addingAccount ? "Sign-in timed out. Try Add account again."
                : "The account check timed out. Try refreshing."}));
            reader.running = false;
        }
    }
    Connections {
        target: Session
        function onLockedChanged() {
            if (!Session.isLocked()) {
                if (root.autopilotEnabled || root.pendingCount) checkSoon.restart();
                return;
            }
            if (root.opened) IslandState.closeMenu();
            if (root.operation === "status" || root.operation === "refresh" || root.addingAccount) root.stopRequest();
            root.snapshot = {threads: [], accounts: []};
            root.quotaCheckedAt = 0;
            root.threadId = "";
            root.connected = false;
            root.error = "";
            root.notice = "";
            root.warning = "";
        }
    }
}
