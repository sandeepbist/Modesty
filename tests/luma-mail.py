import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from luma import accessibility as access, freefall, gmail, navigation


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS/(name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


live, assistant = load("luma-live"), load("luma-assistant")
TARGET = {"class":"zen","pid":17,"address":"0x1","stableId":"a1","title":"Test"}
REQUEST = dict(voice=True,voiceSession=True,voiceWindows=True,voiceBatch="id",voiceTarget=TARGET,
               aiEnabled=True,currentWindowAllowed=True,systemAccess=True,desktop=True,
               model="gemini-3.5-flash-lite")
ASK = "Open Gmail and write an email to lee@example.com with subject Weekend and body Be there at five."


class Mail(unittest.TestCase):
    def setUp(self):
        self.planner = self.enterContext(patch.object(gmail.planner,"request",side_effect=AssertionError))
        self.ipc = self.enterContext(patch.object(assistant.system_tools,"ipc",return_value=True))
        self.emit = self.enterContext(patch.object(assistant,"emit"))
        self.focus = self.enterContext(patch.object(access,"focused",return_value=TARGET))

    def test_early_only_opens_gmail_once_and_never_emits_mail_fields(self):
        emit = Mock()
        transcript = live.Transcript([],emit)
        for text in ("Open Gmail","Open Gmail and write an email","Open Gmail and write an email to Lee",ASK):
            transcript.receive({"serverContent":{"interimInputTranscription":{"text":text}}})
        self.assertEqual([c.kwargs for c in emit.call_args_list if c.args==("prepareMail",)], [{"kind":"compose"}])
        self.assertFalse(any(c.args==("final",) for c in emit.call_args_list))
        transcript.receive({"serverContent":{"inputTranscription":{"text":ASK}}})
        self.assertEqual(emit.call_args.kwargs["text"], ASK)
        self.assertIsNone(emit.call_args.kwargs["shortcut"])
        for text in ("Don't open Gmail", "Open Gmail?", "Write an email if he replies", "Email is closed"):
            self.assertFalse(gmail.early(text))

    def test_literal_and_generated_fields(self):
        self.assertEqual(gmail.fields(ASK,"compose",True),dict(to="lee@example.com",subject="Weekend",body="Be there at five."))
        self.assertEqual(gmail.fields("Write an email to lee at example dot com","compose",True),dict(to="lee@example.com"))
        self.assertEqual(gmail.fields("Write an email as I dictate.","compose",True),{})
        self.assertEqual(gmail.fields("Draft a mail saying call lee@example.com","compose",True),dict(body="call lee@example.com"))
        self.assertEqual(gmail.fields("Add to the email, See you soon.","edit",True),dict(body="See you soon."))
        with self.assertRaises(ValueError):
            gmail.fields("To alex@example.com and bob@example.com","edit",False)
        self.planner.side_effect = None
        self.planner.return_value = dict(to="guess@example.com",subject="Update",body="How are you?")
        self.assertEqual(gmail.fields("Draft an email asking Alex how he is","compose",True),
                         dict(subject="Update",body="How are you?"))

        self.assertEqual(gmail.fields("Draft an email in Gmail to alex@example.com asking how he is","compose",True),
                         dict(to="alex@example.com",subject="Update",body="How are you?"))

    def test_no_implicit_edit_or_automatic_mail_send(self):
        for text in ("Write a note about today","Type hello in the search box","Add another workspace","Say hello"):
            self.assertEqual(gmail.intent(text,True),"")
        for text in ("Click Send","Press Enviar","Select Submit","Click Save"):
            self.assertTrue(freefall.matches(text))
        self.focus.assert_not_called()
        for text in ("Subject, Meeting", "Body, see you there", "Add to the email, Thanks"):
            self.assertEqual(gmail.intent(text,True),"edit")
            self.assertEqual(gmail.intent(text,False),"")

    def test_origin(self):
        doc = Mock()
        for url in (gmail.INBOX, gmail.INBOX+"u/0/#inbox"):
            doc.get_document_attribute_value.return_value=url
            self.assertTrue(access.gmail(doc))
        for url in ("http://mail.google.com/mail/","https://mail.google.com.bad/mail/",
                    "https://mail.google.com@bad/mail/","https://mail.google.com/foo/"):
            doc.get_document_attribute_value.return_value=url
            self.assertFalse(access.gmail(doc))

    def test_inbox_once_with_grants_and_early_open(self):
        for key in ("voice","voiceSession","voiceBatch","voiceWindows","systemAccess","aiEnabled",
                    "desktop","currentWindowAllowed"):
            self.assertFalse(assistant.voice_window(ASK,REQUEST|{key:False}))
        self.assertFalse(assistant.voice_window(ASK,REQUEST|dict(preview=True)))
        self.ipc.assert_not_called()
        with patch.object(gmail,"run") as run:
            self.ipc.return_value=False
            assistant.voice_window(ASK,REQUEST)
            run.assert_not_called()
            self.assertEqual(self.emit.call_args.kwargs["event"],"error")
        launch = Mock()
        gmail.run("Open Gmail","inbox",{},launch,Mock(),False)
        gmail.run("Open Gmail","inbox",{"prepared":"inbox"},launch,Mock(),False)
        launch.assert_called_once_with(gmail.INBOX)

    def test_fresh_compose_only_and_recheck_document(self):
        self.enterContext(patch.object(access,"identity",side_effect=lambda n:n))
        self.enterContext(patch.object(gmail,"current",return_value=(TARGET,"doc")))
        self.enterContext(patch.object(gmail.time,"sleep"))
        click=self.enterContext(patch.object(access,"click",side_effect=lambda n,check:check()))
        locate=self.enterContext(patch.object(gmail,"locate",return_value={"body":"old"}))
        with self.assertRaisesRegex(ValueError,"existing draft"):
            gmail.compose(Mock(),"")
        with self.assertRaisesRegex(ValueError,"Draft changed"):
            gmail.compose(Mock(),"other")
        click.assert_not_called()
        locate.side_effect=[{"compose":"button"},{"body":"new"}]
        self.assertEqual(gmail.compose(Mock(),"")[-1],"new")
        click.assert_called_once()
        with self.assertRaisesRegex(ValueError,"tab changed"):
            gmail.check_document(TARGET,"other",Mock())

    def test_preserve_existing_text_and_stop_before_next_write(self):
        nodes={"body":"b","subject":"s","to":"t"}
        self.enterContext(patch.object(gmail,"compose",return_value=(TARGET,"doc",nodes,"b")))
        self.enterContext(patch.object(access,"api"))
        self.enterContext(patch.object(access,"visible",return_value=True))
        check=self.enterContext(patch.object(gmail,"check_document"))
        text=self.enterContext(patch.object(access,"text",side_effect=lambda n:"prior" if n=="s" else ""))
        write=self.enterContext(patch.object(access,"write",side_effect=lambda n,v,guard,append:guard()))
        with self.assertRaisesRegex(ValueError,"Existing text"):
            gmail.run(ASK,"compose",{"prepared":"inbox"},Mock(),Mock(),False)
        write.assert_not_called()
        text.side_effect=None
        text.return_value=""
        check.side_effect=[None,None,ValueError("stopped")]
        with self.assertRaisesRegex(ValueError,"stopped"):
            gmail.run(ASK,"compose",{"prepared":"inbox"},Mock(),Mock(),False)
        self.assertEqual([c.args[0] for c in write.call_args_list],["t","s"])

    def test_window_navigation_dispatch_guard(self):
        with patch.object(navigation,"run",side_effect=lambda q,g:"accepted" if g() else None):
            assistant.converse(REQUEST|dict(query="Next tab"))
            self.assertEqual(self.emit.call_args.kwargs["text"],"accepted")
            self.ipc.assert_called_once_with("voiceWindowAllowed","id")
            self.focus.return_value=TARGET|dict(stableId="b9")
            assistant.converse(REQUEST|dict(query="Next tab"))
            self.assertEqual(self.emit.call_args.kwargs["event"],"error")

    def test_queued_guidance_never_uploads_changed_window(self):
        def switch_during_capture(target):
            self.focus.return_value=target|dict(title="different")
            return []
        with patch.object(assistant,"window_context",side_effect=switch_during_capture) as capture, \
                patch("luma.controls.snapshot",return_value=Mock(items=[])) as snapshot, \
                patch.object(assistant,"answer_transport") as upload, patch.object(assistant,"secret",return_value="fixture"), \
                patch.object(assistant,"check_cooldown"):
            query="Explain this window"
            self.focus.return_value=TARGET|dict(pid=4)
            self.assertTrue(assistant.voice_window(query,REQUEST))
            capture.assert_not_called()
            snapshot.assert_not_called()
            self.focus.return_value=TARGET
            self.assertTrue(assistant.voice_window(query,REQUEST))
            snapshot.assert_called_once_with(TARGET)
            capture.assert_called_once_with(TARGET)
            upload.assert_not_called()


if __name__=="__main__":
    unittest.main()
