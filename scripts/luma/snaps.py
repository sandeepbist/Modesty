"""Short-lived, local snap experiment. Never persist microphone samples."""
from array import array
from collections import deque
import json
import math
import os
import re
import select
import signal
import subprocess
import sys
import time


def proposal(query):
    text = " ".join(query.casefold().split()).strip(" .!")
    if not re.fullmatch(r"(?:(?:every time|whenever|when) i snap(?: my fingers)?[, ]+"
                        r"(?:toggle )?zoom(?: in)?(?: (?:and |or )?(?:unzoom|(?:zoom )?out))?"
                        r"(?: (?:around|at) (?:the |my )?(?:pointer|cursor))?|(?:start|enable) snap[ -]to[ -]zoom)", text):
        return None
    return {"op": "snaps", "review": True,
            "label": "Snap to zoom · Use the microphone locally for 2 minutes. Sharp sounds can trigger desktop zoom. Tap the pill to stop."}


class Detector:
    """Look for a single bright transient surrounded by quieter 10 ms frames."""
    def __init__(self):
        self.frames = deque(maxlen=11)
        self.cooldown = 0

    def feed(self, samples):
        energy = sum(v * v for v in samples)
        edges = sum((a - b) ** 2 for a, b in zip(samples, samples[1:]))
        self.frames.append((energy, edges, max(map(abs, samples))))
        if self.cooldown:
            self.cooldown -= 1
            return False
        if len(self.frames) < self.frames.maxlen:
            return False
        peak, detail, amplitude = self.frames[5]
        floor = max(160 * 120**2, *(self.frames[i][0] for i in (0, 1, 2, 8, 9, 10)))
        if (peak > floor * 9 and detail > peak * .4 and amplitude**2 * 160 > peak * 11
                and peak >= max(frame[0] for frame in self.frames)):
            self.cooldown = 40
            return True
        return False


def zoom():
    data = subprocess.check_output(["hyprctl", "-j", "getoption", "cursor:zoom_factor"], timeout=1)
    value = float(json.loads(data)["float"])
    if not math.isfinite(value) or not 1 <= value <= 10:
        raise ValueError("Unsupported desktop zoom level.")
    return value


def set_zoom(value):
    expression = f"hl.config({{cursor={{zoom_factor={value:.6f}}}}})"
    if subprocess.check_output(["hyprctl", "eval", expression], text=True, timeout=1).strip() != "ok":
        raise ValueError("Could not change desktop zoom.")


def listen():
    if os.environ.get("MODESTY_PREVIEW") == "1":
        raise ValueError("Microphone unavailable in preview.")
    original = zoom()
    if original >= 2:
        raise ValueError("Return desktop zoom below 2× first.")
    enlarged = False
    detector = Detector()
    block = bytearray()
    deadline = time.monotonic() + 120
    with subprocess.Popen(["pw-record", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16",
                           "--latency", "20ms", "--properties", "application.name=Luma node.name=modesty-luma-snaps", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0) as mic:
        try:
            # Parent closes stdin on cancellation, lock or shell shutdown.
            while time.monotonic() < deadline:
                ready, _, _ = select.select([sys.stdin, mic.stdout], [], [], 1)
                if sys.stdin in ready:
                    return
                if mic.stdout not in ready:
                    continue
                chunk = mic.stdout.read(320 - len(block))
                if not chunk:
                    raise ValueError("Could not read microphone input.")
                block.extend(chunk)
                if len(block) != 320:
                    continue
                detected = detector.feed(array("h", block))
                block.clear()
                if not detected:
                    continue
                if abs(zoom() - (2 if enlarged else original)) > .001:
                    return
                set_zoom(original if enlarged else 2)
                enlarged = not enlarged
                print("in" if enlarged else "out", flush=True)
        finally:
            mic.terminate()
            if enlarged and abs(zoom() - 2) < .001:
                set_zoom(original)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    listen()
