pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import qs.theme

Singleton {
    id: root
    readonly property string backend: Qt.resolvedUrl("../scripts/luma-assistant.py").toString().replace("file://", "")
    property var messages: []
    property var conversations: []
    property string conversationId: ""
    property bool purgeCache: false
    property string streamId: ""
    property string streamedText: ""
    property var proposals: []
    property var citations: []
    property var fileResults: []
    property bool liveMetrics:false
    property var attachments: []
    property string sharedText: ""
    property var currentWindow: null
    property string phase: "idle"
    property string status: ""
    property string error: ""
    property real retryAt:0
    property real retryNow:Date.now()
    readonly property int retrySeconds:Math.max(0,Math.ceil(retryAt-retryNow/1000))
    property string router: ""
    property string intent: "auto"
    property string answerModel: ""
    property string memory: ""
    property string memoryError: ""
    property bool loaded: Preferences.preview
    property bool previewActive:false
    readonly property bool busy: worker.running||previewActive
    property string pendingPayload: ""
    property string pendingSave: ""
    property string pendingMemory: ""
    property bool clearing: false
    property bool cancelPending: false
    readonly property bool savingMemory: memoryWriter.running
    property bool received: false
    property int sequence: 0
    property var pendingTask:null
    property real taskExpires:0
    property var recentTasks:[]
    property string proposalBatch:""
    property bool autoLocal:false
    property bool localSession:false
    property string localReply:""
    function cancelShortcut():void {
        if(!localSession)return;
        if(proposalBatch)DesktopActions.cancelNavigation(proposalBatch);
        streamFlush.stop();streamedText="";pendingPayload="";
        localSession=false;localReply="";currentWindow=null;autoLocal=false;proposals=[];received=true;
        if(worker.running){cancelPending=true;worker.running=false;}
        phase="idle";status="";
    }
    function applyAfterReceipt():void {
        if(root.proposals.some(p=>p.receiptExpired||["failed","refused","conflict"].includes(p.status))){
            root.proposals=root.proposals.map(p=>p.status==="pending"?Object.assign({},p,{status:"refused"}):p);
            root.autoLocal=false;
            return;
        }
        if(root.proposals.some(p=>p.status==="requested"))return;
        const next=root.proposals.findIndex(p=>p.status==="pending");
        if(next>=0){root.apply(next);return;}
        root.autoLocal=false;
    }
    function applyAutomatic():void {
        if(!autoLocal)return;
        const batch=proposalBatch;
        Qt.callLater(()=>{
            if(batch!==root.proposalBatch||!root.autoLocal)return;
            if(root.localSession&&!Voice.handsFree){root.cancelShortcut();return;}
            if(root.localSession&&root.proposals.length>1){root.applyAfterReceipt();return;}
            for(let i=0;i<root.proposals.length;i++)root.apply(i);
            root.autoLocal=false;
            if(root.proposals.some(p=>p.status==="failed")){root.error=Reminders.error||"Couldn’t apply part of this request. Check the device or feature availability.";root.phase="error";}
        });
    }
    property var execution:[]
    property string taskToken:""
    property int requestCount:0
    property var usage:({})
    function refreshUsage():void {if(!usageReader.running)usageReader.running=true;}
    function turn(role: string,text: string,hidden: bool,presentation:var,sources:var): var {return {id:Date.now().toString(36)+"-"+(++sequence),role,text,hidden:!!hidden,presentation:presentation||{},citations:sources||[],execution:[]};}
    signal answered()

    IpcHandler {
        target:"luma"
        function ask(query: string): bool {return root.send(query,"auto");}
        function clear(): void {root.clear();}
        function snapshot():string {return JSON.stringify(Session.isLocked()?{ok:false,error:"Unlock before reading desktop context"}:root.context());}
        function execute(value:string):string {
            if(Preferences.preview||Session.isLocked()||!Preferences.lumaDesktop||!Preferences.lumaSystem)return JSON.stringify({ok:false,error:"System execution unavailable"});
            try{
                const action=JSON.parse(value);
                if(action.voiceBatch&&(!root.localSession||!Voice.handsFree||root.proposalBatch!==action.voiceBatch))
                    return JSON.stringify({ok:false,error:"Voice request cancelled"});
                const result=DesktopActions.execute(action,action.operationId||"",action.voiceBatch);
                return JSON.stringify(Object.assign({},result,{services:root.context()}));}
            catch(e){return JSON.stringify({ok:false,error:"Invalid native operation"});}
        }
        function voiceWindowAllowed(batch:string):bool {
            return !!batch&&root.localSession&&root.proposalBatch===batch&&root.busy&&!root.cancelPending&&Voice.windowAccess;
        }
        function receipt(ticket:string):string {return JSON.stringify(DesktopActions.receipt(ticket));}
        function status(): string {return JSON.stringify({busy:root.busy,phase:root.phase,messages:root.messages.length,proposals:root.proposals.length,actions:root.proposals.map(p=>({name:p.name,status:p.status})),error:root.error,router:root.router,intent:root.intent,model:root.answerModel,requests:root.requestCount,access:Preferences.lumaAccess,appearance:Theme.light?"light":"dark",awake:KeepAwake.active,awakeUntil:KeepAwake.until});}
    }
    function receipts(entries:var):var {
        return (entries||[]).slice(-24).map(e=>({at:e.at||Date.now()/1000,tool:{name:e.tool?.name||"",purpose:e.tool?.purpose||"",path:e.tool?.path||"",argv:e.tool?.argv||[],uri:e.tool?.uri||"",action_name:e.tool?.action_name||"",action_args:e.tool?.action_args||"",id:e.tool?.id||"",operation:e.tool?.operation||""},result:{ok:e.result?.ok===true,status:e.result?.status||"",id:e.result?.id||"",revision:e.result?.revision||0,ticket:e.result?.ticket||"",error:e.result?.error||"",path:e.result?.path||"",exitCode:e.result?.exitCode??null,stdout:(e.result?.stdout||"").slice(0,2000),stderr:(e.result?.stderr||"").slice(0,2000),note:e.result?.note||""}}));
    }
    function context(): var {
        if(Session.isLocked())return {ok:false,error:"Unlock before reading desktop context"};
        const metadata=Notes.items.map(n=>({id:n.id,title:n.title,createdAt:n.createdAt,updatedAt:n.updatedAt,status:n.status,pinned:n.pinned,revision:n.revision,dirty:Notes.isDirty(n.id)}));
        return {volume:Math.round(Audio.volume*100),muted:Audio.muted,brightness:Math.round(SystemInfo.brightness*100),
            appearance:Theme.light?"light":"dark",palette:Theme.paletteName,palettes:Object.keys(Theme.palettes),awake:KeepAwake.active,awakeUntil:KeepAwake.until,
            reminders:Reminders.items.filter(r=>!r.done).map(r=>({id:r.id,title:r.title,date:r.date,time:r.time,dueAt:r.at||0,repeat:r.repeat,zone:r.zone,revision:r.revision})),reminderRevision:Reminders.revision,
            notes:metadata,activeNoteId:Notes.activeId,notesLoaded:Notes.loaded,notesError:Notes.error,
            peace:Notifications.dnd,nightlight:Display.nightLight,
            audioOutputs:Audio.outputs.map(n=>({id:DesktopActions.deviceId(n),name:n.description||n.name,default:n===Audio.sink,muted:n.audio.muted,volume:Math.round(n.audio.volume*100)})),
            audioInputs:Audio.inputs.map(n=>({id:DesktopActions.deviceId(n),name:n.description||n.name,default:n===Audio.source,muted:n.audio.muted,volume:Math.round(n.audio.volume*100)})),
            wifi:{available:Wireless.available,enabled:Wireless.enabled,hardwareEnabled:Wireless.hardwareEnabled,connected:Wireless.connectedName,busy:Wireless.busy},
            networks:Wireless.networks.map(n=>({id:DesktopActions.networkId(n),name:n.name,connected:n.connected,known:n.known})),
            bluetooth:{available:Radio.available,enabled:Radio.enabled,busy:Radio.busy},bluetoothDevices:Radio.devices.map(d=>({id:d.dbusPath,name:d.name,connected:d.connected,paired:d.paired})),
            recording:{phase:Recorder.phase,active:Recorder.active,error:Recorder.status.error||""},notifications:Notifications.list.filter(n=>!n.closing).map(n=>({id:String(n.serial),app:n.appName,title:n.summary})),
            wallpapers:SystemInfo.wallpapers.map(w=>({path:w.path,name:w.name||""})),wallpaper:SystemInfo.wallpaper,
            monitors:Display.monitors.map(m=>({id:m.name,width:m.width,height:m.height,scale:m.scale,availableModes:m.availableModes})),displayPending:Display.pending,
            preferences:DesktopActions.preferenceKeys.reduce((values,key)=>{values[key]=Preferences[key];return values;},{}),updates:Updates.state,
            media:{title:Media.title,artist:Media.artist,playing:Media.playing,hasSession:Media.hasSession,identity:Media.active?.identity||"",id:Media.active?.dbusName||"",canPlay:Media.active?.canPlay||false,canPause:Media.active?.canPause||false,
                players:Media.players.map(p=>({id:p.dbusName,identity:p.identity,title:p.trackTitle,playing:p.isPlaying,canPlay:p.canPlay,canPause:p.canPause,canSeek:p.canSeek,canRepeat:p.loopSupported,canShuffle:p.shuffleSupported,length:p.length,position:p.position}))},focus:{phase:FocusTimer.phase,duration:FocusTimer.duration,remaining:FocusTimer.remaining},
            agents:AgentWork.tasks.map(t=>({provider:t.provider,state:t.waiting?"waiting":"working"}))};
    }
    readonly property bool pageAvailable:CanvasState.opened&&CanvasState.privateSession&&LumaCapture.privateReady&&LumaCapture.generation===CanvasState.identity&&LumaCapture.inputDestination!=="closed"&&!LumaCapture.busy&&Preferences.lumaWindowContext&&Preferences.searchAiEnabled&&loaded&&!Preferences.preview&&!Session.isLocked()&&!Voice.active&&!Voice.error&&!busy&&!cancelPending
    function analyzePage(instruction:string):bool {
        if(!pageAvailable)return false;
        return send(instruction.trim()||"Explain this page and answer any questions shown. State any missing context.","conversation",{kind:"analyze_page",generation:CanvasState.identity});
    }
    function send(query: string,requestIntent: string,requestContext:var,spoken:var): bool {
        query=query.trim().slice(0,6000);
        if(!query||busy||cancelPending||!loaded||Preferences.preview||Session.isLocked())return false;
        const local=spoken==="local";
        const voiceAI=local&&Preferences.lumaVoiceAI&&Preferences.searchAiEnabled;
        if(local&&(!Preferences.lumaDesktop||attachments.length||sharedText))return false;
        if(requestContext&&!pageAvailable)return false;
        localSession=local;localReply="";
        error="";currentWindow=null;proposals=[];citations=[];fileResults=[];liveMetrics=false;execution=[];taskToken="";router="";intent="auto";answerModel="";received=false;autoLocal=false;requestCount=0;streamId="";streamedText="";
        const shortcut=spoken&&Preferences.lumaDesktop&&!attachments.length&&!sharedText&&requestIntent==="auto"&&Voice.shortcut?.text===query?Voice.shortcut.answer:null;
        const message=turn("user",local?"Hands-free shortcut":query,local);
        pendingPayload=shortcut?"":requestContext?JSON.stringify({query,requestContext,model:Preferences.searchAiModel,aiEnabled:Preferences.searchAiEnabled,currentWindowAllowed:Preferences.lumaWindowContext}):JSON.stringify({query,intent:requestIntent||"auto",voice:spoken===true||local,voiceSession:local,voiceWindows:local&&Voice.windowAccess,voiceTarget:local&&Voice.windowAccess?Voice.shortcut?.target:null,
            recoveredInterval:local?Voice.shortcut?.recoveredInterval:undefined,
            plannerSession:local&&Voice.windowAccess?Voice.plannerSession:undefined,
            liveRoute:local&&Voice.windowAccess?Voice.shortcut?.route:undefined,
            visualHint:local&&Voice.liveView&&Voice.windowAccess?Voice.shortcut?.visualHint:undefined,
            liveEarly:local?Voice.shortcut?.early:undefined,
            liveLabel:local&&Voice.windowAccess?Voice.shortcut?.label:undefined,
            afterNavigation:local&&Voice.windowAccess?Voice.shortcut?.afterNavigation:undefined,
            voiceContext:local&&Voice.windowAccess?Voice.shortcut?.voiceContext:null,mailContext:local&&Voice.windowAccess?Voice.mailContext:{},codexPlanner:voiceAI&&Preferences.lumaCodexPlanner,voiceBatch:local?message.id:"",localOnly:local&&!voiceAI,applications:Preferences.lumaDesktop?Apps.apps.map(a=>({id:a.id,name:a.name})):[],history:local?[]:messages,attachments,sharedText,model:Preferences.searchAiModel,
            useJev:Preferences.lumaJev,systemAccess:Preferences.lumaSystem,accessMode:local?"review":Preferences.lumaAccess,localFiles:Preferences.lumaLocalFiles,web:Preferences.lumaWeb,desktop:Preferences.lumaDesktop,context:Preferences.lumaDesktop&&(!local||voiceAI)?context():{},taskContext:Preferences.lumaDesktop&&!local?{recentTasks,pendingTask,taskExpires}:{},pendingTask:!local&&Preferences.lumaDesktop&&Date.now()<taskExpires?pendingTask:null,aiEnabled:Preferences.searchAiEnabled,currentWindowAllowed:Preferences.lumaWindowContext});
        if(spoken)message.requestKind="voice";
        if(requestContext)message.requestKind="analyze_page";
        if(!local)messages=messages.concat([message]).slice(-16);
        proposalBatch=message.id;
        if(shortcut){receive(shortcut);applyAutomatic();return true;}
        phase="routing";status="Understanding";
        worker.command=["python3",backend,"chat"];worker.running=true;
        return true;
    }
    signal cancelPreview()
    function beginPreview(query:string):bool {
        if(busy||Preferences.preview||Session.isLocked()||attachments.length||sharedText)return false;
        localSession=false;localReply="";previewActive=true;received=false;autoLocal=false;requestCount=0;proposals=[];citations=[];fileResults=[];liveMetrics=false;error="";streamId="";streamedText="";
        messages=messages.concat([turn("user",query)]).slice(-16);phase="composing";status="Finishing answer";return true;
    }
    function finishPreview():void {
        previewActive=false;
        if(!received)recordFailure("Assistant stopped before answering.");
        status="";refreshUsage();save();
    }
    function usePreview(query:string,answer:var):bool {
        if(busy||!loaded||Preferences.preview||Session.isLocked()||attachments.length||sharedText||!answer?.text||!["research","writing","conversation"].includes(answer.intent))return false;
        messages=messages.concat([turn("user",query),turn("assistant",answer.text,false,answer.presentation,answer.citations)]).slice(-16);
        streamFlush.stop();streamId="";streamedText="";currentWindow=null;proposals=[];fileResults=[];liveMetrics=false;citations=answer.citations||[];error="";status="";
        router=answer.router||"";intent=answer.intent;answerModel=answer.model||"";phase="idle";received=true;retryAt=0;
        save();answered();return true;
    }
    function cancel(): void {
        if(!busy)return;
        if(localSession&&Voice.handsFree){Voice.cancel();return;}
        if(worker.command[2]==="desktop"&&proposals[0]?.status==="requested")mark(0,"dismissed");
        if(previewActive){previewActive=false;cancelPreview();}else{cancelPending=true;worker.running=false;}phase="idle";status="";received=true;
        streamFlush.stop();flushStream();streamedText="";
        messages=messages.concat([turn("assistant","Stopped.")]).slice(-16);save();
    }
    function retry(): bool {
        if(taskToken&&!busy&&!Preferences.preview&&!Session.isLocked()&&Preferences.lumaSystem){
            error="";received=false;streamId="";streamedText="";phase="reading";status="Continuing task";
            pendingPayload=JSON.stringify({token:taskToken,context:context(),accessMode:Preferences.lumaAccess});worker.command=["python3",backend,"continue"];worker.running=true;return true;
        }
        const index=messages.map(m=>m.role).lastIndexOf("user"),last=messages[index];
        if(!last||busy)return false;
        const previous=messages;messages=messages.slice(0,index);
        const started=last.requestKind==="analyze_page"?analyzePage(last.text):send(last.text,"auto",null,last.requestKind==="voice");
        if(!started)messages=previous;
        return started;
    }
    function save(): void {
        if(!loaded||Preferences.preview||localSession)return;
        if(Preferences.lumaRemember){clearing=false;storeConversation();pendingSave=JSON.stringify({active:conversationId,threads:conversations,purgeCache});purgeCache=false;}
        else {pendingSave="";clearing=true;}
        saveDelay.restart();
    }
    function clear(): void {
        if(busy)cancel();
        localReply="";
        messages=[];proposals=[];citations=[];fileResults=[];liveMetrics=false;execution=[];taskToken="";attachments=[];sharedText="";currentWindow=null;error="";phase="idle";status="";router="";intent="auto";answerModel="";
        pendingSave="";clearing=true;saveDelay.restart();
        pendingTask=null;taskExpires=0;recentTasks=[];proposalBatch="";
        conversations=[];conversationId="";streamId="";streamedText="";streamFlush.stop();
    }
    function storeConversation():void {
        if(!conversationId)conversationId=Date.now().toString(36)+"-"+(++sequence);
        const first=messages.find(m=>m.role==="user");
        const record={id:conversationId,title:(first?.text||"New conversation").slice(0,72),updatedAt:Date.now(),messages,citations,taskContext:{recentTasks,pendingTask,taskExpires,systemRun:taskToken}};
        conversations=conversations.filter(t=>t.id!==conversationId).concat([record]).slice(-32);
    }
    function resetConversation():void {
        localReply="";
        messages=[];proposals=[];citations=[];fileResults=[];liveMetrics=false;execution=[];taskToken="";attachments=[];sharedText="";currentWindow=null;error="";status="";phase="idle";pendingTask=null;taskExpires=0;recentTasks=[];proposalBatch="";streamId="";streamedText="";router="";intent="auto";answerModel="";
    }
    function restoreTasks(value:var):void {
        recentTasks=value?.recentTasks||[];
        taskToken=typeof value?.systemRun==="string"&&/^[a-f0-9]{32}$/.test(value.systemRun)?value.systemRun:"";
        taskExpires=value?.taskExpires||0;pendingTask=taskExpires>Date.now()?value?.pendingTask||null:null;
    }
    function newConversation():void {
        if(busy||!loaded)return;
        storeConversation();resetConversation();conversationId=Date.now().toString(36)+"-"+(++sequence);save();
    }
    function selectConversation(id:string):void {
        if(busy||!loaded||id===conversationId)return;
        storeConversation();const record=conversations.find(t=>t.id===id);if(!record)return;
        resetConversation();conversationId=id;messages=record.messages;citations=record.citations||[];restoreTasks(record.taskContext);save();
    }
    function deleteConversation(id:string):void {
        if(busy||!loaded)return;
        conversations=conversations.filter(t=>t.id!==id);purgeCache=true;
        if(id===conversationId){resetConversation();const next=conversations[conversations.length-1];conversationId=next?.id||Date.now().toString(36)+"-"+(++sequence);messages=next?.messages||[];citations=next?.citations||[];restoreTasks(next?.taskContext);}
        save();
    }
    function flushStream():void {
        if(!streamedText)return;
        if(localSession){localReply=streamedText;return;}
        if(!streamId){const message=turn("assistant",streamedText);streamId=message.id;messages=messages.concat([message]).slice(-16);}
        else messages=messages.map(m=>m.id===streamId?Object.assign({},m,{text:streamedText}):m);
    }
    function recordFailure(text:string):void {
        if(worker.command[2]==="desktop"&&proposals[0]?.status==="requested")mark(0,"failed");
        if(localSession){localReply=text;phase="ready";return;}
        error=text;phase="error";
        const last=messages[messages.length-1];
        if(!last?.failed||last.text!==text)messages=messages.concat([Object.assign(turn("assistant",text),{failed:true})]).slice(-16);
    }
    function saveMemory(value: string): void {
        if(Preferences.preview||memoryWriter.running)return;
        memoryError="";memory=value.slice(0,6000);pendingMemory=memory;memoryWriter.running=true;
    }
    function attach(path: string): void {if(attachments.length<3&&!attachments.includes(path))attachments=attachments.concat([path]);}
    function detach(index: int): void {attachments=attachments.filter((_,i)=>i!==index);}
    function shareClipboard(): void {if(!clipboard.running)clipboard.running=true;}
    function mark(index: int,status: string): void {
        proposals=proposals.map((p,i)=>i===index?Object.assign({},p,{status}):p);
        recentTasks=recentTasks.map(t=>t.key===proposalBatch+":"+index?Object.assign({},t,{status}):t);
        save();
    }
    function rememberTask(index:int):void {
        const action=proposals[index],key=proposalBatch+":"+index;
        recentTasks=recentTasks.filter(t=>t.key!==key).concat([{key,batch:proposalBatch,name:action.name,args:action.args,status:action.status,at:Date.now(),noteId:action.name.startsWith("note_")?action.resultId||action.args.id||"":"",revision:action.revision||0,reminderId:action.reminderId||"",expectedUntil:action.expectedUntil||0}]).slice(-8);
    }
    function dismiss(index: int): void {if(proposals[index]?.status==="pending")mark(index,"dismissed");}
    function adjust(index:int,value:real):bool {
        const action=proposals[index];
        if(!action||action.status!=="pending"||busy||!Number.isFinite(value)||!["volume","brightness","focus"].includes(action.name))return false;
        const focus=action.name==="focus",amount=Math.round(Math.max(focus?1:0,Math.min(focus?120:100,value)));
        const args=Object.assign({},action.args,{[focus?"minutes":"level"]:amount});
        const label=(focus?"Focus":action.name==="volume"?"Volume":"Brightness")+" · "+amount+(focus?" minutes":"%");
        const next=proposals.slice();next[index]=Object.assign({},action,{args,label});proposals=next;return true;
    }
    function apply(index: int): void {
        if(Preferences.preview||Session.isLocked()||busy)return;
        const action=proposals[index];
        if(!action||action.status!=="pending")return;
        if(action.name==="snaps"){
            if(!Voice.startSnaps()){
                mark(index,"refused");recordFailure("Enable voice and desktop controls, then stop any active snap session.");return;
            }
            mark(index,"done");phase="ready";CanvasState.close("escape");return;
        }
        if(action.name==="workspace_mode"||action.name==="freefall"){
            const sharing=action.name==="freefall";
            if(!Preferences.lumaDesktop||sharing&&(!Preferences.lumaSystem||!Preferences.lumaWindowContext||
                    !Preferences.searchAiEnabled||Preferences.searchAiModel!==action.args.model)){
                mark(index,"refused");recordFailure("Access or model changed. Review the request again.");return;
            }
            if(sharing)Voice.stopSnaps();
            mark(index,"requested");received=false;error="";autoLocal=false;streamId="";streamedText="";
            phase="acting";status=sharing?"Starting window control":action.args.op==="apply"?"Arranging windows":action.args.op==="forget"?"Removing layout":"Saving layout";
            pendingPayload=JSON.stringify({action,desktop:Preferences.lumaDesktop,terminal:Preferences.terminal,
                applications:sharing?[]:Apps.apps.map(a=>({id:a.id,name:a.name})),model:Preferences.searchAiModel,
                aiEnabled:Preferences.searchAiEnabled,systemAccess:Preferences.lumaSystem,currentWindowAllowed:Preferences.lumaWindowContext});
            worker.command=["python3",backend,"desktop"];worker.running=true;return;
        }
        if(action.name==="system_step"){
            if(!Preferences.lumaSystem||typeof action.args?.id!=="string"||!/^[a-f0-9]{32}$/.test(action.args.id))return;
            mark(index,"requested");received=false;error="";autoLocal=false;streamId="";streamedText="";phase="reading";status="Continuing task";
            pendingPayload=JSON.stringify({token:action.args.id,context:context(),accessMode:localSession?"review":Preferences.lumaAccess});worker.command=["python3",backend,"resume"];worker.running=true;return;
        }
        const result=perform(action,index);
        settle(index,result);
    }
    function settle(index:int,result:var):void {
        const action=proposals[index];if(!action)return;
        const final=["persisted","verified","failed","conflict","refused"].includes(result.status);
        const status=!result.ok&&result.status!=="pending"?result.status||"failed":result.status||"requested";
        proposals=proposals.map((p,i)=>i===index?Object.assign({},p,{status,ticket:result.ticket||p.ticket||"",requestedAt:p.requestedAt||Date.now(),receiptExpired:false,resultId:result.id||p.resultId||"",revision:result.revision||p.revision||0,reminderId:p.name==="reminder"?result.id||p.reminderId||"":p.reminderId||""}):p);
        if(!final){save();return;}
        if(localSession){
            if(!result.ok)recordFailure(result.error||"Could not apply the shortcut.");
            else if(!proposals.some(p=>["pending","requested"].includes(p.status)))phase="ready";
            if(autoLocal&&proposals.length>1)applyAutomatic();
            return;
        }
        rememberTask(index);
        const receipt={at:Date.now()/1000,tool:{name:"desktop_action",purpose:action.label,action_name:action.name,action_args:JSON.stringify(action.args)},result};
        execution=execution.concat([receipt]);
        let target=-1;for(let i=messages.length-1;i>=0;i--)if(messages[i].role==="assistant"&&!messages[i].hidden){target=i;break;}
        if(target>=0)messages=messages.map((m,i)=>i===target?Object.assign({},m,{execution:receipts((m.execution||[]).concat([receipt]))}):m);
        else {const answer=turn("assistant",action.label);answer.execution=receipts([receipt]);messages=messages.concat([answer]).slice(-16);}
        if(!result.ok){error=result.error||"Native operation failed";phase="error";}
        else if(!proposals.some(p=>["pending","requested"].includes(p.status)))phase="ready";
        messages=messages.concat([turn("assistant","Native outcome "+status+": "+action.label+". "+(result.id?"Item id "+result.id+" revision "+(result.revision||0)+". ":"")+(result.error||""),true)]).slice(-16);save();
    }
    function perform(action:var,index:int):var {
        if(Preferences.preview||Session.isLocked()||!action||typeof action.args!=="object")return {ok:false,status:"refused",error:"Native controls unavailable"};
        if(action.name==="appearance"||action.name==="awake"){
            const undo=action.name==="appearance"?{mode:Theme.light?"light":"dark"}:{active:KeepAwake.active,until:KeepAwake.until};
            proposals=proposals.map((p,i)=>i===index?Object.assign({},p,{undo}):p);
        }
        const result=DesktopActions.execute(action,proposalBatch+":"+index,proposalBatch);
        if(action.name==="awake")proposals=proposals.map((p,i)=>i===index?Object.assign({},p,{expectedUntil:KeepAwake.until}):p);
        return result;
    }
    Timer {interval:100;repeat:true;running:root.proposals.some(p=>p.status==="requested"&&p.ticket&&!p.receiptExpired);onTriggered:{
        for(let index=0;index<root.proposals.length;index++){
            const action=root.proposals[index];if(action.status!=="requested"||!action.ticket||action.receiptExpired)continue;
            if(Date.now()-action.requestedAt>8000){
                if(root.localSession){
                    DesktopActions.cancelNavigation(root.proposalBatch);
                    root.settle(index,{ok:false,status:"failed",error:"Couldn’t verify "+action.label});
                }else root.proposals=root.proposals.map((p,i)=>i===index?Object.assign({},p,{receiptExpired:true}):p);
                root.save();continue;
            }
            const receipt=DesktopActions.receipt(action.ticket);
            if(["persisted","verified","failed","conflict","refused"].includes(receipt.status))root.settle(index,Object.assign({},receipt,{ok:["persisted","verified"].includes(receipt.status),ticket:action.ticket}));
        }
    }}
    function undoReminder(index:int):void {
        const p=proposals[index];if(p?.name!=="reminder"||!canUndo(index)||Preferences.preview||Session.isLocked()||busy)return;
        const action=Object.assign({},p,{name:"reminder_remove",args:{id:p.reminderId,expectedRevision:p.revision},label:"Undo reminder",status:"pending",ticket:"",requestedAt:Date.now()});
        proposals=proposals.map((p,i)=>i===index?action:p);
        settle(index,DesktopActions.execute(action,proposalBatch+":"+index+":undo",proposalBatch));
    }
    function canUndo(index:int):bool {
        const p=proposals[index];if(!p)return false;
        if(p.reminderId)return p.name==="reminder"&&["scheduled","persisted"].includes(p.status)&&Reminders.items.some(r=>r.id===p.reminderId&&r.revision===p.revision&&!r.done&&!r.delivered.length);
        if(p.name==="appearance")return ["done","verified"].includes(p.status)&&!!p.undo&&Theme.light===(p.args.mode==="light");
        if(p.name==="awake")return ["done","verified"].includes(p.status)&&!!p.undo&&KeepAwake.active===p.args.enabled&&KeepAwake.until===p.expectedUntil;
        return false;
    }
    function undoAction(index:int):void {
        const p=proposals[index];if(!canUndo(index)||Preferences.preview||Session.isLocked()||busy)return;
        if(p.reminderId){undoReminder(index);return;}
        if(p.name==="appearance"&&["done","verified"].includes(p.status)&&p.undo&&Theme.light===(p.args.mode==="light")){Theme.setMode(p.undo.mode);mark(index,"undone");}
        else if(p.name==="awake"&&["done","verified"].includes(p.status)&&p.undo&&KeepAwake.active===p.args.enabled&&KeepAwake.until===p.expectedUntil){if(p.undo.active&&p.undo.until>Date.now())KeepAwake.setFor((p.undo.until-Date.now())/1000);else KeepAwake.setActive(p.undo.active&&!p.undo.until);mark(index,"undone");}
    }
    function receive(data:var):void {
        if(root.localSession&&Voice.windowAccess){
            if(data.event==="progress"){
                Voice.trace(data.step);
                if(Voice.openAiLive&&["observed","changed","unchanged","replan","blocked"].includes(data.step))
                    Voice.outcome("progress",data.step);
            }
            else if(data.event==="phase"&&data.phase==="routing")Voice.trace("routing");
            else if(data.event==="answer"||data.event==="error"){
                if(data.event==="error"&&data.reason&&data.reason!=="error")Voice.trace(data.reason);
                Voice.trace(data.event);
            }
        }
        if(data.event==="text"){root.streamedText=data.text||"";root.phase="composing";root.status="Writing";if(!streamFlush.running)streamFlush.start();}
        else if(data.event==="window_context"){root.currentWindow=data.window;}
        else if(data.event==="phase"){root.phase=data.phase;root.status=data.text;}
        else if(data.event==="usage"){root.requestCount=data.requests||0;}
        else if(data.event==="intent"){root.intent=data.intent||"auto";}
        else if(data.event==="task"&&!root.localSession){root.taskToken=data.token||"";root.save();}
        else if(data.event==="execution"){
            root.execution=data.execution||[];
            if(data.token&&!root.localSession)root.taskToken=data.token;
            const last=root.execution.slice(-1)[0];
            if(last&&!root.localSession){
                const summary="Observed task steps: "+JSON.stringify(root.receipts(root.execution).map(e=>({tool:e.tool.name,purpose:e.tool.purpose,ok:e.result.ok,status:e.result.status,error:e.result.error,path:e.result.path,exitCode:e.result.exitCode})));
                const index=root.messages.findIndex(m=>m.receiptBatch===root.taskToken&&m.hidden);
                const receipt=root.turn("assistant",summary,true);receipt.receiptBatch=root.taskToken;
                root.messages=index>=0?root.messages.map((m,i)=>i===index?receipt:m):root.messages.concat([receipt]).slice(-16);root.save();
            }
        }
        else if(data.event==="answer"){
            if(root.localSession&&Voice.windowAccess){
                if(data.voiceContext)Voice.rememberWindow(data.voiceContext);
                Voice.mailContext=data.mailContext?Object.assign({},data.mailContext,{until:Date.now()+120000}):{};
            }
            const appliedLayout=data.router==="workspace_mode"&&root.proposals[0]?.args?.op==="apply";
            const privateReview=data.actions?.some(p=>p.name==="freefall");
            if(privateReview)root.messages=root.messages.filter(m=>m.id!==root.proposalBatch);
            if(root.localSession&&!data.actions?.length&&!appliedLayout)root.localReply=data.text||"";
            streamFlush.stop();root.received=true;root.requestCount=data.cached?0:data.requests??root.requestCount;
            if(root.streamId)root.messages=root.messages.map(m=>m.id===root.streamId?Object.assign({},m,{text:data.text,presentation:data.presentation||{},citations:data.citations||[],execution:root.receipts(data.execution||root.execution)}):m);
            else if(data.text&&!privateReview&&!root.localSession){const answer=root.turn("assistant",data.text,data.localTask===true,data.presentation,data.citations);answer.execution=root.receipts(data.execution||root.execution);root.messages=root.messages.concat([answer]).slice(-16);}
            root.streamedText="";if(data.model)root.retryAt=0;
            root.proposals=data.actions||[];root.citations=data.citations||[];root.fileResults=data.files||[];root.liveMetrics=data.liveMetrics===true;if(data.execution)root.execution=data.execution;root.router=data.router||"";root.intent=data.intent||root.intent;root.answerModel=data.model??Preferences.searchAiModel;
            root.pendingTask=root.localSession?null:data.pendingTask||null;root.taskExpires=root.pendingTask?Date.now()+120000:0;
            const voiceActions=root.localSession&&Preferences.lumaVoiceAI&&Preferences.searchAiEnabled&&
                root.proposals.every(p=>["workspace_switch","window_minimize","window_restore","window_focus","window_move"].includes(p.name)||
                    ((data.router==="codex"||data.router==="learned")&&Preferences.lumaCodexPlanner&&["open_app","volume","brightness","audio_mute","media_play","media_pause","media_next","media_previous","media_stop","focus","focus_pause","focus_cancel","nightlight","peace"].includes(p.name)));
            root.autoLocal=(data.localTask===true||((!root.localSession||voiceActions)&&Preferences.lumaAccess==="full"))&&root.proposals.length>0&&root.proposals.length<=4&&root.proposals.every(p=>p.review!==true&&!["system_step","note_delete","sleep","system","display","update","wifi_forget","bluetooth_forget"].includes(p.name));
            root.phase=root.proposals.length?"review":"ready";root.status="";root.save();root.answered();
            if(appliedLayout)CanvasState.close("escape");
            else if(!CanvasState.opened&&!Session.isLocked()&&!root.localSession)Context.showLuma(true);
        } else if(data.event==="error"){streamFlush.stop();root.flushStream();root.streamedText="";root.received=true;root.recordFailure(data.text||"Could not complete request");root.retryAt=data.retryAt||0;root.status="";root.save();}
    }
    Process {
        id: worker;command:["python3",root.backend,"chat"];stdinEnabled:true
        onStarted:{write(root.pendingPayload+"\n");root.pendingPayload="";}
        stdout:SplitParser {onRead:line=>{
            if(root.cancelPending)return;
            try{root.receive(JSON.parse(line));}catch(e){root.error="Could not read assistant response";root.phase="error";}
        }}
        onExited:code=>{root.cancelPending=false;if(!root.received){streamFlush.stop();root.flushStream();root.streamedText="";root.recordFailure("Assistant stopped before answering.");root.save();}root.status="";
            root.applyAutomatic();
            root.refreshUsage();}
    }
    Timer {id:streamFlush;interval:70;onTriggered:root.flushStream()}
    onRetryAtChanged:retryNow=Date.now()
    Timer {interval:1000;repeat:true;running:root.retryAt>root.retryNow/1000;onTriggered:root.retryNow=Date.now()}
    Timer {interval:8000;repeat:true;running:root.busy&&!root.localSession&&!CanvasState.opened&&!Session.isLocked()&&!IslandState.menuOpen&&!IslandState.settingsOpen;onTriggered:Context.showLuma(false)}
    Timer {id:saveDelay;interval:80;onTriggered:{if(saver.running){restart();return;}saver.command=["python3",root.backend,root.clearing?"clear":"save"];saver.payload=root.pendingSave;root.pendingSave="";root.clearing=false;saver.running=true;}}
    Process {id:saver;property string payload:"";stdinEnabled:true;onExited:code=>{if(code!==0)root.error="Could not save conversation on this PC.";}onStarted:if(command[2]==="save"){write(payload+"\n");payload="";}}
    Process {id:memoryWriter;onExited:code=>{if(code!==0)root.memoryError="Could not save personal notes on this PC.";}command:["python3",root.backend,"memory"];stdinEnabled:true;onStarted:{write(JSON.stringify(root.pendingMemory)+"\n");root.pendingMemory="";}}
    Process {id:clipboard;command:["python3","-c","import subprocess,sys; p=subprocess.run(['wl-paste','--type','text','--no-newline'],capture_output=True,timeout=3); sys.stdout.buffer.write(p.stdout[:16000])"]
        stdout:StdioCollector {onStreamFinished:root.sharedText=text}
    }
    Process {id:usageReader;command:["python3",root.backend,"usage"];running:!Preferences.preview;stdout:StdioCollector {onStreamFinished:{try{root.usage=JSON.parse(text);}catch(e){}}}}
    Process {command:["python3",root.backend,"state"];running:!Preferences.preview
        stdout:StdioCollector {onStreamFinished:{try{const d=JSON.parse(text);root.messages=Preferences.lumaRemember?d.messages||[]:[];root.conversations=Preferences.lumaRemember?d.threads||[]:[];root.conversationId=d.active||"";root.citations=Preferences.lumaRemember?d.citations||[]:[];if(Preferences.lumaRemember)root.restoreTasks(d.taskContext);root.memory=d.memory||"";}catch(e){root.error="Could not restore conversation";}root.loaded=true;}}
    }
    readonly property bool sharingWindow:worker.running&&worker.command[2]==="desktop"&&proposals[0]?.name==="freefall"
    Connections {
        target:Preferences
        function onLumaRememberChanged(){if(!Preferences.lumaRemember){root.clearing=true;root.pendingSave="";saveDelay.restart();}}
        function onLumaDesktopChanged(){if(!Preferences.lumaDesktop&&worker.running&&worker.command[2]==="desktop")root.cancel();}
        function onLumaWindowContextChanged(){if(!Preferences.lumaWindowContext&&root.sharingWindow)root.cancel();}
        function onLumaSystemChanged(){if(!Preferences.lumaSystem&&root.sharingWindow)root.cancel();}
        function onSearchAiEnabledChanged(){if(!Preferences.searchAiEnabled&&root.sharingWindow)root.cancel();}
    }
    Connections {target:KeepAwake;function onErrorChanged(){if(KeepAwake.error&&root.proposals.some(p=>p.name==="awake"&&["done","verified"].includes(p.status))){root.proposals=root.proposals.map(p=>p.name==="awake"?Object.assign({},p,{status:"failed"}):p);root.error=KeepAwake.error;root.phase="error";}}}
    Connections {target:Reminders;function onErrorChanged(){if(Reminders.error&&root.proposals.some(p=>p.name==="reminder"&&["scheduled","persisted"].includes(p.status))){root.error="Reminder is active, but could not be saved: "+Reminders.error;root.phase="error";}}}
    Connections {target:Session;function onLockedChanged(){if(Session.locked&&root.busy)root.cancel();}}
    Connections {target:Apps;function onClosed(appId:string,succeeded:bool,status:string){
        const index=root.proposals.findIndex(p=>p.name==="close_app"&&p.args?.id===appId&&p.status==="requested");
        if(index>=0){root.mark(index,!succeeded?"failed":status==="closed"?"done":"requested");if(!succeeded)root.recordFailure(Apps.error||"No matching application window");}
    }}
}
