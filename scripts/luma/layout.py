"""Apply an approved layout using desktop entries and observed Hyprland windows."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from .modes import validate


def hypr(*args):
    return subprocess.check_output(["hyprctl", *args], text=True, timeout=3).strip()


def windows():
    return [w for w in json.loads(hypr("-j", "clients")) if w.get("mapped")]


def identities(identifier):
    import gi
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix
    stem = identifier.removesuffix(".desktop")
    entry = GioUnix.DesktopAppInfo.new(stem + ".desktop")
    if entry is None or not entry.should_show():
        raise ValueError(f"{stem} is no longer available in the launcher.")
    return {value.casefold() for value in (stem, entry.get_startup_wm_class()) if value}


def match_window(clients, classes, name):
    def matches_app(w):
        if any((w.get(k) or "").casefold() in classes for k in ("class", "initialClass")):
            return True
        # Same classless Wayland fallback as the music rule in hyprland/rules.lua.
        return ("spotify" in classes and not w.get("class") and not w.get("initialClass")
                and _special(w.get("workspace", {})) == "special:music"
                and w.get("initialTitle") in {"Spotify", "Spotify Free"})
    matches = [w for w in clients if matches_app(w)]
    if len(matches) > 1:
        raise ValueError(f"Multiple {name} windows are open. Select one window and try again.")
    if matches and not re.fullmatch(r"0x[a-fA-F0-9]+", matches[0].get("address", "")):
        raise ValueError("Invalid window address.")
    return matches[0] if matches else None


def dispatch(action):
    if hypr("eval", "hl.dispatch(hl.dsp." + action + ")") != "ok":
        raise ValueError("Hyprland refused the desktop change.")


def apply_layout(apps, catalog, terminal):
    validate(apps, catalog)
    original = json.loads(hypr("-j", "activewindow")).get("address")
    clients = windows()
    targets = []
    for app in apps:
        name = catalog[app["id"]]
        classes = identities(app["id"])
        if any(classes & other for _, other, _ in targets):
            raise ValueError("Two apps share the same window identity.")
        targets.append((name, classes, match_window(clients, classes, name)))

    launcher = Path(__file__).resolve().parents[1] / "launch-app.py"
    for app, (name, _, current) in zip(apps, targets):
        if not current:
            result = subprocess.run([sys.executable, str(launcher), app["id"], terminal],
                                    capture_output=True, timeout=5)
            if result.returncode:
                raise ValueError(f"Could not launch {name}.")
    # Launch all missing apps before waiting, then resolve a single coherent set.
    deadline = time.monotonic() + 12
    while True:
        clients = windows()
        resolved = [match_window(clients, classes, name) for name, classes, _ in targets]
        if all(resolved):
            break
        if time.monotonic() >= deadline:
            raise ValueError(f"Waiting for {targets[resolved.index(None)][0]} timed out.")
        time.sleep(.12)

    focus = None
    for app, window, (name, _, prior) in zip(apps, resolved, targets):
        if prior and (window["address"], window.get("pid")) != (prior["address"], prior.get("pid")):
            raise ValueError(f"The {name} window changed.")
        address = window["address"]
        number = app["workspace"]
        if number and window["workspace"].get("id") != number:
            dispatch(f'window.move({{window="address:{address}",workspace="{number}",follow=false}})')
        if not app["background"] and not focus:
            focus = address
    if not focus and any(not current for _, _, current in targets):
        focus = original
    if focus and re.fullmatch(r"0x[a-fA-F0-9]+", focus) and json.loads(hypr("-j", "activewindow")).get("address") != focus:
        dispatch(f'focus({{window="address:{focus}"}})')
    for attempt in range(10):
        current = {w["address"]: w for w in windows()}
        placed = all(w["address"] in current and (not a["workspace"] or
                     current[w["address"]]["workspace"].get("id") == a["workspace"])
                     for a, w in zip(apps, resolved))
        if placed and (not focus or json.loads(hypr("-j", "activewindow")).get("address") == focus):
            return "Layout applied."
        time.sleep(.06)
    raise ValueError("Could not verify every workspace and the focused window.")


PARKED = "special:luma"
CONTROLS = {
    "workspace_switch": ("Switch to", ("workspace",)),
    "window_minimize": ("Minimize", ("id",)),
    "window_restore": ("Restore", ("id",)),
    "window_focus": ("Focus", ("id",)),
    "window_move": ("Move", ("id", "workspace")),
}


def check_control(name, args):
    if name not in CONTROLS or not isinstance(args, dict) or set(args) != set(CONTROLS[name][1]):
        raise ValueError("Invalid desktop action.")
    number = args.get("workspace")
    if "workspace" in args and (type(number) is not int or not 1 <= number <= 99):
        raise ValueError("Use a workspace number from 1 to 99.")
    identifier = args.get("id", "")
    if not isinstance(identifier, str) or identifier and not re.fullmatch(r"[\w.+-]+", identifier):
        raise ValueError("Use an installed desktop app ID.")


def _verify(check):
    for _ in range(10):
        if check():
            return
        time.sleep(.06)
    raise ValueError("Could not verify the desktop change.")


def _special(workspace):
    value = workspace.get("address") or workspace.get("name", "")
    return value if isinstance(value, str) and value.startswith("special:") else ""


def _visible_specials():
    return {_special(m.get("specialWorkspace") or {}) for m in json.loads(hypr("-j", "monitors"))}


def _active():
    return json.loads(hypr("-j", "activewindow")).get("address")


def _focused_desktop():
    monitor = next((m for m in json.loads(hypr("-j", "monitors")) if m.get("focused")), {})
    return monitor.get("activeWorkspace", {}).get("id"), _special(monitor.get("specialWorkspace") or {})


def _hide_special(name,send=dispatch):
    if not re.fullmatch(r"special:[\w.-]+", name):
        raise ValueError("Unsupported special workspace.")
    send(f'workspace.toggle_special("{name[8:]}")')


def execute(name, args, *, expected=None):
    check_control(name, args)
    number = args.get("workspace")
    if name == "workspace_switch":
        if _focused_desktop()[0] != number:
            dispatch(f'focus({{workspace="{number}"}})')
            _verify(lambda: _focused_desktop()[0] == number)
        current, overlay = _focused_desktop()
        if current == number and overlay:
            _hide_special(overlay)
        _verify(lambda: _focused_desktop() == (number, ""))
        return f"Switched to workspace {number}."

    clients = windows()
    identifier = args["id"]
    if identifier:
        window = match_window(clients, identities(identifier), identifier)
    elif name == "window_restore":
        parked = [w for w in clients if _special(w["workspace"]) == PARKED]
        if len(parked) != 1:
            raise ValueError("Name the app to restore.")
        window = parked[0]
    else:
        active = _active()
        window = next((w for w in clients if active and w.get("address") == active), None)
    if not window:
        raise ValueError("No matching window is open." if identifier else "No active window.")
    address = window.get("address")
    if not isinstance(address, str) or not re.fullmatch(r"0x[a-fA-F0-9]+", address):
        raise ValueError("Invalid window address.")
    send = dispatch
    target = f'window="address:{address}"'
    if expected is not None:
        from . import navigation
        stable = window.get("stableId")
        if (not isinstance(expected,dict) or type(window.get("pid")) is not int
                or not isinstance(stable,str) or not re.fullmatch(r"[a-f0-9]+",stable)
                or any(window.get(k)!=expected.get(k) for k in ("address","stableId","pid"))):
            raise ValueError("Focus changed. Try again in the target window.")
        target = 'window=selector'

        def send(action):
            navigation._dispatch(window,action,lambda:True)
    special = _special(window["workspace"])
    minimize = name == "window_minimize"
    restore = name == "window_restore"
    # Music and other scratchpads have their own keybinds. Keep those windows there.
    if special and special != PARKED and name != "window_move":
        if not re.fullmatch(r"special:[\w.-]+", special):
            raise ValueError("Unsupported special workspace.")
        if minimize:
            if special in _visible_specials():
                if sum(_special(w["workspace"]) == special for w in clients) > 1:
                    raise ValueError("This workspace contains other windows.")
                if _focused_desktop()[1] != special:
                    raise ValueError("Focus the app's monitor first.")
                _hide_special(special,send)
        else:
            if special not in _visible_specials():
                send(f'focus({{workspace="{special}"}})')
            send(f'focus({{{target}}})')
    elif name == "window_focus":
        if special == PARKED:
            raise ValueError("Restore the minimized window first.")
        send(f'focus({{{target}}})')
    else:
        if window.get("pinned") or len(window.get("grouped") or ()) > 1:
            raise ValueError("Unpin or ungroup the window first.")
        if restore:
            if special != PARKED:
                raise ValueError("Choose a minimized window.")
            number = json.loads(hypr("-j", "activeworkspace")).get("id")
            if type(number) is not int or number <= 0:
                raise ValueError("Select a numbered workspace first.")
        if minimize:
            if PARKED in _visible_specials():
                raise ValueError("Hide the Luma workspace first.")
            special = PARKED
        destination = PARKED if minimize else str(number)
        if minimize or window["workspace"].get("id") != number:
            send(f'window.move({{{target},workspace="{destination}",follow={str(restore).lower()}}})')

    def verified():
        current = next((w for w in windows() if w.get("address") == address), None)
        if current is None or any(current.get(k) != window.get(k) for k in ("pid", "stableId")):
            return False
        if minimize:
            return _special(current["workspace"]) == special and special not in _visible_specials() and _active() != address
        if number and current["workspace"].get("id") != number:
            return False
        return name == "window_move" or _active() == address

    _verify(verified)
    return {"window_minimize": "Window minimized.", "window_restore": "Window restored.",
            "window_focus": "Window focused.", "window_move": f"Window moved to workspace {number}."}[name]
