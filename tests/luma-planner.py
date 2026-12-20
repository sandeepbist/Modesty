import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luma import planner


BROWSER = "org.fixture.Sail.desktop"
MANAGER = "org.fixture.Drawer.desktop"
DESTINATIONS = dict(browsers={BROWSER: "Sail Browser"}, managers={MANAGER: "Drawer Files"},
                    places=["home", "downloads"])
APPS = [{"id": BROWSER, "name": "Sail Browser"}, {"id": MANAGER, "name": "Drawer Files"}]


def operation(name, **args):
    return dict(name=name, args=json.dumps(args))


class Planner(unittest.TestCase):
    def setUp(self):
        self.provider = self.enterContext(patch.object(planner, "request"))

    def ask(self, query, kind, *actions, **options):
        self.provider.return_value = dict(kind=kind, answer="", actions=list(actions))
        return planner.plan(query, APPS, **(dict(window_control=True, destinations=DESTINATIONS) | options))

    def test_shortcut_eligibility_requires_a_standalone_plan_without_implicit_players(self):
        for standalone,commands,eligible in (
                (True,[operation("workspace_switch",workspace=4)],True),
                (False,[operation("workspace_switch",workspace=4)],False),
                (True,[operation("media_pause")],False),
                (True,[operation("media_play"),operation("workspace_switch",workspace=4)],False)):
            self.provider.return_value = dict(kind="desktop",answer="",actions=commands,standalone=standalone)
            _,_,actions = planner.plan("My request",APPS,window_control=True)
            self.assertTrue(all(a.get("standalone",False)==eligible for a in actions))

    def test_navigates_to_spoken_websites_and_places(self):
        cases = [
            ("Open Python's website in a new tab in Sail", "web", BROWSER, "HTTPS://PYTHON.ORG", "https://python.org"),
            ("Go to python dot org slash docs", "web", "", "https://python.org/docs", "https://python.org/docs"),
            ("Open python.org/slash/Docs.", "web", "", "https://python.org/slash/Docs", "https://python.org/slash/Docs"),
            ("Show Downloads in Drawer Files", "folder", MANAGER, "downloads", "downloads"),
            ("Open the file manager", "folder", "", "home", "home"),
        ]
        for query, location, identifier, value, expected in cases:
            with self.subTest(query=query):
                action = operation("open_location", kind=location, id=identifier, value=value)
                self.assertEqual(self.ask(query, "destination", action), (
                    "destination", "", [dict(name="open_location", args=dict(kind=location, id=identifier,
                                                                           value=expected))]))

    def test_focused_operations_require_a_bound_window_and_valid_arguments(self):
        for query, name, args in (("Look up falling stars", "search", {"text":"falling stars"}),
                                  ("Jump back half a minute", "seek", {"seconds":-30})):
            action = operation(name, **args)
            result = self.ask(query, "focused", action, focused_app="Sail")
            self.assertEqual(result[2], [dict(name=name,args=args)])
            for opts in ({}, {"window_control":False,"focused_app":"Sail"}):
                with self.assertRaises(ValueError):
                    self.ask(query, "focused", action, **opts)
        for action in (operation("search",text="invented"),operation("search",text=""),operation("search",text="fall"),
                       operation("seek",seconds=True),operation("seek",seconds=0),
                       operation("seek",seconds=5,id="elsewhere"),operation("open_app",id=BROWSER)):
            with self.assertRaises(ValueError):
                self.ask("Find falling stars", "focused", action, focused_app="Sail")

    def test_selection_requires_focus_and_does_not_launch(self):
        self.assertEqual(self.ask("Pick the second sample", "select", focused_app="Draw"), ("select","",[]))
        with self.assertRaises(ValueError):
            self.ask("Pick the second sample", "select")
        with self.assertRaises(ValueError):
            self.ask("Pick the second sample", "select", operation("open_app",id=BROWSER), focused_app="Draw")

    def test_navigation_capabilities_match_the_current_view(self):
        op=operation("navigate",key="next_tab")
        result=self.ask("Advance a tab","focused",op,focused_app="firefox")
        self.assertEqual(result[2],[dict(name="navigate",args={"key":"next_tab"})])
        for options in ({},{"focused_app":"editor"},{"focused_app":"firefox","after_navigation":True}):
            with self.assertRaises(ValueError):
                self.ask("Advance a tab","focused",op,**options)
        with self.assertRaises(ValueError):
            self.ask("Advance a tab?","focused",op,focused_app="firefox")

    def test_new_tab_accepts_only_blank_or_spoken_text(self):
        query = "Open a new tab and type Blue  Café."
        for text, identifier, value, expected in [
            ("Open a blank tab", "", "", ""),
            (query, "", "blue  CAFÉ", "Blue  Café"),
            ("In Sail, open a new tab and type SAIL", BROWSER, "SAIL", "SAIL"),
        ]:
            with self.subTest(text=text):
                action = operation("open_location", kind="tab", id=identifier, value=value)
                self.assertEqual(self.ask(text, "destination", action), (
                    "destination", "", [dict(name="open_location", args=dict(kind="tab", id=identifier,
                                                                           value=expected))]))
        for value in ("Blue Café", "text from another request", "x\ny"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ask(query + " x\ny", "destination", operation("open_location", kind="tab", id="", value=value))

    def test_spoken_domain_cannot_be_substituted(self):
        for domain in ("wikipedia.org", "wikipedia dot org", "www.wikipedia.org"):
            with self.subTest(domain=domain), self.assertRaisesRegex(ValueError, "differs"):
                self.ask("Take me to " + domain, "destination",
                         operation("open_location", kind="web", id="", value="https://python.org/"))

    def test_rejects_unsafe_or_unspoken_urls(self):
        for value in (
            "http://python.org", "https://localhost", "https://api.localhost", "https://portal.internal",
            "https://share.local", "https://127.0.0.1", "https://2130706433", "https://[::1]",
            "https://python.org:443", "https://someone@python.org", "https://python.org\\@other.org",
            "https://python.org\n", "https://python.org//docs", "https://python.org/../docs",
            "https://python.org/%2fdocs", "https://python.org?query=yes", "https://python.org/#docs",
            "https://python.org/docs",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ask("Open python.org", "destination", operation("open_location", kind="web", id="", value=value))
        for query in ("Open python.org/start/docs", "Open python.org/docs?query=yes"):
            with self.subTest(query=query), self.assertRaises(ValueError):
                self.ask(query, "destination", operation("open_location", kind="web", id="",
                                                        value="https://python.org/docs"))

    def test_unspoken_sole_handler_is_the_default_without_a_model_override(self):
        for query,kind,handler,value in (
            ("Open Wikipedia.", "web", BROWSER, "https://wikipedia.org"),
            ("Open Downloads", "folder", MANAGER, "downloads"),
            ("Open a new tab", "tab", BROWSER, ""),
        ):
            with self.subTest(kind=kind):
                action = operation("open_location", kind=kind, id=handler, value=value)
                result = self.ask(query, "destination", action)
                self.assertEqual(result[2][0]["args"], dict(kind=kind, id="", value=value))
                role = "managers" if kind == "folder" else "browsers"
                multiple = DESTINATIONS | {role: DESTINATIONS[role] | {"second.desktop": "Second"}}
                with self.assertRaisesRegex(ValueError, "Name the destination app"):
                    self.ask(query, "destination", action, destinations=multiple)
                with self.assertRaises(ValueError):
                    self.ask(query+" in Second", "destination", action, destinations=multiple)

    def test_rejects_wrong_role_place_and_action_shapes(self):
        folder = dict(kind="folder", id=MANAGER, value="downloads")
        valid = operation("open_location", **folder)
        invalid = [
            (),
            (valid, valid),
            (operation("open_app", id=MANAGER),),
            (operation("open_location", **(folder | {"id": BROWSER})),),
            (operation("open_location", **(folder | {"id": "Drawer Files"})),),
            (operation("open_location", **(folder | {"value": "/home/user/downloads"})),),
            (operation("open_location", **(folder | {"value": False})),),
            (operation("open_location", **folder, submit=True),),
        ]
        for actions in invalid:
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                self.ask("Open Downloads in Drawer Files", "destination", *actions)
        with self.assertRaises(ValueError):
            self.ask("Open Downloads in Drawer Files", "desktop", valid)

    def test_capabilities_are_isolated_per_request(self):
        self.ask("Open a blank tab", "answer")
        prompt, schema = self.provider.call_args.args
        self.assertEqual(json.loads(prompt.rsplit("\n", 1)[-1])["destinations"], DESTINATIONS)
        self.assertIn("destination", schema["properties"]["kind"]["enum"])
        for grant, destinations in ((False, DESTINATIONS), (True, None), (True, {})):
            with self.subTest(grant=grant, destinations=destinations):
                action = operation("open_location", kind="tab", id="", value="")
                with self.assertRaises(ValueError):
                    self.ask("Open a blank tab", "destination", action, window_control=grant, destinations=destinations)
                prompt, schema = self.provider.call_args.args
                self.assertNotIn("destinations", json.loads(prompt.rsplit("\n", 1)[-1]))
                self.assertNotIn("destination", schema["properties"]["kind"]["enum"])
                self.assertNotIn("open_location", schema["properties"]["actions"]["items"]["properties"]["name"]["enum"])
                self.assertEqual("pointer" in schema["properties"]["kind"]["enum"], grant)

    def test_pointer_has_the_same_target_rules_as_guide(self):
        query = "Point at the reload button in Sail Browser"
        launch = operation("open_app", id=BROWSER)
        kind, _, actions = self.ask(query, "pointer", launch, destinations=None)
        self.assertEqual(kind, "pointer")
        self.assertEqual(actions[0]["args"], {"id": BROWSER})
        self.assertEqual(self.ask("Hover over reload", "pointer"), ("pointer", "", []))
        self.assertEqual(self.ask("Click reload", "background"), ("background", "", []))
        for actions in [(launch, launch), (operation("open_app", id=MANAGER),),
                        (operation("workspace_switch", workspace=2),)]:
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                self.ask(query, "pointer", *actions)
        with self.assertRaises(ValueError):
            self.ask(query, "pointer", launch, window_control=False)
        with self.assertRaises(ValueError):
            self.ask("Point at Sail", "pointer", aliases={BROWSER: "Sail"})


if __name__ == "__main__":
    unittest.main()
