pragma Singleton
import QtQuick
import Quickshell
Singleton {
    id: root
    enum RestingMode { Pills, Dock }
    property int restingMode: IslandState.Pills
    function toggleDock():void {
        if(Session.isLocked()||Session.secure)return;
        restingMode=restingMode===IslandState.Dock?IslandState.Pills:IslandState.Dock;
    }
    property string menu: "none"
    property string previewPanel: ""
    property bool settingsOpen: false
    property string settingsPage: "layout"
    property string hoverStage: "clock"
    property bool pointerInside: false
    property var measuredPanels: ({})
    readonly property var detailFrame: Object.freeze({top:40,inset:6,padding:16})
    readonly property real detailChromeHeight:detailFrame.top+detailFrame.inset+2*detailFrame.padding
    function measurePanel(name:string, height:real):void {
        if(!Number.isFinite(height)||height<=0)return;
        const value=Math.ceil(height);
        if(measuredPanels[name]!==value)measuredPanels=Object.assign({},measuredPanels,{[name]:value});
    }
    function detailHeight(name:string, maximum:real):real {
        // Keep the overview's height until the asynchronous detail has a measurement.
        if (!measuredPanels[name]) return ControlLayout.panelHeight;
        return Math.min(maximum,Math.max(250,measuredPanels[name]+Preferences.innerPadding*2+detailChromeHeight));
    }
    readonly property bool menuOpen: menu !== "none"
    // Playback never changes the resting shape. Only deliberate interaction reveals media.
    readonly property bool voiceStop: Voice.handsFree || Voice.snapsActive || Luma.sharingWindow
    readonly property bool pillCovered: menuOpen || settingsOpen || !!previewPanel || IslandDrop.dragging
    onPillCoveredChanged: if(pillCovered && Voice.handsFree)Voice.cancel()
    readonly property string state: IslandDrop.dragging ? "dropcue" : previewPanel || (menuOpen ? menu : voiceStop ? "idle" : Context.active ? "context" : Notifications.popups.length ? "toast" : Recorder.active&&!Recorder.selecting ? "recording" : FocusTimer.active ? "focusstatus" : "idle")
    readonly property var sizes: ({ dropcue:[176,Preferences.barHeight],files:[380,IslandDrop.panelHeight],aiaccounts:[548,Math.min(650,(root.measuredPanels.aiaccounts ?? 320)+Preferences.innerPadding*2)],notes:[Notes.libraryOpen?700:440,Notes.libraryOpen?496:440],performance:[Preferences.controlsWidth,root.detailHeight("performance",610)],activities:[Activities.width,Preferences.barHeight],focusstatus:[Activities.width,Preferences.barHeight],focus:[Preferences.controlsWidth,root.detailHeight("focus",440)], recording:[Activities.width,Preferences.barHeight],recorder:[Preferences.controlsWidth,root.detailHeight("recorder",360)],unlockcheck: [390, 280], wifi:[Preferences.controlsWidth,root.detailHeight("wifi",480)], bluetooth: [Preferences.controlsWidth, Math.max(310,Math.min(480,226+Radio.devices.length*48))], display:[Preferences.controlsWidth,root.detailHeight("display",510)], sound:[Preferences.controlsWidth,root.detailHeight("sound",490)], authentication: [380, root.measuredPanels.authentication?root.measuredPanels.authentication+Preferences.innerPadding*2:286], context: [Context.width, Preferences.barHeight], idle: [Preferences.collapsedWidth + (Preferences.showSeconds ? 20 : 0), Preferences.barHeight], clock: [216, 96], media: [Preferences.mediaWidth, Math.max(186,166+Preferences.innerPadding*2)], privacy: [350, Math.max(200, Math.min(350, 135 + Audio.captureStreams.length * 65))], toast: [390, Math.max(128,Math.min(260,Notifications.popupHeight+Preferences.innerPadding*2))], calendar: [Reminders.calendarEditing?Math.max(340,Preferences.calendarWidth):Preferences.calendarWidth,Reminders.calendarExpanded?460:320], quicksettings: [Preferences.controlsWidth, ControlLayout.panelHeight], settings: [900, 650], themes: [666, 378 + Preferences.innerPadding*2], wallpapers: [1056, 276 + Preferences.innerPadding*2], power: [420, root.measuredPanels.power ?? (127 + Preferences.innerPadding*2)], launcher: [Preferences.launcherWidth, 94+Preferences.launcherVisibleRows*56], notifhistory: [Preferences.controlsWidth, Notifications.list.length?400:250] })
    readonly property string owner: ["performance", "quicksettings", "wifi", "bluetooth", "display", "sound", "notifhistory", "recorder", "focus", "recording", "focusstatus"].includes(state) || (state==="context"&&!["workspace","welcome","volume","brightness","luma"].includes(Context.kind)) ? "controls" : state === "media" ? "media" : "clock"
    function hover(stage: string, inside: bool): void {
        if (inside) { hoverStage = stage; pointerInside = true; }
        else if (hoverStage === stage) pointerInside = false;
    }
    function setHovered(inside: bool): void { pointerInside = inside; }
    function resetHover(): void {
        pointerInside = false;
    }
    function openMenu(name: string): void {
        if(Session.isLocked())return;
        if(name==="authentication" && !SystemInfo.preview && !Authorization.active)return;
        if (name === "aiaccounts") {
            if (Recorder.selecting || CanvasState.privateSession) return;
            CanvasState.close();
            Tray.close();
        }
        if(name==="notes"&&menu!=="notes")Notes.libraryOpen=false;
        if(name==="calendar"&&menu!=="calendar"){Reminders.calendarExpanded=false;Reminders.calendarEditing=false;}
        if (name === "settings") {
            closeMenu();
            Tray.close();
            // Release the layer's exclusive keyboard focus before mapping Settings.
            Qt.callLater(() => settingsOpen = true);
            return;
        }
        if (sizes[name] && !["idle", "toast", "context"].includes(name)) { if(menu==="notes"&&name!=="notes")Notes.flush("switch"); previewPanel = ""; menu = name; }
    }
    function closeMenu(): void { if(menu==="notes")Notes.flush("close"); previewPanel = ""; menu = "none"; }
    function toggle(name: string): void { if (name === "settings") { if (settingsOpen) settingsOpen = false; else openMenu(name); return; } if (menu === name) dismissCurrent(); else openMenu(name); }
    function dismissCurrent(): void {
        const popup = state === "toast" ? Notifications.popups[0] : null;
        closeMenu();
        if (popup) Notifications.dismiss(popup);
    }
}
