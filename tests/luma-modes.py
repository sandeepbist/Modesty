"""Offline Luma integration checks. Never capture the desktop or microphone."""
import importlib.util
from array import array
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from luma import freefall, layout, modes, shortcuts, snaps

spec = importlib.util.spec_from_file_location("assistant", ROOT / "scripts/luma-assistant.py")
assistant = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assistant)

APPS = [{"id": "studio", "name": "Studio Nightly"}, {"id": "org.edit", "name": "Editor"},
        {"id": "org.listen", "name": "Radio Player"}]
CATALOG = modes.installed(APPS)
PAYLOAD = dict(applications=APPS, desktop=True, systemAccess=True, currentWindowAllowed=True,
               aiEnabled=True, model="gemini-3.5-flash-lite", useJev=True)


def request(query, **options):
    with patch.object(assistant, "emit") as emit, patch.object(assistant, "route", side_effect=AssertionError), \
            patch.object(assistant, "secret", side_effect=AssertionError):
        assistant.converse(dict(PAYLOAD, query=query) | options)
        return emit.call_args.kwargs


class Modes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        state = patch.object(assistant, "STATE", self.state)
        state.start()
        self.addCleanup(state.stop)

    def test_learn_modify_recall_forget(self):
        result = request("Remember sound check mode: Studio on workspace 1, Radio in the background")
        save = result["actions"][0]
        self.assertTrue(save["review"])
        self.assertFalse(modes.load(self.state))
        with patch.object(assistant, "emit"), patch.object(layout, "apply_layout", side_effect=AssertionError):
            assistant.run_desktop_request(dict(PAYLOAD, action=save))
        self.assertEqual((self.state / "luma-modes.json").stat().st_mode & 0o777, 0o600)
        modified = request("Sound check mode with Editor on the 2nd")["actions"][0]
        self.assertEqual(modified["args"]["apps"][-1], dict(id="org.edit", workspace=2, background=False))
        self.assertTrue(modified["args"]["apps"][1]["background"])
        self.assertIn("sound check", request("list modes")["text"])
        recall = request("switch to sound check mode", aiEnabled=False)
        self.assertEqual(recall["actions"][0]["args"]["apps"], save["args"]["apps"])
        self.assertTrue(recall["localTask"])
        self.assertEqual(recall["requests"], 0)
        with patch.object(assistant, "emit"), patch.object(layout, "apply_layout") as apply:
            assistant.run_desktop_request(dict(PAYLOAD, action=modified))
            apply.assert_called_once_with(modified["args"]["apps"], CATALOG, "foot")
        forget = request("forget sound check mode")["actions"][0]
        self.assertTrue(forget["review"])
        modes.commit(forget["args"], CATALOG, self.state)
        self.assertFalse(modes.load(self.state))
        self.assertFalse(request("sound check mode")["actions"])

    def test_generated_layout_has_no_executable_fields(self):
        item = dict(id="studio", workspace=3, background=False)
        query = "Create sketch mode, put my drawing app on the third desktop"
        for bad in (item | {"id": "missing"}, item | {"command": "run"}, item | {"workspace": True},
                    item | {"workspace": 102}, item | {"background": 1}):
            with self.assertRaises(ValueError):
                modes.plan(query, APPS, self.state, lambda *_: {"apps": [bad]})
        plan = modes.plan(query, APPS, self.state, lambda *_: {"apps": [item]})
        self.assertEqual(plan["apps"], [item])
        self.assertTrue(plan["review"])
        self.assertFalse(modes.load(self.state))
        for text in ("switch to dark mode", "what is developer mode?", "how to turn on airplane mode", "open editor"):
            self.assertIsNone(modes.plan(text, APPS, self.state))
        self.assertIsNone(modes.resolve("studio", {"a": "Studio Red", "b": "Studio Blue"}))

    def test_temporary_layout_and_question_boundaries(self):
        text = "Open Studio on workspace one and Editor on two"
        result = shortcuts.spoken(text, APPS, self.state)
        self.assertEqual(result, request(text, voice=True, localOnly=True))
        action = result["actions"][0]
        self.assertTrue(action["review"])
        self.assertEqual(action["args"]["op"], "apply")
        self.assertEqual([a["workspace"] for a in action["args"]["apps"]], [1, 2])
        self.assertFalse(modes.load(self.state))
        modes.commit(request("Remember study mode, Studio on 1")["actions"][0]["args"], CATALOG, self.state)
        for text in ("Study mode?", "Open Editor?", "Pause the music?"):
            self.assertIsNone(shortcuts.spoken(text, APPS, self.state))
            self.assertFalse(request(text, voice=True)["actions"])
        self.assertIsNone(shortcuts.spoken("Click Save", APPS, self.state))

    def test_local_commands_do_not_use_network(self):
        for query, name in (("open studio", "open_app"), ("pause the music", "media_pause"),
                            ("Please resume my music.", "media_play")):
            action = request(query)["actions"][0]
            self.assertEqual(action["name"], name)
        self.assertFalse(request("remember audio mode, missing on 1", aiEnabled=False)["actions"])

    def test_spoken_definition_and_corrupt_layout(self):
        self.assertIn("Which apps", request("Study mode")["text"])
        result = request("When I say study mode, put Studio on workspace one and Editor on two")
        self.assertTrue(result["actions"][0]["review"])
        self.assertEqual([a["workspace"] for a in result["actions"][0]["args"]["apps"]], [1, 2])
        self.assertFalse(modes.load(self.state))
        (self.state / "luma-modes.json").write_text('{"study":null}')
        self.assertEqual(request("study mode")["event"], "error")

    def test_replay_spoken_requests_without_cloud_or_notes(self):
        apps = [{"id": "t3code", "name": "T3 Code Nightly"}, {"id": "zen", "name": "Zen Browser"}]
        for query in ("Remember development hold, 33 code in workspace one and Zen browser in workspace two.",
                      "Remember development mode T three code on workspace one Zen on workspace two",
                      "Remember development mode, T3 Code on the first workspace and Zen Browser on the second"):
            answer = request(query, applications=apps, voice=True)
            self.assertEqual(answer["requests"], 0)
            action = answer["actions"][0]
            self.assertTrue(action["review"])
            self.assertEqual(action["args"]["name"], "development")
            self.assertEqual([(a["id"], a["workspace"]) for a in action["args"]["apps"]],
                             [("t3code", 1), ("zen", 2)])
        self.assertFalse(modes.load(self.state))
        for query in ("Remember studio hold, uncertain app on workspace 2", "Remember my layout on workspace one"):
            self.assertFalse(request(query, voice=True)["actions"])
        for query, name in (("Resumed the music.", "media_play"), ("Lower the volume to 60 percent", "volume"),
                            ("set brightness to sixty percent", "brightness"), ("Open tee three code", "open_app")):
            answer = request(query, applications=apps, voice=True)
            self.assertEqual(answer["actions"][0]["name"], name)
            self.assertEqual(answer["requests"], 0)
        self.assertIsNone(assistant.tasks.command("Lower the volume by 60 percent"))
        self.assertIsNone(assistant.tasks.command("I resumed the music"))
        self.assertIsNone(assistant.tasks.command("Resumed the music."))
        self.assertIsNone(assistant.tasks.command("Open tee three code", apps))

    def test_snap_zoom_is_opt_in_and_filters_steady_audio(self):
        for text in ("Whenever I snap, zoom in and out", "Enable snap to zoom"):
            proposal = request(text, accessMode="full", aiEnabled=False)["actions"][0]
            self.assertTrue(proposal["review"])
            self.assertEqual(proposal["name"], "snaps")
        self.assertIsNone(snaps.proposal("Explain snap to zoom"))
        detector = snaps.Detector()
        quiet = [0] * 160
        pulse = quiet.copy()
        pulse[42:44] = [15000, -15000]
        self.assertFalse(any(detector.feed([1000, -1000] * 80) for _ in range(50)))
        frames = [quiet] * 12 + [pulse] + [quiet] * 12 + [pulse] + [quiet] * 50
        self.assertEqual(sum(detector.feed(frame) for frame in frames), 1)
        self.assertEqual(sum(detector.feed(frame) for frame in [pulse] + [quiet] * 6), 1)

    def test_local_voice_never_falls_back_to_cloud(self):
        for text in ("Tell me about my notes", "run a shell command", "buy something", "call a friend"):
            result = request(text, voice=True, localOnly=True, accessMode="full")
            self.assertEqual(result["event"], "error")
        self.assertEqual(request("volume to fifty five percent", voice=True, localOnly=True)["actions"][0]["args"]["level"], 55)
        target = dict(address="0xff", pid=33, title="Settings", **{"class": "Demo"})
        with patch.object(freefall, "BINARY", Path(__file__)), patch.object(freefall, "active_window", return_value=target):
            for text in ("Click Save", "Click the blue button", "Guide me through this app"):
                response = request(text, voice=True, localOnly=True, accessMode="full")
                self.assertTrue(response["actions"][0]["review"])
                self.assertFalse(response["localTask"])
                self.assertEqual(response["requests"], 0)
                self.assertNotIn("freefall", response["text"].casefold())

    def test_voice_navigation(self):
        apps = APPS + [dict(id="spotify.desktop", name="Spotify")]
        for query, name, args in (
                ("Switch to workspace 2.", "workspace_switch", {"workspace": 2}),
                ("Go to the second workspace", "workspace_switch", {"workspace": 2}),
                ("Switch to work space two.", "workspace_switch", {"workspace": 2}),
                ("Minimize Spoty", "window_minimize", {"id":"spotify.desktop"}),
                ("Hide Studio", "window_minimize", {"id":"studio"}),
                ("Restore Editor", "window_restore", {"id":"org.edit"}),
                ("Focus Editor", "window_focus", {"id":"org.edit"}),
                ("Move Spotify to workspace three", "window_move", {"id":"spotify.desktop","workspace":3})):
            with self.subTest(query=query):
                answer=shortcuts.spoken(query, apps, self.state)
                self.assertTrue(answer["localTask"])
                self.assertEqual(answer["actions"][0]["name"], name)
                self.assertEqual(answer["actions"][0]["args"], args)
                self.assertEqual(answer, request(query,voice=True,voiceSession=True,applications=apps))
        for query in ("Switch to workspace 0", "Minimize Spotify?", "Hide", "Don't hide Studio",
                      "What happens if you minimize Spotify", "Move Editor to workspace 120"):
            self.assertIsNone(shortcuts.spoken(query,apps,self.state),query)
        with self.assertRaises(ValueError):
            assistant.validated_action(dict(name="window_minimize",args={"id":"unknown"}),apps)

    def test_voice_semantics_without_direct_match(self):
        payload=dict(PAYLOAD,voice=True,voiceSession=True,localFiles=False,query="Give me my second desktop")
        with patch.object(assistant, "route",return_value=dict(provider="jev",direct_plan=True,
                actions=["workspace_switch"],arguments={"workspace_switch":2.0})), patch.object(assistant,"emit") as emit:
            assistant.converse(payload.copy())
            self.assertEqual(emit.call_args.kwargs["actions"][0]["args"],{"workspace":2})
        with patch.object(assistant, "route", return_value=dict(provider="jev",window_task="background")), \
                patch.object(freefall,"active_window",return_value={"title":"Test","class":"Example"}), \
                patch.object(freefall, "BINARY", MagicMock()), patch.object(assistant, "emit") as emit:
            text = "Sort the rows in this view by price"
            assistant.converse(dict(payload, query=text))
            action=emit.call_args.kwargs["actions"][0]
            self.assertTrue(action["review"])
            self.assertEqual(action["args"]["task"],text)
            self.assertEqual(action["name"],"freefall")

    def test_opted_in_voice_keeps_window_sharing_separate(self):
        payload = dict(PAYLOAD, query="Explain how this works", voice=True, voiceSession=True,
                       localOnly=False, localFiles=False, accessMode="full")
        with patch.object(assistant, "route", side_effect=StopIteration) as route, \
                patch.object(assistant, "emit"), patch.object(assistant.subprocess, "check_output",
                                                              side_effect=AssertionError):
            with self.assertRaises(StopIteration):
                assistant.converse(payload)
        self.assertFalse(route.call_args.args[2]["window"])
        self.assertEqual(payload["accessMode"], "review")
        self.assertEqual(request("Pause music", voice=True, voiceSession=True)["requests"], 0)

    def test_private_window_review_and_identity(self):
        target = {"address": "0x12", "pid": 54, "class": "Test", "stableId": "1"}
        with patch.object(freefall, "BINARY", Path(__file__)), patch.object(freefall, "active_window", return_value=target):
            for prefix, mode in (("Freefall guide", "guide"), ("Free fall do", "background")):
                result = request(prefix + " find the first field", accessMode="full")
                action = result["actions"][0]
                self.assertTrue(action["review"])
                self.assertEqual(action["args"]["mode"], mode)
                self.assertIn("Google Gemini", action["label"])
                self.assertIn("Test", action["label"])
            for option in ("desktop", "systemAccess", "currentWindowAllowed", "aiEnabled"):
                self.assertEqual(request("Freefall do click", **{option: False})["event"], "error")
        with patch.object(freefall, "verified", return_value=True), patch.object(freefall, "active_window", return_value={}), \
                patch.object(subprocess, "Popen", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "changed"):
                freefall.run(action["args"], "fixture")

    def test_snap_stop_restores_zoom_after_partial_frame(self):
        mic = MagicMock()
        data = array("h", [0] * 160 * 14)
        data[160 * 7 + 42:160 * 7 + 44] = array("h", [15000, -15000])
        source = io.BytesIO(data.tobytes())
        mic.stdout.read.side_effect = lambda count: source.read(min(97, count))
        def ready(*_):
            return ([mic.stdout] if source.tell() < len(data) * 2 else [sys.stdin]), [], []
        with patch.dict(snaps.os.environ, MODESTY_PREVIEW="0"), patch.object(snaps.select, "select", ready), \
                patch.object(snaps, "zoom", side_effect=[1.25, 1.25, 2]), patch.object(snaps, "set_zoom") as set_zoom, \
                patch.object(snaps.subprocess, "Popen") as recorder, patch("builtins.print"):
            recorder.return_value.__enter__.return_value = mic
            snaps.listen()
        mic.terminate.assert_called_once()
        self.assertEqual([call.args[0] for call in set_zoom.call_args_list], [2, 1.25])

    def test_placement_reuse_and_background(self):
        apps = [dict(id="studio", workspace=1, background=False), dict(id="org.listen", workspace=0, background=True)]
        def window(cls, address, number):
            return {"address": address, "class": cls, "mapped": True, "workspace": {"id": number}}
        clients = [window("studio", "0x123", 4), window("org.listen", "0x456", None)]
        def move(action):
            self.assertIn("follow=false", action)
            self.assertIn("address:0x123", action)
            clients[0]["workspace"]["id"] = 1
        with patch.object(layout, "windows", return_value=clients), patch.object(layout, "identities", lambda app: {app}), \
                patch.object(layout, "hypr", return_value=json.dumps(clients[0])), patch.object(layout, "dispatch", side_effect=move) as dispatch, \
                patch.object(subprocess, "run", side_effect=AssertionError):
            for _ in range(2):
                self.assertEqual(layout.apply_layout(apps, CATALOG, "foot"), "Layout applied.")
            self.assertEqual(dispatch.call_count, 1)
            clients.append(window("studio", "0x789", 1))
            with self.assertRaisesRegex(ValueError, "Multiple"):
                layout.apply_layout(apps, CATALOG, "foot")
            self.assertEqual(dispatch.call_count, 1)


class DesktopExecutor(unittest.TestCase):
    def setUp(self):
        self.normal={"id":1,"address":"1","type":"normal"}
        self.client={"address":"0xa","class":"Spotify","mapped":True,"pid":14,"stableId":"abc","workspace":self.normal}
        self.clients=[self.client]
        self.active=self.client
        self.shown={}
        self.actions=[]
        self.enterContext(patch.object(layout, "hypr", side_effect=self.fake))
        self.enterContext(patch.object(layout,"identities",return_value={"spotify"}))
        self.enterContext(patch.object(layout.time,"sleep"))
        self.addCleanup(lambda:self.assertEqual(self.actions,[]))

    def fake(self,*args):
        if args[0]=="eval":
            expected, change=self.actions.pop(0)
            self.assertEqual(args[1],"hl.dispatch(hl.dsp."+expected+")")
            change()
            return "ok"
        return json.dumps({"activeworkspace":self.normal,"activewindow":self.active,"clients":self.clients,
                           "monitors":[{"focused":True,"activeWorkspace":self.normal,"specialWorkspace":self.shown}]}[args[1]])

    def test_active_window_is_bound_through_dispatch(self):
        from luma import navigation
        with patch.object(navigation,"_dispatch",return_value=True) as send:
            for key,value in (("address","0x4"),("stableId","abcd"),("pid",15)):
                with self.assertRaisesRegex(ValueError,"Focus changed"):
                    layout.execute("window_minimize",{"id":""},expected=self.client | {key:value})
            send.assert_not_called()
            layout.execute("window_focus",{"id":""},expected=self.client)
            self.assertEqual(send.call_args.args[:2],(self.client,'focus({window=selector})'))

    def test_minimize_and_restore(self):
        def park():
            self.client["workspace"]={"address":"special:luma","type":"special"}
            self.active={}
        self.actions.append(('window.move({window="address:0xa",workspace="special:luma",follow=false})',park))
        layout.execute("window_minimize",{"id":"spotify.desktop"})
        def restore():
            self.client["workspace"]=self.normal
            self.active=self.client
        self.actions.append(('window.move({window="address:0xa",workspace="1",follow=true})',restore))
        layout.execute("window_restore",{"id":""})
        self.actions.append(('window.move({window="address:0xa",workspace="3",follow=false})',
                             lambda:self.client.update(workspace={"id":3})))
        layout.execute("window_move",{"id":"spotify.desktop","workspace":3})

    def test_existing_music_scratchpad_stays_intact(self):
        music={"address":"special:music","type":"special"}
        self.client.update({"class":"","initialTitle":"Spotify Free"})
        self.client["workspace"]=self.shown=music
        def hide():
            self.active=self.shown={}
        self.actions.append(('workspace.toggle_special("music")',hide))
        layout.execute("window_minimize",{"id":"spotify.desktop"})
        layout.execute("window_minimize",{"id":"spotify.desktop"})
        self.actions.extend([('focus({workspace="special:music"})', lambda:setattr(self,"shown",music)),
                             ('focus({window="address:0xa"})',lambda:setattr(self,"active",self.client))])
        layout.execute("window_restore",{"id":"spotify.desktop"})
        self.assertEqual(self.client["workspace"],music)

    def test_switch_also_dismisses_the_destination_overlay(self):
        self.shown={"address":"special:music"}
        self.actions.append(('focus({workspace="2"})', lambda:self.normal.update(id=2)))
        self.actions.append(('workspace.toggle_special("music")',lambda:setattr(self,"shown",{})))
        layout.execute("workspace_switch",{"workspace":2})

    def test_refuses_ambiguous_invalid_or_unverified_change(self):
        for name,args in (("workspace_switch",{"workspace":True}),("workspace_switch",{"workspace":100}),
                          ("window_focus",{"id":"address:0xa"}),("window_move",{"workspace":3})):
            with self.assertRaises(ValueError):
                layout.execute(name,args)
        self.clients.append(dict(self.client,address="0xb"))
        with self.assertRaisesRegex(ValueError,"Multiple"):
            layout.execute("window_minimize",{"id":"spotify.desktop"})
        self.actions.append(('focus({workspace="2"})',lambda:None))
        with self.assertRaisesRegex(ValueError,"verify"):
            layout.execute("workspace_switch",{"workspace":2})
        self.actions.append(('focus({window="address:0xa"})',lambda:self.client.update(stableId="def")))
        with self.assertRaisesRegex(ValueError,"verify"):
            layout.execute("window_focus",{"id":""})


if __name__ == "__main__":
    unittest.main()
