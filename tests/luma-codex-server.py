import json
from pathlib import Path
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luma import codex_server


SCHEMA = {
    "type": "object", "required": ["answer"], "additionalProperties": False,
    "properties": {"answer": {"type": "string"}},
}

FIXTURE = """
import json
import os
from pathlib import Path
import sys

directory = Path(__file__).parent
scenario = (directory / "scenario").read_text()
trace = directory / "trace"
assert sys.argv[1:3] == ["--luma-app-server", "--stdio"]
assert all(key not in os.environ for key in ("CODEX_HOME", "CODEX_SQLITE_HOME", "OPENAI_API_KEY"))
flags = dict(arg.split("=", 1) for index, arg in enumerate(sys.argv) if sys.argv[index - 1] == "-c")
catalog = json.loads(flags["model_catalog_json"])
model = json.loads(Path(catalog).read_text())["models"][0]
assert model["shell_type"] == "disabled"
assert model["apply_patch_tool_type"] is None
assert model["experimental_supported_tools"] == []
assert flags["mcp_servers"] == "{}"
assert "--strict-config" in sys.argv

def emit(**message):
    print(json.dumps(message), flush=True)

def note(method, **params):
    emit(method=method, params=params)

def reply(**result):
    emit(id=message["id"], result=result)

def complete(status="completed", thread_id=None, turn_id=None):
    note("turn/completed", threadId=thread_id or thread, turn={"id": turn_id or turn, "status": status})

def answer(value, phase="final_answer"):
    note("item/completed", threadId=thread, turnId=turn,
         item={"type": "agentMessage", "phase": phase, "text": value})

threads = 0
for line in sys.stdin:
    message = json.loads(line)
    method = message["method"]
    params = message.get("params", {})
    with trace.open("a") as log:
        print(json.dumps(message), file=log)
    if method == "initialize":
        assert params["capabilities"]["experimentalApi"]
        version = "0.178.0" if scenario == "version" else "0.177.4"
        reply(userAgent=f"modesty-luma/{version} (fixture)")
    elif method == "initialized":
        pass
    elif method == "config/read":
        assert params == {"cwd": str(Path.cwd()), "includeLayers": True}
        settings = {"mcp_servers": {}, "model_provider": "openai", "model_catalog_json": catalog,
                    "web_search": "disabled"}
        user_config = {"mcp_servers": {"personal": {"command": "do-not-start"}}} if scenario == "config" else {}
        reply(config=settings, layers=[{"name": {"type": "user"}, "config": user_config}])
    elif method == "thread/start":
        threads += 1
        thread = f"thread-{threads}"
        turn = f"turn-{threads}"
        assert params["ephemeral"] and params["approvalPolicy"] == "never"
        assert params["permissions"] == ":read-only"
        assert all(params[key] == [] for key in ("environments", "selectedCapabilityRoots",
                                                "runtimeWorkspaceRoots", "dynamicTools"))
        reply(thread={"id": thread, "ephemeral": True, "path": None}, approvalPolicy="never",
              model=model["slug"], modelProvider="openai", instructionSources=[],
              sandbox={"type": "workspaceWrite" if scenario == "sandbox" else "readOnly",
                       "networkAccess": False})
    elif method == "turn/start":
        assert params["threadId"] == thread
        assert params["outputSchema"]["properties"] == {"answer": {"type": "string"}}
        assert params["input"][0]["type"] == "text"
        prompt = params["input"][0]["text"]
        if prompt == "no-start-ack":
            continue
        if prompt in ("hold", "ignore-interrupt", "approval"):
            reply(turn={"id": turn, "status": "inProgress"})
            if prompt == "approval":
                emit(id=999, method="item/commandExecution/requestApproval", params={})
            continue
        complete(thread_id="unrelated-thread", turn_id=turn)
        answer("not a plan", phase="commentary")
        answer(json.dumps({"answer": prompt}) if prompt != "bad-json" else "[]")
        complete("failed" if prompt == "failed" else "completed")
        reply(turn={"id": turn, "status": "inProgress"})
    elif method == "turn/interrupt":
        assert params == {"threadId": thread, "turnId": turn}
        if prompt != "ignore-interrupt":
            complete("interrupted")
            reply()
    elif method == "thread/unsubscribe":
        assert params == {"threadId": thread}
        reply(status="unsubscribed")
    else:
        raise AssertionError(method)
"""


class CodexServer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scripts = self.root / "scripts"
        scripts.mkdir()
        (scripts / "modesty-codex").write_text(textwrap.dedent(FIXTURE))
        self.trace = scripts / "trace"
        self.scenario = scripts / "scenario"
        self.scenario.write_text("")
        self.enterContext(patch.object(codex_server, "__file__", str(scripts / "luma/codex_server.py")))
        self.enterContext(patch.dict("os.environ", {
            "CODEX_HOME": "/fixture/unused", "CODEX_SQLITE_HOME": "/fixture/unused", "OPENAI_API_KEY": "unused",
        }))

    def start(self):
        server = codex_server.Server()
        self.addCleanup(server.close)
        return server

    def messages(self):
        return [json.loads(line) for line in self.trace.read_text().splitlines()]

    def elapsed_cancel(self, seconds=0.2):
        deadline = time.monotonic() + seconds
        return lambda: time.monotonic() >= deadline

    def test_reuses_process_but_opens_and_releases_a_fresh_thread_for_each_plan(self):
        server = self.start()
        for value in ("café", "next"):
            self.assertEqual(server.request(value, SCHEMA, lambda: False), {"answer": value})
        messages = self.messages()
        self.assertEqual([msg["method"] for msg in messages], [
            "initialize", "initialized", "config/read", "thread/start", "turn/start", "thread/unsubscribe",
            "thread/start", "turn/start", "thread/unsubscribe",
        ])
        self.assertEqual([msg["params"]["threadId"] for msg in messages if msg["method"] == "turn/start"],
                         ["thread-1", "thread-2"])

    def test_cancels_active_turn_then_reuses_the_process(self):
        server = self.start()
        with self.assertRaisesRegex(ValueError, "cancelled"):
            server.request("hold", SCHEMA, self.elapsed_cancel())
        self.assertEqual([msg["method"] for msg in self.messages()][-2:],
                         ["turn/interrupt", "thread/unsubscribe"])
        self.assertEqual(server.request("next", SCHEMA, lambda: False), {"answer": "next"})

    def test_stops_the_process_if_the_turn_never_acknowledges_or_interrupts(self):
        self.enterContext(patch.object(codex_server, "_CLEANUP_TIMEOUT", 0.2))
        for prompt in ("no-start-ack", "ignore-interrupt"):
            with self.subTest(prompt=prompt):
                server = self.start()
                with self.assertRaisesRegex(ValueError, "cancelled"):
                    server.request(prompt, SCHEMA, self.elapsed_cancel())
                with self.assertRaises(ConnectionError):
                    server.request("must not send", SCHEMA, lambda: False)

    def test_rejects_unisolated_config_and_thread_before_sending_a_prompt(self):
        self.scenario.write_text("config")
        with self.assertRaisesRegex(ConnectionError, "isolate"):
            self.start()
        self.scenario.write_text("sandbox")
        server = self.start()
        with self.assertRaisesRegex(ConnectionError, "isolate"):
            server.request("must not send", SCHEMA, lambda: False)
        self.assertNotIn("turn/start", [msg["method"] for msg in self.messages()])

    def test_rejects_an_unverified_app_server_version(self):
        self.scenario.write_text("version")
        with self.assertRaisesRegex(ConnectionError, "isolate"):
            self.start()
        self.assertEqual([msg["method"] for msg in self.messages()], ["initialize"])

    def test_rejects_approval_requests(self):
        server = self.start()
        with self.assertRaisesRegex(ConnectionError, "isolate"):
            server.request("approval", SCHEMA, lambda: False)
        with self.assertRaises(ConnectionError):
            server.request("must not send", SCHEMA, lambda: False)

    def test_releases_thread_after_failed_turn_or_invalid_plan(self):
        server = self.start()
        for prompt, error in (("bad-json", "invalid plan"), ("failed", "unavailable")):
            with self.subTest(prompt=prompt), self.assertRaisesRegex(ValueError, error):
                server.request(prompt, SCHEMA, lambda: False)
            self.assertEqual(self.messages()[-1]["method"], "thread/unsubscribe")
        self.assertEqual(server.request("next", SCHEMA, lambda: False), {"answer": "next"})


if __name__ == "__main__":
    unittest.main()
