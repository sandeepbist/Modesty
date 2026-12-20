pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id:root
    readonly property string backend:Qt.resolvedUrl("../scripts/luma-voice.py").toString().replace("file://", "")
    property string phase:"idle"
    readonly property bool active:["starting","listening","finishing"].includes(phase)
    readonly property bool openAiLive: Preferences.lumaOpenAiLive
    readonly property bool liveMode: (openAiLive || Preferences.lumaGeminiLive) && Preferences.lumaVoiceAI && Preferences.searchAiEnabled
    readonly property bool desktopView: openAiLive && Preferences.lumaDesktopView && liveView
    property bool liveCapture:false
    readonly property bool liveView: Preferences.lumaLiveView && modelLed && liveMode
    property bool sharingView:false
    property string routingProblem:""
    property bool codexBusy:false
    function allowsView(claim:string):bool {
        return !!claim && claim===identity && liveView && windowAccess && liveCapture && held &&
            phase==="listening" && (session==="listen" || session==="working") && !IslandState.pillCovered;
    }
    property string plannerSession:""
    readonly property bool keepWarm:Preferences.lumaVoiceWarm&&!liveMode
    onLiveModeChanged:{
        if(handsFree)cancel();
        if(liveMode&&!active)stopWorker();
        else if(keepWarm)prepare();
    }
    property bool held:false
    property bool ready:false
    property bool workerStarted:false
    property bool refreshPending:false
    property bool available:true
    property string identity:""
    property int sequence:0
    property string transcript:""
    property string error:""
    property real level:0
    property real speechLevel:0
    readonly property bool windowControlConfigured: !Preferences.preview && Preferences.lumaVoice &&
        Preferences.lumaVoiceAI && Preferences.searchAiEnabled && Preferences.lumaVoiceWindows &&
        Preferences.lumaAccess==="full" && Preferences.lumaDesktop && Preferences.lumaSystem && Preferences.lumaWindowContext
    readonly property bool modelLed: Preferences.lumaCodexPlanner && windowControlConfigured
    property bool accessibilityReady: false
    Process {
        running: root.windowControlConfigured
        command: ["busctl", "--user", "set-property", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", "IsEnabled", "b", "true"]
        onExited: code => {
            root.accessibilityReady = code === 0;
            if (code !== 0 && root.windowControlConfigured)
                root.setupMessage = "Couldn’t enable desktop accessibility for text entry.";
        }
    }
    readonly property bool learning: modelLed && Preferences.lumaLearnShortcuts && !Session.isLocked()
    property var patterns: []
    property string patternSalt: Math.random().toString()
    property string activePattern: ""
    readonly property int learnedCount: patterns.filter(p=>p.ready).length
    onLearningChanged: if(!learning) forgetShortcuts()
    onModelLedChanged: if(handsFree) cancel()
    function forgetShortcuts():void {
        patterns=[];activePattern="";patternSalt=Math.random().toString();
    }
    function discardPattern():void {
        if(activePattern)patterns=patterns.filter(p=>p.key!==activePattern);
        activePattern="";
    }
    function repeatable(p:var):bool {
        if(!p.standalone || p.review || p.receiptExpired || !p.args)return false;
        if(["open_app","window_focus"].includes(p.name))
            return !!p.args.id && Apps.apps.some(app=>app.id===p.args.id);
        return ["workspace_switch","brightness","peace","nightlight"].includes(p.name);
    }
    function recall(next:var):var {
        activePattern="";
        if(!learning||next.afterNavigation||next.recoveredInterval!==undefined||next.text.length>180||
            next.text.endsWith("?")||mailContext.draft)return null;
        const phrase=next.text.toLowerCase().trim().replace(/\s+/g," ").replace(/[.!]+$/,"");
        activePattern=Qt.md5(patternSalt+phrase);
        const match=patterns.find(p=>p.key===activePattern);
        if(!match?.ready||!match.actions.every(repeatable))return null;
        trace("shortcut");
        return {event:"answer",text:"",actions:match.actions.map(p=>Object.assign({},p,{status:"pending"})),
            intent:"desktop",router:"learned",model:"",requests:0};
    }
    function settlePattern():void {
        const key=activePattern;
        activePattern="";
        if(!learning||!key)return;
        const previous=patterns.find(p=>p.key===key);
        const keep=patterns.filter(p=>p.key!==key);
        const steps=Luma.proposals;
        if(Luma.error||!["codex","learned"].includes(Luma.router)||!steps.length||steps.length>4||
            !steps.every(p=>p.status==="verified"&&repeatable(p))){
            if(previous)patterns=keep;
            return;
        }
        const actions=steps.map(p=>({name:p.name,args:p.args,label:p.label,review:false,standalone:true}));
        const ready=!!previous&&JSON.stringify(previous.actions)===JSON.stringify(actions);
        patterns=keep.concat([{key,actions,ready}]).slice(-48);
        if(ready&&!previous.ready)trace("learned");
    }
    readonly property string liveAction: {
        if(modelLed||phase!=="listening"||!Preferences.lumaDesktop)return "";
        const match=transcript.trim().match(/^(?:please )?(paused?|resumed?|play) (?:(?:my|the) )?(?:music|media)[.!]*$/i);
        return !match?"":match[1].toLowerCase().startsWith("pause")?"Pause music":"Play music";
    }
    property string session: "off"
    readonly property bool handsFree: session!=="off"
    readonly property bool awaitingCommand: session==="working" || session==="review" || session==="details"
    readonly property bool windowAccess: handsFree && windowControlConfigured && !Session.isLocked()
    property var mailContext: ({})
    property var windowContext: null
    property var commandTarget: null
    Timer {id:forgetWindow;onTriggered:root.windowContext=null}
    function rememberWindow(context:var):void {
        if(!windowAccess||!context)return;
        if(context.source&&context.target){
            for(const next of backlog){
                if(sameTarget(context.source,next.afterNavigation??next.target))
                    next.afterNavigation=context.target;
            }
        }
        windowContext=context;
        forgetWindow.interval=context.launch?8000:120000;
        forgetWindow.restart();
    }
    function sameTarget(a:var,b:var):bool {
        return a===b||!!(a&&b&&a.stableId&&a.stableId===b.stableId&&a.address===b.address&&
            a.pid===b.pid&&a.class===b.class&&a.title===b.title);
    }
    property string preparedMail: ""
    function prepareMail(kind:string):void {
        if(!windowAccess||!liveCapture||session!=="listen"||Luma.busy||backlog.length||preparedMail)return;
        if(kind!=="compose"&&kind!=="inbox")return;
        if(kind==="compose"&&mailContext.inbox&&mailContext.until>Date.now())return;
        if(Qt.openUrlExternally("https://mail.google.com/mail/"))
            preparedMail=kind;
    }
    property var shortcut: null
    property var backlog: []
    property string lastCommand: ""
    property string inFlight: ""
    property bool hasDetails: false
    property int lastTurn: 0
    property int executingTurn: 0
    function outcome(status:string, text:string):void {
        if(liveCapture&&liveProcess.running&&identity&&liveProcess.claim===identity&&!Session.isLocked()&&
                (executingTurn||status==="cancelled")){
            const detail=desktopView&&sharingView&&allowsView(identity)?text.slice(0,480):"";
            liveProcess.write(JSON.stringify({command:"result",id:identity,turn:executingTurn,status,text:detail})+"\n");
        }
        if(status!=="progress")executingTurn=0;
    }
    property double releasedAt: 0
    property int finalMs: 0
    property var recentEvents: []
    property double sessionStart: 0
    property bool reconnecting: false
    function trace(step:string):void {
        if(!handsFree||Session.isLocked()||![
            "starting","listening","reconnecting","network","setup-timeout","auth","quota","bad-response",
            "provider-error","planner-disconnected","codex-unavailable","codex-quota","invalid-plan","destination-app","destination-url",
            "microphone","microphone-disconnected","missing-key","key-unreadable","dependency","voice",
            "accepted","dispatch","routing","codex","codex_result","live_quota","live_auth","live_unavailable","live_ready",
            "web","folder","tab","observed","unverified","view","controls","navigate","no_accessibility","no_editor","editor","typing",
            "search","seek","select","clarify","desktop","background","pointer","guide","destination",
            "learned","shortcut","replan","drag","open_then_act","utility","early","live_tool","interrupt","check",
            "move","click","click_at","key","type","changed","unchanged","done","blocked","answer","error","stop"
        ].includes(step))return;
        if(step==="codex")codexBusy=true;
        if(["codex_result","answer","error","interrupt","stop"].includes(step))codexBusy=false;
        recentEvents=recentEvents.concat([{ms:Date.now()-sessionStart,step}]).slice(-40);
    }
    function toggleListening(): void {
        if(handsFree||active){cancel();return;}
        if(snapsActive){stopSnaps();return;}
        if(Luma.sharingWindow){Luma.cancel();return;}
        startHandsFree();
    }
    function startHandsFree(): void {
        if(active||handsFree||Preferences.preview||Session.isLocked()||Recorder.selecting)return;
        const blocked = !Preferences.lumaDesktop||!Preferences.lumaVoice ? "Voice control is off"
            : installing ? "Voice setup in progress" : Luma.busy ? "Luma is busy"
            : Luma.attachments.length||Luma.sharedText||CanvasState.hasDraft||CanvasState.pendingOpen ? "Finish your draft first" : "";
        if(blocked){error="";error=blocked;return;}
        if(IslandState.menuOpen)IslandState.closeMenu();
        if(IslandState.pillCovered)return;
        if(CanvasState.opened)CanvasState.close("escape");
        lastCommand="";session="listen";
        sessionStart=Date.now();recentEvents=[];trace("starting");
        if(windowAccess)Hyprland.refreshToplevels();
        if(handsFree)begin();
    }
    function endSession(): void {
        discardPattern();
        trace("stop");
        if(handsFree&&Luma.localSession)Luma.cancelShortcut();
        session="off";backlog=[];preparedMail="";mailContext={};inFlight="";shortcut=null;hasDetails=false;
        windowContext=null;commandTarget=null;forgetWindow.stop();
        lastCommand="";transcript="";commandFeedback.stop();
    }
    function stopCapture(): void {
        sharingView=false;routingProblem="";codexBusy=false;executingTurn=0;
        reconnecting=false;
        plannerSession="";
        if(liveCapture){
            liveCapture=false;ready=false;liveProcess.running=false;
        }else if(active)send("cancel");
        identity="";held=false;phase="idle";level=0;speechLevel=0;transcript="";
        timeout.stop();idle.restart();
    }
    function details(): void {
        if(!handsFree||session==="details"||Session.isLocked())return;
        if(!Luma.localSession){feedback("No details yet");return;}
        session="details";stopCapture();
        CanvasState.conversation();
        if(!CanvasState.opened&&!CanvasState.pendingOpen)cancel();
    }
    function feedback(label:string): void {
        lastCommand=label;
        if(label)commandFeedback.restart();else commandFeedback.stop();
    }
    function enqueue(data:var,text:string): void {
        if(data.turn && data.turn<=lastTurn)return;
        if(data.turn)lastTurn=data.turn;
        if(!data.early)transcript="";
        finalMs=data.finalMs||0;
        if(!text){preparedMail="";if(session==="listen")feedback("Could you repeat that?");return;}
        const prepared=preparedMail;preparedMail="";
        const control=text.toLowerCase().replace(/[.!?]+$/,"").trim();
        if(["stop listening","stop"].includes(control)){cancel();return;}
        if(["cancel","cancel that","never mind","clear queue"].includes(control)){
            outcome("cancelled","");
            discardPattern();
            backlog=[];inFlight="";hasDetails=false;mailContext={};codexBusy=false;
            windowContext=null;commandTarget=null;forgetWindow.stop();
            if(Luma.localSession)Luma.cancelShortcut();
            session="listen";feedback("Cancelled");return;
        }
        if(["show details","show me the details","open details"].includes(control)){details();return;}
        if(backlog.length>=8){feedback("Queue full · repeat later");return;}
        const window=windowAccess&&data.target===undefined?(Hyprland.activeToplevel??
            Hyprland.toplevels.values.find(w=>w.lastIpcObject?.focusHistoryID===0)):null;
        const info=window?.lastIpcObject;
        const target=info?{address:info.address,stableId:info.stableId,pid:info.pid,class:info.class,title:window.title}:
            windowAccess?data.target??null:null;
        trace("accepted");
        if(data.early)trace("early");
        if(data.liveTool)trace("live_tool");
        const afterNavigation=data.continuation&&windowContext?.source&&sameTarget(windowContext.source,target)
            ?windowContext.target:undefined;
        backlog=backlog.concat([{text,prepared,target,turn:data.turn||0,answer:data.shortcut??null,
            route:data.route,label:data.label,visualHint:liveView?data.visualHint:undefined,early:data.early,afterNavigation,
            recoveredInterval:data.recoveredInterval??undefined,at:Date.now()}]);
        dispatchNext();
    }
    function dispatchNext():void {
        if(session!=="listen" || !backlog.length || Luma.busy || Luma.autoLocal || Luma.cancelPending)return;
        if(Session.isLocked()||!Preferences.lumaDesktop){cancel();return;}
        const next=backlog[0];backlog=backlog.slice(1);
        if(Date.now()-next.at>60000){backlog=[];feedback("Old requests cleared");return;}
        feedback("");hasDetails=false;inFlight=next.text;session="working";executingTurn=next.turn;
        if(!mailContext.until||Date.now()>mailContext.until)mailContext={};
        mailContext=Object.assign({},mailContext,{prepared:next.prepared});
        commandTarget=next.target;
        if(windowAccess&&windowContext&&(windowContext.launch||sameTarget(windowContext.target,next.afterNavigation??next.target)))
            next.voiceContext=windowContext;
        windowContext=null;forgetWindow.stop();
        if(modelLed&&(!next.route||next.route==="plan"||next.route==="live_task"))next.answer=recall(next);
        const needsLayout=next.answer?.actions?.some(p=>p.name==="workspace_mode");
        shortcut=needsLayout?Object.assign({},next,{answer:null}):next;
        trace("dispatch");
        const sent=Luma.send(next.text,"auto",null,"local");
        shortcut=null;
        if(!sent){outcome("failed","Command unavailable");discardPattern();commandTarget=null;session="listen";inFlight="";backlog=[];feedback("Command unavailable");}
    }
    Timer {
        interval:70;repeat:true
        running:root.session==="working"||(root.session==="listen"&&root.backlog.length>0)
        onTriggered:{
            if(!running||Luma.busy||Luma.autoLocal)return;
            if(root.session==="listen"){root.dispatchNext();return;}
            if(Luma.proposals.some(p=>p.status==="requested"&&!p.receiptExpired))return;
            const pending=Luma.proposals.find(p=>p.status==="pending"||p.receiptExpired);
            if(pending){
                root.discardPattern();
                root.outcome("progress","Waiting for approval");
                root.session="review";root.hasDetails=true;
                root.inFlight=pending.name==="freefall"?"Window access":pending.label||"Review required";
                return;
            }
            const first=Luma.proposals[0];
            root.settlePattern();
            const last=Luma.proposals[Luma.proposals.length-1];
            if(!Luma.error&&last?.status==="verified"&&["open_app","window_focus"].includes(last.name)&&last.args?.id)
                root.rememberWindow({launch:last.args.id,origin:root.commandTarget});
            root.commandTarget=null;
            const verified=!!first&&Luma.proposals.every(p=>p.status==="verified");
            const failed=!!Luma.error||!!first&&!verified;
            const reply=(Luma.error||Luma.localReply||(verified?first.label:"Outcome unverified")).trim();
            root.outcome(failed?"failed":verified?"verified":"reported",
                         verified?Luma.proposals.map(p=>p.label).join(", "):reply);
            root.hasDetails=reply.length>32||reply.includes("\n");
            root.session="listen";root.inFlight="";
            root.feedback(reply.replace(/\s+/g," ").slice(0,64));
            root.dispatchNext();
        }
    }
    Timer {id:commandFeedback;interval:3200;onTriggered:root.lastCommand=""}
    readonly property bool snapsActive: snaps.running
    property bool zoomed: false
    function stopSnaps(): void { if(snaps.running)snaps.stdinEnabled=false; }
    function startSnaps(): bool {
        if(snaps.running||active||Session.isLocked()||Preferences.preview||!Preferences.lumaDesktop||!Preferences.lumaVoice)return false;
        if(handsFree)endSession();
        zoomed=false;snaps.stdinEnabled=true;snaps.running=true;
        return true;
    }
    Process {
        id: snaps
        command:["python3",Qt.resolvedUrl("../scripts/luma/snaps.py").toString().replace("file://","")]
        stdout:SplitParser {onRead:line=>root.zoomed=line==="in"}
        onExited:code=>{
            root.zoomed=false;
            if(code!==0&&!Session.isLocked())root.error="Snap zoom stopped. Check your microphone and desktop zoom.";
        }
    }
    property real loadSeconds:0
    property int peakMiB:0
    property string runtime:""
    readonly property string installer:Qt.resolvedUrl("../install.py").toString().replace("file://", "")
    property bool installed:false
    readonly property bool installing:setup.running
    readonly property bool checking:installationStatus.running
    property string setupMessage:""
    function checkInstallation():void {if(!installationStatus.running)installationStatus.running=true;}
    function install():void {
        if(installing||active||Preferences.preview||Session.isLocked())return;
        setupMessage="Setup window opened. Follow download progress there.";
        error="";refreshPending=false;stopWorker();setup.running=true;
    }
    Process {
        id:installationStatus;command:["python3",root.backend,"--status"]
        stdout:StdioCollector {onStreamFinished:{try{root.installed=!!JSON.parse(text).installed;}catch(e){root.setupMessage="Couldn't check voice installation.";}}}
    }
    Process {
        id:setup;command:["foot","--title=Luma voice setup","python3",root.installer,"--install-voice"]
        onExited:code=>{
            root.setupMessage=code===0?"Setup finished. Press Ctrl + backtick to start or stop listening.":code===130?"Setup cancelled. Voice settings unchanged.":"Setup interrupted or failed. Retry installation.";
            if(code===0){root.available=true;root.error="";Preferences.set("lumaVoice",true);if(root.keepWarm)root.prepare();}
            root.checkInstallation();
        }
    }
    readonly property string status:error||(!ready&&active?"Preparing voice…":phase==="starting"?"Opening microphone…":phase==="listening"?"Listening":phase==="finishing"?"Finishing…":"")
    signal started()
    signal submitted(string text)
    signal cancelled()
    IpcHandler {
        target:"voice"
        function liveViewAllowed(claim:string):bool {return root.allowsView(claim);}
        function desktopViewAllowed(claim:string):bool {return root.desktopView&&root.allowsView(claim);}
        function diagnostics():string {return JSON.stringify(root.recentEvents);}
        function forgetShortcuts():void {root.forgetShortcuts();}
        function status():string {return JSON.stringify({phase:root.phase,session:root.session,learning:root.learning,learnedCount:root.learnedCount,queued:root.backlog.length,windows:Preferences.lumaVoiceWindows,accessibilityReady:root.accessibilityReady,live:root.liveMode,openAiLive:root.openAiLive,desktopView:root.desktopView,liveTools:root.liveMode&&root.modelLed,routingProblem:root.routingProblem,codexBusy:root.codexBusy,liveView:root.liveView,sharingView:root.sharingView,codexPlanner:Preferences.lumaCodexPlanner&&Preferences.lumaVoiceAI&&Preferences.searchAiEnabled,ai:Preferences.lumaVoiceAI&&Preferences.searchAiEnabled,held:root.held,ready:root.ready,available:root.available,snapZoom:root.snapsActive,handsFree:root.handsFree,finalMs:root.finalMs,error:root.error,loadSeconds:root.loadSeconds,peakMiB:root.peakMiB,runtime:root.runtime});}
        function cancel():void {root.stopSnaps();root.cancel();}
        function refresh():bool {
            if(root.active||Session.isLocked()||Preferences.preview||!Preferences.lumaVoice)return false;
            if(worker.running){root.refreshPending=true;root.stopWorker();}
            else root.prepare();
            return true;
        }
    }

    function stopWorker():void {
        if(!worker.running)return;
        worker.running=false;shutdown.restart();
    }
    function prepare():void {
        if(installing||Preferences.preview||!Preferences.lumaVoice||Session.isLocked()||(liveMode&&(!active||handsFree)))return;
        if(!worker.running){ready=false;available=true;worker.running=true;}
        idle.restart();
    }
    function begin():void {
        if(installing||held||active||!Preferences.lumaVoice||Preferences.preview||Session.isLocked()||(Luma.busy&&!(handsFree&&Luma.localSession))||Recorder.selecting){
            if(handsFree&&!active)endSession();
            return;
        }
        stopSnaps();
        if(!handsFree){CanvasState.show();if(!CanvasState.opened)return;}
        lastTurn=0;releasedAt=0;
        error="";transcript="";level=0;speechLevel=0;held=true;identity=Date.now().toString(36)+"-"+(++sequence);phase="starting";
        if(handsFree&&(openAiLive||Preferences.lumaGeminiLive)){
            if(!liveMode){fail("Enable AI for live voice");return;}
            liveCapture=true;ready=false;runtime=openAiLive?"gpt-live-1.2":"gemini-live";
            timeout.interval=16000;timeout.restart();
            if(!liveProcess.running)startLive();
            return;
        }
        if(!handsFree)started();
        prepare();
        if(workerStarted)send("start");
        timeout.interval=60000;timeout.restart();
    }
    function startLive():void {
        liveProcess.claim=identity;
        liveProcess.running=true;
    }
    Process {
        id:liveProcess
        property string claim:""
        command:["python3",Qt.resolvedUrl("../scripts/luma-live.py").toString().replace("file://","")]
        stdinEnabled:true
        onStarted:{
            if(!root.liveCapture||claim!==root.identity){running=false;return;}
            write(JSON.stringify({command:"start",id:claim,live:true,openai:root.openAiLive,desktopView:root.desktopView,windows:root.windowAccess,modelLed:root.modelLed,liveView:root.liveView&&root.windowAccess,
                applications:root.modelLed?[]:Apps.apps.map(a=>({id:a.id,name:a.name}))})+"\n");
        }
        stdout:SplitParser {onRead:line=>{
            if(!root.liveCapture)return;
            try{root.receive(JSON.parse(line));}catch(e){root.fail("Invalid live voice response");}
        }}
        onExited:{
            if(!root.liveCapture)return;
            if(claim!==root.identity)root.startLive();
            else root.fail("Live voice disconnected");
        }
    }
    function send(command:string):void {
        if(!workerStarted||!worker.running||!identity)return;
        const message={command,id:identity};
        if(command==="start"&&Preferences.lumaDesktop){
            message.applications=Apps.apps.map(a=>({id:a.id,name:a.name}));
            message.handsFree=handsFree;message.continuous=handsFree;
        }
        worker.write(JSON.stringify(message)+"\n");
    }
    function release():void {
        if(handsFree){cancel();return;}
        held=false;
        if(!active||phase==="finishing")return;
        releasedAt=Date.now();
        phase="finishing";send("stop");level=0;timeout.interval=ready?30000:120000;timeout.restart();
    }
    function cancel():void {
        const local=handsFree;
        const capture=active;
        stopCapture();endSession();error="";
        if(local&&CanvasState.pendingOpen)CanvasState.close("escape");
        if(!local&&capture)cancelled();
    }
    function fail(message:string):void {
        stopCapture();endSession();error=message;
    }
    function receive(data:var):void {
        if(data.event==="ready"){
            ready=true;available=true;loadSeconds=data.loadSeconds||0;peakMiB=data.peakMiB||0;runtime=data.runtime||"cpu";
            if(phase==="finishing"){timeout.interval=30000;timeout.restart();}
            return;
        }
        if(data.event==="unavailable"){available=false;ready=false;fail(data.text||"Voice unavailable");root.stopWorker();return;}
        if(!identity||data.id!==identity||!active)return;
        if(data.event==="reconnecting"&&liveCapture&&held){
            trace("reconnecting");trace(data.reason);
            sharingView=false;reconnecting=true;ready=false;phase="starting";transcript="";preparedMail="";level=0;speechLevel=0;
            timeout.interval=16000;timeout.restart();
        }
        else if(data.event==="view")sharingView=allowsView(data.id)&&data.sharing===true;
        else if(data.event==="listening"&&held){
            trace("listening");reconnecting=false;
            if(liveCapture){
                plannerSession=data.plannerSession||"";
                runtime=data.runtime||(plannerSession?"gemini-live-tools":"gemini-live");
                ready=true;available=true;
            }
            phase="listening";if(handsFree)timeout.stop();
        }
        else if(liveCapture&&handsFree&&data.event==="routing"){
            routingProblem=!data.reason?"":data.reason==="quota"?"quota":data.reason==="auth"?"auth":"unavailable";
            trace("live_"+(routingProblem||"ready"));
        }
        else if(liveCapture&&handsFree&&["interrupt","revised","overflow"].includes(data.event)){
            trace("interrupt");
            enqueue({},"cancel");
            if(data.event==="revised")feedback("Speech changed · please repeat");
            if(data.event==="overflow")feedback("Queue full · please repeat");
        }
        else if(data.event==="missed"&&openAiLive&&session==="listen")feedback("No task received · Please repeat");
        else if(data.event==="caption"&&openAiLive&&session==="listen"&&!transcript&&!backlog.length){
            feedback((data.text||"").trim().slice(-96));
        }
        else if(data.event==="prepareMail")prepareMail(data.kind);
        else if(data.event==="partial")transcript=(data.text||"").slice(0,6000);
        else if(data.event==="level"&&held){
            level=Math.max(0,Math.min(1,data.value||0));
            speechLevel=(data.speech??(level>.35))?level:0;
        }
        else if(data.event==="error"){trace(data.reason||"error");fail(data.text||"Voice failed. Request not submitted.");}
        else if(data.event==="final"){
            const text=(data.text||"").trim().slice(0,6000);
            if(handsFree){enqueue(data,text);return;}
            finalMs=releasedAt?Math.max(0,Date.now()-releasedAt):0;
            identity="";held=false;phase="idle";level=0;timeout.stop();idle.restart();
            shortcut=data.shortcut?{text,answer:data.shortcut}:null;
            if(text){transcript=text;submitted(text);}else error="No speech heard. Try again.";
            shortcut=null;
        }
    }
    Process {
        id:worker;command:["python3",root.backend];stdinEnabled:true
        onStarted:{root.workerStarted=true;if(root.active&&!root.liveCapture){root.send("start");if(!root.held)root.send("stop");}}
        stdout:SplitParser {onRead:line=>{if(root.liveCapture)return;try{root.receive(JSON.parse(line));}catch(e){}}}
        onExited:{shutdown.stop();root.workerStarted=false;if(root.liveCapture)return;root.ready=false;if(root.active)root.fail("Voice stopped. Your request was not submitted.");if(root.refreshPending){root.refreshPending=false;root.prepare();}}
    }
    // Bound shutdown if a native inference call delays termination.
    Timer {id:shutdown;interval:3000;onTriggered:if(worker.running)worker.signal(9)}
    Timer {id:idle;interval:180000;onTriggered:{if(root.active||root.keepWarm){restart();return;}root.stopWorker();}}
    Timer {id:timeout;interval:60000;onTriggered:{if(root.handsFree)root.fail("Voice connection timed out");else root.fail(root.phase==="finishing"?"Voice took too long. Request not submitted.":"Voice reached its 60-second limit. Try a shorter request.");}}
    Connections {
        target:CanvasState
        function onOpenedChanged(){
            if(root.session!=="details"){
                if(!CanvasState.opened||root.handsFree)root.cancel();
                return;
            }
            if(CanvasState.opened)return;
            if(Session.isLocked()||IslandState.pillCovered||!Luma.localSession||
                    ["lock","shutdown","protection-loss","mode-change","target-gone","monitor-gone","focus-replaced"].includes(CanvasState.closeReason)){root.cancel();return;}
            if(!Luma.busy&&!Luma.autoLocal&&Luma.proposals.some(p=>p.status==="pending")){
                Luma.cancelShortcut();root.backlog=[];root.inFlight="";root.session="listen";root.hasDetails=false;
                root.feedback("Dismissed");
            }else root.session="working";
            root.begin();
        }
    }
    Connections {target:Session;function onLockedChanged(){if(Session.isLocked()){root.stopSnaps();root.cancel();root.recentEvents=[];if(!root.keepWarm)root.stopWorker();}else if(root.keepWarm)root.prepare();}}
    Connections {
        target:Preferences
        ignoreUnknownSignals:true
        function onLumaDesktopChanged(){if(!Preferences.lumaDesktop){root.stopSnaps();if(root.handsFree)root.cancel();}}
        function onLumaVoiceChanged(){if(!Preferences.lumaVoice){root.stopSnaps();root.cancel();root.stopWorker();}else if(root.keepWarm)root.prepare();}
        function onLumaLiveViewChanged(){if(root.handsFree)root.cancel();}
        function onLumaDesktopViewChanged(){if(root.handsFree)root.cancel();}
        function onLumaOpenAiLiveChanged(){if(root.handsFree)root.cancel();}
        function onLumaVoiceWindowsChanged(){if(root.handsFree)root.cancel();}
        function onLumaWindowContextChanged(){if(root.handsFree)root.cancel();}
        function onLumaSystemChanged(){if(root.handsFree)root.cancel();}
        function onLumaAccessChanged(){if(root.handsFree)root.cancel();}
        function onLumaCodexPlannerChanged(){if(root.handsFree)root.cancel();}
        function onLumaVoiceAIChanged(){if(root.handsFree)root.cancel();}
        function onSearchAiEnabledChanged(){if(root.handsFree)root.cancel();}
        function onLumaVoiceWarmChanged(){if(root.keepWarm)root.prepare();else idle.restart();}
    }
    Component.onCompleted:if(keepWarm)prepare()
}
