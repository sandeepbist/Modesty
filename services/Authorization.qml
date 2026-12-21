pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Polkit

Singleton {
    id: root
    readonly property bool enabled: Quickshell.env("MODESTY_PREVIEW") !== "1"
    readonly property var flow: agentLoader.item?.flow ?? null
    readonly property bool registered: agentLoader.item?.isRegistered ?? false
    property bool keyringReady: false
    property var prompt: null
    property bool submitted: false
    property string returnMenu: "none"
    property var requestInfo: ({})
    readonly property bool active: !!prompt || !!agentLoader.item?.isActive
    readonly property bool blocked: Session.locked || Session.secure || Recorder.selecting || IslandDrop.dragging
    function describeRequest(): void {
        if (!enabled || !flow || metadata.running || metadata.requestCookie === flow.cookie) return;
        metadata.requestCookie = flow.cookie;
        metadata.command = ["python3", decodeURIComponent(Qt.resolvedUrl("../scripts/auth-request.py").toString().replace("file://","")), flow.actionId, flow.message];
        metadata.running = true;
    }
    onFlowChanged: { requestInfo = {}; Qt.callLater(describeRequest); }
    Process {
        id: metadata
        property string requestCookie: ""
        stdout: StdioCollector {
            onStreamFinished: {
                if (root.flow?.cookie !== metadata.requestCookie) return;
                try { root.requestInfo = JSON.parse(text); } catch(e) {}
            }
        }
        onExited: Qt.callLater(root.describeRequest)
    }

    function present(): void {
        closeDelay.stop();
        if (blocked || !active) { cancel(); return; }
        if (IslandState.menu !== "authentication") returnMenu = IslandState.menu;
        if (Voice.handsFree || Voice.active) Voice.cancel();
        if (Luma.sharingWindow) Luma.cancel();
        if (CanvasState.opened) CanvasState.close("escape");
        Tray.close();
        IslandState.openMenu("authentication");
    }
    function restore(): void {
        if (active || IslandState.menu !== "authentication") return;
        if (!blocked && returnMenu !== "none" && returnMenu !== "authentication") IslandState.openMenu(returnMenu);
        else IslandState.closeMenu();
        returnMenu = "none";
    }
    // Retries arrive as new GCR requests. Hold the panel through the round trip.
    Timer {
        id: closeDelay
        interval: 180
        onTriggered: { root.prompt = null; root.submitted = false; root.restore(); }
    }

    function submit(text: string, chosen: bool): void {
        if (!enabled || blocked || IslandState.state !== "authentication") return;
        if (prompt) {
            if (submitted || /[\r\n\u0000]/.test(text) || (!prompt.confirm && !text)) return;
            submitted = true;
            bridge.write(prompt.id + ":1" + (chosen ? "1" : "0") + text + "\n");
        } else if (flow?.isResponseRequired) flow.submit(text);
    }
    function cancel(): void {
        if (prompt) {
            closeDelay.stop();
            if (!submitted) bridge.write(prompt.id + ":00\n");
            prompt = null;
            submitted = false;
        }
        if (flow && !flow.isCompleted) flow.cancelAuthenticationRequest();
        restore();
    }
    function receive(data): void {
        if (data.event === "ready") keyringReady = true;
        else if (data.event === "standby") keyringReady = false;
        else if (data.event === "request") {
            if ((active && !closeDelay.running) || blocked) {
                bridge.write(data.id + ":00\n");
                return;
            }
            submitted = false;
            prompt = data;
            present();
        } else if (data.event === "done" && prompt?.id === data.id) {
            submitted = true;
            closeDelay.restart();
        }
    }
    Process {
        id: bridge
        command: ["/bin/sh", decodeURIComponent(Qt.resolvedUrl("../scripts/pill-auth").toString().replace("file://",""))]
        stdinEnabled: true
        stdout: SplitParser {
            onRead: line => {
                try { root.receive(JSON.parse(line)); } catch(e) { bridge.running = false; }
            }
        }
        onExited: {
            root.keyringReady = false;
            if (root.prompt) { root.prompt = null; root.submitted = false; root.restore(); }
        }
        Component.onCompleted: if (root.enabled) running = true
    }
    Loader {
        id: agentLoader
        active: root.enabled
        sourceComponent: PolkitAgent {
            path: "/org/modesty/PolicyAgent"
            onAuthenticationRequestStarted: {
                if (root.prompt || root.blocked) { root.flow?.cancelAuthenticationRequest(); return; }
                if (isActive) root.present();
            }
            onIsActiveChanged: {
                if (root.prompt) return;
                if (isActive) root.present();
                else root.restore();
            }
        }
    }
    onBlockedChanged: if (blocked && active) cancel()
    Connections {
        target: IslandState
        function onMenuChanged() {
            if (IslandState.menu !== "authentication" && root.active) root.cancel();
        }
    }
}
