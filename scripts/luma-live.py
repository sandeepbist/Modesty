#!/usr/bin/env python3
import array
import base64
from collections import deque
import errno
import json
import math
import os
import queue
from pathlib import Path
import re
import runpy
import signal
import socket
import subprocess
import sys
import threading
import time

from luma import accessibility, gmail
from luma.modes import installed
from luma.shortcuts import spoken, tasks

URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
MODEL = "models/gemini-transcribe-live-1"
RATE, SAMPLE_BYTES, FRAME_MS = 16000, 2, 100
BLOCK = RATE * SAMPLE_BYTES * FRAME_MS // 1000
# Short turns can spill into the next final transcript without a quiet lead-in.
LEAD_IN = bytes(RATE * SAMPLE_BYTES * 1600 // 1000)
STARTUP_BYTES = RATE * SAMPLE_BYTES * 16
RETRY_DELAYS = (.25, 1)
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home()/".local/state")/"modesty"
ERROR_TEXT = {
    "auth": "Gemini rejected the API key. Check the key and its permissions.",
    "quota": "Gemini Live quota reached. Try again later or check your Gemini quota.",
    "network": "Gemini Live connection lost. Check your network and try again.",
    "setup-timeout": "Gemini Live took too long to connect. Try again.",
    "bad-response": "Gemini Live returned an unexpected response. Try again.",
    "microphone": "Could not start the microphone. Check PipeWire.",
    "microphone-disconnected": "Microphone disconnected.",
    "missing-key": "Set a Gemini key first.",
    "key-unreadable": "Could not read the Gemini key. Check file permissions.",
    "dependency": "Install python-websockets for Gemini Live.",
    "voice": "Gemini Live stopped unexpectedly. Try again.",
}

CLAUSE_BREAK = re.compile(
    r"(?:\s*[,.;!]\s*|\s+)(?:and\s+)?then\b[,.;!]?(?:\s+|$)|\s*[,.;!]\s+|\s+and\s+", re.I)
IMPERATIVE = re.compile(
    r"(?:please\s+)?(?:go to|take me to|switch(?: to)?|jump to|focus|change to|minimi[sz]e|"
    r"hide|restore|show|bring back|pause|play|resume|open|launch)\s+(.+)", re.I)
EARLY_ACTIONS = {"workspace_switch", "window_minimize", "window_restore", "window_focus",
                 "media_pause", "media_play"}


class LiveError(RuntimeError):
    def __init__(self, reason):
        super().__init__("Voice connection ended. Start a new session.")
        self.reason = reason


def rejected(code, detail):
    detail = detail.casefold()
    if code in (8, 429) or any(word in detail for word in (
            "quota", "resource_exhausted", "resource exhausted", "resource has been exhausted", "rate limit")):
        return "quota"
    if code in (7, 16, 401, 403) or any(word in detail for word in (
            "api_key_invalid", "api key not valid", "invalid api key", "api key expired",
            "reported as leaked", "unauthenticated", "permission_denied", "permission denied")):
        return "auth"
    return "bad-response"


def check_packet(msg):
    if not isinstance(msg, dict):
        raise LiveError("bad-response")
    if "error" in msg:
        error = msg["error"]
        if not isinstance(error, dict):
            raise LiveError("bad-response")
        raise LiveError(rejected(error.get("code"), f"{error.get('status')} {error.get('message')}"))


def transcription(content, key):
    value = content.get(key)
    if value is None:
        return ""
    if not isinstance(value, dict) or not isinstance(value.get("text", ""), str):
        raise LiveError("bad-response")
    return value.get("text", "").strip()


def failure_reason(exc, listening):
    from websockets.exceptions import ConnectionClosed, InvalidMessage, InvalidStatus, WebSocketException

    if isinstance(exc, LiveError):
        return exc.reason
    if isinstance(exc, InvalidStatus):
        return rejected(exc.response.status_code, (exc.response.body or b"")[:2048].decode(errors="replace"))
    if isinstance(exc, ConnectionClosed):
        close = exc.rcvd or exc.sent
        if close is None:
            return "network"
        reason = rejected(close.code, close.reason)
        if reason == "bad-response" and close.code in {1000, 1001, 1005, 1006, 1011, 1012, 1013, 1014}:
            return "network"
        return reason
    if isinstance(exc, InvalidMessage) and isinstance(exc.__cause__, (ConnectionError, EOFError)):
        return "network"
    if isinstance(exc, TimeoutError):
        return "network" if listening else "setup-timeout"
    if isinstance(exc, (ConnectionError, EOFError, socket.gaierror)) or (
            isinstance(exc, OSError) and exc.errno in {errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH}):
        return "network"
    if isinstance(exc, (WebSocketException, json.JSONDecodeError, UnicodeError)):
        return "bad-response"
    return "voice"


def action_key(shortcut):
    if not shortcut:
        return None
    action = shortcut["actions"][0]
    return action["name"], action["args"]


def setup():
    return {"setup":{"model":MODEL, "realtimeInputConfig":{"automaticActivityDetection":{"disabled":True}},
                     "generationConfig":{"responseModalities":["TEXT"]},
                     "inputAudioTranscription":{"languageCodes":[],
                        "customVocabulary":["Gmail","Modesty","Hyprland","Luma","Spotify","Zen Browser","T3 Code","Antigravity"]}}}


def send_audio(connection, block):
    connection.send(json.dumps({"realtimeInput":{"audio":{
        "data":base64.b64encode(block).decode("ascii"), "mimeType":"audio/pcm;rate=16000"}}}))


class Transcript:
    def __init__(self, applications, emit, *, model_led=False):
        self.emit = emit
        self.model_led = model_led
        self.router = None
        self.apps = applications
        self.app_names = installed(applications)
        self.turn = 0
        self.partial = ""
        self.previous_partial = ""
        self.carry = []
        self.committed = []
        self.last_voice = 0
        self.mail_candidate = ""
        self.prepared = False

    def meter(self, block):
        samples = array.array("h", block)
        rms = math.sqrt(sum(x*x for x in samples)/len(samples))/32768
        level = max(0, min(1, (20*math.log10(max(rms, 1e-6))+60)/42))
        if level > .35:
            self.last_voice = time.monotonic()
        self.emit("level", value=level, speech=level>.28)
        return level

    def shortcut(self, text):
        try:
            return spoken(text, self.apps, STATE)
        except ValueError:
            return None

    def early_clause(self, text):
        command = IMPERATIVE.fullmatch(text.strip(" .!"))
        if not command or "?" in text:
            return None
        answer = self.shortcut(text)
        if not answer or not answer.get("localTask") or len(answer["actions"]) != 1:
            return None
        action = answer["actions"][0]
        name, args = action["name"], action["args"]
        if action["review"]:
            return None
        if name not in EARLY_ACTIONS:
            return None
        if name.startswith("window_"):
            identifier = args["id"]
            target = " ".join(command[1].casefold().split())
            app_name = " ".join(self.app_names.get(identifier, "").casefold().split())
            if not identifier or target not in {app_name, identifier.removesuffix(".desktop").casefold()}:
                return None
        return answer

    def followup_started(self, tail):
        if re.fullmatch(r"(?:minimi[sz]e|restore|switch to workspace|open|launch)",tail,re.I):
            return True
        if self.early_clause(tail) or gmail.early(tail):
            return True
        answer = self.shortcut(tail) if re.match(r"(?:open|launch) ",tail,re.I) else None
        return bool(answer and answer.get("localTask") and len(answer["actions"])==1
                    and answer["actions"][0]["name"]=="open_app" and not answer["actions"][0]["review"])

    def remaining(self, text):
        for original, key in self.committed:
            parts = CLAUSE_BREAK.split(text, maxsplit=1)
            head = parts[0].rstrip(" ,;")
            if head.casefold() != original.casefold() and action_key(self.early_clause(head)) != key:
                return None
            text = parts[1].strip() if len(parts) == 2 else ""
            if len(parts) == 2 and not text:
                return None
        if self.committed and text:
            head = CLAUSE_BREAK.split(text, maxsplit=1)[0].strip()
            next_key = action_key(self.early_clause(head))
            if next_key == self.committed[-1][1]:
                return None
        return text

    def reset(self):
        self.partial = ""
        self.previous_partial = ""
        self.carry = []
        self.committed.clear()
        self.mail_candidate = ""
        self.prepared = False

    def finish(self, text, shortcut=None, **extra):
        self.turn += 1
        elapsed = round((time.monotonic()-self.last_voice)*1000) if self.last_voice else 0
        self.emit("final", text=text, shortcut=shortcut, turn=self.turn, finalMs=elapsed, **extra)

    def reconcile(self, final):
        words = final.split()
        partial = self.partial.split()
        def normalized(tokens):
            return [w.casefold().rstrip(".,!?") for w in tokens]
        if (self.carry and normalized(words[:len(self.carry)]) == normalized(self.carry)
                and normalized(words) != normalized(partial)):
            rest = words[len(self.carry):]
            if not rest or not partial or normalized(rest) != normalized(partial[:len(rest)]):
                return "", [], None
            words = rest
            final = " ".join(words)
        if (not 0 < len(words) < len(partial) or self.committed or self.prepared
                or words[-1][-1] in ".!?" or
                final.casefold().split() != self.partial.casefold().split()[:len(words)]):
            return final, [], None
        # Live can move the end of one utterance into the next final packet.
        tail = partial[len(words):]
        duration = re.search(r"\b"+tasks.DURATION, self.partial, re.I)
        if (duration and len(re.findall(r"\d+",self.partial))==1
                and re.findall(r"\d+",self.previous_partial)==re.findall(r"\d+",self.partial)
                and re.fullmatch(r"[\w '’-]{1,100}\.", self.partial)
                and self.partial.casefold().startswith(self.previous_partial.casefold().rstrip("."))):
            amount, unit = re.fullmatch(r"(\d+)\s*([a-z]+)",duration[0],re.I).groups()
            return self.partial, tail, int(amount)*tasks.UNITS[unit.casefold()]
        return "", tail, None

    def receive(self, msg):
        check_packet(msg)
        content = msg.get("serverContent", {})
        if not isinstance(content, dict):
            raise LiveError("bad-response")
        interim = transcription(content, "interimInputTranscription")
        final = transcription(content, "inputTranscription")
        if not self.model_led and interim and not self.prepared and not self.committed:
            candidate = gmail.early(interim)
            if candidate and candidate==self.mail_candidate:
                self.emit("prepareMail",kind=candidate)
                self.prepared = True
            self.mail_candidate = candidate
        if final:
            final, tail, interval = self.reconcile(final) if max(len(final),len(self.partial)) <= 6000 else ("",[],None)
            remaining = self.remaining(final)
            had_early = bool(self.committed)
            self.reset()
            self.carry = tail
            if self.router:
                self.router.hear(final,True,interval)
            elif interval is not None:
                self.finish(final, recoveredInterval=interval)
            elif remaining is None:
                self.finish("Voice clarification", dict(event="answer", actions=[], router="local",
                    text="Speech changed. What should I do next?"))
            elif remaining:
                self.finish(remaining, None if self.model_led else self.shortcut(remaining))
            elif had_early:
                self.emit("partial", text="")
            else:
                self.finish("")
            return

        if not interim:
            return
        self.previous_partial = self.partial
        if interim == self.partial:
            return
        previous = self.remaining(self.partial)
        self.partial = interim
        if self.model_led:
            self.emit("partial",text=interim[:6000])
            if self.router and len(interim)<=6000:
                self.router.hear(interim)
            return
        remaining = self.remaining(interim)
        if (not self.prepared and remaining and previous and len(interim) <= 6000
                and "?" not in previous and "?" not in remaining):
            parts = CLAUSE_BREAK.split(remaining, maxsplit=1)
            if len(parts) == 2:
                head, tail = (part.strip() for part in parts)
                answer = self.early_clause(head)
                key = action_key(answer)
                previous_head = CLAUSE_BREAK.split(previous, maxsplit=1)[0].strip()
                if (key and key == action_key(self.early_clause(previous_head))
                        and self.followup_started(tail)):
                    self.committed.append((head, key))
                    self.finish(head, answer)
                    remaining = tail
        self.emit("partial", text=(remaining or "")[:6000])


def stream(connection, audio, transcript, stopped):
    started = time.monotonic()
    frames = quiet = 0
    rotate = False
    preroll = deque(maxlen=3)
    while not stopped.is_set():
        try:
            block = audio.read(BLOCK)
        except (OSError, EOFError):
            raise LiveError("microphone-disconnected") from None
        if stopped.is_set():
            return
        if len(block) != BLOCK:
            raise LiveError("microphone-disconnected")
        level = transcript.meter(block)
        if transcript.router:
            transcript.router.pump()
        if not frames:
            preroll.append(block)
            quiet += 1
            if level > .32:
                connection.send(json.dumps({"realtimeInput":{"activityStart":{}}}))
                send_audio(connection,LEAD_IN)
                for chunk in preroll:
                    send_audio(connection,chunk)
                preroll.clear()
                frames,quiet = 1,0
        else:
            send_audio(connection,block)
            frames += 1
            quiet = quiet+1 if level < .30 else 0
            if quiet * FRAME_MS >= 400 or frames * FRAME_MS >= 45000:
                connection.send(json.dumps({"realtimeInput":{"activityEnd":{}}}))
                frames = 0
        while not stopped.is_set():
            try:
                packet = json.loads(connection.recv(timeout=.001))
            except TimeoutError:
                break
            if stopped.is_set():
                return
            transcript.receive(packet)
            if "goAway" in packet:
                rotate = True
        age = time.monotonic()-started
        if (rotate or age >= 540) and quiet * FRAME_MS >= 1500 and not transcript.partial:
            return
        if age >= 585:
            if frames:
                connection.send(json.dumps({"realtimeInput":{"activityEnd":{}}}))
            until = time.monotonic()+2
            while not stopped.is_set() and time.monotonic()<until:
                try:
                    packet = json.loads(connection.recv(timeout=.3))
                except TimeoutError:
                    continue
                if stopped.is_set():
                    return
                transcript.receive(packet)
                if packet.get("serverContent",{}).get("generationComplete"):
                    break
            if transcript.partial:
                transcript.reset()
                transcript.emit("partial",text="")
            return


def final_target():
    try:
        return accessibility.focused()
    except (OSError,ValueError,subprocess.SubprocessError):
        return None


def live_view_allowed(identity, desktop=False):
    root = Path(__file__).resolve().parents[1]
    try:
        method = "desktopViewAllowed" if desktop else "liveViewAllowed"
        result = subprocess.check_output(["qs","-p",str(root),"ipc","call","voice",method,identity],
                                         timeout=.5,stderr=subprocess.DEVNULL)
        return result.strip()==b"true"
    except (OSError,subprocess.SubprocessError):
        return False


def start_recorder():
    try:
        return subprocess.Popen(["pw-record","--raw","--rate",str(RATE),"--channels","1","--format","s16",
            "--latency","20ms","--media-role","Communication","--properties",
            "application.name=Luma node.name=modesty-luma-live","-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, pipesize=STARTUP_BYTES)
    except OSError:
        raise LiveError("microphone") from None


def stop_recorder(recorder):
    if recorder.poll() is None:
        recorder.terminate()
        try:
            recorder.wait(timeout=1)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
    recorder.stdout.close()


def read_results(identity, stopped, results):
    pending = b""
    try:
        while not stopped.is_set():
            block = os.read(sys.stdin.fileno(),8192)
            if not block:
                return
            pending += block
            while b"\n" in pending:
                line,pending = pending.split(b"\n",1)
                item = json.loads(line)
                if (item.get("id")==identity and item.get("command")=="result"
                        and type(item.get("turn")) is int
                        and item.get("status") in ("verified","reported","failed","cancelled","progress")):
                    results.put_nowait(dict(turn=item["turn"],status=item["status"],text=str(item.get("text",""))[:480]))
            if len(pending)>8192:
                return
    except (OSError,ValueError,AttributeError,queue.Full):
        return
    finally:
        stopped.set()


def main():
    if sys.argv[1:]==["--install-openai"]:
        from luma.openai_live import install
        install()
        return
    command = json.loads(sys.stdin.readline(2_000_000))
    identity = command["id"]
    if command.get("command")!="start" or command.get("live") is not True or not identity:
        return
    stopped = threading.Event()
    listening = False
    def emit(event, **args):
        if event=="final" and "target" not in args and command.get("windows") is True:
            args["target"] = final_target()
        print(json.dumps(dict(event=event,id=identity,**args)), flush=True)
    openai = command.get("openai") is True
    results = queue.Queue(maxsize=64)
    def stop(*_):
        stopped.set()
        if not openai:
            raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    threading.Thread(target=read_results,args=(identity,stopped,results),daemon=True).start()
    if openai:
        import asyncio
        from luma import openai_live
        def allowed():
            return not stopped.is_set() and live_view_allowed(identity,command.get("desktopView") is True)
        try:
            capture = runpy.run_path(str(Path(__file__).with_name("luma-window.py")))["live_jpeg"]
            asyncio.run(openai_live.listen(command,stopped,results,Transcript([],emit),final_target,
                                           allowed,capture,start_recorder,stop_recorder))
        except Exception as exc:
            reason = exc.reason if isinstance(exc,LiveError) else str(exc)
            if reason not in openai_live.ERRORS:
                reason = "network"
            if not stopped.is_set():
                emit("error",reason=reason,text=openai_live.ERRORS[reason])
        finally:
            stopped.set()
        return
    recorder = router = plans = None
    try:
        try:
            from websockets.sync.client import connect
        except ImportError:
            raise LiveError("dependency") from None
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
        try:
            key = os.environ.get("GEMINI_API_KEY", "").strip() or (config/"modesty/gemini.key").read_text().strip()
        except FileNotFoundError:
            key = ""
        except (OSError, UnicodeError):
            raise LiveError("key-unreadable") from None
        if not key:
            raise LiveError("missing-key")
        transcript = Transcript(command.get("applications", []), emit, model_led=command.get("modelLed") is True)
        if stopped.is_set():
            return
        if transcript.model_led and command.get("windows") is True:
            from luma import plan_session, realtime
            plans = plan_session.Session()
            plans.start(warm=True)
            view = None
            if command.get("liveView") is True:
                capture = runpy.run_path(str(Path(__file__).with_name("luma-window.py")))["live_jpeg"]
                def allowed():
                    return listening and live_view_allowed(identity) and not stopped.is_set()
                view = realtime.LiveView(capture,allowed)
            router = realtime.Router(realtime.LiveTools(URL,key,results),transcript.finish,emit,final_target,view,
                                     failure_reason=failure_reason)
            transcript.router = router
        recorder = start_recorder()
        retries = 0
        while not stopped.is_set():
            ready_at = None
            try:
                with connect(URL,additional_headers={"x-goog-api-key":key},compression=None,open_timeout=6,close_timeout=.5) as connection:
                    if stopped.is_set():
                        return
                    connection.send(json.dumps(setup()))
                    response = json.loads(connection.recv(timeout=8))
                    check_packet(response)
                    if not isinstance(response.get("setupComplete"), dict):
                        raise LiveError("bad-response")
                    if stopped.is_set():
                        return
                    if recorder is None:
                        recorder = start_recorder()
                    if stopped.is_set():
                        return
                    emit("listening",**({"plannerSession":plans.token} if plans else {}))
                    ready_at = time.monotonic()
                    listening = True
                    try:
                        stream(connection, recorder.stdout, transcript, stopped)
                    finally:
                        listening = False
                    if router:
                        router.reset()
                retries = 0
            except Exception as exc:
                if stopped.is_set():
                    return
                reason = failure_reason(exc, ready_at is not None)
                if ready_at is not None and time.monotonic() - ready_at >= 30:
                    retries = 0
                if reason not in {"network", "setup-timeout"} or retries == len(RETRY_DELAYS):
                    raise LiveError(reason) from None
                if recorder is not None:
                    stop_recorder(recorder)
                    recorder = None
                if stopped.is_set():
                    return
                transcript.reset()
                if router:
                    router.reset()
                transcript.last_voice = 0
                emit("reconnecting", reason=reason)
                if stopped.wait(RETRY_DELAYS[retries]):
                    return
                retries += 1
    except Exception as exc:
        if not stopped.is_set():
            reason = exc.reason if isinstance(exc, LiveError) else "voice"
            emit("error", reason=reason, text=ERROR_TEXT[reason])
    finally:
        stopped.set()
        if recorder is not None:
            stop_recorder(recorder)
        if router:
            router.close()
        if plans:
            plans.close()


if __name__ == "__main__":
    main()
