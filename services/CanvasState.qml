pragma Singleton
import QtQuick
import Quickshell

Singleton {
    id: root
    property bool opened: false
    property bool hasDraft: false
    property string closeReason: ""
    property string mode:"public"
    readonly property bool protectedSession:mode!=="public"
    readonly property bool privateSession:opened&&mode==="private"
    readonly property bool presentationAllowed:Preferences.preview||!Session.locked&&(protectedSession
        ?LumaCapture.captureReady&&(mode!=="private"||LumaCapture.privateReady)
        :LumaCapture.state?.enabled===false)
    onPresentationAllowedChanged:if(opened&&!presentationAllowed)close("protection-loss")
    property bool pendingOpen:false
    property bool pendingConversation:false
    property double identity:0
    signal conversationRequested()
    signal typingRequested()
    function conversation():void {pendingConversation=true;show();if(opened){pendingConversation=false;conversationRequested();}}
    function show(): void {
        if (Session.isLocked() || Recorder.selecting) return;
        if(!Preferences.preview){
            if(LumaCapture.busy){pendingOpen=true;return;}
            if(LumaCapture.state===null){pendingOpen=true;LumaCapture.refresh();return;}
            if(LumaCapture.state.enabled&&(!LumaCapture.captureReady||(Preferences.lumaPrivateTyping&&!LumaCapture.privateReady))){
                pendingOpen=LumaCapture.state.supported&&!LumaCapture.state.loaded&&LumaCapture.startupChecks<12;
                SystemInfo.error=LumaCapture.error||LumaCapture.status;return;
            }
        }
        if(opened){if(privateSession){LumaCapture.openPrivate(identity);typingRequested();}return;}
        IslandState.closeMenu();
        Tray.close();
        mode=!Preferences.preview&&LumaCapture.captureReady?(Preferences.lumaPrivateTyping?"private":"protected"):"public";
        identity=Math.max(Date.now(),identity+1);
        pendingOpen=false;
        opened = true;
    }
    function close(reason="incidental"): void {
        const safety=["escape","lock","shutdown","protection-loss","mode-change","target-gone","monitor-gone","focus-replaced"].includes(reason);
        if(privateSession&&!safety)return;
        closeReason=reason;pendingOpen=false;pendingConversation=false;
        if(privateSession)LumaCapture.closePrivate(reason);
        opened=false;
    }
    function toggle(): void { if (opened&&!privateSession) close(); else show(); }
    function settle():void {
        if(LumaCapture.busy)return;
        if(pendingOpen&&LumaCapture.state!==null){const conversation=pendingConversation;show();if(opened&&conversation){pendingConversation=false;conversationRequested();}}
    }
    Connections {target:LumaCapture;
        function onStateChanged(){root.settle();}
        function onBusyChanged(){root.settle();}
        function onPrivateEnded(reason){root.close(reason==="escape"?"escape":"protection-loss");}
    }
    Connections {target:Preferences;function onLumaPrivateTypingChanged(){if(root.opened&&root.protectedSession)root.close("mode-change");}}
    Connections {target:Session;function onLockedChanged(){if(Session.locked)root.close("lock")}}
    Connections {target:IslandState;function onMenuChanged(){if(IslandState.menuOpen)root.close()}function onSettingsOpenChanged(){if(IslandState.settingsOpen)root.close()}}
}
