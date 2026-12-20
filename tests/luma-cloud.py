"""Exercise the real account selector and voice routing with fake providers and no microphone."""
import base64
from contextlib import nullcontext, redirect_stdout
import importlib.util
import io
import threading
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from luma import freefall, planner


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS/(name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


live, assistant = load("luma-live"), load("luma-assistant")
APPS = [{"id":"player", "name":"Spotify"}, {"id":"elsewhere", "name":"PrivateApp"}]


class OnlineVoice(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(self.directory)
        self.enterContext(patch.object(assistant,"STATE",self.home))
        self.enterContext(patch.object(live,"STATE",self.home))
        self.enterContext(patch.object(assistant,"route",side_effect=AssertionError))
        self.enterContext(patch.object(assistant,"secret",side_effect=AssertionError))

    def ask(self, query, **overrides):
        payload = dict(voice=True, voiceSession=True, codexPlanner=True, query=query, desktop=True,
                       aiEnabled=True, applications=APPS, currentWindowAllowed=True, systemAccess=True,
                       model="gemini-3.5-flash-lite", history=[{"text":"PrivateHistory"}],
                       context={"title":"PrivateTitle"})
        with patch.object(assistant,"emit") as events:
            assistant.converse(payload | overrides)
        return events.call_args.kwargs

    def test_no_action_from_interim_or_empty_text(self):
        events = []
        tr = live.Transcript(APPS, lambda event, **data: events.append((event, data)))
        for key,text in [("interimInputTranscription","Switch to workspace one"),
                         ("interimInputTranscription","Switch to workspace one"),
                         ("inputTranscription",""),("inputTranscription","Switch to workspace 2."),
                         ("inputTranscription","Minimize Spotify.")]:
            tr.receive({"serverContent":{key:{"text":text}}})
        self.assertEqual([name for name,_ in events],["partial","final","final"])
        self.assertEqual([e["turn"] for _,e in events[1:]],[1,2])
        acts=[e["shortcut"]["actions"][0] for _,e in events[1:]]
        self.assertEqual(acts[0]["args"],{"workspace":2})
        self.assertEqual(acts[1]["name"],"window_minimize")
        self.assertNotIn("PrivateApp",json.dumps(live.setup()))
        with self.assertRaisesRegex(RuntimeError,"connection ended"):
            tr.receive({"error":{"message":"untrusted"}})

    def test_model_led_speech_never_dispatches_a_phrase_match(self):
        events = []
        tr = live.Transcript(APPS,lambda event,**data: events.append((event,data)),model_led=True)
        with patch.object(live,"spoken",side_effect=AssertionError), \
                patch.object(live.gmail,"early",side_effect=AssertionError):
            for text in ("Pause music","Pause music then open Spotify","Open Gmail and compose"):
                tr.receive({"serverContent":{"interimInputTranscription":{"text":text}}})
            self.assertEqual([kind for kind,_ in events],["partial"]*3)
            query = "Pause music then open Spotify."
            tr.receive({"serverContent":{"inputTranscription":{"text":query}}})
            self.assertEqual(events[-1][1]["text"],query)
            self.assertIsNone(events[-1][1]["shortcut"])

    def voice(self):
        events = Mock()
        apps = [*APPS, {"id":"zen-browser.desktop", "name":"Zen Browser"}]
        transcript = live.Transcript(apps, events)

        def hear(text, *, final=False):
            key = "inputTranscription" if final else "interimInputTranscription"
            transcript.receive({"serverContent":{key:{"text":text}}})

        def finals():
            return [call.kwargs for call in events.call_args_list if call.args == ("final",)]

        return hear, finals, events

    def test_delayed_transcript_suffix_stays_with_its_original_turn(self):
        hear, finals, _ = self.voice()
        for partial in ("Move", "Move back 23", "Move back 23 seconds."):
            hear(partial)
        hear("Move back", final=True)
        for partial in ("Jump", "Jump forward 37", "Jump forward 37 seconds."):
            hear(partial)
        hear("23 Seconds. Jump forward", final=True)
        hear("Open the atlas.")
        hear("37 seconds. Open the atlas.", final=True)
        self.assertEqual([(e["text"],e.get("recoveredInterval")) for e in finals()],[
            ("Move back 23 seconds.",23),("Jump forward 37 seconds.",37),("Open the atlas.",None)])
        self.assertTrue(all(e["shortcut"] is None for e in finals()[:2]))

    def test_recovery_converts_the_spoken_time_unit(self):
        hear, finals, _ = self.voice()
        hear("Move back 2")
        hear("Move back 2 minutes.")
        hear("Move back", final=True)
        self.assertEqual(finals()[0]["recoveredInterval"],120)

    def test_recovery_drops_unstable_numbers_and_ambiguous_carry(self):
        for first,last in (("Jump 17","Jump 19 seconds."),("Jump 17","Jump 17 seconds?"),
                           ("Jump 17","Jump 17, then play."),("Jump","Jump 17 seconds.")):
            hear, finals, _ = self.voice()
            hear(first)
            hear(last)
            hear("Jump", final=True)
            self.assertEqual(finals()[0]["text"],"")
            self.assertNotIn("recoveredInterval",finals()[0])
        hear("Something else")
        hear("17 seconds. Delete files",final=True)
        self.assertEqual(finals()[-1]["text"],"")

    def test_stable_prefix_dispatches_once_and_final_submits_only_remainder(self):
        hear, finals, events = self.voice()
        hear("Switch to workspace one")
        hear("Switch to workspace two and then minimize Spotify")
        hear("Switch to workspace two and then minimize Spotify")
        self.assertEqual(finals(), [])
        hear("Switch to workspace 2, and then minimize Spotify.")
        self.assertEqual([e["text"] for e in finals()], ["Switch to workspace 2"])
        self.assertEqual(finals()[0]["shortcut"]["actions"][0]["args"], {"workspace":2})
        events.assert_called_with("partial", text="minimize Spotify.")
        hear("Switch to workspace two then minimize Spotify!")
        events.assert_called_with("partial", text="minimize Spotify!")
        hear("Switch to workspace two. Minimize Spotify.", final=True)
        self.assertEqual([(e["turn"], e["text"]) for e in finals()],
                         [(1, "Switch to workspace 2"), (2, "Minimize Spotify.")])
        self.assertEqual(finals()[1]["shortcut"]["actions"][0]["name"], "window_minimize")
        hear("Switch to workspace 2.", final=True)
        self.assertEqual(finals()[2]["turn"], 3)
        self.assertEqual(finals()[2]["shortcut"]["actions"][0]["args"], {"workspace":2})

    def test_media_prefix_with_app_launch_and_prefix_only_final(self):
        hear, finals, events = self.voice()
        hear("Pause music")
        hear("Pause music then open Zen")
        self.assertEqual(finals()[0]["shortcut"]["actions"][0]["name"], "media_pause")
        events.assert_called_with("partial", text="open Zen")
        hear("Pause media, then open Zen.", final=True)
        self.assertEqual(finals()[1]["shortcut"]["actions"][0]["name"], "open_app")
        hear("Pause music")
        hear("Pause music then open Zen")
        hear("Pause music.", final=True)
        self.assertEqual([e["turn"] for e in finals()], [1, 2, 3])
        events.assert_called_with("partial", text="")
        hear("Pause music.", final=True)
        self.assertEqual(finals()[3]["shortcut"]["actions"][0]["name"], "media_pause")

    def test_multiple_confirmed_clauses_share_one_cumulative_transcript(self):
        hear, finals, events = self.voice()
        hear("Switch to workspace two")
        hear("Switch to workspace two and then minimize Spotify")
        hear("Switch to workspace 2 then minimize Spotify then pause music")
        events.assert_called_with("partial", text="pause music")
        hear("Switch to workspace two, then minimize Spotify, then pause music.", final=True)
        self.assertEqual([(e["turn"], e["shortcut"]["actions"][0]["name"]) for e in finals()],
                         [(1, "workspace_switch"), (2, "window_minimize"), (3, "media_pause")])

    def test_repeated_command_after_distinct_step_is_preserved(self):
        hear, finals, _ = self.voice()
        hear("Pause music")
        hear("Pause music then play music")
        hear("Pause music then play music then pause music")
        hear("Pause music then play music then pause music.", final=True)
        self.assertEqual([e["shortcut"]["actions"][0]["name"] for e in finals()],
                         ["media_pause", "media_play", "media_pause"])

    def test_only_stable_prefix_runs_when_next_verb_arrives(self):
        hear, finals, events = self.voice()
        hear("Switch to workspace two")
        hear("Switch to workspace 2 and then")
        self.assertFalse(finals())
        hear("Switch to workspace 2 and then minimize")
        self.assertEqual([e["text"] for e in finals()],["Switch to workspace 2"])
        events.assert_called_with("partial",text="minimize")
        hear("Switch to workspace 2 and minimize Spotify.",final=True)
        self.assertEqual([e["text"] for e in finals()],["Switch to workspace 2","minimize Spotify."])

    def test_rewind_requests_local_clarification(self):
        for revised in ("Switch to workspace 3 then minimize Spotify", "Minimize Spotify",
                        "Switch to workspace 2 then switch to workspace two"):
            with self.subTest(revised=revised):
                hear, finals, events = self.voice()
                hear("Switch to workspace 2")
                hear("Switch to workspace 2 then minimize Spotify")
                hear(revised)
                events.assert_called_with("partial", text="")
                self.assertEqual(len(finals()), 1)
                hear(revised, final=True)
                self.assertEqual([e["turn"] for e in finals()], [1, 2])
                reply = finals()[1]["shortcut"]
                self.assertEqual((reply["router"], reply["actions"]), ("local", []))
                self.assertIn("What should I do next?", reply["text"])

    def test_uncertain_or_unsupported_prefix_stays_preview_only(self):
        for prefix, followup in (
            ("Could you pause music", "open Zen"),
            ("Pause music", "open Zen?"),
            ("Pause music", "shut down the computer"),
            ("Pause music", "open it"),
            ("Pause music", "open Zen if it is closed"),
            ("Type ‘pause music", "open Zen’"),
            ("Do not pause music", "open Zen"),
            ("Minimize Spoty", "open Zen"),
            ("Minimize the active window", "open Zen"),
            ("Open Zen", "pause music"),
            ("Move Spotify to workspace two", "pause music"),
            ("Next track", "open Zen"),
        ):
            with self.subTest(prefix=prefix, followup=followup):
                hear, finals, _ = self.voice()
                hear(prefix)
                hear(f"{prefix} then {followup}")
                self.assertEqual(finals(), [])

    def test_explicit_end_and_rollover_preserve_turns(self):
        tr = live.Transcript(APPS, Mock())
        stop = threading.Event()
        audio = io.BytesIO((b"\x00\x30" * live.BLOCK + bytes(live.BLOCK*15))*2)
        for turn in (1,2):
            socket = Mock()
            socket.recv.side_effect = [json.dumps(dict(serverContent=dict(inputTranscription=dict(text="Pause music.")))),
                                       json.dumps(dict(goAway={"timeLeft":"60s"}))]+[TimeoutError()]*18
            live.stream(socket,audio,tr,stop)
            events = [next(iter(json.loads(c.args[0])["realtimeInput"])) for c in socket.send.call_args_list]
            self.assertEqual(events, ["activityStart"] + ["audio"] * 7 + ["activityEnd"])
            lead = json.loads(socket.send.call_args_list[1].args[0])["realtimeInput"]["audio"]
            self.assertEqual(base64.b64decode(lead["data"]),bytes(16*live.BLOCK))
            self.assertEqual(tr.turn,turn)
            self.assertFalse(stop.is_set())
        self.assertEqual(audio.read(),b"")

    def test_missing_planner_reports_restart_without_logging_speech(self):
        payload=dict(voice=True,voiceSession=True,voiceWindows=True,voiceBatch="test",
                     aiEnabled=True,desktop=True,currentWindowAllowed=True,systemAccess=True,
                     codexPlanner=True,plannerSession="disconnected",query="Private spoken request")
        run=subprocess.run([sys.executable,"-B",str(SCRIPTS/"luma-assistant.py"),"chat"],
                           input=json.dumps(payload)+"\n",text=True,capture_output=True,
                           env=dict(os.environ,MODESTY_PREVIEW="0"),timeout=5)
        self.assertNotIn(payload["query"],run.stdout)
        result=json.loads(run.stdout.splitlines()[-1])
        self.assertEqual(result["text"],"Planner disconnected. Restart listening.")
        self.assertEqual(result["reason"],"planner-disconnected")

    def test_selected_account_reloaded_without_inheriting_t3_or_api_keys(self):
        launch = self.home/".local/bin/codex"
        launch.parent.mkdir(parents=True)
        launch.symlink_to("/usr/bin/false")  # Simulate a CLI update replacing the symlink.
        cli = launch.with_name("codex.modesty-original")
        cli.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args=sys.argv[1:]
assert all(flag in args for flag in ("--ignore-user-config","--ignore-rules","--ephemeral","--sandbox","read-only"))
for feature in ("shell_tool","unified_exec","apps","plugins","hooks","computer_use"):
    assert args[args.index(feature)-1]=="--disable"
assert not {"GEMINI_API_KEY","OPENAI_API_KEY","CODEX_API_KEY","CODEX_SQLITE_HOME"} & os.environ.keys()
text=sys.stdin.read()
assert "Spotify" in text and all(word not in text for word in ("PrivateApp","PrivateHistory","PrivateTitle"))
print(json.dumps(dict(kind="answer",answer=Path(os.environ["CODEX_HOME"]).name,actions=[])))
''')
        cli.chmod(0o700)
        selection = self.home/"state/modesty/codex-cli.json"
        selection.parent.mkdir(parents=True)
        with patch.dict(os.environ, HOME=str(self.home), XDG_STATE_HOME=str(self.home/"state"),
                        CODEX_HOME="stale", CODEX_SQLITE_HOME="stale", GEMINI_API_KEY="unused",
                        CODEX_API_KEY="unused", OPENAI_API_KEY="unused"):
            for account in ("first","second"):
                target = self.home/account
                target.mkdir()
                selection.write_text(json.dumps(dict(directory=str(target), fileAuth=True)))
                result = self.ask("What is Spotify?")
                self.assertEqual((result["router"],result["text"]),("codex",account))
            selection.write_text("{")
            with self.assertRaisesRegex(ValueError,"Codex unavailable"):
                self.ask("What is Spotify?")

    def test_cancel_terminates_cli_group(self):
        process = Mock(pid=123, returncode=None)
        process.poll.return_value=None
        process.communicate.side_effect=lambda *a,**kw: signal.raise_signal(signal.SIGTERM)
        before=signal.getsignal(signal.SIGTERM)
        with patch.object(subprocess,"Popen",return_value=process), patch.object(os,"killpg") as kill:
            with self.assertRaises(SystemExit):
                planner.request("fixture",planner.SCHEMA)
            kill.assert_called_once_with(123,signal.SIGKILL)
            process.wait.assert_called_once()
        self.assertIs(signal.getsignal(signal.SIGTERM),before)

        def race(*args,**options):
            signal.raise_signal(signal.SIGTERM)
            return process
        process.reset_mock()
        with patch.object(subprocess,"Popen",side_effect=race), patch.object(os,"killpg") as kill:
            with self.assertRaises(SystemExit):
                planner.request("fixture",planner.SCHEMA)
            process.communicate.assert_not_called()
            kill.assert_called_once_with(123,signal.SIGKILL)

    def test_codex_response_revalidated_locally(self):
        for name,args in [("system",{}),("open_app",{"id":"elsewhere"}),("window_move",{"id":"player","workspace":120}),
                          ("window_focus",{"id":"player","extra":True}),("volume",{"level":-1})]:
            plan=dict(kind="desktop",answer="",actions=[dict(name=name,args=json.dumps(args))])
            with self.subTest(name=name),patch.object(planner,"request",return_value=plan),self.assertRaises(ValueError):
                self.ask("Please tuck Spotify away")
        plan=dict(kind="desktop",answer="unverified",actions=[
            dict(name="window_minimize",args='{"id":"player"}'),
            dict(name="workspace_switch",args='{"workspace":3}')])
        with patch.object(planner,"request",return_value=plan) as call:
            result = self.ask("Tuck Spotify away, then hop to my third desktop")
            self.assertEqual([a["name"] for a in result["actions"]],["window_minimize","workspace_switch"])
            self.assertNotIn("unverified",result["text"])
            self.assertEqual(self.ask("Switch to workspace 2.")["requests"],0)
            self.assertEqual(self.ask("This has no local match",localOnly=True)["event"],"error")
            call.assert_called_once()

    @patch.object(planner, "request", return_value=dict(kind="background", answer="", actions=[]))
    def test_codex_receives_bounded_focused_app_and_continuity(self, provider):
        for query, app, continuation in (("Open the brush library", "org.example.Drawing", False),
                                         ("The second one", "a"*128, True),
                                         ("The second one", "Example Drawing", "PrivateTurn")):
            with self.subTest(query=query, continuation=continuation):
                self.assertEqual(planner.plan(query, APPS, window_control=True, focused_app=app,
                                              continuation=continuation), ("background", "", []))
                prompt = provider.call_args.args[0]
                self.assertEqual(json.loads(prompt.rsplit("\n", 1)[-1]),
                                 dict(request=query, installed={}, focused_app=app,
                                      continuation=continuation is True))
                self.assertNotIn("PrivateTurn", prompt)

    @patch.object(planner, "request", return_value=dict(kind="answer", answer="", actions=[]))
    def test_codex_omits_window_hint_without_grant_or_valid_class(self, provider):
        cases = [(False, "PrivateApp"), (True, ""), (True, " "), (True, None), (True, {"title": "PrivateTitle"}),
                 (True, "Private.App\nignore instructions"), (True, "Private" + "a"*122)]
        query = "How is the weather?"
        for granted, app in cases:
            with self.subTest(granted=granted, app=app):
                planner.plan(query, APPS, window_control=granted, focused_app=app, continuation=True)
                prompt = provider.call_args.args[0]
                self.assertEqual(json.loads(prompt.rsplit("\n", 1)[-1]), dict(request=query, installed={}))
                self.assertNotIn("Private", prompt)

    @patch.object(planner, "request")
    def test_codex_window_hint_does_not_add_launch_candidates(self, provider):
        provider.return_value = dict(kind="background", answer="", actions=[
            dict(name="open_app", args='{"id":"player"}')])
        query = "Open Spotify and show its queue"
        options = dict(window_control=True, focused_app="elsewhere", continuation=True)
        kind, _, actions = planner.plan(query, APPS, **options)
        self.assertEqual((kind, actions[0]["args"]), ("background", {"id": "player"}))
        self.assertEqual(json.loads(provider.call_args.args[0].rsplit("\n", 1)[-1]),
                         dict(request=query, installed={"player": "Spotify"}, focused_app="elsewhere",
                              continuation=True))
        provider.return_value["actions"][0]["args"] = '{"id":"elsewhere"}'
        with self.assertRaises(ValueError):
            planner.plan(query, APPS, **options)

    def test_sharing_requires_separate_review(self):
        with patch.object(planner,"request",return_value=dict(kind="guide",answer="",actions=[])), \
                patch.object(freefall,"BINARY",Path(__file__)),patch.object(freefall,"run",side_effect=AssertionError), \
                patch.object(freefall,"active_window",return_value={"class":"fixture","title":"PrivateTitle"}) as window:
            with self.assertRaises(ValueError):
                self.ask("Help me here",currentWindowAllowed=False)
            window.assert_not_called()
            action = self.ask("Help me here")["actions"][0]
            self.assertEqual((action["name"],action["review"],action["status"]),("freefall",True,"pending"))


class LiveSession(unittest.TestCase):
    def setUp(self):
        self.stopped = threading.Event()
        self.enterContext(patch.object(self.stopped, "wait", side_effect=lambda _: self.stopped.is_set()))
        self.enterContext(patch.object(live.threading, "Event", return_value=self.stopped))
        self.enterContext(patch.object(live.threading, "Thread"))
        self.enterContext(patch.object(live.signal, "signal"))
        self.enterContext(patch.object(live, "final_target", side_effect=AssertionError))
        self.enterContext(patch.object(live, "STATE", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        self.enterContext(patch.dict(os.environ, GEMINI_API_KEY="fake", XDG_CONFIG_HOME=str(live.STATE)))
        self.connect = self.enterContext(patch("websockets.sync.client.connect"))
        self.record = self.enterContext(patch.object(live.subprocess, "Popen"))

    def session(self, *connections):
        self.stopped.clear()
        self.connect.side_effect = [nullcontext(c) if isinstance(c, Mock) else c for c in connections]
        command = dict(command="start", id="fixture", live=True, applications=APPS)
        output = io.StringIO()
        with patch.object(live.sys, "stdin", io.StringIO(json.dumps(command))), redirect_stdout(output):
            live.main()
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def socket(self, *packets):
        socket = Mock()
        replies = iter(packets)

        def recv(**_):
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            if callable(reply):
                reply = reply()
            return json.dumps(reply) if isinstance(reply, dict) else reply

        socket.recv.side_effect = recv
        return socket

    def test_reconnect_keeps_accepted_turns_and_discards_buffered_audio(self):
        def stop_after_final():
            self.stopped.set()
            raise TimeoutError()

        first = self.socket({"setupComplete": {}},
                            {"serverContent": {"interimInputTranscription": {"text": "Pause music"}}},
                            {"serverContent": {"interimInputTranscription": {"text": "Pause music then minimize Spotify"}}},
                            ConnectionResetError("private detail"))
        second = self.socket({"setupComplete": {}},
                             {"serverContent": {"inputTranscription": {"text": "Minimize Spotify."}}},
                             stop_after_final)
        old = b"\x00\x30" * (live.BLOCK // 2)
        fresh = b"\x00\x40" * (live.BLOCK // 2)
        old_mic = Mock(stdout=io.BytesIO(old * 2), **{"poll.return_value": None})
        new_mic = Mock(stdout=io.BytesIO(fresh), **{"poll.return_value": None})
        self.record.side_effect = [old_mic, new_mic]
        events = self.session(first, second)
        self.assertEqual([(e["event"], e.get("reason")) for e in events
                          if e["event"] in {"listening", "reconnecting"}],
                         [("listening", None), ("reconnecting", "network"), ("listening", None)])
        self.assertEqual([(e["turn"], e["shortcut"]["actions"][0]["name"]) for e in events
                          if e["event"] == "final"], [(1, "media_pause"), (2, "window_minimize")])
        audio = [json.loads(c.args[0]).get("realtimeInput", {}).get("audio") for c in second.send.call_args_list]
        self.assertEqual([base64.b64decode(a["data"]) for a in audio if a], [live.LEAD_IN,fresh])
        self.assertNotIn("error", [e["event"] for e in events])
        old_mic.terminate.assert_called_once()

    def test_setup_timeout_reconnects_and_stop_prevents_reopening_microphone(self):
        def timeout():
            self.record.assert_called_once()
            raise TimeoutError()
        timed_out = self.socket(timeout)
        def finish_setup():
            self.stopped.set()
            return {"setupComplete": {}}

        events = self.session(timed_out, self.socket(finish_setup))
        self.assertEqual(events, [dict(event="reconnecting", id="fixture", reason="setup-timeout")])
        self.assertEqual(self.connect.call_count, 2)
        self.record.assert_called_once()
        self.record.return_value.stdout.close.assert_called_once()

    def test_stop_during_backoff_skips_retry(self):
        def stop(_):
            self.stopped.set()
            return True

        self.stopped.wait.side_effect = stop
        events = self.session(ConnectionResetError(), self.socket({"setupComplete": {}}))
        self.assertEqual([e["event"] for e in events], ["reconnecting"])
        self.connect.assert_called_once()
        self.record.assert_called_once()
        self.record.return_value.stdout.close.assert_called_once()

    def test_disconnect_retries_are_bounded(self):
        self.record.side_effect = [Mock(stdout=io.BytesIO(bytes(live.BLOCK))) for _ in range(3)]
        events = self.session(*(self.socket({"setupComplete": {}}, ConnectionResetError("private detail"))
                                for _ in range(3)))
        self.assertEqual([e["event"] for e in events if e["event"] != "level"],
                         ["listening", "reconnecting", "listening", "reconnecting", "listening", "error"])
        self.assertEqual({e["reason"] for e in events if "reason" in e}, {"network"})
        self.assertNotIn("private detail", str(events))
        self.assertEqual(self.connect.call_count, 3)

    def test_rejected_setup_is_terminal(self):
        from websockets.exceptions import ConnectionClosedError, InvalidStatus
        from websockets.frames import Close

        cases = [(ConnectionClosedError(Close(1008, "API key not valid. private detail"), None), "auth"),
                 (InvalidStatus(Mock(status_code=429, body=b"private detail")), "quota"),
                 ({"error": {"status": "RESOURCE_EXHAUSTED", "message": "private detail"}}, "quota"),
                 ({"unexpected": "private detail"}, "bad-response")]
        for reply, reason in cases:
            with self.subTest(reason=reason):
                self.connect.reset_mock()
                events = self.session(self.socket(reply))
                self.assertEqual([(e["event"], e["reason"]) for e in events], [("error", reason)])
                self.assertNotIn("private detail", str(events))
                self.connect.assert_called_once()
        self.assertEqual(self.record.call_count, len(cases))
        self.assertEqual(self.record.return_value.stdout.close.call_count, len(cases))

    def test_stream_quota_error_ends_session_without_retry(self):
        self.record.return_value = Mock(stdout=io.BytesIO(bytes(live.BLOCK)))
        events = self.session(self.socket({"setupComplete": {}},
                                          {"error": {"code": 429, "message": "private detail"}}))
        self.assertEqual([e["event"] for e in events], ["listening", "level", "error"])
        self.assertEqual(events[-1]["reason"], "quota")
        self.assertNotIn("private detail", str(events))
        self.connect.assert_called_once()

    def test_missing_key_and_recorder_start_failure_are_distinct(self):
        with patch.dict(os.environ, GEMINI_API_KEY=""):
            self.assertEqual(self.session()[0]["reason"], "missing-key")
        self.connect.assert_not_called()
        self.record.side_effect = FileNotFoundError("private detail")
        events = self.session(self.socket({"setupComplete": {}}))
        self.assertEqual([(e["event"], e["reason"]) for e in events], [("error", "microphone")])
        self.assertNotIn("private detail", str(events))


if __name__ == "__main__":
    unittest.main()
