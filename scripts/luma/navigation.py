import json
import re
import subprocess

from . import layout


_BROWSERS = {
    "zen", "zen-browser", "app.zen_browser.zen", "firefox", "firefox-esr", "org.mozilla.firefox",
    "chromium", "org.chromium.chromium",
    "google-chrome", "google-chrome-stable", "com.google.chrome",
    "brave-browser", "com.brave.browser",
    "librewolf", "io.gitlab.librewolf-community",
}
_BROWSER_SCOPE = r"(?: (?:in|on) (?:this|the current) (?:browser|page|tab|window)| here)?"
_SHORTCUTS = {
    r"scroll down": ("", "Down"),
    r"scroll up": ("", "Up"),
    r"(?:page down|(?:go|scroll) down (?:a|one) page)": ("", "Page_Down"),
    r"(?:page up|(?:go|scroll) up (?:a|one) page)": ("", "Page_Up"),
    r"(?:go|scroll|jump) to (?:the )?top(?: of (?:this|the) page)?": ("CTRL", "Home"),
    r"(?:go|scroll|jump) to (?:the )?bottom(?: of (?:this|the) page)?": ("CTRL", "End"),
    r"(?:(?:go|switch) to )?(?:the )?next tab": ("CTRL", "Page_Down"),
    r"(?:(?:go|switch) to )?(?:the )?(?:previous|prior) tab": ("CTRL", "Page_Up"),
    r"(?:open (?:a )?)?new tab": ("CTRL", "t"),
    r"(?:go )?back": ("ALT", "Left"),
    r"(?:go )?forward": ("ALT", "Right"),
    r"(?:reload|refresh)(?: (?:this |the )?(?:page|tab))?": ("", "F5"),
}
_WINDOW = r" (?:(?:this|the(?: (?:current|active))?) )?window"
_MODES = {
    rf"maximi[sz]e(?:{_WINDOW})?": (1, "Window is maximized."),
    rf"(?:(?:go )?full ?screen(?:{_WINDOW})?|make{_WINDOW} full ?screen)": (2, "Window is fullscreen."),
    rf"(?:restore{_WINDOW}|unmaximi[sz]e(?:{_WINDOW})?|exit full ?screen)": (0, "Window is in its normal mode."),
}
_IPC_ERRORS = (OSError, subprocess.SubprocessError)


def _target():
    try:
        window = json.loads(layout.hypr("-j", "activewindow"))
        if not isinstance(window, dict) or not window.get("visible") or window.get("hidden"):
            raise ValueError("Focus a visible window first.")
        address, stable_id, pid = (window.get(k) for k in ("address", "stableId", "pid"))
        if (not isinstance(address, str) or not re.fullmatch(r"0x[0-9a-f]+", address)
                or not isinstance(stable_id, str) or not re.fullmatch(r"[0-9a-f]+", stable_id)
                or type(pid) is not int or pid <= 0):
            raise ValueError("Could not identify the active window.")
        candidates = [w for w in layout.windows()
                      if w.get("address") == address or w.get("stableId") == stable_id]
    except (*_IPC_ERRORS, json.JSONDecodeError, AttributeError, TypeError) as error:
        raise ValueError("Could not read the active Hyprland window.") from error
    if len(candidates) > 1:
        raise ValueError("The active window could not be identified uniquely.")
    if not candidates or any(candidates[0].get(k) != window.get(k) for k in (
            "address", "stableId", "pid", "class", "visible", "hidden")):
        raise ValueError("The active window changed. Try again.")
    return window


_BROWSER_KEYS = {"new_tab":("CTRL","t"), "next_tab":("CTRL","Page_Down"), "previous_tab":("CTRL","Page_Up"),
                 "back":("ALT","Left"), "forward":("ALT","Right"), "reload":("","F5"),
                 "scroll_up":("","Up"), "scroll_down":("","Down")}
_WINDOW_STATES = {"maximize":1, "fullscreen":2, "unmaximize":0}
KEYS = {**_BROWSER_KEYS, "page_down":("", "Page_Down"), "page_up":("", "Page_Up"),
        "tab":("","Tab"), "previous_field":("SHIFT","Tab"), "escape":("","Escape"),
        "top":("CTRL","Home"), "bottom":("CTRL","End")}


def available_keys(app):
    return [k for k in KEYS if k not in _BROWSER_KEYS or app.lower() in _BROWSERS]+list(_WINDOW_STATES)


def press(key, guard):
    if key not in KEYS and key not in _WINDOW_STATES:
        raise ValueError("Unsupported navigation key.")
    window = _target()
    if key not in available_keys(window["class"]):
        raise BrowserRequired("Focus a supported browser window first.")
    if key in _WINDOW_STATES:
        accepted = _set_mode(window,_WINDOW_STATES[key],guard)
    else:
        mods, symbol = KEYS[key]
        accepted = _dispatch(window,f'send_shortcut({{window=selector, mods="{mods}", key="{symbol}"}})',guard)
    if not accepted:
        raise ValueError("Navigation cancelled.")


class BrowserRequired(ValueError):
    pass


def run(query, guard):
    text = " ".join(query.lower().split()).rstrip(".!")
    text = re.sub(r"^please,? |,? please$", "", text)
    shortcut = next((keys for pattern, keys in _SHORTCUTS.items()
                     if re.fullmatch(pattern + _BROWSER_SCOPE, text)), None)
    mode = next((state for pattern, state in _MODES.items() if re.fullmatch(pattern, text)), None)
    if shortcut is None and mode is None:
        return None

    window = _target()
    if mode:
        state, receipt = mode
        return receipt if _set_mode(window,state,guard) else "Navigation cancelled."
    if shortcut:
        browser = window.get("class")
        if not isinstance(browser, str) or browser.lower() not in _BROWSERS:
            raise BrowserRequired("Focus a supported browser window first.")
        mods, key = shortcut
        action = f'send_shortcut({{window=selector, mods="{mods}", key="{key}"}})'
        checks = f'or window.class:lower() ~= "{browser.lower()}"'
        chord = (f"{mods}+" if mods else "") + key.replace("_", " ")
        receipt = f"Hyprland accepted the {chord} shortcut."
        return receipt if _dispatch(window, action, guard, checks) else "Navigation cancelled."


def _set_mode(window,state,guard):
    action = f'window.fullscreen_state({{window=selector, action="set", internal={state}, client={state}}})'
    verify = (f'if window.fullscreen ~= {state} or window.fullscreen_client ~= {state} then '
              'return "unverified" end')
    return _dispatch(window, action, guard, verify=verify)


def _dispatch(window, action, guard, checks="", verify="", before=""):
    code = f'''
local window = hl.get_active_window()
if not window or not window.visible or window.hidden
    or window.address ~= "{window["address"]}" or window.stable_id ~= "{window["stableId"]}"
    or window.pid ~= {window["pid"]} {checks} then
    return "changed"
end
local selector = "stableid:{window["stableId"]}"
local target = hl.get_window(selector)
if not target or target.address ~= window.address then return "changed" end
{before}
if not hl.dispatch(hl.dsp.{action}).ok then return "refused" end
{verify}
return "accepted"
'''
    if not guard():
        return False
    try:
        result = layout.hypr("repl", code)
    except _IPC_ERRORS as error:
        raise ValueError("Could not confirm whether Hyprland handled the navigation request.") from error
    if result == "changed":
        raise ValueError("The active window changed. Try again.")
    if result == "unverified":
        raise ValueError("Could not verify the requested window state.")
    if result != "accepted":
        raise ValueError("Hyprland did not confirm the navigation request.")
    return True
