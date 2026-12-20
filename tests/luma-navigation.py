"""Offline checks for Luma's local navigation commands."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luma import navigation


BROWSER = {
    "address": "0x1a", "stableId": "a7", "pid": 432, "class": "zen",
    "mapped": True, "visible": True, "hidden": False,
}


class Navigation(unittest.TestCase):
    def setUp(self):
        self.active = dict(BROWSER)
        self.clients = [dict(BROWSER)]
        self.reply = "accepted"
        self.hypr = self.enterContext(patch.object(navigation.layout, "hypr", side_effect=self.ipc))
        self.guard = Mock(return_value=True)

    def ipc(self, *args):
        if args == ("-j", "activewindow"):
            return json.dumps(self.active)
        if args == ("-j", "clients"):
            return json.dumps(self.clients)
        self.assertEqual(args[0], "repl")
        self.guard.assert_called_once_with()
        return self.reply

    def test_model_navigation_keeps_browser_keys_out_of_other_apps(self):
        navigation.press("back",self.guard)
        self.assertIn('mods="ALT", key="Left"',self.hypr.call_args.args[1])
        self.active["class"] = self.clients[0]["class"] = "org.example.Draw"
        self.assertNotIn("back",navigation.available_keys(self.active["class"]))
        with self.assertRaises(navigation.BrowserRequired):
            navigation.press("back",self.guard)
        self.guard.reset_mock()
        navigation.press("maximize",self.guard)
        self.assertIn("window.fullscreen ~= 1",self.hypr.call_args.args[1])

    def test_fixed_browser_dispatch(self):
        commands = {
            "Please, scroll down on this page.": ("", "Down"),
            "scroll up, please!": ("", "Up"),
            "go down one page": ("", "Page_Down"),
            "page up": ("", "Page_Up"),
            "go to the top of the page": ("CTRL", "Home"),
            "scroll to the bottom": ("CTRL", "End"),
            "switch to the next tab": ("CTRL", "Page_Down"),
            "previous tab": ("CTRL", "Page_Up"),
            "open a new tab": ("CTRL", "t"),
            "go back": ("ALT", "Left"),
            "go forward": ("ALT", "Right"),
            "refresh this page": ("", "F5"),
        }
        self.clients.append(dict(BROWSER, address="0x2b", stableId="b8"))
        for query, (mods, key) in commands.items():
            with self.subTest(query=query):
                self.hypr.reset_mock()
                self.guard.reset_mock()
                receipt = navigation.run(query, self.guard)
                self.assertIn("accepted", receipt)
                self.assertIn(key.replace("_", " "), receipt)
                self.assertEqual(self.hypr.call_count, 3)
                code = self.hypr.call_args.args[1]
                for clause in ('window.address ~= "0x1a"', 'window.stable_id ~= "a7"',
                               'window.class:lower() ~= "zen"', 'stableid:a7',
                               'target.address ~= window.address'):
                    self.assertLess(code.index(clause), code.index("hl.dispatch"))
                self.assertIn(f'hl.dsp.send_shortcut({{window=selector, mods="{mods}", key="{key}"}})', code)

    def test_window_modes_require_observed_state(self):
        self.active["class"] = self.clients[0]["class"] = "org.example.Editor"
        for query, state, receipt in (
            ("maximise the active window", 1, "Window is maximized."),
            ("make this window full screen", 2, "Window is fullscreen."),
            ("restore the window", 0, "Window is in its normal mode."),
        ):
            with self.subTest(query=query):
                self.guard.reset_mock()
                self.assertEqual(navigation.run(query, self.guard), receipt)
                code = self.hypr.call_args.args[1]
                self.assertIn(f'window=selector, action="set", internal={state}, client={state}', code)
                self.assertIn(f'window.fullscreen ~= {state} or window.fullscreen_client ~= {state}', code)
        self.guard.reset_mock()
        self.reply = "unverified"
        with self.assertRaisesRegex(ValueError, "verify the requested window state"):
            navigation.run("restore this window", self.guard)

    def test_rejects_non_commands_without_ipc(self):
        for query in (
            "What happens if I scroll down?", "Scroll down?",
            "don't scroll down", "please do not open a new tab",
            "scroll down if you can", '"scroll down"', "scroll down and go back",
            "scroll down, cancel that", "cancel", "close the tab",
            "type hello", "press Ctrl+T", "open Firefox", "restore Firefox",
        ):
            with self.subTest(query=query):
                self.assertIsNone(navigation.run(query, self.guard))
        self.hypr.assert_not_called()
        self.guard.assert_not_called()

    def test_refuses_invalid_or_changed_target_before_dispatch(self):
        for active, clients, reason in (
            ({}, [], "visible window"),
            (BROWSER | {"stableId": 'a7"; injected()'}, [BROWSER], "identify"),
            (BROWSER, [BROWSER | {"stableId": "b8"}], "window changed"),
            (BROWSER, [BROWSER, BROWSER | {"address": "0x2b"}], "uniquely"),
            (BROWSER | {"class": "firefox-impostor"},
             [BROWSER | {"class": "firefox-impostor"}], "supported browser"),
        ):
            with self.subTest(reason=reason):
                self.active, self.clients = active, clients
                self.hypr.reset_mock()
                with self.assertRaisesRegex(ValueError, reason):
                    navigation.run("scroll down", self.guard)
                self.assertTrue(all(call.args[0] == "-j" for call in self.hypr.call_args_list))
        self.guard.assert_not_called()

    def test_guard_cancels_at_dispatch_boundary(self):
        def cancelled():
            self.assertEqual(self.hypr.call_count, 2)
            return False

        self.guard.side_effect = cancelled
        self.assertEqual(navigation.run("go back", self.guard), "Navigation cancelled.")
        self.guard.assert_called_once_with()
        self.assertEqual(self.hypr.call_count, 2)

    def test_final_focus_check_and_dispatch_errors_never_return_success(self):
        for reply, reason in (("changed", "window changed"), ("refused", "did not confirm"), ("ok", "did not confirm")):
            with self.subTest(reply=reply):
                self.guard.reset_mock()
                self.reply = reply
                with self.assertRaisesRegex(ValueError, reason):
                    navigation.run("go back", self.guard)


if __name__ == "__main__":
    unittest.main()
