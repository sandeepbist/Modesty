"""Exercise real GCR prompts with an isolated bus, daemon and disposable vault."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def isolated():
    import dbus
    import time

    with subprocess.Popen(["/bin/sh", ROOT/"scripts/pill-auth"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, bufsize=0) as agent:
        def event(kind):
            assert select.select([agent.stdout], [], [], 12)[0], kind
            row = agent.stdout.readline()
            assert b"fixture-reply" not in row
            msg = json.loads(row)
            assert msg["event"] == kind, msg
            return msg

        def answer(request, value):
            agent.stdin.write(f'{request["id"]}:{int(bool(value))}0{value}\n'.encode())
            assert event("done")["id"] == request["id"]

        event("ready")
        bus = dbus.SessionBus()
        assert not bus.name_has_owner("org.freedesktop.secrets")
        for name in ("org.gnome.keyring.SystemPrompter", "org.modesty.SudoPrompt"):
            try:
                bus.call_blocking(name, "/", "org.freedesktop.DBus.Peer", "Ping", "", (), timeout=2)
            except dbus.DBusException as error:
                assert error.get_dbus_name() == "org.freedesktop.DBus.Error.AccessDenied", error
            else:
                raise AssertionError("Unverified sender accepted")
        helper = Path(os.environ["XDG_RUNTIME_DIR"])/"modesty-auth/agent"
        refusal = subprocess.run([helper, "Password:"], capture_output=True, timeout=2)
        assert refusal.returncode and not refusal.stdout
        daemon = subprocess.Popen(["gnome-keyring-daemon", "--foreground", "--components=secrets",
                 "--control-directory=" + os.environ["XDG_RUNTIME_DIR"] + "/keyring"], stdout=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if bus.name_has_owner("org.freedesktop.secrets"): break
                time.sleep(.03)
            service = dbus.Interface(bus.get_object("org.freedesktop.secrets", "/org/freedesktop/secrets"),
                                     "org.freedesktop.Secret.Service")
            def lookup():
                return subprocess.Popen(["secret-tool","lookup","test","modesty-fixture"],stdout=subprocess.PIPE)

            secret = "fixture-reply • 42"
            with subprocess.Popen(["secret-tool", "store", "--label=Dummy", "test", "modesty-fixture"],
                                  stdin=subprocess.PIPE) as client:
                client.stdin.write(b"simulation")
                client.stdin.close()
                new = event("request")
                assert new["password-new"] and not new["admin"]
                answer(new, secret)
                assert client.wait(5) == 0
            path = service.ReadAlias("default")
            service.Lock([path])
            with lookup() as client:
                unlock = event("request")
                assert not unlock["password-new"] and not unlock["confirm"]
                answer(unlock, "")
                assert client.wait(5) != 0
            with lookup() as client:
                unlock = event("request")
                agent.stdin.write(f'{new["id"]}:10stale\n'.encode())
                assert not select.select([agent.stdout], [], [], .15)[0]
                answer(unlock, "fixture-reply wrong")
                retry = event("request")
                assert retry["warning"] and retry["id"] != unlock["id"]
                answer(retry, secret)
                assert client.communicate(timeout=5)[0].strip() == b"simulation"
            service.Lock([path])
            with lookup() as client:
                event("request")
                agent.stdin.close()
                assert agent.wait(4) == 0
                assert client.wait(5) != 0
        finally:
            daemon.terminate()
            daemon.wait(4)


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated"] and os.getenv("MODESTY_TEST_VAULT") == os.environ.get("HOME") and os.getenv("MODESTY_TEST_VAULT"):
        isolated()
    else:
        with tempfile.TemporaryDirectory() as home:
            runtime = Path(home)/"run"
            (runtime/"keyring").mkdir(mode=0o700, parents=True)
            runtime.chmod(0o700)
            (Path(home)/".local/share/keyrings").mkdir(parents=True)
            subprocess.run(["dbus-run-session", "--", sys.executable, "-I", __file__, "--isolated"],
                env=dict(PATH="/usr/bin", HOME=home, MODESTY_TEST_VAULT=home,
                         XDG_RUNTIME_DIR=str(runtime), LANG="C.UTF-8"), check=True, timeout=25)
        print("PASS isolated keyring creation, cancellation, stale replies, retry, unlock and shell shutdown")
        from qml import run
        run('''import QtQuick
import QtTest
import Quickshell
import "modules/island" as Island
import qs.services
ShellRoot {
    FloatingWindow {
        visible: true; implicitWidth: 380; implicitHeight: 520
        Island.AuthenticationMenu { id: panel; width: parent.width; focus: true }
    }
    TestCase { id: keys; when: false }
    function check(ok, message) { if (!ok) throw new Error(message); }
    Timer {
        running: true; interval: 120
        onTriggered: { try {
            const field = keys.findChild(panel, "authResponse"), again = keys.findChild(panel, "authRepeat");
            check(panel.preview && !Authorization.enabled, "Live agent enabled during preview");
            Authorization.receive({event:"request",id:1,"password-new":true});
            keys.wait(50);
            check(IslandState.state === "authentication" && field.activeFocus && again.visible, "Password focus");
            keys.keyClick("a");
            keys.keyClick(Qt.Key_Return);
            keys.keyClick("b");
            check(again.activeFocus && panel.mismatch && field.echoMode === TextInput.Password, "Repeat password");
            Authorization.receive({event:"request",id:2,admin:true});
            check(Authorization.prompt.id === 1 && field.text === "a", "Concurrent request disrupted typing");
            Authorization.receive({event:"done", id:1});
            Authorization.receive({event:"request",id:3,warning:"Try again"});
            keys.wait(60);
            check(panel.hasError && field.activeFocus && !field.text && !again.text && !again.visible, "Retry state");
            keys.keyClick("x");
            Authorization.receive({event:"done",id:1});
            keys.wait(210);
            check(field.text === "x" && !Authorization.submitted, "Stale completion cleared input");
            keys.keyClick(Qt.Key_Escape);
            keys.wait(50);
            check(!Authorization.active && !field.text && !IslandState.menuOpen, "Escape did not cancel");
            Authorization.receive({event:"request", id:4,confirm:true, message:"Check", description:"Details"});
            keys.wait(50);
            check(!field.visible && !again.visible && panel.caption.includes("Check"), "Confirmation");
            Authorization.receive({event:"done",id:4});
            keys.wait(250);
            check(!Authorization.active && !IslandState.menuOpen, "Prompt stayed open");
            console.log("PASS pill focus, repeat, overlap, retry, stale completion, Esc and confirmation");
            Qt.quit();
        } catch(e) { console.error(e); Qt.exit(1); } }
    }
}''', 'PASS pill focus, repeat, overlap, retry, stale completion, Esc and confirmation')
