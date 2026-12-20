"""Local Whisper streaming previews and final recognition on the Vulkan device."""
import ctypes
import hashlib
import os
from pathlib import Path
import sysconfig

MODEL = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/"modesty/voice/ggml-small.en-q5_1.bin"
SHA256 = "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30"
VOCABULARY = "T3 Code. Zen Browser. Antigravity. Spotify. Workspace. Vibe mode. Development mode. Media playback. Music. Volume. Brightness."
RATE = 16000


class Whisper:
    def __init__(self):
        with MODEL.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
                raise ValueError("Invalid Whisper model")
        driver = Path("/usr/share/vulkan/icd.d/nvidia_icd.json")
        if driver.exists() and Path("/dev/nvidia0").exists():
            os.environ.setdefault("VK_DRIVER_FILES", str(driver))
        import numpy as np
        import webrtcvad
        # Source-built wheels can retain a temporary RUNPATH after the build is removed.
        library = Path(sysconfig.get_path("platlib"))
        for name in ("ggml-base", "ggml-cpu", "ggml-vulkan", "ggml", "whisper"):
            ctypes.CDLL(library / f"lib{name}.so")
        from pywhispercpp.model import Model
        self.model = Model(str(MODEL), context_params={"use_gpu": True, "flash_attn": True},
                           n_threads=2, language="en", no_context=True, print_progress=False,
                           print_realtime=False, no_timestamps=True, single_segment=True,
                           temperature_inc=0.0, greedy={"best_of": 1}, suppress_nst=True)
        # Compile shaders before reporting ready, never on the first real command.
        self.model.transcribe(np.zeros(RATE, dtype=np.float32), audio_ctx=640)

    def close(self):
        self.model = None

    def transcribe(self, capture, partial):
        import numpy as np
        import webrtcvad
        detector = webrtcvad.Vad(1)
        blocks, completed = [], []
        total = voiced = quiet = 0
        due = .65
        last_text = ""
        last_size = 0
        last_decode = ""

        def decode():
            if voiced < 12 or capture.cancelled.is_set():
                return ""
            # Reserve two seconds beyond the end. Full context covers a 30s window.
            segments = self.model.transcribe(np.concatenate(blocks), audio_ctx=640 if total < 10*RATE else 0,
                                             initial_prompt=VOCABULARY, extract_probability=True)
            return " ".join(s.text.strip() for s in segments if s.probability >= .40 and s.text.strip())

        while not capture.cancelled.is_set():
            block = capture.blocks.get()
            if block is None:
                break
            blocks.append(block)
            total += len(block)
            pcm = (np.clip(block, -1, 1) * 32767).astype("<i2")
            for i in range(0, len(pcm) - 159, 160):
                frame = pcm[i:i+160]
                if detector.is_speech(frame.tobytes(), RATE) and np.max(np.abs(frame.astype(np.int32))) > 170:
                    voiced += 1
                    quiet = 0
                else:
                    quiet += 1
            # Split long dictation at a pause. Bound memory even without a pause.
            split = total >= 25*RATE or (total >= 12*RATE and quiet >= 40)
            preview = (voiced >= 12 and total >= due*RATE and capture.blocks.empty()
                       and not capture.released.is_set())
            if not split and not preview:
                continue
            last_decode = decode()
            last_size = total
            text = " ".join(filter(None, [*completed, last_decode]))
            if text and text != last_text and not capture.cancelled.is_set():
                partial(text)
                last_text = text
            if split:
                if last_decode:
                    completed.append(last_decode)
                blocks.clear()
                total = voiced = quiet = last_size = 0
                last_decode = ""
            due = total/RATE + .40
        if capture.cancelled.is_set():
            return ""
        tail = last_decode if last_size == total else decode()
        return " ".join(filter(None, [*completed, tail]))
