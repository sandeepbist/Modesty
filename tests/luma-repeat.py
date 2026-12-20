#!/usr/bin/env python3
"""Exercise the system tool loop with scripted answers and no desktop or network."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("assistant", ROOT / "scripts/luma-assistant.py")
assistant = importlib.util.module_from_spec(spec)
with patch.object(Path, "home", return_value=Path("/nonexistent/modesty-test-home")):
    spec.loader.exec_module(assistant)

NOTES = dict(name="notes_list", purpose="Find the note")
READ = dict(name="notes_read", purpose="Read the note", id="note-a")
WRITE = dict(name="desktop_action", purpose="Update the note", action_name="note_update",
             action_args='{"id":"note-a","expectedRevision":1,"body":"updated"}')


class RepeatReads(unittest.TestCase):
    def ask(self, *batches, outcomes=(), access="review", ledger=None, state=None):
        def transport(_system, _contents, _schema, model, _key, _purpose, _chunk, on_request):
            on_request()
            batch = next(replies, ())
            return dict(answer="Finished." if not batch else "", system_tools=list(batch)), model

        replies = iter(batches)
        results = iter(outcomes)
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with patch.multiple(assistant, MEMORY=folder / "memory", ANSWER_CACHE=folder / "cache",
                                COOLDOWN=folder / "cooldown"), \
                    patch.object(assistant, "secret", return_value="fixture-key"), \
                    patch.object(assistant, "urlopen", side_effect=AssertionError("Network request")), \
                    patch.object(assistant, "answer_transport", side_effect=transport), \
                    patch.object(assistant, "emit") as emit, \
                    patch.object(assistant.system_tools, "STATE", folder / "system"), \
                    patch.object(assistant.system_tools, "ipc", return_value={"access": access}), \
                    patch.object(assistant.system_tools, "execute",
                                 side_effect=lambda *_args, **_kwargs: next(results, {"ok": True})) as execute:
                assistant.converse(dict(query="Find the relevant item", intent="local", useJev=False,
                                        localFiles=False, web=False, accessMode=access, _systemRun=state), ledger)
                answer = emit.call_args.kwargs
                if answer.get("event") == "answer" and answer.get("execution"):
                    token = next((event.kwargs["token"] for event in emit.call_args_list
                                  if event.kwargs["event"] == "task"), state)
                    with self.assertRaisesRegex(ValueError, "Task already finished"):
                        with assistant.system_tools.continue_run(token):
                            pass
                return answer, [call.args[0] for call in execute.call_args_list]

    def assertClarification(self, answer, requests):
        self.assertEqual(answer["event"], "answer")
        self.assertEqual(answer["requests"], requests)
        self.assertIn("clarify", answer["text"].lower())
        self.assertEqual(answer["actions"], [])

    def test_notes_list_stops_after_intervening_read(self):
        answer, calls = self.ask([NOTES], [READ], [dict(NOTES, purpose="Find again", query=" ", status="active")])
        self.assertEqual([call["name"] for call in calls], ["notes_list", "notes_read"])
        self.assertClarification(answer, 3)

    def test_duplicate_and_new_note_in_same_batch(self):
        other = dict(READ, id="note-b")
        repeat = dict(READ, purpose="Read it again")
        answer, calls = self.ask([READ, repeat, other], [repeat])
        self.assertEqual([call["id"] for call in calls], ["note-a", "note-b"])
        self.assertClarification(answer, 2)

    def test_notes_search_keeps_different_queries_and_statuses(self):
        first = dict(NOTES, query="Shopping")
        other_query = dict(NOTES, query="Travel")
        other_status = dict(first, status="trash")
        answer, calls = self.ask([first], [other_query, other_status], [dict(first, query=" shopping ")])
        self.assertEqual([(call["query"], call["status"]) for call in calls],
                         [("Shopping", "active"), ("Travel", "active"), ("Shopping", "trash")])
        self.assertClarification(answer, 3)

    def test_file_offsets_and_path_aliases(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "fixture.txt"
            alias = path.with_name("alias.txt")
            path.touch()
            alias.symlink_to(path)
            read = dict(name="read_file", purpose="Read the file", path=str(path))
            answer, calls = self.ask([read], [dict(read, offset=48000)], [dict(read, path=str(alias), offset=0)])
        self.assertEqual([call["offset"] for call in calls], [0, 48000])
        self.assertClarification(answer, 3)

    def test_read_after_successful_mutation(self):
        answer, calls = self.ask([READ], [WRITE], [READ], [READ], access="full")
        self.assertEqual([call["name"] for call in calls], ["notes_read", "desktop_action", "notes_read"])
        self.assertClarification(answer, 4)
        self.assertTrue(answer["execution"][1]["result"]["ok"])

    def test_failed_read_is_also_an_attempt(self):
        answer, calls = self.ask([READ], [READ], outcomes=[{"ok": False, "error": "Locked"}])
        self.assertEqual(len(calls), 1)
        self.assertClarification(answer, 2)

    def test_failed_mutation_does_not_reopen_reads(self):
        outcomes = [{"ok": True}, {"ok": False, "error": "Change refused"}]
        answer, calls = self.ask([READ], [WRITE], [READ], access="full", outcomes=outcomes)
        self.assertEqual([call["name"] for call in calls], ["notes_read", "desktop_action"])
        self.assertClarification(answer, 3)

    def test_conflict_allows_refresh(self):
        outcomes = [{"ok": True}, {"ok": False, "status": "conflict"}]
        answer, calls = self.ask([READ], [WRITE], [READ], [READ], access="full", outcomes=outcomes)
        self.assertEqual([call["name"] for call in calls], ["notes_read", "desktop_action", "notes_read"])
        self.assertClarification(answer, 4)

    def test_stale_file_hash_allows_refresh(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = str(Path(temporary) / "fixture.txt")
            read = dict(name="read_file", purpose="Read the file", path=path)
            write = dict(name="write_file", purpose="Update the file", path=path, mode="replace",
                         content="updated", expected_sha256="a" * 64)
            outcomes = [{"ok": True}, {"ok": False, "error": "File changed since it was read. Read again before editing."}]
            answer, calls = self.ask([read], [write], [read], [read], access="full", outcomes=outcomes)
        self.assertEqual([call["name"] for call in calls], ["read_file", "write_file", "read_file"])
        self.assertClarification(answer, 4)

    def test_mutation_still_requires_review(self):
        answer, calls = self.ask([READ], [READ, WRITE])
        self.assertEqual([call["name"] for call in calls], ["notes_read"])
        self.assertEqual(answer["requests"], 2)
        self.assertEqual([action["name"] for action in answer["actions"]], ["system_step"])

    def test_resumed_ledger_blocks_equivalent_read(self):
        call = assistant.system_tools.validated(dict(NOTES, query="Shopping"))
        ledger = [dict(id=assistant.system_tools.call_id(call), tool=call, result={"ok": True})]
        answer, calls = self.ask([dict(NOTES, query=" shopping ")], ledger=ledger, state="a" * 32)
        self.assertEqual(calls, [])
        self.assertClarification(answer, 1)


if __name__ == "__main__":
    unittest.main()
