.pragma library
.import "../../theme/Palette.js" as Palette
// One catalog drives navigation, page content and individual-setting search.
function toggle(key,label,description,extra) { return Object.assign({kind:"toggle",key:key,label:label,description:description||""},extra||{}); }
function slider(key,label,min,max,step,unit,extra) { return Object.assign({kind:"slider",key:key,label:label,min:min,max:max,step:step,unit:unit||""},extra||{}); }
function choice(key,label,options,extra) { return Object.assign({kind:"choice",key:key,label:label,options:options.map(o=>typeof o==="object"?o:{value:o,label:String(o)})},extra||{}); }
function textInput(key,label,description) { return {kind:"text",key:key,label:label,description:description||""}; }
function action(id,label,keywords) { return {kind:"action",key:id,label:label,keywords:keywords||""}; }
function block(id,title,items,custom,keywords) { return {id:id,title:title,items:items||[],custom:custom||"",keywords:keywords||""}; }
var groups=[{id:"island",title:"Island"},{id:"personal",title:"Personalization"},{id:"apps",title:"Apps & workflow"},{id:"assistant",title:"Luma"},{id:"system",title:"System"}];
var fonts=["SF Compact Rounded","Instrument Sans","Inter Variable","Adwaita Sans"];
var pages=[
 {id:"layout",group:"island",title:"Layout & spacing",icon:"web_asset",blocks:[
  block("pill","Pills",[slider("barHeight","Pill height",28,44,1," px"),slider("collapsedWidth","Clock width",72,150,1," px"),slider("clusterGap","Space between pills",6,28,1," px"),toggle("showAlbum","Media pill"),toggle("showStatus","Status pill")]),
  block("spacing","Screen & windows",[slider("topMargin","Gap from screen edge",0,32,1," px"),slider("windowGap","Window gap adjustment",-32,40,1," px")]),
  block("panels","Panel proportions",[slider("innerPadding","Inner padding",6,16,1," px"),slider("mediaWidth","Player width",300,440,5," px"),slider("controlsWidth","Control center width",340,440,5," px"),slider("calendarWidth","Calendar width",280,400,5," px")])]},
 {id:"clock",group:"island",title:"Clock & calendar",icon:"schedule",blocks:[
  block("time","Time",[toggle("use24Hour","24-hour clock"),toggle("showSeconds","Show seconds")]),
  block("calendar","Calendar",[toggle("remindersEnabled","Calendar reminders"),action("calendar","Open calendar","dates year reminder advance")])]},
 {id:"music",group:"island",title:"Music & media",icon:"music_note",blocks:[
  block("capsule","Music capsule",[toggle("mediaAutoHide","Hide when unused","Appears for media playback. Paused tracks remain accessible."),toggle("liveMedia","Expand during playback"),toggle("mediaVisualizer","Visualizer"),toggle("mediaLyrics","Synced lyrics"),toggle("compactMissingLyrics","Compact when lyrics are unavailable","Hover to reveal the track title.")])]},
 {id:"status",group:"island",title:"Status & activities",icon:"info",blocks:[
  block("feedback","System feedback",[toggle("contextEvents","Show status in pills"),toggle("contextWorkspace","Workspace names","Show the application name, or a number for an empty workspace."),toggle("contextVolume","Volume changes"),toggle("contextBrightness","Brightness changes"),toggle("contextDevices","Connection changes"),toggle("contextBattery","Battery & charging"),toggle("deviceIndicator","Earbud battery ring","Show connected earbuds and their charge in the status pill."),slider("contextDuration","Status duration",800,4000,100," ms"),toggle("welcomeAtLogin","Welcome at login"),action("hello","Replay Welcome")]),
  block("agents","Coding agents",[toggle("agentActivity","Agent activity"),toggle("agentFeedback","Completion & attention"),slider("agentActivityInterval","Time between updates",5,30,1," s")]),
  block("privacy","Privacy",[toggle("privacyRadar","Capture activity","Show microphone and video use in the left pill."),slider("privacyIndicatorGap","Privacy indicator gap",0,40,1," px"),slider("privacyIndicatorRightPadding","Privacy indicator right padding",0,40,1," px")])]},
 {id:"controls",group:"island",title:"Control center",icon:"tune",blocks:[
  block("editor","Tile layout",[],"controls","drag drop resize reorder tiles controls"),
  block("style","Tile appearance",[slider("controlGap","Space between tiles",4,16,1," px"),slider("controlRadius","Corner radius",8,24,1," px"),slider("controlIconSize","Icon size",18,30,1," px"),slider("sliderThickness","Slider thickness",4,14,1," px")]),
  block("footer","Footer & tray",[toggle("footerVisible","Show footer"),toggle("footerTray","Application tray"),toggle("footerPerformance","Performance shortcut"),toggle("footerSettings","Settings shortcut"),slider("trayIconSize","Tray icon size",16,24,1," px"),slider("traySpacing","Tray icon spacing",0,12,1," px")])]},
 {id:"appearance",group:"personal",title:"Appearance",icon:"palette",blocks:[
  block("type","Type",[
   slider("bodyFontSize","Body size",8,13,.25," pt"),
   choice("fontFamily","Body font",fonts),
   choice("clockFontFamily","Display font",[{value:"body",label:"Use body font"}].concat(fonts),{description:"Used by headings, clocks and timers.",keywords:"lock screen font typography"}),
   toggle("crispText","Precise text rendering")]),
  block("shape","Shape & depth",[
   slider("spacingUnit","Spacing unit",3,5,1," px",{description:"Base gap used by panel headers and Settings."}),
   slider("fieldRadius","Small radius",4,16,1," px",{description:"Text fields and small controls."}),
   slider("surfaceRadius","Medium radius",8,24,1," px",{description:"Cards and previews."}),
   slider("expandedRadius","Large radius",16,36,1," px",{description:"Expanded island panels."}),
   toggle("shadows","Soft shadows")]),
  block("interface","Interface",[choice("themeMode","Color mode",[{value:"light",label:"Light"},{value:"dark",label:"Dark"}],{service:"Theme"}),slider("uiScale","Interface scale",.85,1.25,.05,"×"),action("themes","Choose theme")])]},
 {id:"themes",group:"personal",title:"Themes",icon:"colors",blocks:[
  block("themes","Saved themes",[],"themes","create manage edit rename delete custom generated theme palette"),
  block("palette","Wallpaper palette",[toggle("wallpaperColors","Colors from wallpaper"),toggle("matugenAutomatic","Automatic palette","Faithful wallpaper tones with balanced contrast."),choice("matugenScheme","Color scheme",Palette.schemeOptions,{when:"matugenAutomatic",values:[false]}),slider("matugenContrast","Contrast",-1,1,.1,"",{when:"matugenAutomatic",values:[false]}),choice("matugenSource","Source color",[0,1,2,3,4].map(n=>({value:n,label:n?"Color "+(n+1):"Recommended"})),{when:"matugenAutomatic",values:[false]})]),
  block("applications","Application colors",[toggle("themeGtk","GTK applications"),toggle("themeFolders","Palette folders","Match Adwaita or Papirus folders to the palette. Turning this off restores your original icons.",{when:"themeGtk",values:[true]}),toggle("themeQt","Qt applications"),toggle("themeFoot","Terminal colors","Foot and the optional Modesty Kitty profile."),toggle("themeSpotify","Spotify")])]},
 {id:"wallpaper",group:"personal",title:"Wallpaper",icon:"wallpaper",blocks:[
  block("image","Wallpaper",[action("wallpapers","Choose wallpaper"),toggle("wallpaperLivePreview","Live desktop preview","Preview the focused image on the desktop while browsing.")]),
  block("transition","Transitions",[choice("wallpaperTransition","Effect",[{value:"fade",label:"Crossfade"},{value:"none",label:"Instant"}]),slider("wallpaperDuration","Duration",.2,.7,.05," s",{when:"wallpaperTransition",values:["fade"]})]) ]},
 {id:"motion",group:"personal",title:"Motion",icon:"motion_photos_on",blocks:[
  block("animation","Animation",[choice("motion","Style",[{value:"fluid",label:"Fluid"},{value:"gentle",label:"Gentle"},{value:"instant",label:"Reduced motion"}]),slider("motionSpeed","Animation speed",.65,1.5,.05,"×"),slider("hoverLift","Hover movement",0,10,1," px"),slider("tooltipDelay","Tooltip delay",150,1000,50," ms")])]},
 {id:"companion",group:"personal",title:"Window companion",icon:"person",blocks:[
  block("character","Companion",[toggle("companionEnabled","Show companion","Follows supported window edges. Hidden while Luma is open."),choice("companionSide","Window corner",[{value:"left",label:"Left"},{value:"right",label:"Right"}]),slider("companionInset","Distance from corner",0,160,2," px"),slider("companionSize","Size",40,90,2," px")]),
  block("windows","Supported windows",[toggle("companionZen","Zen browser"),toggle("companionTerminal","Terminals")],"","anime swordsman character position left right pet") ]},
 {id:"launcher",group:"apps",title:"Launcher",icon:"search",blocks:[
  block("search","Search & results",[toggle("fuzzyApps","Fuzzy search","Match abbreviated names and application keywords."),toggle("rememberApps","Learn frequent applications"),toggle("launcherCalculator","Calculator","Start with = for calculations and unit conversions.")]),
  block("layout","Layout",[toggle("launcherDescriptions","App descriptions","Show a second line beneath application names."),slider("launcherWidth","Width",420,680,10," px"),slider("launcherVisibleRows","Visible applications",3,8,1,""),action("launcher","Open launcher")])]},
 {id:"search",group:"assistant",title:"Assistant",icon:"luma",blocks:[
  block("answers","Answers",[toggle("searchAiEnabled","AI answers"),toggle("lumaJev","Jev decisions","Understand intent and choose tools for submitted requests."),toggle("lumaAutoAnswer","Answer while typing"),slider("lumaAnswerDelay","Typing pause",700,3000,100," ms",{when:"lumaAutoAnswer",values:[true]}),choice("searchAiModel","Answer model",[{value:"gemini-3.5-flash-lite",label:"3.5 Flash-Lite"},{value:"gemini-3.8-flash",label:"3.8 Flash"},{value:"gemini-3.1-flash-lite",label:"3.1 Flash-Lite"},{value:"gemini-2.5-flash-lite",label:"2.5 Flash-Lite"}])]),
  block("conversation","Conversations",[toggle("lumaRemember","Save conversations"),toggle("lumaActionDetails","Expand action details"),slider("lumaTextSize","Reply text size",12,18,1," px"),action("canvas","Open Luma")]),
  block("capture","Screen sharing",[],"capture","screen share privacy invisible Google Meet Discord")]},
 {id:"luma-access",group:"assistant",title:"Access & tools",icon:"shield",blocks:[
  block("execution","Execution",[toggle("lumaSystem","System tools","Files, commands and supported application interfaces."),choice("lumaAccess","Access mode",[{value:"review",label:"Review commands"},{value:"full",label:"Full access"}],{when:"lumaSystem",values:[true],description:"Full access automatically applies requested steps, including commands that change files or use the network/session. It can delete or alter your data if asked. Administrator commands still require system authentication. Action history records each step."})]),
  block("context","Context & research",[toggle("lumaDesktop","Desktop context","Application names, controls, media and live system readings."),toggle("lumaWindowContext","Read current window","Allow window capture for requests and optional live streaming."),toggle("lumaWeb","Internet research"),toggle("lumaLocalFiles","Local file search")])]},
 {id:"luma-voice",group:"assistant",title:"Voice",icon:"mic",blocks:[
  block("installation","Voice setup",[],"voice","GPT-Live OpenAI Gemini Moonshine speech STT download install microphone local model"),
  block("voice","Pill listening",[toggle("lumaVoice","Voice input","Press Ctrl + backtick to start or stop. Change the key under Keyboard shortcuts."),toggle("lumaVoiceAI","AI for voice sessions","Send general requests and enabled context to your AI provider. Nearby speech can trigger requests.",{when:"lumaVoice",values:[true]}),toggle("lumaOpenAiLive","GPT-Live-1.2","Stream nearby speech to OpenAI while listening. Uses your API project and takes priority over Gemini Live. Window actions can still use Gemini and the selected Codex account.",{when:"lumaVoiceAI",values:[true]}),
    toggle("lumaGeminiLive","Gemini Live transcription","Stream speech to Google when GPT-Live is off. Uses Gemini quota.",{when:"lumaVoice",values:[true]}),
    toggle("lumaCodexPlanner","Use selected Codex account","Use the selected account’s quota for spoken requests and app names. Window control also includes app roles and standard folder names.",{when:"lumaVoiceAI",values:[true]}),
    toggle("lumaLearnShortcuts","Learn voice shortcuts","After two matching verified desktop tasks, repeat the same phrase to skip planning. Keeps action choices in memory. Turn off or lock to forget.",{when:"lumaVoiceWindows",values:[true]}),
    toggle("lumaVoiceWindows","Hands-free window control","With Full access this enables desktop accessibility. While listening, Luma can type, click and share the target window with Gemini without a picker. Nearby speech can trigger tasks. Tap the pill to stop.",{when:"lumaVoice",values:[true]}),
    toggle("lumaLiveView","Share live video","Share the focused window with the live provider while listening, including during silence. Requires Codex and Full access. Tap the pill to stop.",{when:"lumaVoiceWindows",values:[true]}),
    toggle("lumaDesktopView","GPT-Live · Entire desktop","With live video enabled, send all displays to OpenAI, including other apps, private messages and notifications. Turn off to share only the focused window.",{when:"lumaOpenAiLive",values:[true]}),
    toggle("lumaVoiceWarm","Preload local voice at login","Keep the local model ready. Uses RAM. The microphone stays off until you start listening.",{when:"lumaVoice",values:[true]})]),
  block("appearance","Feedback",[toggle("lumaEffects","Living light","Palette light responds to listening, thinking and actions. Motion pauses when idle or hidden.")])]},
 {id:"luma-layout",group:"assistant",title:"Appearance & layout",icon:"tune",blocks:[
  block("size","Proportions",[slider("searchWidth","Width",420,960,5," px"),slider("searchBarHeight","Input height",64,104,1," px"),slider("searchMaxHeight","Maximum height",240,720,5," px"),slider("searchRows","Result rows",2,10,1," rows"),slider("searchRadius","Corner radius",14,34,1," px")]),
  block("position","Position",[slider("searchX","Horizontal",0,100,.1," %"),slider("searchY","Vertical",0,100,.1," %")]),
  block("motion","Motion",[slider("searchMotion","Panel transition",0,400,10," ms"),slider("searchTravelDuration","Pill morph",0,1200,10," ms"),action("searchReset","Reset layout")]),
  block("prefixes","Typed shortcuts",[textInput("searchWebPrefix","Web prefix","Type prefix: followed by a query."),textInput("searchFilePrefix","File prefix","Type prefix: followed by a filename.")])]},
 {id:"luma-knowledge",group:"assistant",title:"Knowledge",icon:"description",blocks:[block("knowledge","Indexed folders",[],"knowledge","PDF notes documents folder index passages")]},
 {id:"luma-providers",group:"assistant",title:"Models & memory",icon:"key",blocks:[block("providers","Providers & personal notes",[],"searchAi","API key Gemini Jev TypeSafe memory notes quota") ]},
 {id:"notifications",group:"apps",title:"Notifications",icon:"notifications",blocks:[
  block("notifications","Notifications",[toggle("peace","Peace","Keep notification history without popups.",{service:"Notifications"}),toggle("notificationBody","Message previews"),slider("notificationDuration","Popup duration",2000,12000,500," ms")])]},
 {id:"shortcuts",group:"apps",title:"Keyboard shortcuts",icon:"keyboard",blocks:[block("shortcuts","Shortcuts",[],"shortcuts","keybind keybinding keyboard super zen terminal spotify themes wallpaper applications workspaces media system pill")]},
 {id:"terminal",group:"apps",title:"Terminal",icon:"terminal",blocks:[block("launch","Terminal applications",[choice("terminal","Terminal applications",["foot","kitty","alacritty","wezterm"],{description:"Used for Terminal=true applications launched by Modesty. Ordinary Kitty uses your normal profile."})]),block("effects","Native cursor trail",[],"terminalEffects","kitty animated animation cursor trail setup optional terminal"),block("artwork","Artwork & rotation",[],"terminal","foot greeting image ascii illustration portrait legends collection favorites hidden size monochrome palette rotation")]},
 {id:"focus",group:"apps",title:"Focus timer",icon:"timer",blocks:[block("focus","Sessions",[toggle("focusQuiet","Peace during focus","Silence popups during focus, then restore your previous setting. Manual changes take priority."),slider("focusMinutes","Default focus",1,120,1," min"),slider("breakMinutes","Break duration",1,60,1," min"),action("focus","Open focus timer")])]},
 {id:"connections",group:"system",title:"Devices & display",icon:"computer",blocks:[
  block("devices","Devices",[action("wifi","Wi-Fi"),action("bluetooth","Bluetooth"),action("display","Displays"),action("sound","Sound")]),
  block("comfort","Comfort & power",[toggle("awake","Keep awake","Prevent automatic locking, blanking and idle sleep.",{service:"KeepAwake"}),toggle("nightLight","Night light","",{service:"Display"}),slider("temperature","Color temperature",2000,6500,25," K",{service:"Display",when:"nightLight",values:[true],description:"Enable night light to adjust."}),action("power","Power menu")])]},
 {id:"lock",group:"system",title:"Lock screen & profile",icon:"lock",blocks:[
  block("lock","Style",[
   choice("lockScreenStyle","Lock screen style",[{value:"legacy",label:"Legacy"},{value:"modern",label:"Modern"}]),
   action("lockpreview","Preview lock screen","preview test entry exit animation unlock wallpaper clock")]),
  block("clock","Clock",[
   slider("lockClockSize","Clock size",80,160,2,"%",{displayScale:100/124,description:"100% uses the default size for your display."}),
   slider("lockFrost","Clock frost",0,100,5,"%",{when:"lockScreenStyle",values:["modern"],description:"Blurred wallpaper color inside the clock digits."}),
   choice("lockClockStyle","Clock style",[{value:"soft",label:"Soft"},{value:"sculpted",label:"Sculpted"},{value:"classic",label:"Classic"}],{when:"lockScreenStyle",values:["legacy"]})]),
  block("motion","Transitions",[
   slider("modernLockDuration","Clock travel duration",220,650,10," ms",{when:"lockScreenStyle",values:["modern"],description:"Matches entry and exit. Follows the speed set in Motion."}),
   toggle("lockRebound","Unlock rebound","A small bounce as the clock docks.",{when:"lockScreenStyle",values:["modern"]}),
   slider("lockDuration","Legacy transition duration",250,900,10," ms",{when:"lockScreenStyle",values:["legacy"]})]),
  block("wallpaper","Wallpaper",[
   slider("lockDim","Wallpaper dimming",0,.7,.05,"%",{displayScale:100}),
   slider("lockBlur","Wallpaper blur",0,1,.05,"%",{displayScale:100,when:"lockScreenStyle",values:["legacy"]})]),
  block("security","Authentication",[action("unlockcheck","Verify unlock password","pam authentication"),action("locknow","Lock now")]),
  block("profile","Profile picture",[],"profile","avatar account image picture")]},
 {id:"recording",group:"system",title:"Screen recording",icon:"videocam",blocks:[block("recording","Recording",[slider("recordCountdown","Countdown",0,5,1," s"),choice("recordFps","Frame rate",[30,60].map(n=>({value:n,label:n+" fps"}))),toggle("recordCursor","Include pointer"),action("recorder","Open recorder")])]},
 {id:"updates",group:"system",title:"Updates",icon:"download",blocks:[block("updates","Modesty updates",[],"updates","ota download install reload restart rollback version dependencies compatibility qt hyprland quickshell")]}];
var legacy=["layout","clock","appearance","motion","launcher","notifications","controls","lock","connections","shortcuts"];
function target(id,label,preferences,keywords) { return {id:id,label:label,preferences:preferences||[],keywords:keywords||""}; }
var customTargets={
 themes:[target("new-theme","New theme",[],"create save edit delete manage custom themes")],
 capture:[target("private-capture","Hide Luma from screen sharing",[],"screen share privacy invisible Google Meet Discord"),target("private-typing","Private typing",["lumaPrivateTyping"],"keyboard focus Analyze Page")],
 terminalEffects:[target("trail","Native cursor trail",[],"kitty animated animation cursor"),target("open","Open animated terminal",[],"kitty launch profile"),target("setup","Set up optional profile",[],"kitty install repair packages")],
 terminal:[target("show-artwork","Show artwork",["terminalGreeting"],"greeting visibility"),target("collection","Artwork collection",["terminalArtCollection"],"portraits action cards legends rotation"),target("pinned","Keep this artwork",["terminalArtPinned"],"pinned rotate collection"),target("favorites","Favorite artwork",["terminalArtFavorites"],"add remove favorite"),target("hidden","Hide artwork",["terminalArtHidden"],"hidden show rotation"),target("favorites-only","Favorites only",["terminalArtFavoritesOnly"]),target("minimal","Minimal greeting",["terminalArtMinimal"]),target("format","Artwork format",["terminalArtFormat"],"image ASCII"),target("palette","Artwork palette",["terminalArtMode"],"character colors monochrome ASCII"),target("size","Artwork size",["terminalArtSize"],"columns"),target("gallery","Browse artwork",[],"gallery find artwork")],
 searchAi:[target("gemini","Gemini API key",[],"provider credentials answers"),target("jev","Jev API key",[],"provider credentials TypeSafe tools decisions"),target("notes","Personal notes",[],"memory"),target("save-notes","Save notes"),target("clear-notes","Clear notes"),target("delete-conversations","Delete all conversations")],
 knowledge:[target("folders","Add knowledge folder",["lumaKnowledgeRoots"],"PDF notes documents indexed roots"),target("rebuild","Refresh local index",[],"rebuild passages")],
 profile:[target("choose-image","Choose profile image",["profileImage"],"avatar account picture"),target("remove-image","Remove profile image")],
 voice:[target("setup","Install local voice",[],"repair installation microphone Moonshine speech model STT")],
 shortcuts:[target("search-shortcuts","Search shortcuts",[],"keyboard keybind bindings")],
 controls:[target("layout","Control tile layout",[],"drag resize reorder undo redo")],
 updates:[target("check","Check for updates"),target("download","Download update"),target("install","Install and reload"),target("reload","Reload shell"),target("rollback","Roll back",[],"restore previous revision")]
};
pages.forEach(p=>p.blocks.forEach(b=>{b.targets=customTargets[b.custom]||[];}));
function page(id) { return pages.find(p=>p.id===(id==="media"?"music":id))||null; }
function resolve(id,block,key) {
 if(id==="lock"&&block==="lock"&&["lockClockSize","lockClockStyle","lockDuration","lockDim","lockBlur"].includes(key))block="";
 if(id==="clock"&&key==="clockFontFamily"){id="appearance";block="type";}
 if(id==="layout"&&key==="expandedRadius"){id="appearance";block="shape";}
 if(id==="appearance"&&block==="interface"&&["fontFamily","crispText","shadows"].includes(key))block=key==="shadows"?"shape":"type";
 if(id==="launcher"&&block==="search"&&key==="terminal"){id="terminal";block="launch";}
 if(id==="media"){id="music";if(block==="pill")block="capsule";}
 if(key==="musicMode"){id="music";block="capsule";key="liveMedia";}
 if(id==="appearance"&&(["themes","palette","applications"].includes(block)||(!block&&key&&page("themes").blocks.some(b=>b.items.some(s=>s.key===key)||b.targets.some(t=>t.id===key)))))id="themes";
 var p=page(id);if(!p)return null;
 if(!block&&key)block=p.blocks.find(b=>b.items.some(s=>s.key===key)||b.targets.some(t=>t.id===key))?.id;
 var b=block?p.blocks.find(b=>b.id===block):null;
 if(block&&!b)return null;
 if(key&&b&&!b.items.some(s=>s.key===key)&&!b.targets.some(t=>t.id===key)&&key!==b.id)return null;
 return {page:p.id,block:block||"",key:key||""};
}
function prerequisite(setting) {
 if(!setting.when)return null;
 for(var p of pages)for(var b of p.blocks)for(var s of b.items)if(s.key===setting.when){
  var value=setting.values[0];var option=(s.options||[]).find(o=>o.value===value);
  return {page:p.id,block:b.id,key:s.key,label:s.label,message:s.label+" must be "+(option?option.label:typeof value==="boolean"?(value?"on":"off"):String(value))+"."};
 }
 return null;
}
function owners(defaults) {
 var result={};
 function add(key,t){if(key in defaults){if(!result[key])result[key]=[];result[key].push(t);}}
 pages.forEach(p=>p.blocks.forEach(b=>{
  b.items.filter(s=>s.kind!=="action"&&!s.service).forEach(s=>add(s.key,{page:p.id,block:b.id,key:s.key}));
  b.targets.forEach(t=>t.preferences.forEach(key=>add(key,{page:p.id,block:b.id,key:t.id})));
 }));
 return result;
}
function search(query) {
 var words=query.toLowerCase().trim().split(/\s+/).filter(Boolean);
 if(!words.length)return [];
 var results=[];
 pages.forEach(p=>p.blocks.forEach(b=>{
  var entries=b.items.concat(b.targets.map(t=>({key:t.id,label:t.label,keywords:t.keywords})));
  entries.forEach(s=>{
   var own=(s.label+" "+(s.description||"")+" "+(s.key||"")+" "+(s.keywords||"")+" "+(s.options||[]).map(o=>o.label).join(" ")).toLowerCase();
   var haystack=own+" "+p.title.toLowerCase()+" "+b.title.toLowerCase()+" "+b.keywords.toLowerCase();
   if(words.every(w=>haystack.includes(w)))results.push({page:p.id,block:b.id,key:s.key,label:s.label,path:p.title+" · "+b.title,icon:p.icon,score:words.every(w=>own.includes(w))?0:1});
  });
 }));
 return results.sort((a,b)=>a.score-b.score);
}
