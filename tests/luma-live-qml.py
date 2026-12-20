"""Exercise the actual voice action timer and pill without opening an input device."""
from pathlib import Path
import tempfile
from unittest.mock import patch
import qml
from PIL import Image


pill_images = tempfile.TemporaryDirectory()
qml.run('''import QtQuick
import QtTest
import Quickshell
import "modules/island" as Island
import qs.services
ShellRoot {
    FloatingWindow {
        visible:true;implicitWidth:1280;implicitHeight:480
        Island.IslandSurface {id:surface;availableWidth:1280;availableHeight:480}
    }
    TestCase {id:input;when:false}
    function check(value,message){if(!value)throw new Error(message);}
    Timer {interval:150;running:true;onTriggered:{try{
        IslandState.restingMode=IslandState.Pills;
        Preferences.motion="fluid";Preferences.collapsedWidth=105;Preferences.showSeconds=false;
        const pulse=input.findChild(surface,"lumaPulse");
        check(pulse,"Pill missing");
        input.wait(400);
        const original=surface.clockStage.baseRestingWidth;
        Voice.phase="listening";Voice.ready=true;Voice.level=.75;
        input.wait(65);
        check(pulse.amount>0&&pulse.amount<1,"Listening did not animate");
        Voice.transcript="Pause the music.";input.wait(500);
        check(pulse.displayed==="Pause music"&&surface.clockStage.baseRestingWidth>original,"Pill did not grow");
        Voice.phase="idle";input.wait(50);Voice.phase="listening";input.wait(500);
        check(pulse.amount>.99,"Interrupted transition did not recover");
        Preferences.motion="instant";Voice.phase="idle";input.wait(40);
        check(!pulse.visible&&Math.abs(original-surface.clockStage.baseRestingWidth)<1,"Idle width or animation leaked");
        Preferences.uiScale=.9;Preferences.motion="gentle";Preferences.barHeight=35;
        Preferences.collapsedWidth=105;Preferences.lumaEffects=true;Voice.transcript="";
        input.wait(350);
        const words=input.findChild(pulse,"voiceCaption");
        const orb=input.findChild(pulse,"voiceOrb");
        Voice.session="listen";Voice.phase="listening";input.wait(150);
        check(pulse.amount>.02&&pulse.amount<.9&&surface.clockStage.height>35,"Voice expansion snapped or stayed flat");
        input.wait(550);
        const expanded=surface.clockStage.width;
        check(expanded>=340&&surface.clockStage.height>=80&&orb.visible,"Full listening surface missing");
        Voice.routingProblem="quota";input.wait(70);
        check(pulse.detail.includes("quota")&&orb.visible,"Live failure hid the pill");
        Voice.routingProblem="";Voice.trace("codex");input.wait(70);
        check(pulse.detail.includes("Codex")&&orb.visible,"Missing planner status");
        Voice.trace("codex_result");
        IslandState.restingMode=IslandState.Dock;input.wait(600);
        check(surface.dockClockWidth>=pulse.width&&surface.dockHeight>=80&&orb.visible,"Dock clipped voice");
        IslandState.restingMode=IslandState.Pills;input.wait(600);
        function checkGlass(name){
            let saved=false;
            pulse.grabToImage(r=>{saved=r.saveToFile("GLASS_PATH/"+name+".png");});
            input.wait(180);
            check(saved,"Missing pill image");
        }
        checkGlass("listening");
        Preferences.lumaEffects=false;input.wait(80);checkGlass("static");Preferences.lumaEffects=true;
        check(surface.clockAvailable&&surface.clockHitRegion.height>=80,"Bottom of voice pill is not interactive");
        Voice.speechLevel=.81;Voice.transcript="Switch to workspace two";input.wait(210);
        check(orb.energy>0&&orb.energy<.91,"No speech attack");
        Voice.speechLevel=0;const peak=orb.energy;input.wait(40);
        check(orb.energy>0&&orb.energy<peak,"Release did not smooth speech");
        check(words.fade>0&&words.fade<1,"Live words did not fade in");
        input.wait(300);
        check(words.text===Voice.transcript&&words.fade===1,"Unexpected visible voice label");
        check(surface.clockStage.width===expanded,"Transcript resized the pill");
        Voice.inFlight=Voice.transcript;Voice.session="working";Voice.transcript="";input.wait(45);
        check(surface.clockStage.width===expanded&&words.text==="Switch to workspace two","Handoff flashed");
        Voice.phase="idle";Voice.session="off";Voice.inFlight="";input.wait(125);
        check(surface.clockStage.height>35&&surface.clockStage.height<84,"Close snapped");
        Voice.session="listen";Voice.phase="listening";input.wait(680);
        check(surface.clockStage.height>=80&&words.fade===1,"Interrupted close lost the caption");
        Voice.phase="idle";Voice.session="off";input.wait(700);
        check(!orb.visible&&surface.clockStage.height===35&&Math.abs(surface.clockStage.width-surface.clockStage.privacyExtension-105)<1,"Idle surface retained voice geometry");
        Preferences.motion="instant";
        Luma.proposals=[{name:"workspace_mode",status:"pending"}];CanvasState.opened=true;
        input.wait(50);check(pulse.displayed==="Review layout","Review missing");
        IslandState.restingMode=IslandState.Dock;input.wait(50);
        check(pulse.visible&&surface.dockClockWidth>=pulse.width,"Dock clipped review");
        Luma.proposals=[];CanvasState.opened=false;
        Voice.session="listen";Voice.sharingView=true;
        check(pulse.detail.includes("Sharing window")&&pulse.stoppable,"Live view is invisible");
        Voice.sharingView=false;Context.show("volume","60%","volume_up",800);input.wait(80);
        check(surface.dockHeight>=80&&surface.clockHitRegion.height>=80,"Dock clipped the voice target");
        check(IslandState.state==="idle"&&pulse.visible&&pulse.caption.includes("Stop"),"Volume hid Stop");
        Voice.phase="listening";Voice.transcript="Put Editor on workspace one and Studio on the second";input.wait(80);
        check(pulse.displayed.endsWith("second")&&pulse.caption.endsWith("Stop"),"Live words displaced Stop");
        Voice.phase="idle";Voice.transcript="";
        IslandState.openMenu("clock");check(!Voice.handsFree,"Open panel hid a live microphone");
        console.log("LUMA PILL PASS");Qt.quit();
    }catch(e){console.error(e);Qt.exit(1);}}}
}
'''.replace("GLASS_PATH",pill_images.name), 'LUMA PILL PASS')
for state in ("listening","static"):
    with Image.open(Path(pill_images.name)/(state+".png")) as image:
        center = image.height//2
        rgba=image.convert("RGBA")
        assert any(min(rgba.getpixel((x,y)))>164 for x in range(24,36) for y in range(center-9,center+9)), "Sphere has no rendered light"
pill_images.cleanup()

# The voice singleton sees only fake meter and recognizer events, never a live mic.
with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    for folder in ("components", "modules", "theme", "assets"):
        (work / folder).symlink_to(qml.ROOT / folder)
    (work / "scripts").mkdir()
    (work / "scripts/luma-voice.py").write_text("import sys\nfor line in sys.stdin: pass\n")
    (work / "scripts/luma-live.py").write_text(
        'import sys,json\nmsg=json.loads(sys.stdin.readline())\nassert msg["live"] and msg["windows"] and msg["liveView"]\n'
        'print(json.dumps(dict(id=msg["id"],event="listening",runtime="gpt-live-1.2" if msg["openai"] else "")),flush=True)\n'
        'for line in sys.stdin:\n'
        ' result=json.loads(line)\n'
        ' assert result["command"]=="result" and result["id"]==msg["id"]\n'
        ' if msg["openai"]: print(json.dumps(dict(id=msg["id"],event="caption",text=result["status"]+" "+result["text"])),flush=True)\n')
    services = work / "services"
    services.mkdir()
    # Use the real key handlers with a signal source that cannot grab a desktop shortcut.
    shortcuts = (qml.ROOT / "services/Shortcuts.qml").read_text()
    (services / "Shortcuts.qml").write_text(shortcuts.replace("import Quickshell.Hyprland", ""))
    (services / "LevelRepeat.js").symlink_to(qml.ROOT / "services/LevelRepeat.js")
    (services / "GlobalShortcut.qml").write_text('''import QtQuick
QtObject {
    property string appid
    property string name
    property string description
    Component.onCompleted: if(appid==="modesty"&&name==="voice")Apps.voiceKey=this
    signal pressed()
    signal released()
}''')
    voice = (qml.ROOT / "services/Voice.qml").read_text()
    calls = work / "accessibility-calls"
    bus = work / "busctl"
    bus.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{calls}"\n')
    bus.chmod(0o700)
    voice = voice.replace('"busctl"', f'"{bus}"')
    (services / "Voice.qml").write_text(voice.replace("Qt.openUrlExternally(", "Apps.openFixture("))
    for name, body in {
        "Preferences": "property bool preview:false;property bool lumaDesktop:true;property bool lumaVoice:true;property bool lumaVoiceWarm:false;property bool lumaOpenAiLive:false; property bool lumaDesktopView:false; property bool lumaGeminiLive:true;property bool lumaVoiceAI:true;property bool searchAiEnabled:true;property bool lumaCodexPlanner:true;property bool lumaLearnShortcuts:true;property bool lumaLiveView:true;property bool lumaVoiceWindows:true;property string lumaAccess:'full';property bool lumaSystem:true;property bool lumaWindowContext:true",
        "Session": "property bool locked:false;function isLocked(){return locked;}",
        "Recorder": "property bool selecting:false",
        "Apps": "property var apps:[];property var voiceKey:null;property var urls:[];function openFixture(url){urls=urls.concat([url]);return true;}",
        "IslandState": "property bool menuOpen:false;property bool pillCovered:false;function closeMenu(){menuOpen=false;}",
        "CanvasState": "property bool opened:false;property bool pendingOpen:false;property int opens:0;property bool hasDraft:false;property string closeReason:"";function close(reason){closeReason=reason;opened=false;} function conversation(){opens++;opened=true;}",
        "Luma": '''property bool busy:false;property bool autoLocal:false;property string error:""
            property string localReply:"";property string router:"codex";property bool localSession:false;property int cancelled:0
            property bool sharingWindow:false;property bool cancelPending:false;property var log:[];property var attachments:[];property string sharedText:""
            function cancelShortcut(){cancelled++;busy=false;localSession=false;proposals=[];}
            property string phase:"ready"; property var proposals:[];property int calls:0
            property var sent:null
            function send(text,intent,context,kind){localSession=true;localReply="";proposals=[];
                sent=Voice.shortcut;
                if(kind==="local")log=log.concat([text]);calls++;return true;}''',
    }.items():
        (services / (name + ".qml")).write_text("pragma Singleton\nimport QtQuick\nimport Quickshell\nSingleton {" + body + "}")
    with patch.object(qml, "ROOT", work):
        qml.run('''import QtQuick
import QtTest
import Quickshell
import qs.services
ShellRoot {
    Shortcuts {id:shortcuts}
    TestCase {id:input;when:false}
    function check(value,message){if(!value)throw new Error(message);}
    function frame(level,count){for(let i=0;i<count;i++)Voice.receive({id:Voice.identity,event:"level",value:level});}
    Timer {interval:30;running:true;onTriggered:{try{
        const key=Apps.voiceKey;
        check(key,"Voice shortcut missing");
        check(Voice.windowControlConfigured&&!Voice.windowAccess,"Desktop setup started a voice session");
        key.pressed();key.released();key.pressed();
        check(Voice.active&&Voice.handsFree&&!CanvasState.opened,"Session did not move to pill");
        input.wait(300);key.pressed();
        check(Voice.active&&Voice.handsFree,"Held key toggled listening twice");
        const id=Voice.identity;
        check(Voice.windowAccess,"Voice window grant missing");
        check(Voice.allowsView(id)&&!Voice.allowsView("expired"),"Stream authorization lost its session");
        Voice.receive({event:"view",id:"expired",sharing:true});
        check(!Voice.sharingView,"Old session enabled sharing");
        Voice.receive({event:"view",id,sharing:true});
        check(Voice.sharingView,"Missing view indicator");
        check(Voice.liveCapture&&Voice.phase==="listening"&&Voice.ready&&!Voice.workerStarted,"Wrong audio worker");
        Voice.receive({event:"routing",id,reason:"quota"});
        check(Voice.routingProblem==="quota"&&Voice.handsFree,"Live tool quota closed the mic");
        Voice.receive({event:"routing",id:"expired",reason:""});
        check(Voice.routingProblem==="quota","Stale route hid the issue");
        Voice.receive({event:"routing",id,reason:""});
        check(!Voice.routingProblem&&Voice.ready,"Recovered route still shown as unavailable");
        function heard(text,turn){Voice.receive({id:Voice.identity,event:"final",text,turn});}
        Voice.receive({event:"partial",id,text:"Pause the music."});
        frame(.8,12);frame(.05,13);
        input.wait(160);
        check(Voice.held&&Voice.phase==="listening"&&Luma.calls===0,"Partial speech ran or stopped the mic");
        Voice.receive({event:"final",id,text:"pause music",turn:1,route:"plan"});
        check(Luma.sent.route==="plan","Lost live route");
        Luma.busy=true;
        heard("pause music",1);heard("next track",2);heard("volume 50",3);
        Voice.receive({event:"reconnecting",id,reason:"network"});
        check(!Voice.sharingView&&!Voice.allowsView(id)&&Voice.reconnecting&&!Voice.ready&&Voice.phase==="starting"&&!Voice.transcript,"Stale listener on reconnect");
        Voice.receive({event:"listening",id,plannerSession:"synthetic-token"});
        check(Voice.plannerSession==="synthetic-token"&&Voice.runtime==="gemini-live-tools","Missing planner connection");
        heard("volume 50",3);
        Voice.trace("Private spoken words");
        Voice.trace("planner-disconnected");
        check(Voice.recentEvents.some(e=>e.step==="planner-disconnected"),"Lost planner failure reason");
        check(!Voice.reconnecting&&Voice.ready&&Voice.recentEvents.some(e=>e.step==="network"),"Missing connection diagnostics");
        check(!/Private|pause|music|volume/.test(JSON.stringify(Voice.recentEvents)),"Diagnostics leaked words");
        input.wait(260);
        check(Voice.backlog.length===2&&Voice.identity===id&&Luma.calls===1&&!CanvasState.opens,"Lost or repeated command");
        Luma.busy=false;input.wait(420);
        check(Luma.log.join(",")==="pause music,next track,volume 50"&&Voice.identity===id,"Wrong order or mic restarted");
        Voice.receive({event:"prepareMail",id,kind:"inbox"});
        Voice.receive({event:"prepareMail",id,kind:"compose"});
        check(Voice.preparedMail==="inbox"&&Apps.urls.length===1&&Apps.urls[0]==="https://mail.google.com/mail/","Gmail preparation repeated or included draft text");
        Voice.preparedMail="";Voice.mailContext={inbox:true,until:Date.now()+120000};
        Voice.receive({event:"prepareMail",id,kind:"compose"});
        check(Apps.urls.length===1,"Pause between opening Gmail and drafting opened a second tab");
        Voice.mailContext={};
        heard("long answer",4);Luma.localReply="Here is a long answer that should stay in the pill";
        input.wait(180);check(Voice.hasDetails&&!CanvasState.opens&&Voice.active,"Reply opened popup");
        heard("click save",5);Luma.proposals=[{name:"freefall",status:"pending",review:true}];
        input.wait(180);check(Voice.session==="review"&&Voice.active&&!CanvasState.opens,"Approval opened automatically");
        heard("show details",6);
        check(!Voice.plannerSession,"Paused microphone retained the old planner session");
        check(Voice.session==="details"&&CanvasState.opened&&!Voice.active,"Explicit review did not pause mic");
        CanvasState.close("escape");input.wait(200);
        check(Voice.active&&Voice.identity!==id&&!Luma.proposals.length,"Dismissed review persisted");
        heard("organize",1);Luma.busy=true;heard("something else",2);
        const count=Luma.calls;
        Voice.receive({id:Voice.identity,event:"interrupt"});
        check(!Luma.busy&&!Voice.backlog.length&&Voice.active,"Interruption left work pending");
        heard("cancel that",3);input.wait(180);
        check(!Luma.busy&&!Voice.backlog.length&&Voice.active&&Luma.calls===count,"Cancel missed pending work");
        Voice.receive({id,event:"final",text:"stale",turn:99});
        check(Luma.calls===count,"Stale worker submitted a command");
        const origin={class:"draw",stableId:"ab",address:"0x1",pid:10,title:"Sketch"};
        const library={class:"catalog",stableId:"ad",address:"0x2",pid:20,title:"Index"};
        function request(text,turn,target){
            Voice.receive({event:"final",text,turn,target,id:Voice.identity});
        }
        request("Open catalog",4,origin);
        Luma.proposals=[{name:"open_app",label:"Open Catalog",args:{id:"catalog"},status:"verified"}];
        request("Find the blue samples",5,origin);input.wait(100);
        check(Luma.sent.voiceContext?.launch==="catalog"&&Luma.sent.voiceContext.origin.pid===10,"Lost launch before follow-up");
        Luma.busy=true;
        request("The second one",6,library);
        Voice.rememberWindow({target:library,turns:[{request:"Find the blue samples",reply:"Which one?"}]});
        Luma.busy=false;input.wait(180);
        check(Luma.sent.target.pid===20&&Luma.sent.voiceContext?.turns[0].reply==="Which one?","Lost queued follow-up");
        Luma.busy=true;
        request("Show me the next one",7,origin);
        Voice.commandTarget=origin;
        Voice.rememberWindow({target:library,turns:[{request:"private",reply:"private"}]});
        Luma.busy=false;input.wait(180);
        check(!Luma.sent.voiceContext&&Luma.sent.target.pid===10,"Prior context followed a manual switch");
        Luma.busy=true;
        const results=Object.assign({},origin,{title:"Results"});
        const player=Object.assign({},origin,{title:"Player"});
        Voice.receive({id:Voice.identity,event:"final",text:"Advance 17 seconds",turn:8,target:origin,recoveredInterval:17});
        Voice.rememberWindow({source:origin,target:results,turns:[]});
        Voice.rememberWindow({source:results,target:player,turns:[]});
        Luma.busy=false;input.wait(180);
        check(Luma.sent.target.title==="Sketch"&&Luma.sent.afterNavigation?.title==="Player"&&
            Luma.sent.recoveredInterval===17,"Lost the original target or the observed navigation");
        Voice.rememberWindow({source:origin,target:results,turns:[{request:"Select",reply:"Selected"}]});
        Voice.receive({event:"final",id:Voice.identity,text:"Describe it",target:origin,continuation:true,route:"guide"});
        input.wait(180);
        check(Luma.sent.afterNavigation?.title==="Results"&&Luma.sent.voiceContext?.target.title==="Results",
            "Lost the rest of a sentence after the window title changed");
        Voice.rememberWindow({target:origin,turns:[{request:"private",reply:"private"}]});
        heard("Stop listening.",9);
        check(!Voice.active&&!Voice.handsFree&&!Voice.liveCapture&&!Voice.windowContext&&!Voice.commandTarget,"Spoken stop failed");
        key.pressed();key.released();input.wait(220);
        check(Voice.ready&&Voice.active,"Missing release blocked the next shortcut");
        const standalone={name:"workspace_switch",args:{workspace:6},label:"Workspace 6",standalone:true,status:"verified"};
        const phrase="Take me to workspace six";
        for(let i=1;i<=3;i++){
            Voice.receive({id:Voice.identity,event:"final",text:phrase,turn:i,shortcut:{router:"oldRule"}});
            check(i===3?Luma.sent.answer?.router==="learned":!Luma.sent.answer,"Wrong owner for a voice request");
            Luma.proposals=[standalone];input.wait(160);
        }
        check(Voice.learnedCount===1&&!JSON.stringify(Voice.patterns).includes(phrase),"Learning kept speech");
        heard(phrase,4);Luma.proposals=[Object.assign({},standalone,{status:"failed"})];input.wait(160);
        check(Voice.learnedCount===0,"Failed shortcut stayed active");
        for(let i=5;i<=6;i++){
            heard("Change the current selection",i);
            Luma.proposals=[Object.assign({},standalone,{standalone:false})];input.wait(160);
        }
        check(!Voice.patterns.length,"Contextual request learned");
        heard(phrase,7);Luma.proposals=[standalone];input.wait(160);
        check(Voice.patterns.length===1,"No first observation");
        Preferences.lumaLearnShortcuts=false;
        check(!Voice.patterns.length,"Disabling learning kept shortcuts");
        Preferences.lumaLearnShortcuts=true;
        check(!Voice.repeatable({name:"media_play",args:{},standalone:true}),"Learned an unbound player");
        check(!Voice.repeatable({name:"window_focus",args:{id:""},standalone:true}),"Learned a focus reference");
        const light={name:"brightness",args:{level:60},label:"Brightness",standalone:true,status:"verified"};
        const routine="Six and sixty";
        for(let i=8;i<=9;i++){
            heard(routine,i);Luma.proposals=[standalone,light];input.wait(160);
        }
        heard("Six and sixty.",10);
        check(Voice.learnedCount===1&&Luma.sent.answer?.actions?.length===2&&
            Luma.sent.answer.actions.every(p=>p.status==="pending"),"Lost the ordered shortcut");
        heard("Cancel that",11);
        check(!Voice.patterns.length,"Cancelled replay still cached");
        heard(phrase,12);Luma.proposals=[standalone];input.wait(160);
        Session.locked=true;
        check(!Voice.patterns.length,"Lock kept shortcuts");
        check(!Voice.active&&!Voice.handsFree&&!Voice.windowAccess,"Lock kept mic or window control active");
        Session.locked=false;Voice.startHandsFree();input.wait(200);
        heard("long task",1);Voice.details();CanvasState.close("protection-loss");input.wait(160);
        check(!Voice.active&&!Voice.handsFree,"Losing protection reopened the mic");
        Voice.startHandsFree();input.wait(220);
        Preferences.lumaLiveView=false;
        check(!Voice.active&&!Voice.handsFree&&!Voice.sharingView,"Stream revocation kept voice active");
        Preferences.lumaOpenAiLive=true;
        Preferences.lumaDesktopView=true;
        Preferences.lumaLiveView=true;
        Voice.startHandsFree();input.wait(220);
        check(Voice.runtime==="gpt-live-1.2"&&Voice.desktopView&&Voice.allowsView(Voice.identity),"Missing full desktop grant");
        Voice.receive({event:"view",id:Voice.identity,sharing:true});
        heard("execute task",1);
        Luma.proposals=[{name:"example",status:"verified",label:"Observed test action"}];
        input.wait(280);
        check(Voice.lastCommand==="verified Observed test action","Missing verified result on the live connection");
        Preferences.lumaDesktopView=false;
        check(!Voice.handsFree&&!Voice.sharingView,"Changing desktop scope did not stop sharing");
        Preferences.lumaOpenAiLive=false;
        Preferences.lumaLiveView=true;Voice.startHandsFree();input.wait(220);
        Preferences.lumaVoiceAI=false;
        check(!Voice.active&&!Voice.handsFree,"Consent revocation kept mic active");
        Voice.startHandsFree();input.wait(100);
        check(!Voice.active&&!Voice.workerStarted&&Voice.error,"Cloud voice silently fell back");
        Preferences.lumaGeminiLive=false;Voice.startHandsFree();input.wait(200);
        check(Voice.active&&Voice.workerStarted&&!Voice.liveCapture,"Explicit local voice unavailable");
        key.pressed();key.released();check(!Voice.active&&!Voice.handsFree,"Second press kept microphone on");
        console.log("LUMA HANDS FREE PASS");Qt.quit();
    }catch(e){console.error(e);Qt.exit(1);}}}
}
''','LUMA HANDS FREE PASS')
    assert calls.read_text().splitlines() == ["--user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true"]
