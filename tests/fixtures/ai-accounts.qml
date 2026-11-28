import QtQuick
import QtTest
import Quickshell
import "../../modules/island" as Island
import qs.services
import qs.theme

// Run in the isolated compositor created by tests/ai-accounts-ui.py.
ShellRoot {
    Component.onCompleted: {
        Preferences.set("fontFamily", "SF Compact Rounded");
        Preferences.set("bodyFontSize", 11.5);
        Preferences.set("motion", "gentle");
    }
    QtObject {
        id: fixture
        readonly property bool opened: IslandState.menu === "aiaccounts"
        property bool busy: false
        property string error: ""
        property string warning: ""
        property string notice: ""
        property string threadId: "t1"
        property string activeAccountId: "a1"
        property bool autopilotEnabled: false
        property int threshold: 90
        property int pendingCount: 0
        property string autopilotState: "Waiting for quota reset"
        property int globalSwitchCalls: 0
        property int autopilotCalls: 0
        property int switchCalls: 0
        property int refreshCalls: 0
        property int setupCalls: 0
        property var threads: [{id: "t1", title: "Fixture thread", accountId: "a1", busy: false}, {id: "t2", title: "Second thread", accountId: "a2", busy: true}]
        property var accounts: [
            {id: "a1", label: "Personal", email: "personal@example.test", plan: "Plus", status: "ready", updatedAt: Date.now()/1000, windows: [
                {id: "primary", period: "session", label: "Session", usedPercent: 42, resetsAt: Date.now()/1000 + 3661},
                {id: "secondary", period: "weekly", label: "Weekly", usedPercent: 27, resetsAt: Date.now()/1000 + 300000}
            ], resetCredits: 0, canSwitch: true, canSelect: false},
            {id: "a2", label: "Work", email: "work@example.test", plan: "Pro", status: "stale", updatedAt: null, windows: [
                {id: "secondary", period: "weekly", label: "Weekly", usedPercent: 100, resetsAt: null}
            ], resetCredits: null, canSwitch: true, canSelect: true},
            {id: "a3", label: "Backup", email: null, status: "signed-out", windows: [], canSwitch: false, canSelect: false, selectReason: "Sign in to T3 Code"}
        ]
        function refresh() { refreshCalls++; }
        function selectThread(id) { threadId = id; }
        function switchAccount(id) { switchCalls++; notice = "Switched to " + id; }
        function switchGlobal(id) { globalSwitchCalls++; notice = "Default set to " + id; }
        function setAutopilot(enabled) { autopilotCalls++; autopilotEnabled = enabled; }
        function setThreshold(percent) { threshold = percent; }
        function setup() { setupCalls++; }
    }
    Island.Island { id: island }

    Timer {
        interval: 350
        running: true
        onTriggered: {
            try { tests.test_contract(); }
            catch (error) { console.error(error, error.stack); Qt.exit(1); }
        }
    }
    TestCase {
        id: tests
        parent: island.contentItem
        property Item panel: null
        name: "AccountsPanel"
        when: false
        function chooseOption(index) {
            const button = findChild(panel, "accounts-more");
            button.clicked();
            const menu = findChild(button, "accounts-options");
            tryVerify(() => menu.opened, 1000);
            verify(island.surface.popupInputRegion !== null, "Options menu shares the island input mask");
            mouseClick(menu.itemAt(index));
            tryVerify(() => !menu.visible, 1000);
        }
        function stage() { return island.surface.diagnostics().stages.find(stage => stage.name === "clock"); }
        function openPanel() {
            IslandState.toggle("aiaccounts");
            tryVerify(() => {
                panel = findChild(island.surface, "accounts-surface");
                return panel !== null;
            }, 3000, "Accounts content loads in the island");
            panel.controller = fixture;
            tryVerify(() => panel.enabled && stage().panel === "aiaccounts" && Math.abs(stage().height - stage().targetHeight) < 2, 3000, "Island settles at account height");
        }
        function test_contract() {
            tryVerify(() => Startup.progress === 1 && island.inputAllowed, 3000, "Island is ready");
            const rest = stage().height;
            openPanel();
            verify(stage().height > rest && stage().panel === "aiaccounts", "The clock pill expands into the accounts stage");
            verify(!findChild(panel, "accounts-close"), "Island panel has no close control");
            const activeDot = findChild(panel, "account-active-dot-a1");
            verify(activeDot.visible && activeDot.width === 7, "Wallpaper-style active dot is visible");
            compare(findChild(panel, "account-name-a1").font.family, Tokens.font, "Account text uses the shell font");
            if (!Tokens.missingFonts.includes("SF Compact Rounded")) compare(Tokens.font, "SF Compact Rounded");
            const current = findChild(panel, "account-switch-a1");
            const backup = findChild(panel, "account-switch-a2");
            const exhausted = findChild(panel, "account-switch-a3");
            verify(current && backup && exhausted, "Account actions render");
            const threadPicker = findChild(panel, "accounts-thread-selector");
            verify(!threadPicker.visible, "Account view hides thread controls by default");
            verify(!current.enabled, "Current account cannot switch");
            verify(backup.enabled, "Ready target can switch");
            verify(!exhausted.enabled, "Signed-out account cannot switch");
            for (const id of ["a1", "a2", "a3"]) {
                const session = findChild(panel, "account-5h-" + id);
                const weekly = findChild(panel, "account-weekly-" + id);
                verify(session.visible && weekly.visible, "Both meters render on every collapsed row");
            }
            compare(findChild(panel, "account-5h-a1").valueText, "58% left");
            compare(findChild(panel, "account-weekly-a1").valueText, "73% left");
            compare(findChild(panel, "account-5h-a2").valueText, "Unknown");
            compare(findChild(panel, "account-weekly-a2").valueText, "0% left");
            compare(findChild(panel, "account-weekly-a3").valueText, "Unknown");
            mouseClick(findChild(panel, "account-card-a1"), 20, 20);
            compare(fixture.globalSwitchCalls, 0, "Rendering and card clicks never switch");
            wait(100);
            mouseClick(backup);
            compare(fixture.globalSwitchCalls, 1, "One click switches the default");
            backup.forceActiveFocus();
            tryVerify(() => backup.activeFocus, 1000, "Switch button takes focus");
            keyClick(Qt.Key_Space);
            compare(fixture.globalSwitchCalls, 2, "Keyboard switches the default once");
            compare(fixture.switchCalls, 0, "Default view never switches one thread");
            fixture.busy = true;
            verify(!backup.enabled, "Busy prevents duplicate switch");
            fixture.busy = false;
            chooseOption(0);
            verify(threadPicker.visible, "Thread picker is available on demand");
            backup.forceActiveFocus();
            keyClick(Qt.Key_Space);
            compare(fixture.switchCalls, 1, "Thread view switches only the selected thread");
            fixture.threadId = "t2";
            verify(!current.enabled, "Running target prevents switch");
            fixture.threadId = "missing";
            verify(!backup.enabled, "Missing target prevents switch");
            fixture.threadId = "t1";
            chooseOption(0);
            const card = findChild(panel, "account-card-a2");
            compare(card.countdown(null), "Reset time unknown");
            compare(card.countdown(0), "Reset due");
            compare(card.countdown(panel.now + 3661), "1h 2m");
            findChild(panel, "account-details-a2").clicked();
            verify(card.expanded, "Quota details expand on demand");
            fixture.accounts = fixture.accounts.map(account => Object.assign({}, account));
            compare(findChild(panel, "account-card-a2"), card);
            verify(card.expanded, "Polling keeps the expanded row open");
            fixture.activeAccountId = "a2";
            const first = findChild(panel, "account-card-a1");
            tryVerify(() => card.parent.y < first.parent.y, 1000, "The active account is first");
            compare(findChild(panel, "account-card-a2"), card);
            verify(card.expanded && findChild(panel, "account-5h-a2").featured, "Account changes retain details and highlight both quotas");
            fixture.activeAccountId = "a1";
            const autopilot = findChild(panel, "accounts-autopilot");
            const slider = findChild(panel, "accounts-threshold");
            compare(fixture.autopilotCalls, 0, "Autopilot only starts by user action");
            verify(!slider.visible, "Disabled Autopilot keeps the threshold row collapsed");
            autopilot.forceActiveFocus();
            keyClick(Qt.Key_Space);
            compare(fixture.autopilotCalls, 1);
            tryVerify(() => slider.visible, 1000, "Autopilot reveals its threshold");
            slider.forceActiveFocus();
            keyClick(Qt.Key_Left);
            compare(fixture.threshold, 89);
            compare(findChild(panel, "accounts-autopilot-state").text, "Waiting for quota reset");
            fixture.autopilotState = "Watching quota";
            verify(!findChild(panel, "accounts-autopilot-state").visible, "Normal Autopilot status stays quiet");
            fixture.pendingCount = 2;
            compare(findChild(panel, "accounts-pending").text, "2 thread switches pending");
            findChild(panel, "accounts-refresh").clicked();
            chooseOption(1);
            compare(fixture.refreshCalls, 1, "Refresh invokes controller");
            compare(fixture.setupCalls, 1, "Add accounts invokes setup");
            backup.forceActiveFocus();
            keyClick(Qt.Key_Escape);
            verify(!fixture.opened, "Escape closes the island panel");
            if (!Tokens.reducedMotion) verify(stage().height > rest + 2, "The island springs back over multiple frames");
            tryVerify(() => !findChild(island.surface, "accounts-surface"), 3000, "Closing releases account content");
            tryVerify(() => Math.abs(stage().height - rest) < 2, 3000, "Island returns to the resting pill");
            fixture.accounts = [];
            fixture.threads = [];
            openPanel();
            IslandState.openMenu("clock");
            verify(!fixture.opened && IslandState.menu === "clock", "Changing the island panel closes accounts");
            tryVerify(() => stage().entries.some(entry => entry.name === "clock" && entry.enabled), 3000, "Clock opens on the same island");
            IslandState.toggle("aiaccounts");
            verify(fixture.opened, "Shortcut state reopens the island panel");
            IslandState.toggle("aiaccounts");
            verify(!fixture.opened, "Shortcut state closes the island panel");
            console.log("PASS Accounts overlay contract and keyboard");
            Qt.quit();
        }
    }
}
