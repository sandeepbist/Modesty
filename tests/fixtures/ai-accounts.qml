import QtQuick
import QtTest
import Quickshell
import "../../modules/island" as Island
import qs.services
import qs.theme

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
        property bool refreshing: false
        property string switchAfterRefresh: ""
        property bool switchingThread: false
        property bool switchingGlobal: false
        property bool resuming: false
        property string queuedAccountId: ""
        property bool standalone: false
        property bool addingAccount: false
        property string error: ""
        property string warning: ""
        property string notice: ""
        property string threadId: "t1"
        property string activeAccountId: "a1"
        readonly property string globalAccountId: activeAccountId
        property bool autopilotEnabled: false
        property int threshold: 90
        property int pendingCount: 0
        property string autopilotState: "Waiting for quota reset"
        property int globalSwitchCalls: 0
        property int autopilotCalls: 0
        property int switchCalls: 0
        property int refreshCalls: 0
        property int setupCalls: 0
        property int resumeCalls: 0
        readonly property real referenceTime: Math.floor(Date.now() / 1000)
        property var threads: [{id: "t1", title: "Fixture thread", accountId: "a1", busy: false}, {id: "t2", title: "Second thread", accountId: "a2", busy: true},
            ...Array.from({length: 28}, (_, i) => ({id: "other-" + i, title: "A long thread title ".repeat(10) + i, project: "A long project name", accountId: "a1", busy: false}))]
        property var accounts: [
            {id: "a1", label: "Codex", email: "personal@example.test", plan: "Plus", status: "ready", updatedAt: Date.now()/1000, windows: [
                {id: "primary", period: "session", label: "Session", usedPercent: 42, resetsAt: referenceTime + 3661},
                {id: "secondary", period: "weekly", label: "Weekly", usedPercent: 27, resetsAt: Date.now()/1000 + 300000}
            ], resetCredits: 0, canSwitch: true, canSelect: false},
            {id: "a2", label: "Work", email: "work@example.test", plan: "Pro", status: "stale", updatedAt: null, windows: [
                {id: "secondary", period: "weekly", label: "Weekly", usedPercent: 100, resetsAt: null}
            ], resetCredits: null, canSwitch: true, canSelect: true},
            {id: "a3", label: "Backup", email: null, status: "signed-out", windows: [], canSwitch: false, canSelect: false, selectReason: "Sign in to T3 Code"},
            {id: "a4", label: "Codex", email: "fourth@example.test", plan: "Free", status: "ready", windows: [
                {id: "secondary", period: "weekly", usedPercent: 5, resetsAt: Date.now()/1000 + 55000}
            ], canSwitch: true, canSelect: true},
            {id: "a5", label: "Codex", email: "fifth@example.test", plan: "Pro", status: "ready", windows: [
                {id: "primary", period: "session", usedPercent: 87, resetsAt: Date.now()/1000 + 5800},
                {id: "secondary", period: "weekly", usedPercent: 31, resetsAt: Date.now()/1000 + 150000}
            ], resetCredits: 3, canSwitch: true, canSelect: true}
        ]
        function refresh() { refreshCalls++; }
        function resumeThread(thread) { if (thread.resumeRunId) resumeCalls++; }
        function selectThread(id) { threadId = id; error = ""; notice = ""; }
        function switchAccount(id) {
            switchCalls++;
            if (threads.find(thread => thread.id === threadId).busy) {
                error = "Wait for this thread to finish its current work.";
                return;
            }
            threads = threads.map(thread => thread.id === threadId ? Object.assign({}, thread, {accountId: id}) : thread);
            notice = "Switched to " + id;
        }
        function switchGlobal(id) { globalSwitchCalls++; notice = "Default set to " + id; }
        function setAutopilot(enabled) { autopilotCalls++; autopilotEnabled = enabled; }
        function setThreshold(percent) { threshold = percent; }
        function setup() { setupCalls++; addingAccount = !addingAccount; }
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
        function stage() { return island.surface.diagnostics().stages.find(stage => stage.name === "clock"); }
        function openPanel() {
            AiAccounts.snapshot = {accounts: fixture.accounts, threads: fixture.threads, activeAccountId: fixture.activeAccountId};
            IslandState.toggle("aiaccounts");
            tryVerify(() => {
                panel = findChild(island.surface, "accounts-surface");
                return panel !== null;
            }, 3000, "Accounts content loads in the island");
            panel.controller = fixture;
            tryVerify(() => panel.enabled && stage().panel === "aiaccounts" && Math.abs(stage().height - stage().targetHeight) < 2, 3000, "Island settles at account height");
        }
        function test_contract() {
            tryVerify(() => Startup.progress === 1 && island.inputAllowed && stage().panel === "idle", 3000, "Island is ready");
            const rest = stage().height;
            openPanel();
            tryVerify(() => stage().height > rest && stage().panel === "aiaccounts", 2000, "The clock pill expands into the accounts stage");
            verify(!findChild(panel, "accounts-close"), "Island panel has no close control");
            const activeDot = findChild(panel, "account-active-dot-a1");
            verify(activeDot.opacity > 0 && activeDot.width === 7, "Wallpaper-style active dot is visible");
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
            const scroll = findChild(panel, "accounts-scroll");
            tryVerify(() => scroll.contentHeight <= scroll.height + 1, 3000, "All five accounts fit without scrolling");
            verify(!findChild(panel, "account-details-a1"), "Account facts are visible without disclosure");
            compare(findChild(panel, "account-name-a1").text, "personal@example.test");
            compare(findChild(panel, "account-plan-a4").text, "Free");
            const creditChip = findChild(panel, "account-credits-a1");
            const creditCount = findChild(panel, "account-credit-count-a1");
            compare(creditCount.text, "0");
            verify(creditChip.visible && !creditChip.available);
            compare(findChild(panel, "account-credit-count-a2").text, "—");
            verify(!findChild(panel, "account-credits-a3").visible);
            compare(findChild(panel, "account-credits-a5").Accessible.name, "3 reset credits available");
            verify(findChild(panel, "account-credits-a5").available);
            fixture.accounts = fixture.accounts.map(account => account.id === "a1"
                ? Object.assign({}, account, {resetCredits: 1}) : account);
            compare(creditCount.text, "1");
            verify(creditChip.available, "New reset credits appear without reopening the panel");
            for (const id of ["a1", "a2", "a3", "a4", "a5"]) {
                const session = findChild(panel, "account-5h-" + id);
                const weekly = findChild(panel, "account-weekly-" + id);
                verify(session.visible && weekly.visible, "Both meters render on every collapsed row");
                compare(session.Accessible.name, "5-hour quota");
                compare(weekly.Accessible.name, "Weekly quota");
            }
            compare(findChild(panel, "account-5h-a1").valueText, "58%");
            compare(findChild(panel, "account-weekly-a1").valueText, "73%");
            compare(findChild(panel, "account-5h-a2").valueText, "—");
            compare(findChild(panel, "account-weekly-a2").valueText, "0%");
            compare(findChild(panel, "account-weekly-a3").valueText, "—");
            const sessionReset = findChild(panel, "account-5h-a1-reset");
            const weeklyReset = findChild(panel, "account-weekly-a1-reset");
            const sessionDate = new Date((fixture.referenceTime + 3661) * 1000);
            const weeklyDate = new Date(fixture.accounts[0].windows[1].resetsAt * 1000);
            const now = panel.now;
            panel.now = fixture.referenceTime;
            compare(sessionReset.text, "1h 01m · " + Qt.formatDateTime(sessionDate, "HH:mm"));
            compare(weeklyReset.text, Qt.formatDateTime(weeklyDate, "d MMM · HH:mm"));
            verify(sessionReset.visible && !sessionReset.truncated && weeklyReset.visible && !weeklyReset.truncated);
            Preferences.set("use24Hour", false);
            compare(sessionReset.text, "1h 01m · " + Qt.formatDateTime(sessionDate, "h:mm AP"));
            panel.now = fixture.referenceTime + 3616;
            compare(sessionReset.text, "45s · " + Qt.formatDateTime(sessionDate, "h:mm AP"));
            verify(!sessionReset.truncated && !weeklyReset.truncated, "Local reset times fit in 12-hour format");
            panel.now = fixture.referenceTime + 3661;
            compare(sessionReset.text, "Reset due");
            panel.now = now;
            const displayWidth = island.surface.availableWidth;
            island.surface.availableWidth = 390;
            tryVerify(() => panel.compact && scroll.contentHeight <= scroll.height + 1
                && Math.abs(stage().height - stage().targetHeight) < 2, 3000, "Five accounts fit in the narrow island");
            verify(!sessionReset.truncated && !weeklyReset.truncated, "Reset times stay readable in the narrow island");
            for (const name of ["accounts-setup", "accounts-autopilot", "accounts-refresh", "accounts-thread-view"]) {
                const action = findChild(panel, name);
                tryVerify(() => action.visible && action.mapToItem(panel, action.width, 0).x <= panel.width, 1000,
                    name + " stays inside the narrow footer");
            }
            island.surface.availableWidth = displayWidth;
            Preferences.set("use24Hour", true);
            tryVerify(() => !panel.compact && scroll.contentHeight <= scroll.height + 1
                && Math.abs(stage().height - stage().targetHeight) < 2, 3000);
            mouseClick(findChild(panel, "account-card-a1"), 20, 20);
            compare(fixture.globalSwitchCalls, 0, "Clicking the current account does nothing");
            wait(100);
            mouseClick(findChild(panel, "account-card-a2"), 20, 20);
            compare(fixture.globalSwitchCalls, 1, "Click anywhere on a selectable row to switch once");
            mouseClick(backup);
            compare(fixture.globalSwitchCalls, 2, "One click switches the default");
            backup.forceActiveFocus();
            tryVerify(() => backup.activeFocus, 1000, "Switch button takes focus");
            keyClick(Qt.Key_Space);
            compare(fixture.globalSwitchCalls, 3, "Keyboard switches the default once");
            compare(fixture.switchCalls, 0, "Default view never switches one thread");
            fixture.busy = true;
            verify(!backup.enabled, "Busy prevents duplicate switch");
            fixture.refreshing = true;
            verify(backup.enabled, "A quota refresh can accept one switch");
            fixture.switchAfterRefresh = "a2";
            verify(!backup.enabled, "Ignore duplicate clicks while the selection is waiting");
            fixture.switchAfterRefresh = "";
            fixture.refreshing = false;
            fixture.busy = false;
            const mode = findChild(panel, "accounts-thread-view");
            mouseClick(mode);
            verify(threadPicker.visible, "Thread picker is available on demand");
            compare(mode.label, "All accounts");
            verify(island.surface.popupInputRegion === null, "Changing mode keeps input inside the island");
            mouseClick(threadPicker);
            const threadList = findChild(panel, "accounts-thread-list");
            tryVerify(() => threadList.activeFocus && threadList.count === 30 && threadList.height > 0, 1000);
            verify(threadList.height < threadList.contentHeight, "The thread list has a bounded scroll area");
            verify(threadList.mapToItem(panel, threadList.width, threadList.height).y <= panel.viewportHeight,
                "Thread list stays inside the panel viewport");
            verify(island.surface.popupInputRegion === null, "The picker stays inside the island input region");
            keyClick(Qt.Key_Down);
            keyClick(Qt.Key_Return);
            compare(fixture.threadId, "t2", "Keyboard selects a thread from the inline list");
            verify(!threadList.visible);
            const feedback = findChild(panel, "accounts-switch-feedback");
            verify(feedback.visible && feedback.text.includes("idle"), "Busy threads show why the switch can wait");
            tryVerify(() => stage().height >= stage().targetHeight - 2, 3000);
            mouseClick(findChild(panel, "account-card-a1"), 24, 20);
            compare(fixture.switchCalls, 1, "Clicking a row rechecks the thread with T3");
            verify(fixture.error.includes("finish"), "A still-running thread reports the reason");
            mouseClick(threadPicker);
            wait(150);
            mouseClick(threadList.itemAtIndex(0));
            compare(fixture.threadId, "t1", "Clicking a list option selects it and closes the list");
            const threadTarget = findChild(panel, "account-card-a2");
            tryVerify(() => threadTarget.visible && threadTarget.mapToItem(scroll, 0, threadTarget.height).y <= scroll.height + 1
                && Math.abs(stage().height - stage().targetHeight) < 2, 3000, "The last account fits after the picker closes");
            mouseClick(threadTarget, 24, 20);
            compare(fixture.switchCalls, 2, "Clicking an account row switches the selected thread");
            verify(threadTarget.inUse);
            verify(feedback.visible && feedback.text.includes("Switched"), "Confirmed switch appears in the panel");
            mouseClick(threadPicker);
            keyClick(Qt.Key_Escape);
            verify(!threadList.visible && fixture.opened, "Escape closes the thread list before the panel");
            fixture.threadId = "missing";
            verify(!backup.enabled, "Missing target prevents switch");
            fixture.threadId = "t1";
            mode.forceActiveFocus();
            keyClick(Qt.Key_Space);
            verify(!threadPicker.visible, "Mode button returns to all accounts");
            const second = findChild(panel, "account-card-a2");
            fixture.accounts = fixture.accounts.map(account => Object.assign({}, account));
            compare(findChild(panel, "account-card-a2"), second);
            const first = findChild(panel, "account-card-a1");
            const later = findChild(panel, "account-card-a5");
            const weeklyOnly = findChild(panel, "account-card-a4");
            const unknown = findChild(panel, "account-card-a3");
            tryVerify(() => first.y < later.y && later.y < weeklyOnly.y && weeklyOnly.y < unknown.y && unknown.y < second.y,
                1000, "Upcoming resets come first, followed by unknown and exhausted accounts");
            fixture.activeAccountId = "a2";
            verify(second.inUse && second.y > first.y, "Changing the active account leaves reset order intact");

            const quotaSnapshot = fixture.accounts;
            fixture.accounts = quotaSnapshot.map(account => account.id === "a1" ? Object.assign({}, account, {
                windows: account.windows.map(window => window.period === "weekly"
                    ? Object.assign({}, window, {usedPercent: 100}) : window)
            }) : account);
            tryVerify(() => first.y > unknown.y && first.y < second.y, 1000, "An exhausted weekly quota moves the row below usable accounts");
            fixture.accounts = quotaSnapshot;
            tryVerify(() => first.y < later.y, 1000, "Fresh headroom restores reset order");
            compare(findChild(panel, "account-card-a1"), first, "Reordering keeps the account row");
            fixture.activeAccountId = "a1";
            const autopilot = findChild(panel, "accounts-autopilot");
            const slider = findChild(panel, "accounts-threshold");
            compare(fixture.autopilotCalls, 0, "Autopilot only starts by user action");
            compare(autopilot.label, "Autopilot");
            verify(!autopilot.Accessible.checked);
            verify(!slider.visible, "Disabled Autopilot keeps the threshold row collapsed");
            autopilot.forceActiveFocus();
            keyClick(Qt.Key_Space);
            compare(fixture.autopilotCalls, 1);
            verify(autopilot.Accessible.checked);
            tryVerify(() => slider.visible, 1000, "Autopilot reveals its threshold");
            slider.forceActiveFocus();
            keyClick(Qt.Key_Left);
            compare(fixture.threshold, 89);
            compare(findChild(panel, "accounts-autopilot-state").text, "Waiting for quota reset");
            fixture.autopilotState = "Watching quota";
            verify(!findChild(panel, "accounts-autopilot-state").visible, "Normal Autopilot status stays quiet");
            fixture.pendingCount = 2;
            compare(findChild(panel, "accounts-pending").text, "2 threads left to switch");
            findChild(panel, "accounts-refresh").clicked();
            const add = findChild(panel, "accounts-setup");
            wait(160);
            compare(add.label, "Add account");
            compare(add.icon, "person_add");
            mouseClick(add);
            compare(fixture.refreshCalls, 1, "Refresh invokes controller");
            compare(fixture.setupCalls, 1, "Add account is available in one click");
            compare(add.label, "Cancel sign-in");
            compare(add.icon, "close");
            mouseClick(add);
            compare(fixture.setupCalls, 2, "Sign-in can be cancelled from the same button");
            fixture.standalone = true;
            verify(!findChild(panel, "accounts-standalone"));
            verify(!add.enabled && findChild(panel, "accounts-refresh").enabled, "CLI mode keeps quota refresh available");
            fixture.standalone = false;
            const originalThreads = fixture.threads;
            fixture.threads = fixture.threads.map(thread => thread.id === "t1"
                ? Object.assign({}, thread, {accountId: "a1", resumeRunId: "blocked-run"}) : thread);
            const resume = findChild(panel, "accounts-resume");
            tryVerify(() => resume.visible && resume.enabled && Math.abs(stage().height - stage().targetHeight) < 2, 3000);
            mouseClick(resume);
            compare(fixture.resumeCalls, 1, "The play button resumes one confirmed thread explicitly");
            fixture.threads = originalThreads;
            AiAccounts.operation = "switch-global";
            AiAccounts.requestedAccountId = "a5";
            AiAccounts.finish(JSON.stringify({waitingForT3: true, cliAccountId: "a5"}));
            compare(AiAccounts.queuedAccountId, "a5");
            compare(AiAccounts.globalAccountId, "a5", "The active dot follows the CLI account immediately");
            compare(AiAccounts.activeAccountId, "a1", "Selecting offline does not claim the default changed");
            AiAccounts.operation = "switch-global";
            AiAccounts.finish(JSON.stringify({accounts: fixture.accounts, threads: fixture.threads, activeAccountId: "a5"}));
            compare(AiAccounts.queuedAccountId, "");
            compare(AiAccounts.activeAccountId, "a5");
            AiAccounts.operation = "refresh";
            const reading = Object.assign({}, AiAccounts.snapshot.accounts[0], {resetCredits: 2});
            AiAccounts.receive(JSON.stringify({quotaReading: reading, activeAccountId: "a1"}));
            verify(AiAccounts.refreshing, "A partial update keeps the refresh running");
            compare(AiAccounts.snapshot.accounts[0].resetCredits, 2);
            AiAccounts.switchGlobal("a2");
            AiAccounts.switchGlobal("a4");
            compare(AiAccounts.switchAfterRefresh, "a2", "Preserve the first click during quota refresh");
            AiAccounts.operation = "";
            AiAccounts.startWaitingSwitch();
            compare(AiAccounts.switchAfterRefresh, "");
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
