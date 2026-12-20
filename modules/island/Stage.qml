import QtQuick
import QtQuick.Effects
import Quickshell.Widgets
import qs.services
import qs.theme
import qs.components
Item {
    id: root
    property real restingWidth:stage==="clock"?Preferences.collapsedWidth+(Preferences.showSeconds?20:0):Preferences.barHeight
    property var presentation: null
    property bool externalDecoration: false
    property bool restingContentInteractive: false
    readonly property real dockProgress: presentation?.progress ?? 0
    readonly property real headerInset: presentation?.header ?? 0
    readonly property real bodyApertureWidth: width
    readonly property real bodyApertureHeight: Math.max(0,height-headerInset)
    // Live activities change restingWidth before the first animation frame.
    property real compactFloor: restingWidth
    readonly property real minimumWidth: Math.min(compactFloor, restingWidth, targetWidth)
    readonly property real minimumHeight: Math.min(Preferences.barHeight, targetHeight)
    readonly property bool returningToPill: !expanded && !inlineContext && !continuousWidth
    readonly property bool settlingWidth: returningToPill && targetWidth === restingWidth
    readonly property bool settlingHeight: returningToPill && targetHeight === Preferences.barHeight
    readonly property real naturalWidth: Tokens.panelExtent(apertureWidth, minimumWidth, maximumWidth, !inlineContext && !continuousWidth)
    readonly property real naturalHeight: Tokens.panelExtent(apertureHeight, minimumHeight, maximumHeight, !inlineContext)
    property string stage
    property string shortcut: ""
    readonly property real trackPull: touch.trackPull
    signal activated(real localX)
    property string panel: "idle"
    property real targetWidth: 33
    property real targetHeight: Preferences.barHeight
    property real maximumWidth: Infinity
    property real maximumHeight: Infinity
    readonly property var panelSources: ({dropcue:"DropCue.qml",files:"FileDropMenu.qml",aiaccounts:"AccountsPanel.qml",notes:"NotesMenu.qml",clock:"WeekCard.qml", context:"ContextPanel.qml",toast:"ToastStack.qml",calendar:"CalendarMenu.qml",media:"MediaCard.qml",privacy:"PrivacyMenu.qml",quicksettings:"ControlCenter.qml",themes:"ThemesMenu.qml",wallpapers:"WallpaperMenu.qml",power:"PowerMenu.qml",launcher:"LauncherMenu.qml",authentication:"AuthenticationMenu.qml",unlockcheck:"UnlockCheckMenu.qml"})
    property bool expanded: panel !== "idle"
    property bool inlineContext: false
    property bool continuousWidth: false
    property bool continuousHeight: false
    readonly property bool resizing: widthMotion.running || levelWidthMotion.running || heightMotion.running
    readonly property alias capsule: capsule
    readonly property Item popupInputRegion: {
        for (let i = 0; i < contentPanes.count; i++) {
            const pane = contentPanes.itemAt(i);
            if (pane?.selected && pane.enabled && pane.item?.popupInputRegion) return pane.item.popupInputRegion;
        }
        return null;
    }
    readonly property Item inputRegion: Item {
        parent: root
        Component.onCompleted: parent = root
        x: -6
        width: root.width > 0 && root.height > 0 ? root.width + 12 : 0
        height: width > 0 ? root.height + 7 : 0
    }
    default property alias restingContent: rest.data
    readonly property bool nearRest: width <= restingWidth * 1.1 && height <= (continuousHeight ? targetHeight : Preferences.barHeight) * 1.1
    readonly property bool restingHovered: !expanded && nearRest && IslandState.pointerInside && IslandState.hoverStage === stage
    readonly property bool contentVisible: {
        for(let i=0;i<contentPanes.count;i++)if(contentPanes.itemAt(i)?.opacity>.01)return true;
        return false;
    }
    function canCrossfade(name: string): bool {
        return !["idle", "context", "dropcue", "toast", "authentication", "unlockcheck"].includes(name);
    }
    readonly property bool showingDisclosure: canCrossfade(panel)
    readonly property real incomingOpacity: {
        if (stage !== "clock" || !showingDisclosure) return 1;
        return contentPanes.itemAt(contentPanes.model.indexOf(panel))?.opacity ?? 0;
    }
    readonly property bool blockingOutgoingContent: {
        if(panel==="idle")return false;
        for(let i=0;i<contentPanes.count;i++) {
            const pane=contentPanes.itemAt(i);
            if(pane&&!pane.selected&&pane.opacity>.01&&!(showingDisclosure&&canCrossfade(pane.modelData)))return true;
        }
        return false;
    }
    scale: 1
    property real sharedHoverLift:0
    property real hoverLift: presentation?naturalHoverLift+(sharedHoverLift-naturalHoverLift)*dockProgress:hoverMotion.value
    readonly property real naturalHoverLift: hoverMotion.value
    FrameSpring {id:hoverMotion;owner:root;targetValue:root.restingHovered?Preferences.hoverLift:0;positionTolerance:.01;dampingRatio:Tokens.panelSpringDamping}
    property real appearanceScale: 1
    property bool proxyPressed: false
    property real sharedPressure: 0
    readonly property real pressure: pressMotion.value * (1 - dockProgress) + sharedPressure * dockProgress
    readonly property real visualWidth: width * appearanceScale - Math.min(7, width * .055) * pressure
    readonly property real visualHeight: height * appearanceScale - Math.min(4, height * .095) * pressure
    FrameSpring {id:pressMotion;owner:root;pressFeedback:true;targetValue:(touch.pressed||root.proxyPressed)&&!root.expanded&&!Tokens.reducedMotion?1:0}
    function diagnostics(): var {
        const entries=[];for(let i=0;i<contentPanes.count;i++){const p=contentPanes.itemAt(i);entries.push({name:p.modelData,selected:p.selected,opacity:p.opacity,enabled:p.enabled,loaded:!!p.item,status:p.status,width:p.width,height:p.height,input:p.item?.diagnostics?p.item.diagnostics():null});}
        return {name:stage,panel,x,y,width,height,targetWidth,targetHeight,radius:capsule.radius,visible,scale,hoverLift,restingHovered,restWidth:rest.width,restHeight:rest.height,restOpacity:rest.opacity,entries};
    }
    property real apertureWidth: widthMotion.value
    property real apertureHeight: continuousHeight ? targetHeight : heightMotion.value
    Component.onCompleted: apertureWidth = widthMotion.value
    onTargetWidthChanged: if (inlineContext || continuousWidth) apertureWidth = targetWidth
    function transferWidth(): void {
        if (inlineContext || continuousWidth) apertureWidth = targetWidth;
        else { widthMotion.reset(apertureWidth); widthMotion.start(); }
    }
    function finishWidth(): void { apertureWidth = targetWidth; }
    onInlineContextChanged: Qt.callLater(transferWidth)
    onContinuousWidthChanged: Qt.callLater(transferWidth)
    width: presentation?.width ?? naturalWidth
    height: presentation?.height ?? naturalHeight
    FrameSpring {
        id:widthMotion;owner:root;targetValue:root.targetWidth
        enabled:widthMotion.available&&!root.inlineContext&&!root.continuousWidth
        frequency:root.settlingWidth ? Tokens.panelDepthFrequency + .25 : Tokens.panelSpringFrequency + .35
        dampingRatio:Tokens.panelSpringDamping
        minimumValue:root.settlingWidth ? -Infinity : root.minimumWidth;maximumValue:root.maximumWidth
        onValueChanged: if (!root.inlineContext && !root.continuousWidth) root.apertureWidth = value
        onAvailableChanged: if (!available && root.inlineContext) Qt.callLater(root.finishWidth)
    }
    // Held volume/brightness keys keep the original short feedback deadline.
    Behavior on apertureWidth {enabled:widthMotion.available&&root.inlineContext&&!root.continuousWidth;SmoothedAnimation {id:levelWidthMotion;velocity:-1;duration:root.expanded?Tokens.morphDuration:Tokens.collapseDuration;reversingMode:SmoothedAnimation.Immediate}}
    FrameSpring {
        id:heightMotion;owner:root;targetValue:root.targetHeight
        enabled:available&&!root.continuousHeight
        frequency:root.settlingHeight ? Tokens.panelSpringFrequency + .35 : Tokens.panelDepthFrequency + .25
        dampingRatio:Tokens.panelSpringDamping
        minimumValue:root.settlingHeight ? -Infinity : root.minimumHeight;maximumValue:root.maximumHeight
    }
    Connections {
        target:Tokens
        function onReducedMotionChanged(){if(Tokens.reducedMotion)root.apertureWidth=root.targetWidth;}
    }
    RectangularShadow { anchors.fill: outline; radius: outline.radius; blur: root.expanded ? 24 : root.restingHovered ? 16 : 10; offset.y: root.expanded ? 7 : root.restingHovered ? 6 : 3; color: "#65000000"; visible: Preferences.shadows && !root.externalDecoration; cached: false
        Behavior on blur { NumberAnimation { duration: Tokens.animMedium } }
        Behavior on offset.y { NumberAnimation { duration: Tokens.animMedium } }
    }
    Rectangle {
        id: outline
        visible: !root.externalDecoration
        x: (root.width-width)/2; y: root.hoverLift+(root.height-height)/2
        width: root.visualWidth; height: root.visualHeight
        radius: capsule.radius
        color: Theme.bgSolid; antialiasing:true
        border.width: 1; border.pixelAligned:false; border.color:Theme.withAlpha(Theme.text,.055)
    }
    ClippingRectangle {
        id: capsule
        anchors.fill: parent
        transform: [
            Scale {
                origin.x: root.width/2; origin.y: root.height/2
                xScale: root.width > 0 ? root.visualWidth/root.width : 1
                yScale: root.height > 0 ? root.visualHeight/root.height : 1
            },
            Translate { y: root.hoverLift }
        ]
        contentInsideBorder: false
        antialiasing: true
        // Shape follows the aperture on every frame, including interrupted closes.
        radius: Math.max(0, Math.min(Preferences.expandedRadius, width / 2, height / 2))
        color: "transparent"
        border.width: 0
        SurfaceLighting {
            anchors.fill: parent
            radius: capsule.radius
            active: visible
            opacity: (1 - root.dockProgress) * Tokens.smoothStep((height - Preferences.barHeight) / 52)
            visible: opacity > 0
            interactive: root.expanded
            focused: root.panel === "authentication"
        }
        Item { id: rest
            clip:root.externalDecoration
            width:root.presentation?.restWidth??Math.min(root.width,root.restingWidth)
            height: Preferences.barHeight
            x:root.presentation?root.presentation.restSceneX-root.x:root.stage==="media"?parent.width-width:root.stage==="controls"?0:(parent.width-width)/2
            property real presence: !root.expanded && root.height <= Preferences.barHeight + 30 ? 1 : 0
            Behavior on presence { NumberAnimation { duration: Tokens.animFast; easing.type: Easing.OutCubic } }
            opacity: Math.max(root.dockProgress, presence)
            visible: opacity > 0; enabled: root.dockProgress>0 || (!root.expanded && root.nearRest)
        }
        Repeater {
            id: contentPanes
            model: root.stage === "media" ? ["media"]
                : root.stage === "controls" ? ["context", "quicksettings"]
                : ["clock", "context", "dropcue", "files", "notes", "aiaccounts", "toast", "calendar", "privacy", "themes", "wallpapers", "power", "launcher", "authentication", "unlockcheck"]
            delegate: Loader {
                id: content
                required property string modelData
                readonly property bool selected: root.expanded && root.panel === modelData && !(modelData === "context" && root.inlineContext)
                readonly property bool picker: modelData==="themes"||modelData==="wallpapers"
                readonly property bool disclosure: !["context", "dropcue", "toast"].includes(modelData)
                property real outgoingScale:1
                property real outgoingReveal:1
                property bool presented:false
                property string presentation:"held"
                property real resumeScale:1
                property real resumeReveal:1
                property real heldWidth: IslandState.sizes[modelData]?.[0] ?? 33
                property real heldHeight: IslandState.sizes[modelData]?.[1] ?? 33
                function resizeContent() { if (selected) { heldWidth = root.targetWidth; heldHeight = root.targetHeight; if(visibleScale>=.995)presented=true; } }
                onSelectedChanged: {
                    if(!selected) {
                        outgoingScale=visibleScale;outgoingReveal=revealAmount;
                        presentation="held";presented=false;
                    } else {
                        presented=false;
                        if(exposure>0&&item) {
                            resumeScale=outgoingScale;resumeReveal=outgoingReveal;
                            resumeMotion.reset(0);presentation="resume";resumeMotion.start();
                        } else presentation="entrance";
                        if(modelData==="launcher"&&item)item.beginSearch();
                    }
                    Qt.callLater(resizeContent);Qt.callLater(focusContent);
                }
                FrameSpring {
                    id:resumeMotion;owner:root;targetValue:1;minimumValue:0;maximumValue:1;positionTolerance:.0002
                    enabled:available&&content.presentation==="resume"
                    onValueChanged:if(content.selected&&content.presentation==="resume"&&value===1)content.presented=true
                }
                Connections { target: root; enabled: content.selected; function onTargetWidthChanged() { Qt.callLater(content.resizeContent); } function onTargetHeightChanged() { Qt.callLater(content.resizeContent); } }
                Component.onCompleted: Qt.callLater(resizeContent)
                readonly property real inset: ["context","dropcue"].includes(modelData) ? 0 : Preferences.innerPadding
                readonly property real layoutWidth: Math.max(0, heldWidth - inset * 2)
                width: picker ? Math.min(layoutWidth, Math.max(0, root.bodyApertureWidth - inset * 2)) : layoutWidth
                height: Math.max(0, heldHeight - inset * 2)
                Binding {
                    target: content.modelData==="wallpapers" ? content.item : null
                    property: "carouselLayoutWidth"
                    value: content.layoutWidth
                }
                x: {const natural=root.stage === "media" ? parent.width-width-inset : root.stage === "controls" ? inset : (parent.width-width)/2;return natural+((parent.width-width)/2-natural)*root.dockProgress;}
                readonly property real bodyApertureWidth: root.bodyApertureWidth
                readonly property real bodyApertureHeight: root.bodyApertureHeight
                readonly property real maximumBodyHeight:Math.max(0,root.maximumHeight-root.headerInset)
                readonly property real viewportHeight:Math.min(height,Math.max(0,maximumBodyHeight-inset*2))
                y: inset+root.headerInset
                readonly property real resumeAmount:resumeMotion.progress
                readonly property real fittingHeight:["quicksettings","notes","aiaccounts","toast","media"].includes(modelData)?viewportHeight:height
                readonly property real presentationScale:presentation==="held"?outgoingScale:presentation==="resume"?resumeScale+(1-resumeScale)*resumeAmount:Math.max(0,Math.min(1,(root.bodyApertureWidth-inset*2)/Math.max(1,layoutWidth),(root.bodyApertureHeight-inset*2)/Math.max(1,fittingHeight)))
                readonly property real visibleScale:presentation==="entrance"&&presented?1:presentationScale
                onPresentationScaleChanged:if(selected&&presentation==="entrance"&&presentationScale>=.995)presented=true
                readonly property real revealAmount: {
                    if(presentation==="held")return outgoingReveal;
                    if(presentation==="resume")return resumeReveal+(1-resumeReveal)*resumeAmount;
                    if(presented)return 1;
                    return disclosure ? Tokens.smoothStep((presentationScale - .18) / .72)
                        : Tokens.smoothStep((presentationScale - .55) / .43);
                }
                transform: [
                    Scale {
                        origin.x:root.stage==="media"?content.width:root.stage==="controls"?0:content.width/2
                        xScale:content.picker ? 1 : content.disclosure ? .94 + .06 * content.visibleScale : content.visibleScale
                        yScale:xScale
                    },
                    Translate {
                        y:content.disclosure ? -14*(1-arrival.value*content.revealAmount) : 0
                    }
                ]
                source: root.panelSources[modelData]
                active: selected || opacity > 0 || (root.stage === "clock" && ["clock","launcher"].includes(modelData))
                    || (modelData === "calendar" && root.panel === "clock")
                    || (root.stage === "controls" && modelData === "quicksettings")
                asynchronous: !picker && !["launcher", "dropcue", "files"].includes(modelData)
                visible: opacity > 0 || (selected && modelData === "launcher")
                enabled: selected && (modelData === "launcher" || (opacity > .7 && visibleScale > .82))
                // Keep the spring's momentum on reversal. Only translation can overshoot.
                readonly property real exposure: arrival.progress
                FrameSpring {
                    id: arrival
                    owner: root.parent
                    enabled: available && root.visible
                    targetValue: content.selected && content.status === Loader.Ready && !root.blockingOutgoingContent ? 1 : 0
                    // Let the incoming picker fill the wider aperture before its predecessor fades.
                    frequency: !content.disclosure ? 8 : !content.selected && root.showingDisclosure
                        ? (content.picker && ["themes","wallpapers"].includes(root.panel) ? 3.8 : 7) : 5.2
                    dampingRatio: Tokens.panelSpringDamping
                    minimumValue: 0
                    positionTolerance: .001
                }
                opacity:exposure*revealAmount*(modelData==="context"&&Context.kind==="workspace"?1-root.dockProgress:1)
                z: selected ? 1 : 0
                function focusContent(): void { if (enabled && item && IslandState.menuOpen) item.forceActiveFocus(); }
                onEnabledChanged: Qt.callLater(focusContent)
                onLoaded: Qt.callLater(focusContent)
            }
        }
    }
    // Keep pointer geometry still while the visible surface settles under it.
    HoverHandler { id: hover; enabled:root.dockProgress===0; margin: 6; blocking: false; onHoveredChanged: IslandState.hover(root.stage, hovered) }
    PillInput {
        id: touch
        parent: root
        Component.onCompleted: parent = root
        x: -6; y: 0; width: root.width + 12; height: root.height + 7
        enabled: (!root.restingContentInteractive || root.expanded) && root.dockProgress===0 && root.width > 0 && root.height > 0 && ((!root.expanded && root.nearRest) || root.panel === "context")
        shortcut: root.panel === "idle" ? root.shortcut : ""
        onTapped: localX => root.activated(localX - 6)
    }
    TapHandler { acceptedButtons: Qt.RightButton; onTapped: root.stage==="clock"&&Voice.handsFree ? Voice.details() : IslandState.menuOpen ? IslandState.dismissCurrent() : IslandState.openMenu("quicksettings") }
}
