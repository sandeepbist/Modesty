"""Offline AT-SPI control snapshot and mutation tests."""
import json
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luma import controls


TARGET = {"pid": 42, "address": "0x42", "stableId": "42", "class": "org.example.Notes", "title": "Notes"}
ROLES = SimpleNamespace(**{name: name.lower().replace("_", " ") for name in (
    "FRAME", "WINDOW", "DOCUMENT_WEB", "DIALOG", "ALERT", "FORM", "TERMINAL", "PASSWORD_TEXT", "TOOL_BAR", "PAGE_TAB")})
STATES = SimpleNamespace(**{name: name for name in (
    "SHOWING", "VISIBLE", "DEFUNCT", "ENABLED", "SENSITIVE", "EDITABLE", "FOCUSED",
    "CHECKABLE", "CHECKED", "SELECTABLE", "SELECTED")})
API = SimpleNamespace(CoordType=SimpleNamespace(WINDOW=1), Role=ROLES, StateType=STATES, Text=SimpleNamespace(
    get_character_count=lambda node: len(node.value),
    get_text=lambda node, start, end: node.value[start:None if end == -1 else end],
))
PATHS = count()


def control(name, role="push button", *, value="", attributes=None, actions=("click",), children=()):
    states = {"SHOWING", "VISIBLE", "ENABLED", "SENSITIVE"}
    editable = role in {"entry", "password text"}
    if editable:
        states |= {"EDITABLE", "FOCUSED"}
    node = SimpleNamespace(
        app=SimpleNamespace(bus_name=":1.42"), path=f"/{next(PATHS)}", role=role,
        name=name, value=value, children=list(children), states=states, url="https://example.test/notes",
        attributes=attributes or {}, actions=actions,
    )

    def insert(offset, text, size):
        if offset != len(node.value) or size != len(text.encode("utf-8")):
            return False
        node.value += text
        return True

    node.get_role = node.get_role_name = lambda: node.role
    node.get_name = lambda: node.name
    node.get_attributes = lambda: node.attributes
    node.get_state_set = lambda: SimpleNamespace(contains=node.states.__contains__)
    node.get_interfaces = lambda: ("Text", "EditableText") if editable else ("Action",)
    node.get_child_count = lambda: len(node.children)
    node.get_child_at_index = lambda i: node.children[i] if i < len(node.children) else None
    node.get_document_attribute_value = lambda key: node.url
    node.get_n_actions = lambda: len(node.actions)
    node.get_action_name = lambda i: node.actions[i]
    node.get_action_description = lambda i: "Activate this control"
    node.clear_cache = lambda: None
    node.do_action = Mock(return_value=True)
    node.insert_text = Mock(side_effect=insert)
    node.set_text_contents = Mock(side_effect=AssertionError("Overwrite"))
    return node


class VisibleControls(unittest.TestCase):
    def setUp(self):
        self.frame = control("Notes", "frame")
        self.focus = self.enterContext(patch.object(controls.access, "focused", return_value=TARGET))
        self.enterContext(patch.object(controls.access, "frame", return_value=self.frame))
        self.enterContext(patch.object(controls.access, "api", return_value=API))
        self.allow = lambda: True

    def search_form(self):
        field = control("Keywords", "entry", value="old", attributes={"text-input-type": "search"})
        field.set_text_contents.side_effect = lambda value: setattr(field, "value", value) or True
        button = control("Search")
        form = control("", "landmark", attributes={"xml-roles": "search"}, children=[field, button])
        self.frame.children = [form]
        return form, field, button

    def test_search_replaces_only_a_verified_search_query(self):
        form, field, button = self.search_form()
        unrelated = control("Search")
        self.frame.children.append(unrelated)
        steps = []
        self.assertTrue(controls.search(TARGET, "雨 and snow", self.allow, steps.append))
        self.assertEqual(field.value, "雨 and snow")
        self.assertEqual(steps, ["type", "click"])
        button.do_action.assert_called_once_with(0)
        unrelated.do_action.assert_not_called()

    def test_search_requires_an_unambiguous_pair_before_typing(self):
        form, field, button = self.search_form()
        for other in (control("Search"), control("Filter", "entry", attributes={"xml-roles":"searchbox"})):
            form.children = [field, button, other]
            self.assertFalse(controls.search(TARGET, "rain", self.allow, Mock()))
        form.children = [field, button]
        field.attributes.clear()
        self.assertFalse(controls.search(TARGET, "rain", self.allow, Mock()))
        field.set_text_contents.assert_not_called()
        button.do_action.assert_not_called()

    def test_search_never_combines_unrelated_forms(self):
        _, field, button = self.search_form()
        self.frame.children = [control("", "form", children=[node]) for node in (field,button)]
        self.assertFalse(controls.search(TARGET, "rain", self.allow, Mock()))
        field.set_text_contents.assert_not_called()
        button.do_action.assert_not_called()

    def test_search_stops_on_replacement_cancellation_or_failed_readback(self):
        self.enterContext(patch.object(controls.time, "sleep"))
        for change in ("replace", "cancel", "ignore"):
            form, field, button = self.search_form()
            replacement = control("Search")
            def changed(step):
                if change == "replace":
                    form.children[1] = replacement
                if change == "ignore":
                    field.value = "different"
            allowed = lambda: change != "cancel" or not field.set_text_contents.called
            with self.assertRaises(ValueError):
                controls.search(TARGET, "rain", allowed, changed)
            field.set_text_contents.assert_called_once_with("rain")
            button.do_action.assert_not_called()
            replacement.do_action.assert_not_called()

    def test_novel_duplicate_names_select_only_the_observed_node(self):
        first, second = (control("Amber Facets", "toggle button") for _ in range(2))
        second.states.add("CHECKED")
        self.frame.children = [first, second]
        snapshot = controls.snapshot(TARGET)
        self.assertEqual([item["label"] for item in snapshot.items], ["Amber Facets", "Amber Facets"])
        self.assertEqual([item["checked"] for item in snapshot.items], [False, True])
        self.assertNotEqual(snapshot.items[0]["id"], snapshot.items[1]["id"])
        snapshot.apply("click", snapshot.items[1]["id"], "", self.allow)
        first.do_action.assert_not_called()
        second.do_action.assert_called_once_with(0)
        self.frame.children[1] = control("Amber Facets", "toggle button")
        self.frame.children[1].states.add("CHECKED")
        with self.assertRaises(ValueError):
            snapshot.apply("click", snapshot.items[1]["id"], "", self.allow)
        self.frame.children[1].do_action.assert_not_called()
        second.do_action.assert_called_once()

    def test_unfamiliar_form_changes_during_grouped_input(self):
        from luma import computer
        first, second, spare = [control(label, "entry") for label in ("District", "Trail", "Notes")]
        self.frame.children = [first, second, spare]
        def rearrange(offset, text, size):
            first.value = text
            self.frame.children = [first, spare, second]
            return True
        first.insert_text.side_effect = rearrange
        seen = []
        def plan(state, parts, check):
            check()
            seen.append([s.copy() for s in state["history"]])
            fields = {c["label"]: c["id"] for c in state["controls"]}
            edits = [dict(action="type",control=fields[label],text=value)
                     for label,value in (("Trail","Elm"),("District","D3"))]
            if not state["history"]:
                return dict(action="edit",control=-1,text="",edits=edits[::-1])
            if len(seen)==2:
                self.assertEqual([first.value,second.value,spare.value],["D3","",""])
                self.assertIn("receipt",seen[-1][0])
                self.assertIn("notExecuted",seen[-1][1])
                return edits[0]
            return dict(action="done",control=-1,text="Two fields completed")
        with patch.object(computer.pointer,"position",return_value=(0,0)):
            reply,_ = computer.run("Use Elm and D3",TARGET,self.allow,lambda target:[],plan)
        self.assertEqual(reply,"Two fields completed")
        self.assertEqual((first.value,second.value,spare.value),("D3","Elm",""))
        first.insert_text.assert_called_once()
        second.insert_text.assert_called_once()
        spare.insert_text.assert_not_called()

    def test_field_renumbering_cannot_repeat_an_append(self):
        from luma import computer
        field = control("Zone","entry")
        self.frame.children = [field]
        def insert(offset,text,size):
            field.value += text
            self.frame.children.insert(0,control("Details"))
            return True
        field.insert_text.side_effect = insert
        def plan(state,parts,check):
            node = next(item for item in state["controls"] if item["label"]=="Zone")
            return dict(action="type",control=node["id"],text="South")
        with patch.object(computer.pointer,"position",return_value=(0,0)), self.assertRaisesRegex(ValueError,"repeating"):
            computer.run("Enter South",TARGET,self.allow,lambda target:[],plan)
        field.insert_text.assert_called_once()
        self.assertEqual(field.value,"South")

    def test_native_checkbox_with_no_exposed_action_checks_the_hit_before_click(self):
        from luma import pointer
        toggle = control("Early shade","check box",actions=())
        toggle.states.add("CHECKABLE")
        toggle.get_extents = lambda units: SimpleNamespace(x=25,y=32,width=140,height=32)
        self.frame.children = [toggle]
        self.frame.get_size = lambda: SimpleNamespace(x=900,y=650)
        self.frame.get_accessible_at_point = Mock(return_value=toggle)
        snapshot = controls.snapshot(TARGET)
        self.assertFalse(snapshot.items[0]["checked"])
        def dispatch(size,point,check,validate):
            self.assertEqual((size,point),((900,650),(95,48)))
            validate()
            if check():
                toggle.states.add("CHECKED")
        with patch.object(pointer,"click_control",side_effect=dispatch) as click:
            self.frame.get_accessible_at_point.return_value=control("Save changes")
            with self.assertRaises(ValueError):
                snapshot.apply("check",1,"on",self.allow)
            self.assertNotIn("CHECKED",toggle.states)
            self.frame.get_accessible_at_point.return_value=toggle
            def repurpose(*args):
                toggle.name="Approve order"
                dispatch(*args)
            click.side_effect=repurpose
            with self.assertRaises(controls.StaleControl):
                snapshot.apply("check",1,"on",self.allow)
            self.assertNotIn("CHECKED",toggle.states)
            toggle.name="Early shade"
            click.side_effect=dispatch
            self.assertTrue(snapshot.apply("check",1,"on",self.allow))
            self.assertIn("CHECKED",toggle.states)
            click.reset_mock()
            self.assertTrue(controls.snapshot(TARGET).apply("check",1,"on",self.allow))
            click.assert_not_called()
        toggle.do_action.assert_not_called()

    def test_type_appends_unicode_and_whitespace_without_exposing_content(self):
        named = control("My notes", "entry", value="Résumé  ")
        misnamed = control("Private lines", "entry", value="Private lines")
        self.frame.children = [named, misnamed]
        snapshot = controls.snapshot(TARGET)
        self.assertNotIn("Résumé", json.dumps(snapshot.items, ensure_ascii=False))
        self.assertNotIn("Private lines", json.dumps(snapshot.items))
        self.assertEqual(snapshot.items[0]["label"], "My notes")
        self.assertTrue(snapshot.items[0]["editable"])
        self.assertTrue(snapshot.items[0]["focused"])
        named.value += "more "
        with self.assertRaises(controls.StaleControl):
            snapshot.apply("type", snapshot.items[0]["id"], "雪", self.allow)
        named.insert_text.assert_not_called()
        snapshot = controls.snapshot(TARGET)
        snapshot.apply("type", snapshot.items[0]["id"], "雪", self.allow)
        self.assertEqual(named.value, "Résumé  more 雪")
        named.set_text_contents.assert_not_called()

    def test_message_prompt_is_an_editor_and_send_button_stays_blocked(self):
        field = control("Send a message", "entry", attributes={"id": "reply-box"})
        send = control("Send a message")
        self.frame.children = [control("Send a message", "form", children=[
            field, send, control("Proceed with draft"), control("Send password", "entry")])]
        view = controls.snapshot(TARGET)
        self.assertEqual([i["label"] for i in view.items], ["Send a message"])
        self.assertEqual(view.apply("type", 1, "Hello", self.allow), "Text verified")
        self.assertEqual(field.value, "Hello")
        send.do_action.assert_not_called()
        self.frame.children[0].name = "Password reset"
        self.assertFalse(controls.snapshot(TARGET).items)

    def test_rich_editor_verifies_paragraphs_as_one_field(self):
        lines = [control("", "entry", value="\n")]
        field = control("Draft", "entry", value="\ufffc", children=lines)
        self.frame.children = [field]
        def insert(offset, text, size):
            self.assertEqual(offset, len(field.children))
            field.children[-1].value = field.children[-1].value.removesuffix("\n") + text
            return True
        field.insert_text.side_effect = insert
        for count in (1, 2):
            if count == 2:
                field.children.append(control("", "entry", value="Second"))
                field.value += "\ufffc"
            field.children[-1].role = "paragraph"
            view = controls.snapshot(TARGET)
            self.assertEqual(len(view.items), 1)
            self.assertEqual(view.items[0]["empty"], count == 1)
            self.assertNotIn("Second", str(view.items))
            self.assertEqual(view.apply("type", 1, "猫", self.allow), "Text verified")
        self.assertEqual([line.value for line in field.children], ["猫", "Second猫"])
        view = controls.snapshot(TARGET)
        field.children[1].value = "edited"
        with self.assertRaises(controls.StaleControl):
            view.apply("type", 1, "again", self.allow)
        field.name = "猫 edited"
        self.assertNotIn("edited", str(controls.snapshot(TARGET).items))
        field.children[1].role = "password text"
        self.assertEqual(controls.snapshot(TARGET).items, [])

    def test_focused_field_survives_the_control_limit(self):
        self.frame.children = [control("Item") for _ in range(70)] + [control("Draft", "entry")]
        view = controls.snapshot(TARGET)
        self.assertEqual([i["id"] for i in view.items], list(range(1,65)))
        self.assertEqual(view.items[-1]["label"], "Draft")
        self.assertEqual(view.apply("type", 64, "Hello", self.allow), "Text verified")

    def test_long_pages_keep_unfocused_editors_and_never_drop_the_focused_one(self):
        fields = [control(f"Field {n}", "entry") for n in range(10)]
        for field in fields[:-1]:
            field.states.remove("FOCUSED")
        self.frame.children = [control("Item") for _ in range(70)] + fields
        view = controls.snapshot(TARGET)
        self.assertEqual(len(view.items), 64)
        for index in (0, 1, 9):
            item = next(i for i in view.items if i["label"] == fields[index].name)
            self.assertEqual(view.apply("type", item["id"], "Text", self.allow), "Text verified")
            self.assertEqual(fields[index].value, "Text")

    def test_keyboard_requires_a_bound_editor_and_verifies_readback(self):
        field = control("Draft", "entry")
        field.get_interfaces = lambda: ("Text", "Component")
        field.get_n_selections = lambda: 0
        field.get_caret_offset = lambda: len(field.value)
        self.frame.children = [field]
        def type_keys(argv, **kwargs):
            self.assertEqual(argv, ["wtype", "-"])
            field.value += kwargs["input"].decode()
        with patch("subprocess.run", side_effect=type_keys) as keys:
            view = controls.snapshot(TARGET)
            self.assertEqual(len(view.items), 1)
            self.assertEqual(view.apply("type", 1, "Hello 猫", self.allow), "Text verified")
            self.assertEqual(field.value, "Hello 猫")
            for text in ("yes\n", "tab\tnext", "\x7f"):
                with self.assertRaises(ValueError):
                    controls.snapshot(TARGET).apply("type", 1, text, self.allow)
            field.get_n_selections = lambda: 1
            with self.assertRaises(ValueError):
                controls.snapshot(TARGET).apply("type", 1, "unsafe", self.allow)
            field.get_n_selections = lambda: 0
            field.states.remove("FOCUSED")
            field.grab_focus = Mock(return_value=True)
            with patch.object(controls.time, "sleep"), self.assertRaises(ValueError):
                controls.snapshot(TARGET).apply("type", 1, "unsafe", self.allow)
            keys.assert_called_once()
            field.insert_text.assert_not_called()

    def test_rich_keyboard_uses_the_paragraph_caret_for_long_dictation(self):
        line = control("", "entry", value="\n")
        line.role = "paragraph"
        field = control("Draft", "entry", value="\ufffc", children=[line])
        field.get_interfaces = lambda: ("Text", "Component")
        field.get_n_selections = line.get_n_selections = lambda: 0
        field.get_caret_offset = lambda: 0
        line.get_caret_offset = lambda: len(line.value.rstrip("\n"))
        self.frame.children = [field]
        def deliver(argv, **kwargs):
            line.value = line.value.rstrip("\n") + kwargs["input"].decode()
        with patch("subprocess.run", side_effect=deliver) as keys:
            text = "A long draft, 猫 " * 8
            self.assertEqual(controls.snapshot(TARGET).apply("type", 1, text, self.allow), "Text verified")
            self.assertEqual(line.value, text)
            keys.reset_mock()
            line.get_caret_offset = lambda: 2
            with self.assertRaises(ValueError):
                controls.snapshot(TARGET).apply("type", 1, "wrong spot", self.allow)
            keys.assert_not_called()

    def test_keyboard_stops_on_takeover_or_partial_delivery(self):
        field = control("Draft", "entry")
        field.get_interfaces = lambda: ("Text", "Component")
        field.get_n_selections = lambda: 0
        field.get_caret_offset = lambda: len(field.value)
        parent = control("New note", "form", children=[field])
        self.frame.children = [parent]
        for reason in ("stop", "switch", "partial", "repurposed", "protected", "protected_last"):
            with self.subTest(reason=reason):
                parent.attributes.clear()
                field.value = ""
                field.name = "Draft"
                self.focus.return_value = TARGET
                view = controls.snapshot(TARGET)
                def deliver(argv, **kwargs):
                    field.value = kwargs["input"].decode()
                    if reason == "switch":
                        self.focus.return_value = TARGET | {"stableId": "other"}
                    if reason == "partial":
                        field.value = field.value[:-1]
                    if reason == "repurposed":
                        field.name = "Password"
                    if reason.startswith("protected"):
                        parent.attributes["protected"] = "true"
                def guard():
                    return (reason != "stop" or not field.value) and self.focus() == TARGET
                with patch("subprocess.run", side_effect=deliver) as keys, patch.object(controls.time, "sleep"):
                    with self.assertRaises(ValueError):
                        view.apply("type", 1, "abcdef" * (1 if reason=="protected_last" else 35), guard)
                    keys.assert_called_once()
                    self.assertLess(len(field.value), 210)

    def test_same_size_change_and_ignored_input_never_verify(self):
        field = control("Tag","entry",value="ink")
        self.frame.children=[field]
        original=controls.snapshot(TARGET)
        field.value="red"
        latest=controls.snapshot(TARGET)
        self.assertFalse(original.same_control(latest,1))
        with self.assertRaises(controls.StaleControl):
            original.apply("type",1,"s",self.allow)
        field.insert_text.side_effect=lambda *_:True
        with patch.object(controls.time,"sleep"), self.assertRaisesRegex(ValueError,"did not confirm"):
            latest.apply("type",1,"s",self.allow)
        field.insert_text.assert_called_once()

    def test_toggle_receipt_requires_observed_state(self):
        button=control("Show markers","check box")
        self.frame.children=[button]
        with patch.object(controls.time,"sleep"), self.assertRaisesRegex(ValueError,"did not confirm"):
            controls.snapshot(TARGET).apply("check",1,"on",self.allow)
        button.do_action.assert_called_once()
        button.do_action.side_effect=lambda _:button.states.add("CHECKED") or True
        self.assertEqual(controls.snapshot(TARGET).apply("check",1,"on",self.allow),"Checked")

    def test_permission_focus_enabled_and_name_are_rechecked(self):
        button = control("Amber Facets")
        self.frame.children = [button]
        snapshot = controls.snapshot(TARGET)
        identifier = snapshot.items[0]["id"]
        with self.assertRaises(ValueError):
            snapshot.apply("click", identifier, "", lambda: False)
        self.focus.return_value = TARGET | {"address": "0x99"}
        with self.assertRaises(ValueError):
            snapshot.apply("click", identifier, "", self.allow)
        self.focus.return_value = TARGET
        with self.assertRaises(ValueError):
            snapshot.apply("click", identifier, "", Mock(side_effect=[True, ValueError("Revoked")]))
        for attr, replacement in (("states", button.states - {"ENABLED"}),
                                  ("states", button.states - {"SHOWING"}), ("name", "Different name"),
                                  ("actions", ("delete",))):
            with self.subTest(attr=attr, replacement=replacement), patch.object(button, attr, replacement):
                with self.assertRaises(ValueError):
                    snapshot.apply("click", identifier, "", self.allow)
        button.do_action.assert_not_called()

    def test_gtk_sensitivity_and_unlabelled_entry(self):
        button = control("Filter",attributes={"toolkit":"GTK"})
        field = control("", "entry",attributes={"toolkit":"GTK","placeholder-text":"Location"})
        disabled = control("Disabled",attributes={"toolkit":"GTK"})
        disabled.states.remove("SENSITIVE")
        self.frame.children = [button,field,disabled]
        for item in self.frame.children:
            item.states.remove("ENABLED")
        snapshot = controls.snapshot(TARGET)
        self.assertEqual([i["label"] for i in snapshot.items],["Filter","Location"])
        button.states.remove("SENSITIVE")
        with self.assertRaises(controls.StaleControl):
            snapshot.apply("click",snapshot.items[0]["id"],"",self.allow)
        button.do_action.assert_not_called()

    def test_denied_controls_and_protected_subtrees_are_omitted(self):
        dangerous = [control(name) for name in (
            "Send message", "Pay now", "Delete draft", "Run script", "Continue")]
        dangerous.append(control("Code editor", "entry", value="contents"))
        dangerous.extend([control("Password value", "password text", value="Password value"),
                          control("Retype text", "entry", attributes={"autocomplete": "one-time-code"}),
                          control("Do task", actions=("delete",)),
                          control("Review option", attributes={"type": "submit"}),
                          control("Open workspace", "terminal", children=[control("Inside terminal")]),
                          control("Private panel", "panel", children=[control("Protected child")],
                                  attributes={"protected": "true"})])
        disguised = control("Amber option")
        disguised.get_action_description = lambda i: "Send message"
        self.frame.children = [*dangerous, disguised, control("Mosaic preview")]
        snapshot = controls.snapshot(TARGET)
        self.assertEqual([item["label"] for item in snapshot.items], ["Mosaic preview"])
        with self.assertRaises(ValueError):
            snapshot.apply("click", 2, "", self.allow)
        with self.assertRaises(ValueError):
            snapshot.apply("type", snapshot.items[0]["id"], "hello", self.allow)
        for item in dangerous:
            item.do_action.assert_not_called()
            item.insert_text.assert_not_called()
        terminal = TARGET | {"class": "com.mitchellh.ghostty"}
        self.focus.return_value = terminal
        with self.assertRaises(ValueError):
            controls.snapshot(terminal)

    def test_visual_navigation_checks_ancestors_and_document(self):
        label = control("Opal", "label")
        label.get_parent = lambda: self.frame
        self.frame.get_size = lambda: SimpleNamespace(x=800, y=600)
        self.frame.get_accessible_at_point = Mock(return_value=label)
        snapshot = controls.snapshot(TARGET)
        snapshot.check_point(250,500)
        self.frame.get_accessible_at_point.assert_called_with(200,300,API.CoordType.WINDOW)
        for parent in (control("Send"), control("API key","label"), control("Other page","document web"), None):
            if parent:
                parent.get_parent = lambda: self.frame
            label.get_parent = lambda: parent
            with self.assertRaises(ValueError):
                snapshot.check_point(250,500)

    def test_browser_blank_toolbar_entry_and_page_are_separate(self):
        from luma import destinations
        target = TARGET | {"class":"firefox"}
        self.focus.return_value = target
        entry = control("Search","entry")
        toolbar = control("Navigation","tool bar",children=[entry])
        entry.get_parent = lambda: toolbar
        toolbar.get_parent = lambda: self.frame
        page = control("Page","document web",children=[control("Button")])
        self.frame.children = [page,toolbar]
        self.assertIs(destinations.tab_state(target)[1],entry)
        snapshot = controls.snapshot(target)
        self.assertEqual([i["label"] for i in snapshot.items],["Search"])
        snapshot.apply("type",1,"winter",self.allow)
        self.assertEqual(entry.value,"winter")
        self.assertIsNone(destinations.tab_state(target)[1])
        with self.assertRaises(ValueError):
            snapshot.apply("type",1,"more",self.allow)
        entry.value = ""
        entry.states.remove("FOCUSED")
        self.assertIsNone(destinations.tab_state(target)[1])
        entry.states.add("FOCUSED")
        for role in ("form","document web","dialog"):
            toolbar.role = role
            self.assertIsNone(destinations.tab_state(target)[1])

    def test_web_scope_and_stale_document(self):
        inside = control("Page options")
        doc = control("Page", "document web", children=[inside])
        nested = control("Embedded", "document web", children=[control("Embedded option")])
        doc.children.append(nested)
        hidden = control("Other", "document web", children=[control("Hidden option")])
        hidden.states.remove("SHOWING")
        self.frame.children = [control("Browser controls"), doc, hidden]
        snapshot = controls.snapshot(TARGET)
        self.assertEqual([item["label"] for item in snapshot.items], ["Page options"])
        snapshot.apply("click", snapshot.items[0]["id"], "", self.allow)
        with patch.object(doc, "url", "https://example.test/elsewhere"):
            with self.assertRaises(ValueError):
                snapshot.apply("click", snapshot.items[0]["id"], "", self.allow)
        hidden.states.add("SHOWING")
        with self.assertRaises(ValueError):
            controls.snapshot(TARGET)
        with self.assertRaises(ValueError):
            snapshot.apply("click", snapshot.items[0]["id"], "", self.allow)
        inside.do_action.assert_called_once()

    def test_route_is_rechecked_after_permission_callback(self):
        first, replacement = control("Amber Facets"), control("Amber Facets")
        self.frame.children = [first]
        snapshot = controls.snapshot(TARGET)

        def replace():
            self.frame.children = [replacement]
            return True

        checks = iter((self.allow, replace))
        with self.assertRaises(ValueError):
            snapshot.apply("click", snapshot.items[0]["id"], "", lambda: next(checks)())
        first.do_action.assert_not_called()
        replacement.do_action.assert_not_called()

    def test_dense_document_limits_work_and_retains_observed_controls(self):
        first = control("Mosaic preview")
        other = control("", "paragraph")
        doc = control("Dense page", "document web")
        doc.get_child_count = lambda: 100_000
        doc.get_child_at_index = Mock(side_effect=lambda index: first if index == 0 else other)
        self.frame.children = [doc]
        snapshot = controls.snapshot(TARGET)
        self.assertEqual([item["label"] for item in snapshot.items], ["Mosaic preview"])
        self.assertLess(doc.get_child_at_index.call_count, 2000)
        snapshot.apply("click", snapshot.items[0]["id"], "", self.allow)
        first.do_action.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
