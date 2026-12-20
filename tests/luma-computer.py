import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from luma import accessibility as access, computer, controls, freefall, planner, pointer
focused = access.focused

spec = importlib.util.spec_from_file_location("assistant",SCRIPTS/"luma-assistant.py")
assistant = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assistant)
TARGET = dict(pid=17,address="0x1",stableId="a1",title="Snow",**{"class":"org.example.Fixture"})
PAYLOAD = dict(voice=True,voiceSession=True,voiceWindows=True,voiceBatch="id",voiceTarget=TARGET,
               searchAiEnabled=True,aiEnabled=True,currentWindowAllowed=True,systemAccess=True,desktop=True,
               model="gemini-3.5-flash-lite",codexPlanner=True,applications=[])


def action(name,control=-1,text="",**kwargs):
    return dict(action=name,control=control,text=text,**kwargs)


def frame(image):
    return [{"inlineData":{"mimeType":"image/png","data":image}}]


class Computer(unittest.TestCase):
    def setUp(self):
        self.focus = self.enterContext(patch.object(access,"focused",return_value=TARGET))
        self.grant = self.enterContext(patch.object(assistant.system_tools,"ipc",return_value=True))
        self.cursor = self.enterContext(patch.object(pointer,"position",return_value=(320,240)))
        self.view = Mock(items=[dict(id=1,label="Prism",clickable=True),dict(id=2,label="Color",editable=True)])
        self.view.control_key.side_effect = lambda node: (self.view.scope,node)
        self.view.apply.return_value = "Verified"
        self.snapshot = self.enterContext(patch.object(controls,"snapshot",return_value=self.view))
        self.capture = self.enterContext(patch.object(assistant,"window_context",return_value=frame("fixture")))
        self.reply = self.enterContext(patch.object(assistant,"emit"))
        self.usage = self.enterContext(patch.object(assistant,"record_usage"))
        self.enterContext(patch.object(computer.time,"sleep"))
        self.enterContext(patch.object(assistant,"secret",return_value="fixture"))
        self.enterContext(patch.object(assistant,"check_cooldown"))
        self.enterContext(patch.object(assistant,"urlopen",side_effect=AssertionError("unexpected network request")))
        self.enterContext(patch.object(freefall,"review",side_effect=AssertionError("unexpected picker")))
        self.enterContext(patch.object(freefall,"run",side_effect=AssertionError("unexpected stream")))
        self.planner = self.enterContext(patch.object(planner,"request",return_value=dict(kind="background",answer="",actions=[])))
        self.transport = self.enterContext(patch.object(assistant,"answer_transport",side_effect=self.decide))
        self.actions = []
        self.states = []

    def decide(self,system,contents,schema,model,key,purpose,on_chunk,on_request,before_submit):
        before_submit()
        on_request()
        self.states.append(json.loads(contents[0]["parts"][0]["text"]))
        return self.actions.pop(0),model

    def ask(self,text,**kwargs):
        assistant.converse(dict(PAYLOAD,query=text)|kwargs)
        return self.reply.call_args.kwargs

    def test_live_window_followup_starts_in_the_observed_app(self):
        context = dict(target=TARGET,turns=[dict(request="Open the palette",reply="Three colors")])
        self.actions = [action("click",1,"Prism"),action("done",text="Swatch selected")]
        self.capture.side_effect = [frame("old"),frame("new")]
        outcome = self.ask("Choose the first one",liveRoute="live_task",voiceContext=context)
        self.planner.assert_not_called()
        self.assertEqual(outcome["text"],"Swatch selected")
        self.assertEqual(self.states[0]["previous"],context["turns"])
        self.view.apply.assert_called_once()

    def test_live_window_followup_can_redirect_only_before_input(self):
        context = dict(target=TARGET,turns=[dict(request="Inspect this",reply="Found one")])
        self.actions = [action("plan")]
        self.planner.return_value = dict(kind="clarify",answer="Which location?",actions=[])
        outcome = self.ask("Take me elsewhere",liveRoute="live_task",voiceContext=context)
        self.assertEqual(outcome["text"],"Which location?")
        self.view.apply.assert_not_called()
        self.planner.assert_called_once()
        self.planner.reset_mock()
        self.actions = [action("click",1,"Prism"),action("plan")]
        outcome = self.ask("Inspect that color",liveRoute="live_task",voiceContext=context)
        self.assertEqual(outcome["event"],"error")
        self.planner.assert_not_called()
        self.view.apply.assert_called_once()

    def test_live_click_uses_a_unique_label_in_the_captured_window(self):
        result=self.ask("Click Prism",liveRoute="select",liveLabel="Prism",liveEarly=True)
        self.assertEqual(result["event"],"answer")
        self.view.apply.assert_called_once()
        self.planner.assert_not_called()
        self.transport.assert_not_called()

    def test_navigation_from_both_models_uses_no_additional_views(self):
        with patch.object(computer.navigation,"press") as press:
            result=self.ask("Move to the previous field",liveRoute="navigate",liveLabel="previous_field")
            self.assertEqual((result["model"],result["requests"]),("Gemini Live",0))
            self.planner.assert_not_called()
            self.usage.assert_not_called()
            self.planner.return_value=dict(kind="focused",answer="",actions=[
                dict(name="navigate",args='{"key":"previous_field"}')])
            result=self.ask("Move to the previous field",liveRoute="plan")
            self.assertEqual(result["model"],"Codex")
            self.usage.assert_called_once_with("codex","voice_plan","ok")
            self.assertEqual([c.args[0] for c in press.call_args_list],["previous_field"]*2)
            self.snapshot.assert_not_called()
            self.capture.assert_not_called()
            self.transport.assert_not_called()

    def test_navigation_still_checks_for_takeover_before_input(self):
        def dispatch(key,guard):
            self.focus.return_value=dict(TARGET,stableId="f1")
            guard()
        with patch.object(computer.navigation,"press",side_effect=dispatch):
            result=self.ask("Go to the top",liveRoute="navigate",liveLabel="top")
        self.assertEqual(result["event"],"error")
        self.assertIn("Focus changed",result["text"])
        self.planner.assert_not_called()
        self.transport.assert_not_called()

    def test_codex_failure_and_layout_log_only_the_provider_outcome(self):
        self.planner.side_effect=ValueError("unavailable")
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.ask("Private phrase",liveRoute="plan")
        self.usage.assert_called_once_with("codex","voice_plan","failed")
        with patch.object(planner,"layout",return_value={}) as layout:
            assistant.codex_plan(layout,"Private layout",{},[])
        self.usage.assert_called_with("codex","voice_layout","ok")

    def test_live_search_requires_literal_terms_and_a_verified_form(self):
        with patch.object(controls,"search",return_value=True) as search:
            result=self.ask("Look for Prism in this view",liveRoute="search",liveLabel="prism")
            self.assertEqual(result["model"],"Gemini Live")
            self.assertEqual(search.call_args.args[1],"Prism")
            self.capture.assert_not_called()
            self.transport.assert_not_called()
            search.return_value=False
            self.actions=[action("blocked",text="No search here")]
            self.ask("Look for Prism",liveRoute="search",liveLabel="Prism")
            self.transport.assert_called_once()
            self.planner.assert_not_called()

    def test_indirect_selection_requires_a_fresh_decision(self):
        self.actions = [action("blocked",text="Target is no longer blue.")]
        self.ask("Select the blue one",liveRoute="select",liveLabel="",visualHint="Prism")
        self.assertEqual(self.states[0]["visualHint"],"Prism")
        self.assertEqual(self.states[0]["request"],"Select the blue one")
        self.capture.assert_called_once_with(TARGET)
        self.view.apply.assert_not_called()
        self.planner.assert_not_called()

    def test_guidance_checks_the_window_and_includes_control_roles(self):
        self.view.items[0]["role"]="button"
        self.view.items[1]["role"]="text"
        self.transport.side_effect=None
        self.transport.return_value=({"answer":"One button."},PAYLOAD["model"])
        result=self.ask("Describe this window",liveRoute="guide")
        self.assertEqual(result["text"],"One button.")
        parts=self.transport.call_args.args[1][0]["parts"]
        self.assertEqual(json.loads(parts[-1]["text"])["controls"],self.view.items)
        self.assertIn("inlineData",parts[0])
        self.transport.reset_mock()
        self.capture.reset_mock()
        def switched(target):
            self.focus.return_value=TARGET|dict(pid=72)
            raise ValueError("Focus changed")
        self.snapshot.side_effect=switched
        self.assertEqual(self.ask("Describe this window",liveRoute="guide")["event"],"error")
        self.transport.assert_not_called()
        self.capture.assert_not_called()

    def test_partial_cannot_replan_into_another_app_or_guess_a_control(self):
        options=dict(liveRoute="select",liveLabel="Prism",liveEarly=True)
        apps=[dict(id="org.gallery.desktop",name="Gallery")]
        self.assertEqual(self.ask("Click Prism in Gallery",applications=apps,**options)["event"],"error")
        self.assertEqual(self.ask("Click Prism",voiceWindows=False,**options)["event"],"error")
        self.assertEqual(self.ask("Click Prism",voiceTarget=TARGET|{"pid":28},**options)["event"],"error")
        self.capture.assert_not_called()
        self.view.items.append(dict(id=3,label="Prism",clickable=True))
        self.assertEqual(self.ask("Click Prism",**options)["event"],"error")
        self.planner.assert_not_called()
        self.transport.assert_not_called()
        self.view.apply.assert_not_called()

    def test_pointer_takeover_disarms_the_waiting_decision(self):
        self.actions = [action("click",1,"Prism")]
        self.cursor.side_effect=[(260,180),(350,260)]
        reply=self.ask("Click Prism")
        self.assertEqual(reply["event"],"error")
        self.assertIn("Pointer moved",reply["text"])
        self.view.apply.assert_not_called()

    def edits(self):
        self.view.items = [dict(id=1,label="Region",editable=True,empty=True),
                           dict(id=2,label="Shade",role="check box",clickable=True,checked=False),
                           dict(id=3,label="Tray",editable=True,empty=True)]
        self.view.apply.return_value = "Verified"
        self.view.same_control.return_value = True
        return [action("type",1,"South"),action("check",2,"on"),action("type",3,"Birch")]

    def test_edit_batch_reobserves_each_target_and_reports_verified_effects(self):
        edits = self.edits()
        self.capture.side_effect = [frame("start"),frame("edited")]
        self.actions = [action("edit",edits=edits),action("done",text="All set")]
        reply = self.ask("Enter South and Birch and enable shade")
        self.assertEqual(reply["text"],"All set")
        self.assertEqual(self.transport.call_count,2)
        self.assertEqual(self.snapshot.call_count,4)
        self.assertEqual(self.view.same_control.call_count,2)
        self.assertEqual([c.args[:3] for c in self.view.apply.call_args_list],
                         [("type",1,"South"),("check",2,"on"),("type",3,"Birch")])
        self.assertEqual([s["receipt"] for s in self.states[1]["history"]],["Verified"]*3)

    def test_no_partial_input_for_bad_batch(self):
        one,two,three = self.edits()
        for invalid in ([one,one],[one,action("click",2,"Shade")],[one,dict(two,text="maybe")],
                        [one,dict(two,control=True)],[one,dict(three,text="x"*6001)],
                        [one,dict(three,other={})],[],[one,dict(three,text="\0")]):
            self.actions = [action("edit",edits=invalid)]
            self.assertEqual(self.ask("Fill these in")["event"],"error")
        self.view.items[2]["empty"]=False
        self.actions = [action("edit",edits=[one,three])]
        self.assertEqual(self.ask("Fill both fields")["event"],"error")
        self.view.apply.assert_not_called()

    def test_takeover_during_first_edit_prevents_second_input(self):
        self.actions = [action("edit",edits=self.edits())]
        def take_over(*args):
            self.cursor.return_value=(610,380)
            return "Text verified"
        self.view.apply.side_effect=take_over
        self.assertIn("Pointer moved",self.ask("Fill the fields")["text"])
        self.view.apply.assert_called_once()

    def test_already_correct_toggle_uses_its_receipt(self):
        edits=self.edits()
        self.view.items[1]["checked"]=True
        self.actions=[edits[1],action("wait"),action("done",text="Already on")]
        self.assertEqual(self.ask("Enable shade")["text"],"Already on")

    def test_input_limit_applies_to_whole_group(self):
        self.actions=[action("edit",edits=self.edits())]
        with patch.object(computer,"MAX_INPUTS",2):
            self.assertIn("input limit",self.ask("Configure all three")["text"])
        self.view.apply.assert_not_called()

    def test_rearrangement_discards_only_outstanding_edits(self):
        edits = self.edits()
        self.view.same_control.return_value = False
        self.actions = [action("edit",edits=edits),action("blocked",text="A new form appeared")]
        self.assertEqual(self.ask("Fill the form")["text"],"A new form appeared")
        self.view.apply.assert_called_once()
        log = self.states[1]["history"]
        self.assertEqual(log[0]["receipt"],"Verified")
        self.assertIn("notExecuted",log[1])
        self.assertNotIn("Birch",json.dumps(log))

    def test_denied_or_unverified_edit_stops_batch(self):
        edits = self.edits()
        for stop in (True,False):
            def apply(*args):
                if stop:
                    self.grant.return_value=False
                    return "Verified"
                return None
            self.grant.return_value=True
            self.view.apply.reset_mock()
            self.view.apply.side_effect=apply
            self.actions=[action("edit",edits=edits)]
            self.assertEqual(self.ask("Fill the form")["event"],"error")
            self.view.apply.assert_called_once()

    def test_visible_observation_does_not_leak_to_next_request(self):
        self.capture.side_effect = [frame("card"),frame("other"),frame("other")]
        self.actions = [action("click",1,"Prism",note="Inventory code QZ14"),
                        action("done",text="Opened"),action("blocked",text="Unknown")]
        self.ask("Check the code and open the tray")
        self.assertEqual(self.states[1]["history"][0]["note"],"Inventory code QZ14")
        self.ask("What's on this page?")
        self.assertNotIn("QZ14",json.dumps(self.states[-1]))

    def test_replaced_control_gets_a_new_view_before_retry(self):
        self.capture.side_effect = [frame("one"),frame("two"),frame("three")]
        self.actions = [action("click",1,"Prism"),action("click",1,"Prism"),action("done",text="Selected")]
        self.view.apply.side_effect = [controls.StaleControl(),None]
        self.assertEqual(self.ask("Choose Prism")["text"],"Selected")
        self.assertIn("notExecuted",self.states[1]["history"][0])
        self.assertEqual(self.view.apply.call_count,2)
        self.capture.side_effect = None
        self.view.apply.side_effect = ValueError("Unknown delivery")
        self.actions = [action("click",1,"Prism")]
        self.assertEqual(self.ask("Choose Prism")["event"],"error")
        self.assertEqual(self.view.apply.call_count,3)

    def test_goal_continues_only_after_observed_destination(self):
        from luma import destinations
        roles = dict(browsers={"com.sail":"Sail Browser"},managers={},places=[])
        args = dict(kind="web",id="",value="https://archive.org/")
        self.planner.return_value = dict(kind="open_then_act",answer="",actions=[
            dict(name="open_location",args=json.dumps(args))])
        query = "Go to archive.org and choose the first collection"
        with patch.object(destinations,"catalog",return_value=roles), \
                patch.object(destinations,"run",return_value=("Unverified",None)) as run:
            self.ask(query)
            self.capture.assert_not_called()
            run.return_value = ("Verified",TARGET)
            self.capture.side_effect = [frame("one"),frame("two")]
            self.actions = [action("click",1,"Prism"),action("done",text="Opened")]
            self.assertEqual(self.ask(query)["text"],"Opened")
            self.assertEqual(self.states[0]["request"],query)
            self.view.apply.assert_called_once()

    def test_model_combines_tools_and_does_not_intercept_the_opening_clause(self):
        self.capture.side_effect = [frame("one"),frame("two"),frame("three")]
        self.actions = [action("search",text="clay"),action("click",1,"Prism"),action("done",text="Selected")]
        with patch.object(controls,"search",return_value=True) as search, \
                patch.object(assistant,"desktop_request",side_effect=AssertionError("premature routing")):
            self.assertEqual(self.ask("Find clay and choose the matching facet")["text"],"Selected")
            search.assert_called_once()
            self.view.apply.assert_called_once()
            self.assertIn("receipt",self.states[1]["history"][0])

    def test_animation_does_not_authorize_repeating_a_single_navigation(self):
        for key in ("reload","new_tab","fullscreen","top"):
            with self.subTest(key=key), patch.object(computer.navigation,"press") as press:
                self.capture.side_effect = [frame(str(n)) for n in range(26)]
                self.actions = [action("key",text=key)]*25
                self.assertIn("repeat",self.ask("Navigate the view")["text"])
                press.assert_called_once()

    def test_progress_beyond_eight_views_and_stall_limit(self):
        self.capture.side_effect = [frame(str(n)) for n in range(11)]
        self.actions = [action("key",text="page_down")]*10+[action("done",text="Found")]
        with patch.object(computer.navigation,"press") as press:
            self.assertEqual(self.ask("Find the first diagram")["text"],"Found")
            self.assertEqual(press.call_count,10)
            self.capture.side_effect = None
            self.actions = [action("key",text=key) for key in ("top","bottom","page_down")]
            self.assertIn("progress",self.ask("Find the second diagram")["text"])

    def test_drag_checks_both_points_and_needs_an_accessible_view(self):
        drag = action("drag",text="Marker to empty slot",x=100,y=50,endX=780,endY=430)
        self.capture.side_effect = [frame("one"),frame("two")]
        self.actions = [drag,action("done",text="Moved")]
        with patch.object(pointer,"drag") as perform:
            self.assertEqual(self.ask("Drag the marker to the empty slot")["text"],"Moved")
            self.assertEqual(perform.call_args.args[:5],("one",100,50,780,430))
            self.assertEqual([c.args for c in self.view.check_point.call_args_list],[(100,50),(780,430)])
            self.capture.side_effect = None
            self.view.check_point.side_effect = [None,ValueError("Protected")]
            self.actions = [drag,drag]
            self.assertEqual(self.ask("Drag the marker")["event"],"error")
            self.snapshot.side_effect = access.NoAccessibleWindow()
            self.assertEqual(self.ask("Drag the marker")["event"],"error")
            perform.assert_called_once()

    def test_reused_control_requires_new_page_evidence(self):
        for changed in (True,False):
            with self.subTest(changed=changed):
                self.capture.side_effect = [frame("start"),frame("redraw"),frame("last")]
                self.actions = [action("click",1,"Next")]*2+[action("done",text="Reached page three")]
                def page(n):
                    view = Mock(items=[dict(id=1,label="Next",clickable=True)],scope=("doc",str(n)))
                    view.control_key.return_value = (view.scope,"next")
                    return view
                first,second = page(1),page(2 if changed else 1)
                self.snapshot.side_effect = [first,second,page(3)]
                reply = self.ask("Move forward two pages")
                first.apply.assert_called_once()
                if changed:
                    second.apply.assert_called_once()
                    self.assertEqual(reply["text"],"Reached page three")
                else:
                    second.apply.assert_not_called()
                    self.assertEqual(reply["event"],"error")
                    self.assertIn("unfinished",reply["text"])

    def test_active_window_actions_carry_captured_identity_without_title(self):
        self.planner.return_value = dict(kind="desktop",standalone=True,answer="",actions=[
            dict(name="window_minimize",args='{"id":""}')])
        result = self.ask("Minimize this window")
        self.assertEqual(result["actions"][0]["expectedWindow"],dict(address="0x1",stableId="a1",pid=17))
        self.focus.return_value = dict(TARGET,stableId="b2")
        with self.assertRaisesRegex(ValueError,"Focus changed"):
            self.ask("Minimize this window")

    def test_queued_continuation_uses_only_the_verified_successor(self):
        results = dict(TARGET,title="Results")
        self.focus.return_value = results
        with self.assertRaisesRegex(ValueError,"view changed"):
            self.ask("Type pear into the field",afterNavigation=results)
        self.capture.assert_not_called()
        self.planner.return_value["newView"] = True
        self.actions = [action("blocked",text="Need more detail")]
        self.ask("Compare the first two entries and select the cheaper one",afterNavigation=results)
        self.capture.assert_called_once_with(results)
        self.capture.reset_mock()
        self.focus.return_value = dict(results,pid=88)
        with self.assertRaisesRegex(ValueError,"follow-up window changed"):
            self.ask("Compare the first two entries",afterNavigation=results)
        self.capture.assert_not_called()

    def test_search_uses_visible_controls_before_sharing(self):
        self.planner.return_value = dict(kind="focused",answer="",actions=[
            dict(name="search",args=json.dumps({"text":"rain shadows"}))])
        with patch.object(controls,"search",return_value=True) as search:
            reply = self.ask("Look up rain shadows")
            self.assertEqual(reply["voiceContext"]["target"],TARGET)
            self.assertEqual(search.call_args.args[:2],(TARGET,"rain shadows"))
            search.side_effect = ValueError("Field changed")
            self.assertEqual(self.ask("Look up rain shadows")["event"],"error")
            self.capture.assert_not_called()
            search.side_effect = None
            search.return_value = False
            self.actions = [action("blocked",text="No field")]
            self.assertEqual(self.ask("Look up rain shadows")["text"],"No field")
            self.capture.assert_called_once()

    def test_tab_change_in_same_window_stops_seek(self):
        target = TARGET | {"class":"firefox"}
        self.focus.return_value = target
        doc = Mock()
        doc.get_document_attribute_value.side_effect = ["https://archive.test/a","https://archive.test/b"]
        with patch.object(access,"frame"), patch.object(access,"document",return_value=doc):
            with self.assertRaisesRegex(ValueError,"active tab changed"):
                computer.focused_action(dict(name="seek",args={"seconds":23}),target,lambda:True,
                    lambda pid,page,seconds,guard: guard(),Mock())

    def test_recovered_interval_cannot_execute_a_different_task(self):
        with patch.object(assistant,"desktop_request") as route, patch.object(assistant.system_tools,"seek_focused") as seek:
            for name,args in [("search",{"text":"17"}),("seek",{"seconds":22})]:
                self.planner.return_value = dict(kind="focused",answer="",actions=[
                    dict(name=name,args=json.dumps(args))])
                with self.assertRaisesRegex(ValueError,"cut off"):
                    self.ask("Go back 17 seconds.", recoveredInterval=17)
            for overrides in ({"codexPlanner":False},{"voiceWindows":False},{"localOnly":True}):
                with self.assertRaisesRegex(ValueError,"cut off"):
                    self.ask("Open another 17.", recoveredInterval=17, **overrides)
            self.planner.return_value = dict(kind="select",answer="",actions=[])
            with self.assertRaisesRegex(ValueError,"cut off"):
                self.ask("Open item 17.", recoveredInterval=17)
            route.assert_not_called()
            self.capture.assert_not_called()
            seek.assert_not_called()
            self.planner.return_value = dict(kind="focused",answer="",actions=[
                dict(name="seek",args='{"seconds":-17}')])
            seek.return_value = "Playback at 32 seconds."
            self.assertEqual(self.ask("Go back 17 seconds.",recoveredInterval=17)["text"],seek.return_value)
            self.assertEqual(seek.call_args.args[:3],(TARGET["pid"],None,-17))

    def test_single_selection_observes_result_without_second_click(self):
        self.planner.return_value = dict(kind="select",answer="",actions=[])
        self.actions = [action("click",1,"Prism"),action("click",1,"Wrong item")]
        self.capture.side_effect = [frame("results"), frame("selected")]
        reply = self.ask("Open the first swatch")
        self.assertIn("changed",reply["text"])
        self.assertTrue(self.states[0]["selectOnly"])
        self.assertEqual(self.capture.call_count,2)
        self.transport.assert_called_once()
        self.view.apply.assert_called_once()

    def test_queued_selection_only_follows_links_in_verified_result_window(self):
        results = dict(TARGET,title="Results")
        self.focus.return_value = results
        self.planner.return_value = dict(kind="select",answer="",actions=[])
        self.actions = [action("click",1,"Prism"),action("click",1,"Prism")]
        self.view.items[0]["role"] = "button"
        self.assertEqual(self.ask("Click the second result",afterNavigation=results)["event"],"error")
        self.view.apply.assert_not_called()
        self.view.items[0]["role"] = "link"
        self.ask("Click the second result",afterNavigation=results)
        self.view.apply.assert_called_once()
        self.capture.reset_mock()
        with self.assertRaises(ValueError):
            self.ask("Open the second item",afterNavigation=dict(results,stableId="other"))
        self.focus.return_value = dict(results,title="Different tab")
        with self.assertRaises(ValueError):
            self.ask("Open the second item",afterNavigation=results)
        self.capture.assert_not_called()

    def test_general_requests_reach_destination_tool_without_sharing(self):
        from luma import destinations
        roles = dict(browsers={"com.sail":"Sail Browser"}, managers={"org.paper":"Paper Files"},
                     places=["home","pictures"])
        apps = [dict(id=k,name=v) for k,v in (roles["browsers"] | roles["managers"]).items()]
        with patch.object(destinations,"catalog",return_value=roles), \
                patch.object(destinations,"run",return_value=("Verified",TARGET)) as run:
            for query,kind,app,value in (
                    ("Open Wikipedia in Sail","web","com.sail","https://www.wikipedia.org/"),
                    ("Open a new tab and type sunrise","tab","","sunrise"),
                    ("Show my pictures in the file manager","folder","","pictures"),
                    ("Open file explorer","folder","","home")):
                args = dict(kind=kind,id=app,value=value)
                self.planner.return_value=dict(kind="destination",answer="",actions=[
                    dict(name="open_location",args=json.dumps(args))])
                result=self.ask(query,applications=apps)
                self.assertEqual(result["router"],"destination")
                self.assertEqual(result["voiceContext"]["target"],TARGET)
                self.assertEqual(run.call_args.args[:3],(args,roles,TARGET))
                self.assertTrue(run.call_args.args[3]())
            self.assertEqual(run.call_count,4)
            self.capture.assert_not_called()
            self.transport.assert_not_called()

    def test_correction_uses_previous_question_and_a_new_view_in_the_same_app(self):
        self.capture.side_effect=[frame("first"),frame("second"),frame("result")]
        self.actions=[action("blocked",text="Which swatch, Prism or Indigo?"),
                      action("click",1,"Prism"),action("done",text="Prism selected")]
        first=self.ask("Pick a swatch")
        self.assertIn(TARGET["class"],self.planner.call_args.args[0])
        self.assertNotIn(TARGET["title"],self.planner.call_args.args[0])
        reply=self.ask("The one with the red badge",voiceContext=first["voiceContext"])
        self.assertEqual(reply["text"],"Prism selected")
        self.assertEqual(self.states[1]["previous"],[dict(request="Pick a swatch",reply=first["text"])])
        self.assertEqual(self.states[1]["history"],[])
        self.assertEqual(self.states[2]["history"][0]["action"],"click")
        self.assertNotIn("swatch",self.planner.call_args.args[0])
        self.assertNotIn("inlineData",json.dumps(reply["voiceContext"]))
        self.assertEqual(self.capture.call_count,3)
        self.view.apply.assert_called_once()

    def test_different_window_of_same_app_starts_fresh(self):
        self.actions=[action("done",text="A private result"),action("blocked",text="Which item?")]
        context=self.ask("Inspect my selection")["voiceContext"]
        other=TARGET|dict(stableId="a2",address="0xb")
        self.focus.return_value=other
        self.ask("The first one",voiceContext=context,voiceTarget=other)
        self.assertFalse(self.states[-1].get("previous"))
        self.assertNotIn("private result",str(self.transport.call_args))

    def test_queued_during_launch_inspects_only_verified_new_window(self):
        editor=TARGET|{"class":"ArtStudio","pid":84,"address":"0x42","stableId":"ab"}
        self.actions=[action("done",text="Opened")]
        self.focus.side_effect=[TARGET,editor]+[editor]*20
        with patch.object(computer.layout,"identities",return_value={"artstudio"}), \
                patch.object(computer.layout,"windows",return_value=[editor]):
            self.ask("Open the brush library",voiceContext={"launch":"studio","origin":TARGET})
        self.capture.assert_called_once_with(editor)
        self.assertIn("ArtStudio",self.planner.call_args.args[0])

    def test_unrelated_focus_during_launch_never_shared(self):
        self.focus.return_value=TARGET|{"class":"somewhere-else","stableId":"aa"}
        with patch.object(computer.layout,"identities",return_value={"artstudio"}):
            reply=self.ask("Click Prism",voiceContext={"launch":"studio","origin":TARGET})
        self.assertEqual(reply["event"],"error")
        self.capture.assert_not_called()
        self.transport.assert_not_called()

    def test_manual_switch_after_launch_does_not_imply_continuation(self):
        self.actions=[action("done",text="Selected")]
        with patch.object(computer.layout,"identities",return_value={"different"}):
            self.ask("Find the highlighted item",voiceContext={"launch":"different","origin":dict(TARGET,pid=85)})
        hint=json.loads(self.planner.call_args.args[0].splitlines()[-1])
        self.assertFalse(hint["continuation"])
        self.assertEqual(hint["focused_app"],TARGET["class"])

    def test_named_app_already_focused_needs_no_second_launch(self):
        self.actions=[action("done",text="Already there")]
        with patch.object(computer.layout,"identities",return_value={TARGET["class"].casefold()}), \
                patch.object(computer,"open_target",side_effect=AssertionError("repeated launch")):
            reply=self.ask("Click Prism in Sketchbook",applications=[dict(name="Sketchbook",id="studio.desktop")])
        self.assertEqual(reply["router"],"window")
        self.capture.assert_called_once_with(TARGET)

    def test_combined_named_task_cannot_fall_through_to_an_unrelated_window(self):
        with self.assertRaisesRegex(ValueError,"verify the named app"):
            self.ask("Open Sketchbook and find the brush library",
                     applications=[dict(name="Sketchbook",id="studio.desktop")])
        self.capture.assert_not_called()

    def test_short_app_name_routes_before_sharing(self):
        with self.assertRaisesRegex(ValueError,"verify the named app"):
            self.ask("Click Save in Meridian",applications=[dict(name="Meridian Studio",id="org.example.sketch")])
        self.planner.assert_called_once()
        self.capture.assert_not_called()
        self.transport.assert_not_called()

    def test_ordinary_item_sharing_an_app_prefix_can_stay_in_current_window(self):
        apps=[dict(name="File Roller",id="archive.desktop")]
        self.planner.return_value["itemsOnly"]=True
        self.actions=[action("done",text="Already selected")]
        reply=self.ask("Select the file on the left",applications=apps)
        prompt,schema=self.planner.call_args.args
        self.assertEqual(json.loads(prompt.splitlines()[-1])["possibleAppNames"],{"archive.desktop":"File"})
        self.assertIn("itemsOnly",schema["required"])
        self.assertNotIn("itemsOnly",planner.SCHEMA["required"])
        self.assertEqual(reply["router"],"window")
        self.capture.assert_called_once_with(TARGET)

    def test_general_route_does_not_inherit_voice_memory(self):
        payload=dict(PAYLOAD,query="Explain color theory",codexPlanner=False,localFiles=False,
                     voiceContext={"target":TARGET,"turns":[{"request":"Private","reply":"Private"}]})
        with patch.object(assistant,"route",return_value={"provider":"model","destination":"auto"}) as route, \
                patch.object(assistant,"review_task_completion",return_value=(True,[])), \
                patch.object(assistant,"answer_transport",return_value=({"answer":"Color.","system_tools":[]},"fixture")):
            assistant.converse(payload)
        self.assertNotIn("voiceContext",payload)
        self.assertNotIn("voiceTarget",payload)
        self.assertNotIn("Private",str(route.call_args))
        self.capture.assert_not_called()

    def test_user_switch_during_app_lookup_aborts_before_focus_or_launch(self):
        editor=TARGET|{"class":"studio","pid":93,"address":"0x14","stableId":"be"}
        for windows in ([],[editor]):
            self.focus.side_effect=[TARGET,TARGET|dict(stableId="a9")]
            with patch.object(computer.layout,"identities",return_value={"studio"}), \
                    patch.object(computer.layout,"windows",return_value=windows), \
                    patch.object(computer.layout,"execute") as focus,patch.object(computer.subprocess,"run") as launch:
                with self.assertRaisesRegex(ValueError,"Focus changed"):
                    computer.open_target("studio",TARGET,lambda:True)
                focus.assert_not_called()
                launch.assert_not_called()

    def test_queued_from_empty_workspace_waits_for_the_requested_app(self):
        with patch.object(access,"focused",focused), \
                patch.object(computer.layout,"hypr",side_effect=["{}",json.dumps(TARGET),json.dumps(TARGET)]), \
                patch.object(computer.layout,"identities",return_value={TARGET["class"].casefold()}), \
                patch.object(computer.layout,"windows",return_value=[TARGET]):
            self.assertEqual(computer.await_launch("studio",None,lambda:True),TARGET)

    def test_novel_multistep_no_picker_or_unrelated_context(self):
        self.capture.side_effect=[frame("one"),frame("two"),frame("three")]
        self.actions=[action("click",1,"Prism"),action("type",2,"blue"),action("done",text="Blue entered")]
        reply=self.ask("Copy the color revealed by the prism into the field",
                       context={"title":"PRIVATE"},history=[{"text":"PRIVATE"}])
        self.assertEqual(reply["text"],"Blue entered")
        self.assertEqual(reply["requests"],3)
        self.assertEqual(reply["actions"],[])
        self.assertEqual([c.args[:3] for c in self.view.apply.call_args_list],[("click",1,""),("type",2,"blue")])
        self.assertEqual(self.snapshot.call_count,3)
        self.assertNotIn("PRIVATE",json.dumps(self.states))
        self.assertTrue(self.states[-1]["changed"])

    def test_click_wording_and_alternate_planner_respect_grant(self):
        self.actions=[action("blocked",text="No matching control.")]
        self.assertEqual(self.ask("Click Prism")["router"],"window")
        self.planner.assert_called_once()
        with patch.object(assistant,"route",return_value={"provider":"jev","window_task":"background"}):
            self.actions=[action("done",text="Already selected.")]
            self.assertEqual(self.ask("Find the active shape",codexPlanner=False)["router"],"window")

    def test_control_name_shared_with_several_app_names_is_not_a_launch_request(self):
        self.actions=[action("blocked",text="No matching control.")]
        self.ask("Click Settings",applications=[dict(name="GTK Settings",id="gtk-settings.desktop"),
                                                 dict(name="Qt Settings",id="qt-settings.desktop")])
        self.planner.assert_called_once()
        self.capture.assert_called_once_with(TARGET)

    def test_named_app_resolved_before_any_capture(self):
        zen=TARGET|dict(pid=903,stableId="ff",**{"class":"zen"})
        self.planner.return_value=dict(kind="background",answer="",actions=[
            dict(name="open_app",args=json.dumps(dict(id="zen.desktop")))])
        def switch(*args):
            self.capture.assert_not_called()
            self.focus.return_value=zen
            return zen
        with patch.object(computer,"open_target",side_effect=switch) as opened:
            self.actions=[action("blocked",text="No matching control.")]
            self.ask("Click Save in Zen",applications=[dict(name="Zen",id="zen.desktop")])
            self.assertEqual(opened.call_args.args[:2],("zen.desktop",TARGET))
            self.capture.assert_called_once_with(zen)

    def test_named_app_without_a_resolved_target_cannot_act_on_the_current_window(self):
        with self.assertRaisesRegex(ValueError,"verify the named app"):
            self.ask("Click Save in Zen",applications=[dict(name="Zen",id="zen.desktop")])
        self.capture.assert_not_called()
        self.view.apply.assert_not_called()

    def test_plan_cannot_launch_unrelated_apps_or_change_system_as_window_step(self):
        for name,args in (("open_app",{"id":"other.desktop"}),("volume",{"level":70})):
            self.planner.return_value=dict(kind="background",answer="",actions=[dict(name=name,args=json.dumps(args))])
            with self.assertRaises(ValueError):
                planner.plan("Inspect this toolbar",[],window_control=True)
        self.capture.assert_not_called()

    def test_cancelled_during_capture_never_uploads(self):
        def revoke(target):
            self.grant.return_value=False
            return frame("one")
        self.capture.side_effect=revoke
        self.assertEqual(self.ask("Click Prism")["event"],"error")
        self.transport.assert_not_called()

    def test_focus_loss_and_ambiguous_target_never_act(self):
        self.assertEqual(self.ask("Click Prism",voiceTarget=None)["event"],"error")
        self.capture.assert_not_called()
        def switch(*args,**kwargs):
            self.focus.return_value=dict(TARGET,title="Private")
            return action("click",1,"Prism"),"model"
        self.transport.side_effect=switch
        self.assertEqual(self.ask("Click Prism")["event"],"error")
        self.view.apply.assert_not_called()

    def test_stop_between_model_and_action(self):
        def revoke(*args,**kwargs):
            self.grant.return_value=False
            return action("click",1,"Prism"),"model"
        self.transport.side_effect=revoke
        self.assertEqual(self.ask("Click Prism")["event"],"error")
        self.view.apply.assert_not_called()

    def test_unchanged_window_does_not_prove_success(self):
        self.actions=[action("click",1,"Prism"),action("done",text="Success")]
        self.assertIn("verify",self.ask("Click Prism")["text"])
        self.view.apply.assert_called_once()

    def test_missing_editor_stops_before_input_and_reports_no_private_text(self):
        for unavailable, marker in ((True,"no_accessibility"), (False,"no_editor")):
            self.reply.reset_mock()
            self.view.items = []
            self.snapshot.side_effect = access.NoAccessibleWindow() if unavailable else None
            self.actions = [action("type", -1, "private draft")]
            reply = self.ask("Draft a note", liveRoute="window")
            self.assertEqual(reply["event"], "error")
            progress = [c.kwargs["step"] for c in self.reply.call_args_list
                        if c.kwargs.get("event")=="progress"]
            self.assertIn(marker, progress)
            self.assertNotIn("private draft", str(progress))
            self.assertNotIn("type", progress)
            self.view.apply.assert_not_called()

    def test_empty_and_partial_accessibility_still_allow_visual_navigation(self):
        self.planner.return_value = dict(kind="select",answer="",actions=[])
        for items in ([],[{"id":1,"label":"About","clickable":True}]):
            self.view.items=items
            self.capture.side_effect=[frame("one"),frame("two")]
            self.actions=[action("click_at",text="Blossom",x=718,y=530)]
            with patch.object(pointer,"click") as click:
                reply=self.ask("Click the blue circle")
                self.assertIn("Clicked once",reply["text"])
                self.assertTrue(self.states[-1]["visualNavigation"])
                self.assertTrue(self.states[-1]["selectOnly"])
                click.assert_called_once()
                self.view.check_point.assert_called_with(718,530)
        self.view.apply.assert_not_called()

    def test_move_without_click_rejects_other_inputs(self):
        self.planner.return_value["kind"]="pointer"
        with patch.object(pointer,"move") as move,patch.object(pointer,"click") as click:
            for step in (action("click",1,"Prism"),action("click_at",text="Prism",x=250,y=500),action("key",text="tab")):
                self.actions=[step]
                self.assertEqual(self.ask("Hover over the shape")["event"],"error")
            self.actions=[action("move",text="Prism",x=250,y=500)]
            self.assertIn("Moved",self.ask("Hover over the shape")["text"])
            move.assert_called_once()
            self.view.apply.assert_not_called()
            click.assert_not_called()

    def test_visual_when_no_accessible_window_and_no_duplicate(self):
        self.snapshot.side_effect=access.NoAccessibleWindow()
        self.actions=[action("click_at",text="Prism",x=350,y=244),action("click_at",text="Blue shape",x=351,y=247)]
        self.capture.side_effect=[frame("one"),frame("two")]
        with patch.object(pointer,"click") as click:
            reply=self.ask("Click Prism")
            click.assert_called_once()
            self.assertIn("once",reply["text"])

    def test_visual_cannot_bypass_denied_control(self):
        for error,label in ((ValueError("ambiguous"),"Prism"),(access.NoAccessibleWindow(),"Delete")):
            self.snapshot.side_effect=error
            self.actions=[action("click_at",text=label,x=330,y=500)]
            with patch.object(pointer,"click") as click:
                self.assertEqual(self.ask("Click Prism")["event"],"error")
                click.assert_not_called()

    def test_reject_unknown_actions_ids_and_non_navigation_keys(self):
        for step in (action("shell"),action("click",True),action("click",6),action("key",text="Return")):
            self.actions=[step]
            self.assertEqual(self.ask("Click Prism")["event"],"error")
        self.view.apply.assert_not_called()

    def test_visual_target_must_still_match(self):
        with patch.object(pointer,"frame_sender"),patch.object(pointer,"pixels",side_effect=[1,2]), \
                patch.object(pointer.navigation,"_dispatch") as dispatch:
            with self.assertRaisesRegex(ValueError,"moved"):
                pointer.click("image",500,200,lambda:"new",lambda:True)
            dispatch.assert_not_called()


class FocusedPlayback(unittest.TestCase):
    def setUp(self):
        self.tools = assistant.system_tools
        self.page = "https://archive.test/#film"
        self.state = dict(CanControl=True,CanSeek=True,PlaybackStatus="Playing",Position=5_000_000,
            Metadata={"mpris:trackid":"/film","xesam:url":self.page,"mpris:length":120_000_000})
        self.players = {"org.mpris.MediaPlayer2.a":":1.10"}
        self.sent = []
        bus = Mock()
        bus.call_sync.side_effect = self.call
        variant = Mock(Error=OSError,Variant=lambda fmt,args:args)
        self.enterContext(patch.object(self.tools,"media_bus",return_value=(bus,variant)))
        self.properties = self.enterContext(patch.object(self.tools,"media_properties",return_value=self.state))
        self.enterContext(patch.object(self.tools.time,"sleep"))

    def call(self, owner, path, interface, method, args, *_):
        if method == "SetPosition":
            self.sent.append((owner,*args))
            self.state["Position"] = args[1]
            return
        value = {"ListNames":lambda:list(self.players), "GetNameOwner":lambda:self.players[args[0]],
                 "GetConnectionUnixProcessID":lambda:17}[method]()
        return Mock(unpack=lambda:(value,))

    def test_relative_seek_rechecks_player_and_clamps(self):
        for delta, position in ((23,28),(-19,9),(-12,0),(157,120)):
            reply = self.tools.seek_focused(17,self.page,delta,lambda:True)
            self.assertIn(f"at {position} seconds",reply)
            self.assertEqual(self.sent[-1],(":1.10","/film",position*1_000_000))

    def test_no_dispatch_for_mismatched_or_ambiguous_media(self):
        for pid, page, allowed in ((18,self.page,True),(17,"https://archive.test/#another",True),
                                   (17,self.page,False)):
            with self.assertRaises(ValueError):
                self.tools.seek_focused(pid,page,30,lambda:allowed)
        self.players["org.mpris.MediaPlayer2.b"] = ":1.11"
        with self.assertRaises(ValueError):
            self.tools.seek_focused(17,self.page,30,lambda:True)
        self.assertEqual(self.sent,[])

    def test_track_replacement_and_unverified_position(self):
        changed = self.state | {"Metadata":self.state["Metadata"] | {"mpris:trackid":"/other"}}
        self.properties.side_effect = [self.state,changed]
        with self.assertRaisesRegex(ValueError,"changed"):
            self.tools.seek_focused(17,self.page,23,lambda:True)
        self.assertEqual(self.sent,[])
        self.properties.side_effect = None
        self.properties.return_value = self.state.copy()
        with self.assertRaisesRegex(ValueError,"verify"):
            self.tools.seek_focused(17,self.page,23,lambda:True)
        self.assertEqual(len(self.sent),1)

    def test_ordinary_progress_is_not_evidence_of_a_short_seek(self):
        times = [0,0]+[i/10 for i in range(1,13)]
        self.properties.side_effect = [self.state | {"Position":5_000_000+round(t*1e6)} for t in times]
        with patch.object(self.tools.time,"monotonic",side_effect=times[1:]):
            with self.assertRaisesRegex(ValueError,"verify"):
                self.tools.seek_focused(17,self.page,1,lambda:True)
        self.assertEqual(len(self.sent),1)


if __name__=="__main__":
    unittest.main()
