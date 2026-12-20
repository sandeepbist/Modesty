#!/usr/bin/env python3
"""Check voice scheduling, transcript revisions, cancellation and stream cleanup."""
import importlib.util
from pathlib import Path
import queue
import json
import math
import sys
import tempfile
import threading
import subprocess
import os
from enum import IntEnum
from types import SimpleNamespace as NS
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "voice", Path(__file__).resolve().parents[1] / "scripts/luma-voice.py")
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)


def capture(released=False, cancelled=False):
    result = NS(id="hold", blocks=queue.Queue(), cancelled=threading.Event(),
                released=threading.Event(), failures=[])
    if released:
        result.released.set()
    if cancelled:
        result.cancelled.set()
    def fail(message):
        result.failures.append(message)
        result.cancelled.set()
    result.fail = fail
    result.blocks.put(NS(tolist=lambda: [0.1, 0.2]))
    result.blocks.put(None)
    return result


class Stream:
    def __init__(self, owner, mode="normal"):
        self.owner, self.mode = owner, mode
        self.audio, self.updates, self.stops, self.closed = [], 0, 0, False

    def add_listener(self, listener):
        self.listener = listener

    def start(self):
        if self.mode == "raise":
            raise RuntimeError("native failure")
        self.listener(NS(line=NS(line_id=2, start_time=2, text="second")))
        self.listener(NS(line=NS(line_id=1, start_time=0, text="first draft")))
        self.listener(NS(line=NS(line_id=1, start_time=0, text="first")))

    def add_audio(self, values, sample_rate):
        assert sample_rate == 16000
        self.audio.extend(values)
        if self.mode == "cancel":
            self.owner.cancelled.set()

    def update_transcription(self):
        self.updates += 1

    def stop(self):
        self.stops += 1
        if self.mode == "error":
            self.listener(type("Error", (), {"error": RuntimeError("decode")})())
        return NS(lines=[NS(text="first"), NS(text="second")])

    def close(self):
        self.closed = True


for mode in ("normal", "cancel", "error", "raise"):
    hold = capture(released=True)
    stream = Stream(hold, mode)
    speech = NS(create_stream=lambda update_interval: stream)
    with patch.object(voice, "emit") as emit:
        try:
            voice.transcribe_capture(speech, hold)
        except RuntimeError:
            assert mode == "raise"
        finals = [call for call in emit.call_args_list if call.args[0] == "final"]
        assert len(finals) == (1 if mode == "normal" else 0)
        if finals:
            assert finals[0].kwargs["text"] == "first second"
            partials = [call.kwargs["text"] for call in emit.call_args_list
                        if call.args[0] == "partial"]
            assert partials == ["second", "first draft second", "first second"]
    assert stream.closed
    assert stream.updates == 0  # Released backlog must not trigger obsolete previews.
    assert stream.stops == (0 if mode in ("cancel", "raise") else 1)
    assert bool(hold.failures) == (mode == "error")

hold = capture(cancelled=True)
stream = Stream(hold)
voice.feed_session(stream, hold)
assert not stream.audio and not stream.updates

# A caught-up hold gets a preview, then respects the wall-clock cooldown.
hold = capture()
hold.blocks = NS(get=iter([NS(tolist=lambda: [0.1]), NS(tolist=lambda: [0.2]), None]).__next__,
                 empty=lambda: True)
stream = Stream(hold)
with patch.object(voice.time, "monotonic", return_value=1):
    voice.feed_session(stream, hold)
assert stream.audio == [0.1, 0.2] and stream.updates == 1
print("PASS voice drain, preview cooldown, revisions, cancellation, errors and cleanup")

class AudioBlock:
    def __init__(self, amplitude):
        self.amplitude = amplitude

    def __len__(self):
        return voice.BLOCK

    def __mul__(self, other):
        return self.amplitude * other.amplitude

    def tolist(self):
        return [self.amplitude]


with patch.dict(sys.modules, {"numpy": NS(mean=lambda value: value, sqrt=math.sqrt), "webrtcvad": None}), \
        patch.object(voice, "emit") as emit:
    hold = voice.Capture("hands-free", hands_free=True)
    quiet, isolated = AudioBlock(0), AudioBlock(.1)
    spoken = [AudioBlock(.1) for _ in range(5)]
    idle_frames = voice.RATE * voice.LIMIT // voice.BLOCK + 1
    waiting = [quiet] * idle_frames + [isolated] * 3 + [quiet] * 13
    onset = [spoken[0]] + [quiet] * 12 + spoken[1:3]
    for block in waiting + onset:
        assert hold.add(block)
        assert hold.blocks.empty()
    assert hold.samples == 0
    for block in (*spoken[3:], quiet):
        assert hold.add(block)
    expected = [quiet] * 6 + onset + [*spoken[3:], quiet]
    assert [hold.blocks.get_nowait() for _ in expected] == expected
    assert hold.blocks.empty()
    assert hold.samples == len(expected) * voice.BLOCK
    assert emit.call_count == len(waiting) + len(onset) + 3
    manual = voice.Capture("manual")
    assert manual.add(quiet) and manual.blocks.get_nowait() is quiet
    hold.samples = voice.LIMIT * voice.RATE
    assert not hold.add(quiet) and hold.cancelled.is_set()
print("PASS hands-free silent wait, speech preroll, utterance cap and manual audio delivery")

# Drive the PipeWire read loop with synthetic blocks while final decoding is blocked.
class Recorder:
    def __init__(self):
        self.incoming = queue.Queue()
        self.terminated = False
        self.stdout = NS(read=self.read, close=lambda: None)

    def read(self, size):
        item = self.incoming.get(timeout=5)
        if isinstance(item, threading.Event):
            item.set()
            item = self.incoming.get(timeout=5)
        return item

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self):
        self.terminated = True
        self.incoming.put(b"")

    def wait(self, timeout):
        assert self.terminated


recorder = Recorder()
quiet, soft, first, second = map(AudioBlock, (0, .003, .1, .2))
synthetic = [quiet, soft, first, second]
fake_numpy = NS(mean=lambda value: value, sqrt=math.sqrt,
                frombuffer=lambda raw, dtype: NS(copy=lambda: synthetic[raw[0]]))
decoded, replies, events = queue.Queue(), queue.Queue(), queue.Queue()


def send(blocks):
    for block in blocks:
        recorder.incoming.put(bytes([synthetic.index(block)]) * (voice.BLOCK * 4))


def transcribe(utterance, partial):
    partial("preview")
    decoded.put(list(iter(utterance.blocks.get, None)))
    reply = replies.get(timeout=5)
    partial("late preview")
    return reply


with patch.dict(sys.modules, {"numpy": fake_numpy, "webrtcvad": None}), \
        patch.object(voice.subprocess, "Popen", return_value=recorder) as popen, \
        patch.object(voice, "emit", side_effect=lambda event, identity, **data:
                     events.put((event, identity, data)) if event != "level" else None) as emit:
    hold = voice.Capture("continuous", hands_free=True, continuous=True)
    decoder = threading.Thread(target=voice.transcribe_capture, args=(NS(transcribe=transcribe), hold),
                               daemon=True)
    hold.thread.start()
    decoder.start()
    assert events.get(timeout=5)[:2] == ("listening", hold.id)
    pause = [quiet] * voice.PAUSE_BLOCKS
    first_turn = [quiet] * 5 + [soft] + [first] * 4 + pause[:-1] + [first] + pause
    second_turn = [soft] + [second] * 4 + pause
    idle_frames = voice.RATE * voice.LIMIT // voice.BLOCK + 1
    caught_up = threading.Event()
    send([quiet] * idle_frames)
    recorder.incoming.put(caught_up)
    assert caught_up.wait(5) and hold.blocks.empty() and events.empty()

    send(first_turn)
    assert decoded.get(timeout=5) == first_turn
    send(second_turn)
    caught_up.clear()
    recorder.incoming.put(caught_up)
    assert caught_up.wait(5) and not recorder.terminated
    replies.put("first command")
    assert decoded.get(timeout=5) == second_turn
    replies.put("")
    finals = []
    while len(finals) < 2:
        event, identity, data = events.get(timeout=5)
        assert identity == hold.id and event in ("partial", "final")
        if event == "final":
            finals.append(data)
    assert [data["text"] for data in finals] == ["first command", ""]
    assert all(isinstance(data["finalMs"], int) and data["finalMs"] >= 0 for data in finals)
    assert hold.samples == 0 and hold.blocks.empty() and not recorder.terminated
    assert sum(call.args[0] == "level" for call in emit.call_args_list) == idle_frames + len(first_turn + second_turn)
    send(second_turn)
    assert decoded.get(timeout=5) == second_turn
    hold.stop()
    replies.put("discarded")
    decoder.join(5)
    hold.thread.join(5)
    assert not decoder.is_alive() and not hold.thread.is_alive()
    assert recorder.terminated and popen.call_count == 1
    assert events.get_nowait()[:2] == ("partial", hold.id) and events.empty()

with patch.dict(sys.modules, {"numpy": fake_numpy, "webrtcvad": None}), patch.object(voice, "emit") as emit:
    hold = voice.Capture("cap", hands_free=True, continuous=True)
    for _ in range(voice.RATE * voice.LIMIT // voice.BLOCK):
        assert hold.add(first)
    assert hold.samples == 0 and not hold.cancelled.is_set()
    assert hold.add(second)
    for _ in range(voice.RATE * voice.LIMIT // voice.BLOCK):
        assert hold.blocks.get_nowait() is first
    assert isinstance(hold.blocks.get_nowait(), voice.UtteranceEnd)
    assert hold.blocks.get_nowait() is second

    hold = voice.Capture("cpu", hands_free=True, continuous=True)
    for block in first_turn + second_turn:
        assert hold.add(block)
    hold.blocks.put_nowait(None)
    streams = [Stream(hold), Stream(hold)]
    emit.reset_mock()
    next_stream = iter(streams)
    voice.transcribe_capture(NS(create_stream=lambda update_interval: next(next_stream)), hold)
    assert all(stream.stops == 1 and stream.closed for stream in streams)
    assert [stream.audio for stream in streams] == [[block.amplitude for block in turn]
                                                    for turn in (first_turn, second_turn)]
    assert sum(call.args == ("final", hold.id) for call in emit.call_args_list) == 2

    for end in ("cancel", "fail"):
        hold = voice.Capture("discard", hands_free=True, continuous=True)
        for block in second_turn:
            assert hold.add(block)
        def cancelled_transcript(utterance, partial):
            assert list(iter(utterance.blocks.get, None)) == second_turn
            if end == "fail":
                hold.fail("decode failure")
            else:
                hold.cancel()
            partial("discarded")
            return "discarded"
        emit.reset_mock()
        voice.transcribe_capture(NS(transcribe=cancelled_transcript), hold)
        assert [call.args[0] for call in emit.call_args_list] == (["error"] if end == "fail" else [])
print("PASS continuous capture, pause and cap boundaries, empty final, stop, cancel and failure")

# Reinstallation must verify cached bytes and preserve the selected model on failure.
class ModelArch(IntEnum):
    SMALL_STREAMING = 4

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    previous, downloaded = root / "previous", root / "downloaded"
    previous.mkdir(); downloaded.mkdir()
    asset = downloaded / "asset.ort"
    asset.write_bytes(b"abc")
    alias = root / "selected"
    alias.symlink_to(previous)
    manifest = {"groups": [{"files": [{"name": "asset.ort", "size": 3,
                 "checksum_type": "crc32c", "checksum": "verified"}]}]}
    modules = {
        "moonshine_voice": NS(ModelArch=ModelArch),
        "moonshine_voice.download": NS(
            find_model_info=lambda language, arch: {},
            download_model_from_info=lambda *args, **kwargs: (downloaded, ModelArch.SMALL_STREAMING)),
        "moonshine_voice.download_file": NS(
            crc32c_file=lambda file: "verified" if file.read_bytes() == b"abc" else "wrong"),
        "moonshine_voice.moonshine_api": NS(
            moonshine_get_stt_dependencies_string=lambda *args: json.dumps(manifest)),
    }
    with patch.dict(sys.modules, modules), patch.object(voice, "MODEL", alias):
        voice.download_model()
        assert alias.resolve() == downloaded
        for invalid in (b"xyz", b"wrong size"):
            alias.unlink(); alias.symlink_to(previous)
            asset.write_bytes(invalid)
            try:
                voice.download_model()
            except RuntimeError as exc:
                assert "integrity check failed" in str(exc)
            else:
                raise AssertionError("Corrupt cached asset accepted")
            assert alias.resolve() == previous
            assert not alias.with_name(".small-streaming-en.tmp").exists()
print("PASS cached model integrity and preservation of the selected model on failure")

with tempfile.TemporaryDirectory() as directory:
    result = subprocess.run([sys.executable, str(Path(voice.__file__)), "--status"],
                            env=dict(os.environ, XDG_DATA_HOME=directory, XDG_CACHE_HOME=directory),
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["installed"] is False
    assert not list(Path(directory).iterdir())
print("PASS voice installation status checks a fresh home without creating files or loading a model")

from qml import run
run('''import QtQuick
import Quickshell
import "modules/settings" as Settings
import qs.services
ShellRoot {
    FloatingWindow {visible:false;implicitWidth:480;implicitHeight:300;Settings.VoiceSettings {anchors.fill:parent}}
    Timer {interval:600;running:true;onTriggered:{
        if(Voice.checking)throw new Error("Installation status did not finish");
        Voice.install();
        if(Voice.installing)throw new Error("Preview launched system installation");
        console.log("VOICE SETUP CHECK PASS");Qt.quit();
    }}
}
''', 'VOICE SETUP CHECK PASS')
