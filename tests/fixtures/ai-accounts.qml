import QtQuick
import QtTest
import Quickshell
import "../../modules/accounts" as Accounts

// Run in the isolated compositor created by tests/ai-accounts-ui.py.
ShellRoot {
    QtObject {
        id: fixture
        property bool opened: false
        property bool busy: false
        property string error: ""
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
        function close() { opened = false; }
        function refresh() { refreshCalls++; }
        function selectThread(id) { threadId = id; }
        function switchAccount(id) { switchCalls++; notice = "Switched to " + id; }
        function switchGlobal(id) { globalSwitchCalls++; notice = "Default set to " + id; }
        function setAutopilot(enabled) { autopilotCalls++; autopilotEnabled = enabled; }
        function setThreshold(percent) { threshold = percent; }
        function setup() { setupCalls++; }
    }
    Accounts.AccountsPanel { id: panel; controller: fixture }
    Timer { interval: 250; running: true; onTriggered: { try { fixture.opened = true; tests.test_contract(); } catch (error) { console.error(error, error.stack); Qt.exit(1); } } }
    TestCase {
        id: tests
        parent: panel.contentItem
        name: "AccountsPanel"
        when: false
        function chooseOption(index) {
            const button = findChild(panel.contentItem, "accounts-more");
            button.clicked();
            const menu = findChild(button, "accounts-options");
            tryVerify(() => menu.opened, 1000);
            mouseClick(menu.itemAt(index));
            tryVerify(() => !menu.visible, 1000);
        }
        function test_contract() {
            wait(250);
            const current = findChild(panel.contentItem, "account-switch-a1");
            const backup = findChild(panel.contentItem, "account-switch-a2");
            const exhausted = findChild(panel.contentItem, "account-switch-a3");
            verify(current && backup && exhausted, "Account actions render");
            const threadPicker = findChild(panel.contentItem, "accounts-thread-selector");
            verify(!threadPicker.visible, "Account view hides thread controls by default");
            verify(!current.enabled, "Current account cannot switch");
            verify(backup.enabled, "Ready target can switch");
            verify(!exhausted.enabled, "Signed-out account cannot switch");
            for (const id of ["a1", "a2", "a3"]) {
                const session = findChild(panel.contentItem, "account-5h-" + id);
                const weekly = findChild(panel.contentItem, "account-weekly-" + id);
                verify(session.visible && weekly.visible, "Both meters render on every collapsed row");
            }
            compare(findChild(panel.contentItem, "account-5h-a1").valueText, "58% left");
            compare(findChild(panel.contentItem, "account-weekly-a1").valueText, "73% left");
            compare(findChild(panel.contentItem, "account-5h-a2").valueText, "Unknown");
            compare(findChild(panel.contentItem, "account-weekly-a2").valueText, "0% left");
            compare(findChild(panel.contentItem, "account-weekly-a3").valueText, "Unknown");
            mouseClick(findChild(panel.contentItem, "account-card-a1"), 20, 20);
            compare(fixture.globalSwitchCalls, 0, "Rendering and card clicks never switch");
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
            const card = findChild(panel.contentItem, "account-card-a2");
            compare(card.countdown(null), "Reset time unknown");
            compare(card.countdown(0), "Reset due");
            compare(card.countdown(panel.now + 3661), "Resets in 1h 2m");
            findChild(panel.contentItem, "account-details-a2").clicked();
            verify(card.expanded, "Quota details expand on demand");
            fixture.accounts = fixture.accounts.map(account => Object.assign({}, account));
            compare(findChild(panel.contentItem, "account-card-a2"), card);
            verify(card.expanded, "Polling keeps the expanded row open");
            fixture.activeAccountId = "a2";
            const first = findChild(panel.contentItem, "account-card-a1");
            tryVerify(() => card.parent.y < first.parent.y, 1000, "The active account is first");
            compare(findChild(panel.contentItem, "account-card-a2"), card);
            verify(card.expanded && findChild(panel.contentItem, "account-5h-a2").featured, "Account changes retain details and highlight both quotas");
            fixture.activeAccountId = "a1";
            const autopilot = findChild(panel.contentItem, "accounts-autopilot");
            const slider = findChild(panel.contentItem, "accounts-threshold");
            compare(fixture.autopilotCalls, 0, "Autopilot only starts by user action");
            verify(!slider.visible, "Disabled Autopilot keeps the threshold row collapsed");
            autopilot.forceActiveFocus();
            keyClick(Qt.Key_Space);
            compare(fixture.autopilotCalls, 1);
            verify(slider.visible, "Autopilot reveals its threshold");
            slider.forceActiveFocus();
            keyClick(Qt.Key_Left);
            compare(fixture.threshold, 89);
            compare(findChild(panel.contentItem, "accounts-autopilot-state").description, "Waiting for quota reset");
            fixture.pendingCount = 2;
            compare(findChild(panel.contentItem, "accounts-pending").text, "2 thread switches pending");
            findChild(panel.contentItem, "accounts-refresh").clicked();
            chooseOption(1);
            compare(fixture.refreshCalls, 1, "Refresh invokes controller");
            compare(fixture.setupCalls, 1, "Add accounts invokes setup");
            backup.forceActiveFocus();
            keyClick(Qt.Key_Escape);
            verify(!fixture.opened, "Escape closes overlay");
            wait(250);
            verify(!panel.visible, "Close animation releases window");
            fixture.accounts = [];
            fixture.threads = [];
            fixture.opened = true;
            wait(200);
            verify(panel.visible, "Empty fixture renders without credentials");
            mouseClick(panel.contentItem, 1, 1);
            verify(!fixture.opened, "Outside click closes overlay");
            console.log("PASS Accounts overlay contract and keyboard");
            Qt.quit();
        }
    }
}
