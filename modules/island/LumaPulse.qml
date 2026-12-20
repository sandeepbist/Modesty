import QtQuick
import qs.services
import qs.components
import qs.theme

Item {
    id: root
    objectName: "lumaPulse"
    required property bool available
    readonly property var proposal: Luma.proposals[0]
    readonly property bool layout: proposal?.name==="workspace_mode"
    readonly property bool review: CanvasState.opened && proposal?.status==="pending" && !Luma.autoLocal &&
                                   (layout || proposal.name==="freefall" || proposal.name==="snaps")
    readonly property bool working: Luma.busy && !Luma.previewActive
    readonly property bool requested: available && !Session.isLocked() && (Voice.active || Voice.handsFree || Voice.snapsActive || working || review || receipt.running || failure.running)
    readonly property real amount: reveal.progress
    readonly property bool stoppable: Voice.handsFree || Luma.sharingWindow || Voice.snapsActive
    readonly property string detail: !Voice.handsFree || Voice.session==="details" ? ""
        : Voice.desktopView && Voice.sharingView ? "Sharing full screen · " + (Voice.codexBusy ? "Codex planning" : "Tap to stop")
        : working && Luma.status==="Sharing focused window" ? "Sharing window · Tap to stop"
        : Voice.session==="review" ? "Review · Say “show details”"
        : Voice.sharingView ? "Sharing window · " + (Voice.codexBusy ? "Codex planning" : Voice.backlog.length ? Voice.backlog.length+" queued" : "Tap to stop")
        : Voice.codexBusy ? "Codex planning · Listening"
        : Voice.routingProblem==="quota" ? "Live quota reached · View paused"
        : Voice.routingProblem==="auth" ? "Check Gemini access · View paused"
        : Voice.routingProblem ? "Live tools offline · View paused"
        : Voice.backlog.length ? Voice.backlog.length+" queued"
        : Voice.session==="working" ? (Voice.reconnecting ? "Working" : "Working · Listening")
        : Voice.liveView && Voice.liveCapture && Voice.phase==="listening" ? "Live view paused · Tap to stop"
        : Voice.hasDetails && Voice.lastCommand ? "Say “show details”" : ""
    readonly property string caption: displayed + (detail ? " · "+detail : "") + (stoppable ? " · Stop" : "")
    readonly property string spoken: Voice.transcript.replace(/\s+/g," ").trim()
    readonly property string label: Luma.sharingWindow ? "Sharing window"
        : Voice.snapsActive ? (Voice.zoomed ? "Snaps · 2×" : "Snaps")
        : review && proposal.name==="snaps" ? "Review mic"
        : review ? (layout ? "Review layout" : "Review sharing")
        : Voice.session==="details" ? (working ? "Working" : "Mic paused")
        : Voice.reconnecting ? "Reconnecting…"
        : Voice.handsFree ? spoken || Voice.lastCommand || Voice.inFlight || (Voice.ready ? "Listening" : "Preparing")
        : Voice.active ? Voice.liveAction || (Voice.ready ? "Listening" : "Preparing")
        : working ? (Luma.phase==="composing" ? "Writing" : Luma.phase==="reading" ? "Reading" :
                    Luma.phase==="acting" ? (layout ? Luma.status : "Taking action") : "Understanding")
        : failure.running ? Voice.error : receipt.running ? "Done" : ""
    property string displayed: ""
    property bool expandedSession: false
    function sync(): void {
        if (Voice.handsFree) expandedSession=true;
        if (requested && label) displayed=label;
        if (!requested && amount===0) { displayed=""; expandedSession=false; }
    }
    onLabelChanged: sync()
    onRequestedChanged: sync()
    onAmountChanged: if (!amount) sync()
    Component.onCompleted: sync()
    readonly property real labelWidth: Math.min(Math.max(0,parent.width-124),expandedSession ? 328 : 170)
    width: labelWidth
    height: Preferences.barHeight + (expandedSession ? 49 * amount : 0)
    visible: amount>0
    FrameSpring {
        id: reveal; owner: root.parent
        targetValue: root.requested ? 1 : 0
        frequency: root.requested ? 1.72 : 1.98
        dampingRatio: .83
        minimumValue: 0; maximumValue: 1; positionTolerance: .001
    }
    Timer { id: failure; interval: 4500 }
    Connections {
        target: Voice
        function onHandsFreeChanged() { root.sync(); }
        function onErrorChanged() {
            if (Voice.error && !CanvasState.opened && !Session.isLocked()) failure.restart();
            else failure.stop();
        }
    }
    Timer { id: receipt; interval: 1200 }
    Connections {
        target: Luma
        function onAnswered() {
            if(["workspace_mode","freefall"].includes(Luma.router)&&!Luma.error)receipt.restart();
        }
    }

    readonly property real presence: Tokens.smoothStep((amount-.37)/.63)
    readonly property bool lit: expandedSession || Voice.handsFree
    Item {
        id: orb
        objectName: "voiceOrb"
        visible: root.lit && root.visible
        opacity: root.presence
        width: 96; height: 96
        x: -18
        anchors.verticalCenter: parent.verticalCenter
        property color accent: Theme.accent
        property color secondary: Theme.secondary
        property real phase: 0
        property real energy: 0
        FrameAnimation {
            running: orb.visible && root.requested && Preferences.lumaEffects && !Tokens.reducedMotion && root.Window.window?.visible===true
            onTriggered: {
                const goal=Voice.phase==="listening" ? Math.sqrt(Voice.speechLevel) : 0;
                const dt=Math.min(.05,frameTime);
                orb.energy+=(goal-orb.energy)*(1-Math.exp(-dt/(goal>orb.energy ? .085 : .32)));
                orb.phase=(orb.phase+dt*(.65+orb.energy*3.6+orb.thinking*1.4))%(2*Math.PI);
            }
            onRunningChanged: if(!running) orb.energy=0
        }
        property real thinking: root.working ? 1 : 0
        Behavior on thinking {enabled:orb.visible&&!Tokens.reducedMotion;NumberAnimation {duration:420}}
        Canvas {
            id: glass
            anchors.centerIn: parent
            width: 54; height: width
            visible: !glow.visible || glow.status!==ShaderEffect.Compiled
            readonly property real t: visible ? orb.phase : 0
            onTChanged: requestPaint()
            onVisibleChanged: if(visible) requestPaint()
            onPaint: {
                const ctx=getContext("2d");
                ctx.reset();
                const r=width/2;
                ctx.translate(r,r);
                const body=ctx.createRadialGradient(0,-5,1,0,0,r);
                body.addColorStop(0,"#0a0a0e");
                body.addColorStop(.83,"#1b1d23");
                body.addColorStop(.96,"#41454b");
                body.addColorStop(1,"#d6e2ec");
                ctx.fillStyle=body;
                ctx.beginPath();ctx.arc(0,0,r,0,Math.PI*2);ctx.fill();ctx.clip();
                const light=ctx.createLinearGradient(-r,0,r,0);
                light.addColorStop(0,Theme.accent);
                light.addColorStop(.38,"#ffffff");
                light.addColorStop(.62,"#ffffff");
                light.addColorStop(1,Theme.secondary);
                const bend=2+orb.energy*14;
                ctx.beginPath();ctx.moveTo(-r,-1);
                ctx.bezierCurveTo(-9,bend*Math.sin(t*2),9,bend*Math.cos(t*2),r,1);
                ctx.strokeStyle=light;
                for(const w of [16,9,5,2]){
                    ctx.lineWidth=w;
                    ctx.globalAlpha=w===2 ? 1 : .8/w;
                    ctx.stroke();
                }
            }
        }
        ShaderEffect {
            id: glow
            anchors.fill: parent
            visible: orb.GraphicsInfo.api!==GraphicsInfo.Software && Preferences.lumaEffects
            property color accent: orb.accent
            property color secondary: orb.secondary
            property color highlight: Theme.light ? "#ffffff" : Theme.text
            property real phase: orb.phase
            property real energy: orb.energy
            property real thinking: orb.thinking
            fragmentShader: Qt.resolvedUrl("../../assets/shaders/luma-orb.frag.qsb")
        }
    }
    PanelText {
        id: words
        objectName: "voiceCaption"
        x: root.lit ? 72 : 0
        width: Math.max(0,parent.width-x)
        height: parent.height
        horizontalAlignment: root.lit ? Text.AlignLeft : Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Tokens.textSize(root.expandedSession ? 16 : 12)
        font.weight: Font.Medium
        y: -10*note.opacity
        elide: root.spoken ? Text.ElideLeft : Text.ElideRight
        property real fade: 1
        opacity: root.presence*fade
    }
    PanelText {
        id: note
        anchors.left: words.left; anchors.right: words.right
        anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: 14
        horizontalAlignment: words.horizontalAlignment
        font.pixelSize: Tokens.textSize(12)
        color: Theme.subtext
        opacity: root.detail ? root.presence : 0
        Behavior on opacity {enabled:!Tokens.reducedMotion;NumberAnimation{duration:220;easing.type:Easing.InOutSine}}
        onOpacityChanged: if(!opacity)text=""
        Connections {target:root;function onDetailChanged(){if(root.detail)note.text=root.detail;}}
        Component.onCompleted: text=root.detail
    }
    function updateWords(): void {
        if (!requested || amount<.5 || Tokens.reducedMotion || !displayed) {
            swap.stop();words.text=displayed;words.fade=1;
        } else if (!fadingOut.running && words.text!==displayed) swap.restart();
    }
    onDisplayedChanged: updateWords()
    Connections {target:Tokens;function onReducedMotionChanged(){if(Tokens.reducedMotion)root.updateWords();}}
    SequentialAnimation {
        id: swap
        NumberAnimation { id:fadingOut; target:words; property:"fade"; to:0; duration:115; easing.type:Easing.InOutSine }
        ScriptAction {script: words.text=root.displayed}
        NumberAnimation { target:words; property:"fade"; to:1; duration:295; easing.type:Easing.OutSine }
    }
}
