"""Offline checks for Luma's current-window requests."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luma import freefall


MODEL = "gemini-3.5-flash-lite"
TARGET = {"class": "Browser", "title": "Project settings", "address": "0x12", "pid": 42, "stableId": "1"}


class WindowRequests(unittest.TestCase):
    def test_requests_require_review_and_show_exact_task(self):
        requests = {
            "Click Save": "background",
            "click the blue button": "background",
            "Could you please click the Export button in this window?": "background",
            "Scroll down on this page, please.": "background",
            "Scroll down on this page, please?": "background",
            "type hello into the search box": "background",
            'Please type "Hello, world!" into the search box.': "background",
            'Type "Sign in" into the search box.': "background",
            "guide me through this app": "guide",
            "Please, could you guide me through this page?": "guide",
            "where is the export button on this screen": "guide",
            "Find the export button on this screen.": "guide",
            "Show me how to export as PDF in this window.": "guide",
            "Can you show me where the Export button is on this page?": "guide",
        }
        with patch.object(freefall, "BINARY", Path(__file__)), \
                patch.object(freefall, "active_window", return_value=TARGET) as active:
            for task, mode in requests.items():
                with self.subTest(task=task):
                    self.assertTrue(freefall.matches(task))
                    action = freefall.proposal(task, MODEL)
                    self.assertEqual(action["op"], "freefall")
                    self.assertEqual(action["mode"], mode)
                    self.assertIs(action["review"], True)
                    self.assertEqual(action["target"], TARGET)
                    self.assertEqual(action["task"], task)
                    self.assertEqual(action["model"], MODEL)
                    for text in (TARGET["class"], TARGET["title"], task, "Google Gemini", MODEL):
                        self.assertIn(text, action["label"])
                    verb = "Guide only" if mode == "guide" else "Allow background actions"
                    self.assertIn(verb, action["label"])
                    self.assertNotIn("freefall", action["label"].lower())
            self.assertEqual(active.call_count, len(requests))

    def test_unrelated_or_ambiguous_requests_have_no_window_effects(self):
        with patch.object(freefall, "BINARY", Path(__file__)), \
                patch.object(freefall, "active_window", side_effect=AssertionError("Window lookup")):
            for request in (
                "What happens when I click the blue button?", "Click the blue button?",
                "Where is the export button in Blender?", "How do I export in this window?",
                "open Firefox", "set volume to 40", "pause the music", "switch to workspace 2",
                "please don't click the blue button", "scroll down if there is more on this page",
                "Could you click the blue button if I asked you to?", "do not scroll down",
                "Click the blue button without touching the green button",
                "Click the blue button and turn off the power button",
                "type hello", "type hello into the terminal", "type hello into the search box and press Enter",
                "Type hello into the search box and change something in the address field",
                "run ls in this window", "show me how to run a shell command in this window",
                "Show me how to run ls in this window", "Freefall do run ls",
                '"click the blue button"', "`scroll down`", "What does 'scroll down' mean?",
                "stop window control", "Freefall stop", "Freefall do not click the blue button",
            ):
                with self.subTest(request=request):
                    self.assertFalse(freefall.matches(request))
                    self.assertIsNone(freefall.proposal(request, MODEL))

    def test_explicit_prefix_still_works(self):
        with patch.object(freefall, "BINARY", Path(__file__)), \
                patch.object(freefall, "active_window", return_value=TARGET):
            for request, mode in (("Freefall find the first field", "guide"),
                                  ("Freefall guide: find the first field", "guide"),
                                  ("Free fall do find the first field", "background"),
                                  ("Freefall background, find the first field", "background")):
                with self.subTest(request=request):
                    self.assertTrue(freefall.matches(request))
                    action = freefall.proposal(request, MODEL)
                    self.assertEqual(action["mode"], mode)
                    self.assertEqual(action["task"], "find the first field")
                    self.assertIs(action["review"], True)
            self.assertTrue(freefall.matches("Freefall guide"))
            self.assertIn("task", freefall.proposal("Freefall guide", MODEL)["message"])

    def test_multiple_windows_sharing_a_process_are_refused(self):
        clients = [dict(TARGET, mapped=True), dict(TARGET, mapped=True, address="0x99")]
        with patch.object(freefall, "active_window", return_value=TARGET), \
                patch.object(freefall.subprocess, "check_output", return_value=json.dumps(clients)):
            with self.assertRaisesRegex(ValueError, "one visible window"):
                freefall.check_target(TARGET)

    def test_missing_installation_does_not_inspect_window(self):
        with patch.object(freefall, "BINARY", Path(__file__).with_name("missing.AppImage")), \
                patch.object(freefall, "active_window", side_effect=AssertionError("Window lookup")):
            self.assertIn("Voice settings", freefall.proposal("Click the blue button", MODEL)["message"])

    def test_execution_refuses_missing_key_and_changed_window(self):
        windows = [TARGET, TARGET | {"address": "0x99"}, TARGET | {"title": "Another page"}]
        with patch.object(freefall, "BINARY", Path(__file__)), \
                patch.object(freefall, "verified", return_value=True), \
                patch.object(freefall.subprocess, "check_output", side_effect=map(json.dumps, windows)), \
                patch.object(freefall.socket, "socket", side_effect=AssertionError("Session socket")):
            action = freefall.proposal("click the blue button", MODEL)
            self.assertEqual(action["target"], TARGET)
            with self.assertRaisesRegex(ValueError, "Google Gemini key"):
                freefall.run(action, "")
            for window in windows[1:]:
                with self.subTest(window=window), self.assertRaisesRegex(ValueError, "window changed"):
                    freefall.run(action, "fixture")


if __name__ == "__main__":
    unittest.main()
