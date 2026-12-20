import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from luma import accessibility, codex_server, plan_session, realtime


class VisualRouting(unittest.TestCase):
    def setUp(self):
        self.target = dict(pid=12,address="0xa",stableId="1",title="Trails",**{"class":"org.example.App"})
        self.focus = self.enterContext(patch.object(accessibility,"focused",return_value=self.target))
        self.tools = Mock()
        self.capture = Mock(return_value=b"image")
        self.allowed = Mock(return_value=True)
        self.view = realtime.LiveView(self.capture,self.allowed)

    def test_only_changed_frames_and_fresh_windows(self):
        for _ in range(2):
            self.view.update(self.tools,self.target,0)
        self.tools.send_frame.assert_called_once_with(b"image")
        self.capture.return_value = b"updated"
        self.view.update(self.tools,self.target,0)
        self.tools.send_frame.assert_called_with(b"updated")
        self.tools.close.assert_not_called()
        self.focus.return_value = dict(self.target,stableId="2")
        self.view.update(self.tools,self.focus.return_value,0)
        self.tools.close.assert_called_once()
        self.assertEqual(self.tools.send_frame.call_count,3)
        self.allowed.return_value = False
        self.view.update(self.tools,self.target,0)
        self.assertIsNone(self.view.target)
        self.assertIsNone(self.view.digest)
        self.assertEqual(self.tools.close.call_count,2)

    def test_focus_change_revocation_and_sensitive_targets_discard_frames(self):
        for title,app in (("Password","app"),("Shell","kitty"),("Unlock","org.keepassxc.KeePassXC")):
            self.focus.return_value = self.target|{"class":app,"title":title}
            self.view.update(self.tools,self.focus.return_value,0)
        self.capture.assert_not_called()
        for change in ("revoke","switch","fail"):
            self.focus.return_value = self.target
            self.allowed.return_value = True
            def capture(target):
                if change=="fail":
                    raise ValueError("Lost source")
                if change=="switch":
                    self.focus.return_value = dict(target,title="Other")
                else:
                    self.allowed.return_value = False
                return b"discard"
            self.capture.side_effect = capture
            self.view.update(self.tools,self.target,0)
            self.assertIsNone(self.view.target)
        self.tools.send_frame.assert_not_called()

    def test_cancel_during_capture_discards_pending_image(self):
        started,release = Event(),Event()
        def capture(target):
            started.set()
            release.wait(2)
            return b"cancelled"
        self.capture.side_effect = capture
        router = realtime.Router(self.tools,Mock(),Mock(),self.focus,self.view)
        router.pump()
        try:
            self.assertTrue(started.wait(1))
            router.clear()
        finally:
            router.close()
            release.set()
            router.worker.join(2)
        self.assertFalse(router.worker.is_alive())
        self.tools.send_frame.assert_not_called()

    def test_unavailable_capture_does_not_restart_unshared_connection(self):
        self.capture.side_effect=ValueError("Lost source")
        self.view.update(self.tools,self.target,0)
        self.tools.connect.assert_not_called()
        self.tools.close.assert_not_called()
        self.tools.send_frame.assert_not_called()

    def test_final_speech_takes_priority_over_a_due_frame(self):
        router=realtime.Router(self.tools,Mock(),Mock(),self.focus,self.view)
        self.addCleanup(router.close)
        with patch.object(router.jobs,"put") as submit:
            router.hear("Change focus",True)
            submit.assert_called_once_with(router.busy)
            self.assertTrue(router.busy[2])

    def test_focus_switch_during_route_discards_the_hint(self):
        self.view.update(self.tools,self.target,0)
        router = realtime.Router(self.tools,Mock(),Mock(),self.focus,self.view)
        self.addCleanup(router.close)
        def changed(*args,**kwargs):
            self.focus.return_value = dict(self.target,stableId="3")
            return dict(route="select",request="Select the green one",label="Fir")
        self.tools.choose.side_effect = changed
        self.assertIsNone(router.choose(realtime.Speech(self.target),"Select the green one",True))
        self.assertIsNone(self.view.target)

    def test_observation_cannot_authorize_a_click_or_invent_speech(self):
        events,finish = Mock(),Mock()
        router = realtime.Router(self.tools,finish,events,self.focus,self.view)
        self.addCleanup(router.close)
        self.tools.choose.return_value = dict(route="select",request="Pick the blue one",label="Ash")
        def wait(condition):
            deadline = time.monotonic()+2
            while not condition():
                self.assertLess(time.monotonic(),deadline)
                router.pump()
                time.sleep(.005)
        wait(lambda: router.sharing)
        events.assert_called_once_with("view",sharing=True)
        self.tools.choose.assert_not_called()
        router.hear("Pick the blue one",True)
        wait(lambda: finish.called)
        self.tools.choose.assert_called_once_with("Pick the blue one",True,view=True,continuation=False,
                                                  navigation=realtime.available_keys(self.target["class"]))
        self.assertEqual(finish.call_args.args,("Pick the blue one",))
        self.assertEqual(finish.call_args.kwargs["label"],"")
        self.assertEqual(finish.call_args.kwargs["visualHint"],"Ash")
        self.allowed.return_value = False
        router.hear("Pick the blue one",True)
        wait(lambda: finish.call_count==2)
        self.assertEqual(finish.call_args.kwargs["visualHint"],"")
        self.assertFalse(router.sharing)

    def test_video_packet_is_only_jpeg(self):
        tools = realtime.LiveTools("fixture","fixture")
        tools.socket = Mock()
        tools.send_frame(b"image")
        self.assertEqual(json.loads(tools.socket.send.call_args.args[0]),
                         dict(realtimeInput=dict(video=dict(mimeType="image/jpeg",data="aW1hZ2U="))))


class Live(unittest.TestCase):
    def setUp(self):
        self.tools = Mock()
        self.finish,self.emit = Mock(),Mock()
        self.router = realtime.Router(self.tools,self.finish,self.emit,lambda:{"id":9})
        self.addCleanup(self.router.close)

    def settle(self):
        deadline=time.monotonic()+2
        while self.router.busy:
            self.assertLess(time.monotonic(),deadline)
            time.sleep(.005)
            self.router.pump()

    def early(self):
        self.tools.choose.return_value=dict(route="select",request="Select Rain",label="Rain")
        self.router.hear("Select Rain then describe this")
        self.router.hear("Select Rain then describe this panel")
        self.settle()
        self.finish.assert_called_once()
        self.assertTrue(self.finish.call_args.kwargs["early"])

    def test_prefix_runs_once_final_preserves_the_remaining_words(self):
        self.early()
        self.tools.choose.return_value=dict(route="guide",request="then describe this panel.")
        self.router.hear("Select Rain, then describe this panel.",True)
        self.settle()
        self.assertEqual([c.args[0] for c in self.finish.call_args_list],["Select Rain","then describe this panel."])
        self.assertEqual(self.finish.call_args.kwargs["route"],"guide")
        self.assertTrue(self.finish.call_args.kwargs["continuation"])
        self.assertTrue(self.tools.choose.call_args.kwargs["continuation"])
        self.assertEqual(self.finish.call_args.kwargs["target"],{"id":9})

    def test_recasing_during_speech_preserves_a_confirmed_prefix(self):
        self.tools.choose.return_value=dict(route="select",request="Click Meadow",label="Meadow")
        self.router.hear("Click Meadow and then tell")
        self.router.hear("Click meadow and then tell me which")
        self.settle()
        self.finish.assert_called_once()
        self.assertTrue(self.finish.call_args.kwargs["early"])
        self.assertEqual(self.finish.call_args.args,("Click Meadow",))

    def test_revised_control_during_speech_stays_a_preview(self):
        self.tools.choose.return_value=dict(route="select",request="Click Meadow",label="Meadow")
        self.router.hear("Click Meadow and then tell")
        self.router.hear("Click Maple and then tell me which")
        self.settle()
        self.finish.assert_not_called()

    def test_revised_prefix_cancels_and_never_replays(self):
        self.early()
        self.router.hear("Select Snow then describe this panel.",True)
        self.emit.assert_called_once_with("revised")
        self.finish.assert_called_once()

    def test_stop_bypasses_pending_cloud_work(self):
        self.router.hear("Tell me about these options",True)
        self.router.hear("stop",True)
        self.settle()
        self.finish.assert_called_once_with("stop",target=None)

    def test_slow_result_cannot_redispatch(self):
        gate=Event()
        self.tools.choose.side_effect=lambda *_,**kwargs:gate.wait(1)
        self.router.hear("Zoom out",True)
        self.router.turns[0].deadline=0
        self.router.pump()
        self.finish.assert_called_once()
        gate.set()
        self.settle()
        self.finish.assert_called_once()

    def test_stop_while_connecting_drops_unsent_text(self):
        gate=Event()
        tools=Mock()
        tools.connect.side_effect=lambda:gate.wait(1)
        router=realtime.Router(tools,self.finish,self.emit,lambda:None)
        router.hear("Pending request",True)
        router.hear("Stop.",True)
        router.close()
        gate.set()
        router.worker.join(2)
        self.assertFalse(router.worker.is_alive())
        tools.choose.assert_not_called()
        self.finish.assert_called_once_with("Stop.",target=None)

    def test_unavailable_tools_do_not_reconnect_for_each_phrase(self):
        self.tools.choose.side_effect=TimeoutError
        for text in ("Choose this one", "Next instruction"):
            self.router.hear(text,True)
            self.settle()
            self.assertEqual(self.finish.call_args.kwargs["route"],"plan")
        self.tools.choose.assert_called_once()

    def test_quota_routes_to_planning_immediately_and_recovers(self):
        self.router.failure_reason = lambda *_: "quota"
        self.tools.choose.side_effect = TimeoutError()
        self.router.hear("First",True)
        self.settle()
        self.emit.assert_called_with("routing",reason="quota")
        self.assertEqual(self.finish.call_args.kwargs["route"],"plan")
        self.router.hear("Second",True)
        self.settle()
        self.tools.choose.assert_called_once()
        self.assertEqual(self.finish.call_args.args,("Second",))
        self.tools.choose.side_effect = None
        self.tools.choose.return_value = dict(route="window",request="Third")
        now=time.monotonic()
        with patch.object(realtime.time,"monotonic",return_value=now+61):
            self.router.hear("Third",True)
            self.settle()
        self.emit.assert_called_with("routing",reason="")
        self.assertEqual(self.finish.call_args.kwargs["route"],"window")

    def test_navigation_requires_final_spoken_request_and_supported_key(self):
        self.router.focus = lambda: {"class":"viewer"}
        for text,quote,key,expected in (
                ("Go to the end","Go to the end","bottom","navigate"),
                ("Next tab","Next tab","next_tab","plan"),
                ("Next field?","Next field?","tab","plan"),
                ("Go to the end and read","Go to the end","bottom","plan"),
                ("Press enter","Press enter","Return","plan")):
            self.tools.choose.return_value=dict(route="navigate",request=quote,label=key)
            self.router.hear(text,True)
            self.settle()
            self.assertEqual(self.finish.call_args.kwargs["route"],expected)
            self.assertEqual(self.finish.call_args.kwargs["label"],key if expected=="navigate" else "")

    def test_live_search_does_not_take_search_terms_from_a_screen(self):
        text="Find a birch catalog on Straße"
        for label,expected in (("birch","search"),("oak","plan"),("","plan"),("cat","plan"),("STRASSE","plan")):
            self.tools.choose.return_value=dict(route="search",request=text,label=label)
            self.router.hear(text,True)
            self.settle()
            self.assertEqual(self.finish.call_args.kwargs["route"],expected)
            self.assertEqual(self.finish.call_args.kwargs["visualHint"],"")

    def test_no_new_text_from_model_and_no_early_edits(self):
        self.tools.choose.return_value=dict(route="window",request="Type one")
        self.router.hear("Type one then change the")
        self.router.hear("Type one then change the title")
        self.settle()
        self.finish.assert_not_called()
        self.tools.choose.return_value=dict(route="select",request="Click Secret",label="Secret")
        self.router.hear("Type one then change the title",True)
        self.settle()
        self.assertEqual(self.finish.call_args.args[0],"Type one then change the title")
        self.assertEqual(self.finish.call_args.kwargs["route"],"plan")

    def test_correction_cancels_current_input_before_routing(self):
        text="Actually use the next one"
        self.tools.choose.return_value=dict(route="replace",request=text)
        self.router.hear(text,True)
        self.settle()
        self.emit.assert_called_once_with("interrupt")
        self.assertEqual(self.finish.call_args.args[0],text)

    def test_no_ambiguous_or_unspoken_exact_match(self):
        label=dict(clickable=True,label="Elm")
        self.assertEqual(realtime.resolve("Elm","Pick Elm",[label]),label)
        self.assertEqual(realtime.resolve("","Pick Elm.",[label]),label)
        self.assertIsNone(realtime.resolve("Elm","Pick Elm",[label,dict(label,label="Elm tree")]))
        self.assertIsNone(realtime.resolve("Elm","Pick Elmer",[label]))

    def test_stale_cancelled_and_duplicate_live_calls_are_not_applied(self):
        tools=realtime.LiveTools("fixture","fixture")
        tools.socket=Mock()
        def call(number,cid):
            return json.dumps({"toolCall":{"functionCalls":[dict(id=cid,name="route",
                args=dict(number=number,route="guide",request="Read this"))]}})
        done=json.dumps({"serverContent":{"turnComplete":True}})
        tools.socket.recv.side_effect=[call(0,"old"),done,call(2,"next"),
            json.dumps({"toolCallCancellation":{"ids":["next"]}}),done,call(3,"next")]
        self.assertIsNone(tools.choose("Read this",True))
        self.assertIsNone(tools.choose("Read this",True))
        with self.assertRaises(ValueError):
            tools.choose("Read this",True)


class Accounts(unittest.TestCase):
    def test_launcher_rechecks_the_selection_before_it_exposes_auth(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,XDG_STATE_HOME=tmp):
            root=Path(tmp)
            state=root/"modesty/codex-cli.json"
            state.parent.mkdir()
            binary=root/".local/bin/codex.modesty-original"
            binary.parent.mkdir(parents=True)
            binary.write_text('#!/bin/sh\nreadlink "$CODEX_HOME/auth.json"\n')
            binary.chmod(0o700)
            for name in ("one","two"):
                (root/name).mkdir()
                (root/name/"auth.json").touch()
            def launch():
                return subprocess.run([sys.executable,str(Path(plan_session.__file__).parents[1]/"modesty-codex"),
                                       "--luma-app-server","--stdio"],cwd=tmp,capture_output=True,text=True,env=env)
            state.write_text(json.dumps(dict(directory=str(root/"one"))))
            env=dict(HOME=tmp,XDG_STATE_HOME=tmp,PATH=os.environ["PATH"],CODEX_HOME=str(root/"two"),
                     MODESTY_LUMA_ACCOUNT=plan_session.selection())
            state.unlink()
            self.assertNotEqual(launch().returncode,0)
            state.write_text(json.dumps(dict(directory=str(root/"two"))))
            self.assertNotEqual(launch().returncode,0)
            self.assertFalse((root/"codex-home").exists())
            state.write_text(json.dumps(dict(directory=str(root/"one"))))
            self.assertEqual(launch().stdout.strip(),str(root/"one/auth.json"))

    def test_switch_during_planning_discards_old_answer(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,XDG_STATE_HOME=tmp), \
                patch.object(codex_server,"Server") as server:
            state=Path(tmp)/"modesty/codex-cli.json"
            state.parent.mkdir()
            state.write_text(json.dumps(dict(directory=tmp,accountId="initial")))
            def switch(prompt,schema,cancelled):
                self.assertFalse(cancelled())
                state.write_text(json.dumps(dict(directory=tmp,accountId="next")))
                self.assertTrue(cancelled())
                return {"id":"stale"}
            server.return_value.request.side_effect=switch
            session=plan_session.Session()
            session.start()
            try:
                with self.assertRaises(ValueError):
                    plan_session.request(session.token,"example",{})
                server.return_value.close.assert_called_once()
            finally:
                session.close()

    def test_server_lifetime_follows_selection_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,XDG_STATE_HOME=tmp), \
                patch.object(codex_server,"Server") as server:
            state=Path(tmp)/"modesty/codex-cli.json"
            state.parent.mkdir()
            first,second=Mock(),Mock()
            server.side_effect=[first,second]
            first.request.return_value={"id":"first"}
            second.request.return_value={"id":"second"}
            session=plan_session.Session()
            session.start()
            try:
                for i in ("first","first","second"):
                    state.write_text(json.dumps(dict(accountId=i,directory=tmp)))
                    result=plan_session.request(session.token,"example",{})
                    self.assertEqual(result,dict(id=i))
                self.assertEqual(server.call_count,2)
                first.close.assert_called_once()
                state.write_text("[]")
                with self.assertRaises(ValueError):
                    plan_session.request(session.token,"must not send",{})
                second.request.assert_called_once()
            finally:
                session.close()
            self.assertFalse(session.worker.is_alive())
            second.close.assert_called_once()
            with self.assertRaises(ValueError):
                plan_session.request(session.token,"after stop",{})


if __name__=="__main__":
    unittest.main()
