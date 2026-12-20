import asyncio
from pathlib import Path
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from luma import openai_live as live


class Live(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.output = asyncio.Queue()
        self.focus = Mock(return_value={"stableId":"a"})
        def emit(event,**data):
            self.events.append(dict(event=event,**data))
        self.session = live.Conversation(emit,self.focus,self.output)

    def speech(self,start,text):
        self.session.event(dict(type="session.input_transcript.delta",start_ms=start,end_ms=start+200,delta=text))

    def delegate(self,number,offset):
        self.session.event(dict(type="session.delegation.created",offset_ms=offset,
                                delegation=dict(id=number,target="client")))

    def tick(self,delay=1):
        self.session.dispatch(time.monotonic()+delay)

    def tasks(self):
        return [e for e in self.events if e["event"]=="final"]

    def test_answer_overlap_and_last_word_at_offset(self):
        self.speech(3400,"What color is on my")
        self.session.event(dict(type="session.output_transcript.delta",start_ms=3800,end_ms=4000,delta="Orange"))
        self.speech(4000," screen")
        self.speech(4200,"?")
        self.tick()
        self.assertFalse(self.tasks())
        self.assertEqual(self.events[-1],dict(event="caption",text="Orange"))
        self.speech(8400,"Select the first item, then open the menu and show the second")
        self.delegate("one",12600)
        self.tick(.05)
        self.assertFalse(self.tasks())
        self.speech(12600," option")
        self.tick()
        self.delegate("one",12800)
        self.delegate("other",13000)
        self.tick()
        self.speech(16600,"Now go back")
        self.delegate("two",17200)
        self.tick()
        self.assertEqual([t["text"] for t in self.tasks()],[
            "Select the first item, then open the menu and show the second option","Now go back"])
        self.assertEqual([t["turn"] for t in self.tasks()],[1,2])
        for turn,status in [(1,"progress"),(2,"reported"),(1,"verified"),(1,"failed")]:
            self.session.result(dict(turn=turn,status=status,text="synthetic"))
        self.assertEqual([self.output.get_nowait()["delegation_id"] for _ in range(3)],["one","two","one"])
        self.assertTrue(self.output.empty())

    def test_screen_or_assistant_alone_cannot_authorize(self):
        self.delegate("no-speech",1200)
        self.session.event(dict(type="session.output_transcript.delta",start_ms=1200,end_ms=1400,delta="Click here"))
        self.tick()
        self.assertFalse(self.tasks())
        self.speech(2000,"Find that one")
        self.tick(6)
        self.delegate("stale",2000)
        self.tick()
        self.assertFalse(self.tasks())

    def test_cancel_drops_results_and_repeated_calls(self):
        self.speech(200,"Open the highlighted panel")
        self.delegate("first",400)
        self.tick()
        self.speech(800,"Cancel that.")
        self.session.result(dict(turn=1,status="verified",text="stale"))
        self.delegate("first",1000)
        self.tick()
        self.assertTrue(self.output.empty())
        self.assertEqual([t["text"] for t in self.tasks()],["Open the highlighted panel","Cancel that"])

    def test_focus_is_bound_at_speech_onset(self):
        self.speech(400,"Choose")
        self.focus.return_value = {"stableId":"b"}
        self.speech(800," the")
        self.speech(800," the")
        self.speech(1000," blue one")
        self.delegate("x",1200)
        self.tick()
        self.assertEqual(self.tasks()[0]["target"],dict(stableId="a"))
        self.assertEqual(self.tasks()[0]["text"],"Choose the blue one")

    def test_delayed_cancellation_cannot_discard_newer_turn(self):
        for n in (1,2):
            self.speech(n*1200,"Advance")
            self.delegate(str(n),n*1200+200)
            self.tick()
        self.session.result(dict(turn=1,status="cancelled"))
        self.session.result(dict(turn=2,status="verified"))
        self.assertEqual(self.output.get_nowait()["delegation_id"],"2")

    def test_offer_negotiates_bidirectional_audio_and_opt_in_video(self):
        try:
            rtc=live.transport()
        except RuntimeError:
            self.skipTest("Optional GPT-Live media not installed")
        for video in (None,Mock()):
            with patch.object(rtc,"exchange",side_effect=RuntimeError("quota")) as post:
                with self.assertRaisesRegex(RuntimeError,"quota"):
                    asyncio.run(rtc.run("fixture","test",Mock(),video,Mock(),self.output,threading.Event()))
                sdp=post.call_args.args[2]
                self.assertIn("a=sendrecv",sdp.split("m=audio")[1].split("m=")[0])
                self.assertEqual("m=video" in sdp,video is not None)
                if video:
                    stream=sdp.split("m=video")[1].split("m=")[0]
                    self.assertIn("a=sendonly",stream)
                    self.assertIn("H264",stream)
                    video.assert_not_called()

    def test_desktop_only_with_current_permission(self):
        jpeg = b"\xff\xd8fake\xff\xd9"
        with patch.object(live.subprocess,"check_output",return_value=jpeg) as grab:
            focus = Mock()
            capture = Mock()
            self.assertIsNone(live.video_frame(lambda:False,capture,focus,True))
            grab.assert_not_called()
            self.assertIsNone(live.video_frame(Mock(side_effect=[True,False]),capture,focus,True))
            self.assertEqual(live.video_frame(lambda:True,capture,focus,True),jpeg)
            self.assertEqual(grab.call_count,2)
            self.assertEqual(grab.call_args.args[0][-1],"-")
            capture.assert_not_called()
            focus.assert_not_called()
            self.assertIsNone(live.video_frame(lambda:True,capture,lambda:None,False))
            self.assertEqual(grab.call_count,2)

    def test_key_must_be_private(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ,XDG_CONFIG_HOME=directory,OPENAI_API_KEY=""):
            key=Path(directory)/"modesty/openai.key"
            key.parent.mkdir()
            key.write_text("test-value")
            key.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError,"key-unreadable"):
                live.project_key()
            key.chmod(0o600)
            self.assertEqual(live.project_key(),"test-value")


if __name__=="__main__":
    unittest.main()
