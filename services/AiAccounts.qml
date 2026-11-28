pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool opened: false
    property string threadId: ""
    property string notice: ""
    property string error: ""
    property var snapshot: ({threads: [], accounts: []})
    property string operation: ""
    property bool connected: false
    readonly property bool busy: operation !== ""
    readonly property var threads: snapshot.threads
    readonly property var accounts: snapshot.accounts.map(account => {
        const reason = !root.connected ? "Refresh before switching accounts."
            : !root.threadId ? "Select a T3 Code thread first."
            : account.threadSwitchReasons?.[root.threadId] ?? "Refresh before switching accounts.";
        return Object.assign({}, account, {canSwitch: !reason, switchReason: reason});
    })
    readonly property string helper: decodeURIComponent(Qt.resolvedUrl("../scripts/ai-accounts.mjs").toString().replace("file://", ""))

    function show(): void {
        if (Preferences.preview || Session.isLocked() || Recorder.selecting || CanvasState.privateSession || opened) return;
        CanvasState.close();
        IslandState.closeMenu();
        Tray.close();
        opened = true;
        request("status");
    }
    function close(): void { opened = false; }
    function toggle(): void { if (opened) close(); else show(); }
    function selectThread(id: string): void {
        if (opened && !busy && threads.some(thread => thread.id === id)) {
            threadId = id;
            notice = "";
        }
    }
    function refresh(): void { request("refresh"); }
    function switchAccount(id: string): void {
        if (accounts.some(account => account.id === id && account.canSwitch)) request("switch", id);
    }
    function setup(): void {
        if (!opened || Session.isLocked() || Preferences.preview) return;
        if (Qt.openUrlExternally("t3code://app/settings/providers")) close();
        else notice = "Open T3 Code Settings → Providers to add another Codex account.";
    }
    function request(action: string, account = ""): void {
        if (!opened || busy || reader.running || Session.isLocked() || Preferences.preview) return;
        notice = "";
        error = "";
        operation = action;
        reader.command = ["node", helper, action, threadId, account];
        deadline.restart();
        reader.running = true;
    }
    function finish(text: string): void {
        if (!busy) return;
        deadline.stop();
        operation = "";
        if (Session.isLocked()) return;
        let data;
        try { data = JSON.parse(text); }
        catch (exception) { data = { error: "Install Node.js 22 or newer and open T3 Code, then refresh." }; }
        connected = Array.isArray(data.threads) && Array.isArray(data.accounts);
        if (connected) {
            snapshot = data;
            threadId = data.threadId || "";
        } else {
            snapshot = {threads: snapshot.threads, accounts: snapshot.accounts.map(account => Object.assign({}, account, {
                status: account.windows.length ? "stale" : account.status
            }))};
        }
        notice = data.notice || "";
        error = data.error || "";
    }

    Process {
        id: reader
        stdout: StdioCollector { onStreamFinished: root.finish(text) }
        onExited: code => { if (code !== 0) root.finish(""); }
    }
    Timer { interval: 300000; running: root.opened; repeat: true; onTriggered: root.request("status") }
    Timer {
        id: deadline
        interval: 35000
        onTriggered: {
            root.finish(JSON.stringify({error: "T3 Code did not respond. Refresh to check the current account."}));
            reader.running = false;
        }
    }
    Connections {
        target: Session
        function onLockedChanged() {
            if (!Session.isLocked()) return;
            root.close();
            root.operation = "";
            deadline.stop();
            reader.running = false;
            root.snapshot = {threads: [], accounts: []};
            root.threadId = "";
            root.connected = false;
            root.error = "";
            root.notice = "";
        }
    }
    Connections { target: CanvasState; function onOpenedChanged() { if (CanvasState.opened) root.close(); } }
    Connections {
        target: IslandState
        function onMenuOpenChanged() { if (IslandState.menuOpen) root.close(); }
        function onSettingsOpenChanged() { if (IslandState.settingsOpen) root.close(); }
    }
}
