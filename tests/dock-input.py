#!/usr/bin/env python3
import re,tempfile
from pathlib import Path
from unittest.mock import patch
import qml
ROOT=qml.ROOT
source=(ROOT/'modules/island/IslandDropTarget.qml').read_text().replace('PanelWindow {','FloatingWindow {',1)
source='\n'.join(line for line in source.splitlines() if not line.strip().startswith(('exclusionMode:','anchors {','margins {','WlrLayershell.')))
island=(ROOT/'modules/island/Island.qml').read_text()
mask=re.search(r'    mask: Region \{.*?\n    \}',island,re.S).group()
guards='\n'.join(re.findall(r'^    readonly property bool (?:sessionBlocked|preparingUnlock|inputAllowed):.*$',island,re.M))
visibility=re.search(r'visible: !!root.screen && .*',island).group().replace('!!root.screen','true')
SOURCE='''import QtQuick
import QtTest
import Quickshell
import "modules/island" as Island
import "NATIVE" as Native
import qs.services
ShellRoot {
 property int phase:0
 FloatingWindow {
  id:root;visible:true;implicitWidth:1000;implicitHeight:700
  property alias surface:surface
  property bool captureActive:false
  property bool fullscreen:false
  readonly property bool hiddenByFullscreen:captureActive || fullscreen
  GUARDS
  Island.IslandSurface {id:surface;availableWidth:1000;availableHeight:700;nativeClockPressed:drop.clockPressed;SURFACE_VISIBLE}
  MASK
 }
 Native.DropTarget {id:drop;sourceIsland:root;visible:!Session.locked&&!Session.secure&&!root.hiddenByFullscreen&&surface.visible}
 TestCase {id:input;when:false}
 function check(ok,label){if(!ok)throw new Error(label);}
 function regionContains(region,item){if(!region.item)return false;const p=item.mapToItem(region.item,item.width/2,item.height/2);return p.x>=0&&p.y>=0&&p.x<region.item.width&&p.y<region.item.height;}
 function walk(item){let a=[item];for(const c of item.children||[])a=a.concat(walk(c));return a;}
 Component.onCompleted:{Preferences.motion="instant";Preferences.barHeight=35;Preferences.uiScale=.9;IslandState.restingMode=IslandState.Dock;}
 Timer {id:checks;interval:100;running:true;repeat:true;onTriggered:{try{
  if(phase===0){
   check(drop.interactive,"Dock clock overlay unavailable");
   check(drop.liveBox.width<=Math.ceil((surface.clockHitRegion.width+12)*Preferences.uiScale),"Drop overlay steals dock controls");
   check(surface.clockOrigin.width===surface.clockHitRegion.width&&surface.clockOrigin.height===35,"CommandCanvas origin is not clock-sized");
   const controls=walk(surface).find(c=>c.Accessible?.name==="Control center"&&c.activeFocusOnTab);
   check(!!controls,"Dock controls missing accessible action");input.mouseClick(controls,controls.width/2,controls.height/2);check(IslandState.menu==="quicksettings","Whole-Stage input steals control action");
   drop.hold();const box=JSON.stringify(drop.heldBox);Preferences.motion="fluid";IslandState.toggleDock();drop.hold();check(JSON.stringify(drop.heldBox)===box,"Repeated drag entry recaptures heldBox");
  }else if(phase===1){
   const embedded=walk(surface).find(c=>c.offer!==undefined&&c.heldBox!==undefined);check(!!embedded,"Embedded drop path missing");embedded.heldBox=embedded.liveBox;embedded.holding=true;const embeddedBox=JSON.stringify(embedded.box);
   const box=JSON.stringify(drop.heldBox);IslandState.toggleDock();check(JSON.stringify(embedded.box)===embeddedBox,"Embedded drag follows projection");embedded.completing=true;embedded.holding=false;check(JSON.stringify(embedded.box)===embeddedBox,"Embedded completion loses held geometry");embedded.completing=false;check(JSON.stringify(drop.box)===box,"Projection moves held drag geometry");drop.completing=true;drop.holding=false;check(JSON.stringify(drop.box)===box,"Completion loses heldBox");
   root.fullscreen=true;
  }else if(phase===2){check(!drop.interactive&&!root.mask.item,"Fullscreen leaves clock input active");root.fullscreen=false;root.captureActive=true;}
  else if(phase===3){check(!drop.interactive&&!root.mask.item,"Capture leaves clock input active");root.captureActive=false;Session.locked=true;}
  else if(phase===4){const mode=IslandState.restingMode;IslandState.toggleDock();check(IslandState.restingMode===mode,"Locked toggle accepted");check(!drop.interactive&&!root.mask.item&&!drop.holding&&!drop.completing,"Lock retains drag or input");Session.locked=false;Session.secure=true;}
  else if(phase===5){const mode=IslandState.restingMode;IslandState.toggleDock();check(IslandState.restingMode===mode&&!drop.interactive,"Secure toggle or input accepted");Session.secure=false;IslandState.closeMenu();Preferences.motion="instant";IslandState.restingMode=IslandState.Dock;}
  else if(phase===6){
   const oldPosition=surface.naturalCenterX-Preferences.barHeight-Preferences.clusterGap;
   check(surface.clockStage.inputRegion.width===surface.clockStage.width+12,"Mask does not follow projected geometry");
   const mode=IslandState.restingMode;Bindings.trigger("dock");check(IslandState.restingMode===mode,"Preview binding action escaped guard");
   Session.locked=true;Session.secure=true;
   check(!surface.visible&&!root.inputAllowed,"Desktop surface appears before authentication");
   Preferences.lockScreenStyle="modern";Session.unlocking=true;
   check(surface.visible&&!root.inputAllowed&&!root.mask.item&&!drop.interactive,"Unlock preparation exposes input");
  }else if(phase===7){
   Session.locked=false;
   check(surface.visible&&!root.inputAllowed&&!root.mask.item,"Secure compositor still owns input");
   Session.secure=false;Session.unlocking=false;
   check(surface.visible&&root.inputAllowed&&root.mask.item,"Unlock replaced the prepared surface");
   checks.stop();
   IslandState.restingMode=IslandState.Pills;input.wait(40);
   const hit=drop.contentItem,clock=surface.clockStage,status=surface.controlStage;
   Preferences.motion="gentle";
   const width=clock.inputRegion.width;
   input.mousePress(hit,hit.width/2,14);input.wait(110);
   check(clock.visualWidth<clock.width&&clock.visualHeight<clock.height&&clock.inputRegion.width===width,"Press changes the hit box or misses the native clock");
   input.wait(450);input.mouseRelease(hit,hit.width/2,14);input.wait(520);
   check(IslandState.restingMode===IslandState.Dock&&!IslandState.menuOpen,"Clock hold did not enter dock exactly once");
   FocusTimer.loaded=false;FocusTimer.duration=1200;FocusTimer.remaining=600;
   const controls=input.findChild(surface,"controlsDockHit"),start=controls.x;
   FocusTimer.phase="paused";
   check(controls.x===start,"Starting a timer moved the dock controls before the first frame");
   input.tryVerify(()=>controls.x>start&&surface.dockActivityWidth<Activities.width,350);
   const displaced=controls.x;FocusTimer.phase="idle";
   check(controls.x===displaced,"Cancelling the timer snapped dock controls");
   input.tryVerify(()=>controls.x===start,750);
   input.mousePress(hit,hit.width/2,14);input.wait(540);input.mouseRelease(hit,hit.width/2,14);input.wait(530);
   check(IslandState.restingMode===IslandState.Pills&&!IslandState.menuOpen,"Dock clock hold did not restore pills");
   const orb=status.width;FocusTimer.phase="paused";
   check(status.width===orb&&status.targetWidth>orb,"Timer jumped directly to full width");
   input.tryVerify(()=>status.width>orb&&status.width<status.targetWidth,350);
   Preferences.motion="instant";FocusTimer.phase="idle";input.wait(50);
   input.mousePress(status,status.width/2,17);input.wait(100);
   check(status.visualWidth===status.width,"Instant mode kept press animation");
   input.wait(460);input.mouseRelease(status,status.width/2,17);
   check(IslandState.menu==="sound","Status hold did not open sound exactly once");IslandState.closeMenu();input.wait(40);
   input.mouseClick(hit,hit.width/2,14);check(IslandState.menu==="clock","Short clock click lost after hold");
   console.log("DOCK INPUT PASS");Qt.quit();
  }
  phase++;
 }catch(e){console.error(e);Qt.exit(1);}}}
}
'''
with tempfile.TemporaryDirectory(prefix='modesty-dock-input-') as d:
    w=Path(d);native=w/'native';native.mkdir();(native/'DropTarget.qml').write_text(source)
    for n in ('components','modules','assets','theme','scripts'):(w/n).symlink_to(ROOT/n)
    (w/'services').mkdir()
    for f in (ROOT/'services').iterdir():
        if f.name!='Session.qml':(w/'services'/f.name).symlink_to(f)
    (w/'services/Session.qml').write_text('pragma Singleton\nimport QtQuick\nimport Quickshell\nSingleton {property bool locked:false;property bool secure:false;property bool unlocking:false;function isLocked(){return locked;}}')
    with patch.object(qml,'ROOT',w):
        qml.run(SOURCE.replace('NATIVE',native.as_uri()).replace('GUARDS',guards)
                .replace('SURFACE_VISIBLE',visibility).replace('MASK',mask),'DOCK INPUT PASS')
