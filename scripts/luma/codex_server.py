"""Run Luma's structured planner through a local Codex app-server.

Adapted from OpenSky's AppServer transport at 556dee7973a0ca9f2756dc6a321f58d9c8ec0974:
https://github.com/Abhishek764/opensky/blob/556dee7973a0ca9f2756dc6a321f58d9c8ec0974/src/opensky/codex_server.py
Copyright (c) 2026 Abhishek and OpenSky contributors. MIT license.
"""

from itertools import chain
import json
import os
from pathlib import Path
import queue
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time


_STARTUP_TIMEOUT = 15
_TURN_TIMEOUT = 30
_CLEANUP_TIMEOUT = 3
_POLL = 0.05
_SERVER_VERSION = "0.177.4"
_MODEL = "gpt-5.6-luna"
_UNAVAILABLE = "Codex unavailable. Check the selected account."
_ISOLATION = "Codex could not isolate the Luma planner."
_DISABLED = (
    "apps", "plugins", "remote_plugin", "hooks", "shell_tool", "unified_exec",
    "shell_snapshot", "multi_agent", "multi_agent_v2", "computer_use",
    "browser_use", "browser_use_external", "in_app_browser", "image_generation",
    "view_image", "goals", "sleep_tool", "tool_suggest", "memories", "code_mode",
    "code_mode_only", "context_management", "current_time_reminder", "token_budget",
    "deferred_executor", "request_permissions_tool", "search_tool", "tool_search",
    "send_message_to_user_async", "standalone_web_search", "agent_message_board", "remote_control",
)


class Server:
    """One process with a fresh ephemeral thread per serialized request."""

    def __init__(self, *, account=None, cancelled=None):
        self._inbox = queue.Queue()
        self._next_id = 0
        self._lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._closed = False
        self._directory = tempfile.TemporaryDirectory(prefix="luma-plan-")
        self._cwd = self._directory.name
        self._process = None
        self._reader = None
        try:
            catalog = Path(self._cwd) / "models.json"
            # The bundled model metadata adds apply_patch even with shell disabled.
            catalog.write_text(json.dumps({"models": [{
                "slug": _MODEL, "display_name": _MODEL, "visibility": "list",
                "base_instructions": "Return only the requested JSON. Tools are unavailable.",
                "supported_in_api": True, "priority": 0,
                "supported_reasoning_levels": [{"effort": "low", "description": "Low"}],
                "shell_type": "disabled", "apply_patch_tool_type": None,
                "experimental_supported_tools": [], "include_apps_usage_instructions": False,
                "support_verbosity": False, "context_window": 272000,
                "use_responses_lite": True, "tool_mode": "direct",
                "truncation_policy": {"mode": "tokens", "limit": 10000},
            }]}), encoding="utf-8")
            overrides = (
                f"model_catalog_json={json.dumps(str(catalog))}", 'model_provider="openai"',
                'web_search="disabled"', 'history.persistence="none"', "mcp_servers={}",
                "tools.update_plan.enabled=false", "tools.experimental_request_user_input.enabled=false",
                "cloud.skills.enabled=false", "skills.include_instructions=false",
                "analytics.enabled=false", "otel.log_user_prompt=false",
            )
            launcher = Path(__file__).resolve().parents[1] / "modesty-codex"
            command = [
                sys.executable, str(launcher), "--luma-app-server", "--stdio",
                "--strict-config", "--enable", "skip_host_skill_discovery",
                *(arg for feature in _DISABLED for arg in ("--disable", feature)),
                *(arg for override in overrides for arg in ("-c", override)),
            ]
            env = {key: os.environ[key] for key in (
                "HOME", "PATH", "LANG", "XDG_STATE_HOME", "XDG_CONFIG_HOME",
                "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
            ) if key in os.environ}
            if account is not None:
                env["MODESTY_LUMA_ACCOUNT"] = account
            self._process = subprocess.Popen(
                command, cwd=self._cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )
            self._stdin_fd = self._process.stdin.fileno()
            os.set_blocking(self._stdin_fd, False)
            self._reader = threading.Thread(target=self._read, daemon=True)
            self._reader.start()

            deadline = time.monotonic() + _STARTUP_TIMEOUT
            initialized = self._call("initialize", {
                "clientInfo": {"name": "modesty-luma", "version": "1"},
                "capabilities": {
                    "experimentalApi": True, "explicitGatewayOauth": True,
                    "optOutNotificationMethods": [
                        "item/agentMessage/delta", "item/reasoning/textDelta",
                        "item/reasoning/summaryTextDelta",
                    ],
                },
            }, deadline, cancelled)
            # Tool exposure and experimental isolation fields are version-specific.
            user_agent = initialized.get("userAgent", "").split(" ", 1)[0]
            if user_agent.rpartition("/")[2] != _SERVER_VERSION:
                raise ConnectionError(_ISOLATION)
            self._send({"method": "initialized"}, deadline, cancelled)
            config = self._call("config/read", {"cwd": self._cwd, "includeLayers": True}, deadline, cancelled)
            layers = config.get("layers")
            effective = config.get("config", {})
            if (not isinstance(layers, list) or any(
                    layer.get("name", {}).get("type") != "sessionFlags" and layer.get("config") != {}
                    for layer in layers
                ) or effective.get("mcp_servers", {}) != {}
                or effective.get("model_catalog_json") != str(catalog)
                or effective.get("model_provider") != "openai"
                or effective.get("web_search") != "disabled"):
                raise ConnectionError(_ISOLATION)
        except OSError as error:
            self.close()
            if isinstance(error, ConnectionError):
                raise
            raise ConnectionError(_UNAVAILABLE) from None
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self._process.stdout:
                message = json.loads(line)
                if not isinstance(message, dict):
                    break
                self._inbox.put(message)
        except (OSError, ValueError):
            pass
        finally:
            self._inbox.put(None)

    def _wait(self, deadline, cancelled):
        if self._closed:
            raise ConnectionError(_UNAVAILABLE)
        if cancelled and cancelled():
            raise ValueError("Codex planning cancelled.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("Codex timed out. Try again.")
        return min(remaining, _POLL)

    def _send(self, message, deadline, cancelled=None):
        pending = memoryview((json.dumps(message, allow_nan=False) + "\n").encode())
        try:
            while pending:
                if select.select([], [self._stdin_fd], [], self._wait(deadline, cancelled))[1]:
                    try:
                        with self._close_lock:
                            if self._closed:
                                raise ConnectionError(_UNAVAILABLE)
                            pending = pending[os.write(self._stdin_fd, pending):]
                    except BlockingIOError:
                        continue
        except OSError:
            raise ConnectionError(_UNAVAILABLE) from None

    def _next(self, deadline, cancelled):
        while True:
            try:
                message = self._inbox.get(timeout=self._wait(deadline, cancelled))
            except queue.Empty:
                continue
            if message is None:
                raise ConnectionError(_UNAVAILABLE)
            if "method" in message and "id" in message:
                self.close()
                raise ConnectionError(_ISOLATION)
            return message

    def _call(self, method, params, deadline, cancelled=None, events=None):
        self._next_id += 1
        request_id = self._next_id
        try:
            self._send({"id": request_id, "method": method, "params": params}, deadline, cancelled)
            while True:
                message = self._next(deadline, cancelled)
                if message.get("id") == request_id:
                    result = message.get("result")
                    if isinstance(result, dict):
                        return result
                    if "error" in message:
                        self._failed(message["error"])
                    raise ConnectionError(_UNAVAILABLE)
                if events is not None:
                    events.append(message)
        except BaseException:
            # The server may have acted before replying to a cancelled RPC.
            self.close()
            raise

    @staticmethod
    def _failed(error):
        message = str(error).lower()
        if any(word in message for word in ("usage limit", "quota", "rate limit", "out of credits", "usagelimitexceeded")):
            raise ValueError("Codex limit reached. Switch accounts.")
        raise ValueError(_UNAVAILABLE)

    def request(self, prompt, schema, cancelled):
        deadline = time.monotonic() + _TURN_TIMEOUT
        while not self._lock.acquire(timeout=self._wait(deadline, cancelled)):
            pass
        thread_id = turn_id = None
        finished = False
        try:
            self._wait(deadline, cancelled)
            started = self._call("thread/start", {
                "cwd": self._cwd, "model": _MODEL, "modelProvider": "openai",
                "ephemeral": True, "approvalPolicy": "never", "permissions": ":read-only",
                "environments": [], "runtimeWorkspaceRoots": [], "selectedCapabilityRoots": [],
                "dynamicTools": [],
                "baseInstructions": "You are Luma's desktop planner. Return only the requested JSON.",
            }, deadline, cancelled)
            thread = started.get("thread")
            thread_id = thread.get("id") if isinstance(thread, dict) else None
            if (not isinstance(thread_id, str) or not thread_id
                or thread.get("ephemeral") is not True or thread.get("path") is not None
                or started.get("approvalPolicy") != "never"
                or started.get("model") != _MODEL or started.get("modelProvider") != "openai"
                or started.get("sandbox") != {"type": "readOnly", "networkAccess": False}
                or started.get("instructionSources") != []):
                self.close()
                raise ConnectionError(_ISOLATION)

            self._wait(deadline, cancelled)
            events = []
            response = self._call("turn/start", {
                "threadId": thread_id, "input": [{"type": "text", "text": prompt, "textElements": []}],
                "outputSchema": schema, "effort": "low",
            }, deadline, cancelled, events)
            turn = response.get("turn")
            turn_id = turn.get("id") if isinstance(turn, dict) else None
            if not isinstance(turn_id, str) or not turn_id:
                self.close()
                raise ConnectionError(_UNAVAILABLE)

            answer = None
            for message in chain(events, iter(lambda: self._next(deadline, cancelled), None)):
                self._wait(deadline, cancelled)
                method, data = message.get("method"), message.get("params", {})
                if data.get("threadId") != thread_id:
                    continue
                if method == "turn/completed" and data.get("turn", {}).get("id") == turn_id:
                    finished = True
                    if data["turn"].get("status") != "completed":
                        self._failed(data["turn"].get("error"))
                    break
                if data.get("turnId") != turn_id or method not in ("item/started", "item/completed"):
                    continue
                item = data.get("item", {})
                if item.get("type") not in ("userMessage", "agentMessage", "reasoning"):
                    self.close()
                    raise ConnectionError(_ISOLATION)
                if (method == "item/completed" and item.get("type") == "agentMessage"
                        and item.get("phase") in (None, "final_answer")):
                    answer = item.get("text")
            try:
                result = json.loads(answer) if isinstance(answer, str) else None
            except ValueError:
                result = None
            if not isinstance(result, dict):
                raise ValueError("Codex returned an invalid plan.")
            return result
        finally:
            try:
                if thread_id and not self._closed:
                    self._release(thread_id, turn_id if not finished else None)
            finally:
                self._lock.release()

    def _release(self, thread_id, turn_id):
        deadline = time.monotonic() + _CLEANUP_TIMEOUT
        try:
            if turn_id:
                # An interrupt reply can arrive on either side of the terminal notification.
                events = []
                self._call("turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, deadline, events=events)
                for message in chain(events, iter(lambda: self._next(deadline, None), None)):
                    data = message.get("params", {})
                    if (message.get("method") == "turn/completed" and data.get("threadId") == thread_id
                            and data.get("turn", {}).get("id") == turn_id):
                        break
            response = self._call("thread/unsubscribe", {"threadId": thread_id}, deadline)
            if response.get("status") not in ("unsubscribed", "notLoaded"):
                self.close()
        except (ValueError, OSError):
            self.close()

    def close(self):
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            if self._process is not None:
                try:
                    if self._process.poll() is None:
                        os.killpg(self._process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self._process.wait()
                self._process.stdin.close()
                if self._reader is not None:
                    self._reader.join()
                self._process.stdout.close()
            self._directory.cleanup()
