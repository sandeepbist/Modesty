"""Run one approved, private-window session of walidboulanouar/freefall."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

VERSION = "0.3.0"
URL = f"https://github.com/walidboulanouar/freefall/releases/download/v{VERSION}/Freefall-linux-x86_64.AppImage"
SHA256 = "40750bd353c954faa61611cdf4afc6e819dec972d1028a6199eb9b20e6834327"
BINARY = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "modesty" / f"freefall-{VERSION}.AppImage"

LEGACY = re.compile(r"free ?fall\b[,: ]*(?:(guide|do|background)\b[,: ]*)?(.*)", re.I | re.S)
POLITE = re.compile(r"^(?:please\b[, ]+)?(?:(?:can|could|would|will) you )?(?:please\b[, ]+)?", re.I)
SURFACE = r"(?:this|the (?:active|current)) (?:app(?:lication)?|window|page|screen|tab|form|dialog)"
WINDOW_SCOPE = rf"(?:(?:in|on|inside|within) {SURFACE}|here)"
FIELD = r"(?:field|(?:text|search|input) box|text area)"
CONTROL_LABEL = r'''(?:(?:"[^"]+"|“[^”]+”|(?!and |or )[\w'’-]+) ){0,8}'''
CONTROL = rf"{CONTROL_LABEL}(?:button|link|menu(?: item)?|tab|icon|checkbox|toggle|dropdown|{FIELD})"
TYPED_TEXT = r'''(?:"[^"]+"|“[^”]+”|(?:(?!\b(?:in|into)\b)[^"“”])+)'''
GUIDANCE = re.compile(
    rf"(?:(?:guide|walk) me through (?:{SURFACE}|.+ {WINDOW_SCOPE})"
    rf"|help me (?:navigate|use|with) {SURFACE}"
    rf"|show me how to .+ {WINDOW_SCOPE}"
    rf"|where(?: is| are|['’]s| can i find| do i find) {CONTROL} {WINDOW_SCOPE}"
    rf"|(?:find|show me) {CONTROL} {WINDOW_SCOPE}"
    rf"|show me where (?:to find {CONTROL}|{CONTROL} (?:is|are)) {WINDOW_SCOPE})", re.I
)
WINDOW_ACTION = re.compile(
    rf"(?:(?P<click>(?:(?:double|right)[ -])?click (?:on )?{CONTROL}(?: {WINDOW_SCOPE})?"
    r"|(?:click|press|select) (?:on )?(?!.*\b(?:and|or)\b)[\w'’-]+(?: [\w'’-]+){0,3})"
    rf"|scroll (?:up|down|left|right|to the (?:top|bottom))(?: (?:a bit|a little))?(?: {WINDOW_SCOPE})?"
    rf"|(?:type|enter) {TYPED_TEXT} (?:in|into) {CONTROL_LABEL}{FIELD}(?: {WINDOW_SCOPE})?)", re.I
)
NON_WINDOW_REQUEST = re.compile(
    r"[\r\n`<>;|]|&&|\$\(|\b(?:if|unless|suppose|imagine|hypothetically|not|never|without|except|then)\b|n['’]t\b"
    r"|\b(?:when|once|after|before) (?:i|you|we)\b"
    r"|\b(?:and|or) (?:click|type|scroll|enter|run|execute|press|open|launch|stop)\b"
    r"|\b(?:terminal|shell|command prompt|sudo|bash|zsh|powershell)\b"
    r"|\bhow to (?:run|execute)\b"
    r"|\b(?:run|execute) (?:a |the )?(?:commands?|scripts?)\b", re.I
)


def _request(query, *, single_click=False):
    task = query.strip()
    if NON_WINDOW_REQUEST.search(task):
        return None
    prefix = LEGACY.fullmatch(task)
    if prefix:
        task = prefix[2].strip()
        if (task.startswith(('"', "'", "“", "‘")) or re.match(r"(?:run|execute)\b", task, re.I)
                or re.fullmatch(r"(?:stop|cancel|end)(?: (?:it|(?:the )?(?:session|window control)))?[.!?]*", task, re.I)):
            return None
        mode = "guide" if (prefix[1] or "guide").casefold() == "guide" else "background"
        return mode, task if task.strip(".!?") else ""
    text = " ".join(task.split())
    polite = POLITE.match(text)
    text = text[polite.end():].rstrip(".!?")
    trailing_please = re.search(r",? please$", text, re.I)
    if trailing_please:
        text = text[:trailing_please.start()]
    if GUIDANCE.fullmatch(text):
        return "guide", task
    action = WINDOW_ACTION.fullmatch(text)
    if action and (not task.endswith("?") or polite[0] or trailing_please):
        return ("select" if single_click and action["click"] else "background"), task
    return None


def window_mode(query, *, single_click=False):
    request = _request(query, single_click=single_click)
    return request[0] if request else None


def matches(query):
    return window_mode(query) is not None


def verified(path):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == SHA256


def install(source=None):
    if verified(BINARY):
        return
    BINARY.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BINARY.parent) as folder:
        path = Path(folder) / "freefall"
        with (open(source, "rb") if source else urlopen(URL, timeout=90)) as response, path.open("wb") as output:
            shutil.copyfileobj(response, output)
        if not verified(path):
            raise ValueError("Window control download failed SHA-256 verification.")
        path.chmod(0o700)
        path.replace(BINARY)


def active_window():
    window = json.loads(subprocess.check_output(["hyprctl", "-j", "activewindow"], timeout=2))
    if (not window.get("address") or not window.get("class") or type(window.get("pid")) is not int
            or window["pid"] <= 0 or window["class"].casefold() in {"quickshell", "modesty"}):
        raise ValueError("Focus the app you want to share before opening Luma.")
    return {k: window.get(k) for k in ("class", "title", "pid", "address", "stableId")}


def proposal(query, model):
    request = _request(query)
    if request is None:
        return None
    return review(*request, model)


def review(mode, task, model):
    if not task:
        return {"message": "Give Luma a task, like “Guide me through this app” or “Scroll down on this page.”"}
    if not BINARY.is_file():
        return {"message": "Install window control from Voice settings first."}
    target = active_window()
    title = " ".join((target.get("title") or "").split())
    window = f"{title} ({target['class']})" if title else target["class"]
    verb = "Guide only" if mode == "guide" else "Allow background actions, including clicks and typing"
    return {"op": "freefall", "mode": mode, "target": target, "task": task,
            "model": model, "review": True,
            "label": (f"{verb} in {window}\n{task}\n"
                      f"The window you pick and this task go to Google Gemini ({model}). "
                      "Choose the window above. Wayland cannot verify the match.")}


def stop(process):
    if process is None or process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    except ProcessLookupError:
        pass


def check_target(target):
    if active_window() != target:
        raise ValueError("The focused window changed. Request window control again.")
    clients = json.loads(subprocess.check_output(["hyprctl", "-j", "clients"], timeout=2))
    windows = [c for c in clients if c.get("mapped") and c.get("pid") == target["pid"]]
    if len(windows) != 1 or windows[0].get("address") != target["address"]:
        raise ValueError("Window control needs one visible window for this app. Close extra windows and try again.")


def run(action, key, *, fixture=False):
    if not verified(BINARY):
        raise ValueError("Window control is missing or damaged. Reinstall it in Voice settings.")
    if not fixture and (not key or action["mode"] not in {"background", "guide"}):
        raise ValueError("Window control requires an approved task and a Google Gemini key in Luma settings.")
    if not fixture:
        check_target(action["target"])
    # A server already listening on the default port must never receive this task.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        address = sock.getsockname()
    url = f"ws://127.0.0.1:{address[1]}/v1/session"
    provider = "fake:demo" if fixture else "gemini:" + action["model"]
    brain = client = None
    with tempfile.TemporaryDirectory(prefix="luma-freefall-") as home:
        env = {k: os.environ[k] for k in ("PATH", "LANG", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
               "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY") if k in os.environ}
        env.update(HOME=home, FREEFALL_OWNER_TOKEN=secrets.token_hex(32), FREEFALL_OWNER_BRAIN=url)
        previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        try:
            brain = subprocess.Popen([BINARY, "brain", "--port", str(address[1]), "--provider", provider,
                                      "--decider", "local", "--only-named-hosted"],
                                     env={**env, "GEMINI_API_KEY": key}, start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(120):
                if brain.poll() is not None:
                    raise ValueError("Window control could not start. Check AppImage and FUSE support.")
                try:
                    with socket.create_connection(address, timeout=.1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise ValueError("Window control took too long to start.")
            # Consent is scoped to the reviewed provider, task and window. Its
            # receipt lives in the temporary home and expires with this process.
            if not fixture:
                check_target(action["target"])
            target = "FixtureApp" if fixture else f"pid:{action['target']['pid']}"
            client = subprocess.Popen([BINARY, "client", "--brain", url, "--mode", action["mode"],
                                       "--private", target, "--max-width", "1280", "--seconds", "90",
                                       "--fake" if fixture else "--yes", "--text", action["task"]],
                                      env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
            output, errors = client.communicate(timeout=220)
            if "confirm false:" in output or "command failed or denied" in output:
                raise ValueError("Window control stopped on an unapproved action. Check the selected app before continuing.")
            if "stopped: Esc pressed twice" in output:
                return "Window control stopped."
            if client.returncode or "first capture sent no frame" in output or " ok=false" in output:
                if "shortcut" in errors.lower() or "stop monitor" in errors.lower():
                    raise ValueError("The desktop could not register the window control stop shortcut. Try asking for guidance.")
                raise ValueError("Window control could not finish. Check the window picker, portal permissions and model access.")
            if "brain verified:" not in output:
                raise ValueError("Could not confirm the private window session.")
            replies = [line[5:].strip() for line in output.splitlines() if line.startswith("say: ")]
            return "\n".join(replies)[:6000] or "Window control ended. Check the selected app for results."
        except subprocess.TimeoutExpired as error:
            raise ValueError("Window control timed out and stopped.") from error
        finally:
            stop(client)
            stop(brain)
            signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--install"]:
        install(*sys.argv[2:])
        print("Window control installed and verified.")
    elif sys.argv[1:] == ["--check"]:
        print(run({"mode": "dry-run", "task": "Show a dry run"}, "", fixture=True))
    else:
        print("ready" if verified(BINARY) else "missing")
