import QtQuick
import QtQuick.Layouts
import Quickshell.Io
import qs.services
import qs.components
import qs.theme

ColumnLayout {
    id: root
    readonly property string freefallPath:Qt.resolvedUrl("../../scripts/luma/freefall.py").toString().replace("file://","")
    property bool ready:false
    property string message:""
    function reveal(key){return voiceSetup.enabled?voiceSetup:setupStatus;}
    spacing:10
    Component.onCompleted:Voice.checkInstallation()
    PanelText {
        Layout.fillWidth:true
        text:Voice.openAiLive?"GPT-Live-1.2 · OpenAI API":Voice.liveMode?"Gemini Live · Automatic language detection":Preferences.lumaGeminiLive?"Gemini Live · AI disabled":Voice.runtime==="whisper-small-en-vulkan"?"Whisper Small · English · Local GPU":"Moonshine Small · English · Local CPU"
        font.pixelSize:Tokens.textSize(12);font.weight:Font.Medium
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:Voice.openAiLive?"Ctrl + backtick starts a paid session. Tap the pill to stop. Your OpenAI project key must be in ~/.config/modesty/openai.key with owner-only permissions. Install media support once.":Voice.liveMode?"The pill sends microphone audio to Google while listening. It retries temporary connection failures twice.":Preferences.lumaGeminiLive?"Enable AI answers and AI for voice sessions, or turn off Gemini Live for local voice.":"Voice recognition runs on this PC. General requests can send the transcript to your configured AI provider."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    ActionButton {
        visible:Voice.openAiLive
        text:liveSetup.running?"Installing…":liveSetup.exitCode===0&&liveSetup.completed?"GPT-Live media ready":liveSetup.completed?"Retry GPT-Live setup":"Set up GPT-Live media"
        enabled:!liveSetup.running&&!Voice.active&&!Preferences.preview&&!Session.isLocked()
        Accessible.name:text
        onClicked:liveSetup.running=true
    }
    Process {
        id:liveSetup
        property bool completed:false
        property int exitCode:-1
        command:["python3",Qt.resolvedUrl("../../scripts/luma-live.py").toString().replace("file://",""),"--install-openai"]
        onExited:code=>{exitCode=code;completed=true;}
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8
        ActionButton {
            id:voiceSetup;objectName:"custom-setup"
            text:Voice.installing?"Installing…":Voice.installed?"Repair installation":"Install local voice"
            enabled:!Voice.installing&&!Voice.checking&&!Voice.active&&!Preferences.preview&&!Session.isLocked()
            Accessible.name:text
            onClicked:Voice.install()
        }
        PanelText {
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            text:Voice.checking?"Checking…":Voice.installed?"Installed":"Not installed"
            font.pixelSize:Tokens.textSize(12);color:Voice.installed?Theme.green:Theme.subtext
        }
    }
    PanelText {
        id:setupStatus;objectName:"custom-setup-prerequisite";activeFocusOnTab:!voiceSetup.enabled
        Accessible.name:text
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:Preferences.preview?"Voice installation is unavailable in preview.":Session.isLocked()?"Unlock your session to install local voice.":Voice.active?"Finish voice input before repairing installation.":Voice.installing?"Wait for voice installation to finish.":Voice.checking?"Wait for the voice installation check.":Voice.setupMessage||Voice.error||"Setup opens a terminal with download progress. Your password is requested only if a system dependency is missing."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Press Ctrl + backtick once or click the mic in search. Keep speaking while commands run. Say “Cancel that” to clear pending work. Say “Show details” or right-click the pill for review. Press again, tap the pill or say “Stop listening” to stop. Details and approvals pause the mic. Close them to resume. Locking ends the session."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8
        visible:Voice.learning&&Voice.learnedCount>0
        PanelText {
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            text:Voice.learnedCount===1?"1 learned shortcut":Voice.learnedCount+" learned shortcuts"
            font.pixelSize:Tokens.textSize(12);color:Theme.subtext
        }
        ActionButton {
            text:"Forget shortcuts"
            Accessible.name:text
            onClicked:Voice.forgetShortcuts()
        }
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Say “Remember writing mode, put [app] on workspace 1 and [app] on 2”. Say “Writing mode” to reuse it. “List modes” shows saved layouts."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Try “Enable snap to zoom” for two minutes. Approve local microphone use, then snap to toggle 2× zoom. Tap the pill to stop."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Window control"
        font.pixelSize:Tokens.textSize(12);font.weight:Font.Medium
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Luma checks the focused window during tasks. Gemini can use the last three exchanges in that window for follow-ups. They expire after two minutes or when you stop. The separate Freefall client uses a window picker."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8
        ActionButton {
            text:setup.running?"Installing…":root.ready?"Freefall installed":"Install Freefall"
            enabled:!root.ready&&!setup.running&&!probe.running&&!Preferences.preview&&!Session.isLocked()
            Accessible.name:text
            onClicked:{root.message="";setup.running=true;}
        }
        PanelText {
            Layout.fillWidth:true;wrapMode:Text.WordWrap
            text:root.message||(root.ready?"Verified · 0.3.0":probe.running?"Checking…":"Linux x86_64 · 78 MB")
            font.pixelSize:Tokens.textSize(12);color:root.ready?Theme.green:Theme.subtext
        }
    }
    Process {
        id:probe;command:["python3",root.freefallPath];running:!Preferences.preview
        stdout:StdioCollector {onStreamFinished:root.ready=text.trim()==="ready"}
    }
    Process {
        id:setup;command:["python3",root.freefallPath,"--install"]
        onExited:code=>{
            root.message=code===0?"":"Download or verification failed. Retry installation.";
            probe.running=true;
        }
    }
}
