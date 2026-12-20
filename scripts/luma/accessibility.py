import json
import time
from urllib.parse import urlsplit
from functools import lru_cache

from . import layout


@lru_cache(maxsize=1)
def api():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError):
        raise ValueError("Install at-spi2-core and python-gobject for window control.") from None
    Atspi.set_timeout(450, 450)
    return Atspi


def focused(*, allow_empty=False):
    w = json.loads(layout.hypr("-j", "activewindow"))
    if allow_empty and w=={}:
        return None
    if not w.get("address") or not w.get("pid") or not w.get("class") or not w.get("title"):
        raise ValueError("Focus the target window first.")
    if w["class"].casefold() in {"quickshell","modesty","pinentry","polkit-gnome-authentication-agent-1"}:
        raise ValueError("Choose an application window.")
    return {k:w.get(k) for k in ("pid","address","stableId","class","title")}


class NoAccessibleWindow(ValueError):
    pass


def frame(target):
    a = api()
    matches = [f for app in a.get_desktop(0) if app and app.get_process_id()==target["pid"]
               for f in app if f and f.get_role() in (a.Role.FRAME,a.Role.WINDOW)
               and f.get_name()==target["title"] and visible(f,a)]
    if not matches:
        raise NoAccessibleWindow("This app has no accessible window.")
    if len(matches)!=1:
        raise ValueError("No unique accessible window. Focus the app and retry.")
    return matches[0]


def visible(node, a):
    state = node.get_state_set()
    return (state.contains(a.StateType.SHOWING) and state.contains(a.StateType.VISIBLE)
            and not state.contains(a.StateType.DEFUNCT) and node.get_role()!=a.Role.PASSWORD_TEXT)


def walk(parent, *, documents=False, mail=False):
    a = api()
    stack = [parent]
    left = 2200
    while stack:
        node = stack.pop()
        if not node or not visible(node,a):
            continue
        yield node
        if node.get_role()==a.Role.DOCUMENT_WEB:
            if documents or node!=parent:
                continue
        if mail and node.get_role()==a.Role.TABLE_ROW and (node.get_attributes() or {}).get("xml-roles")=="row":
            continue
        count = node.get_child_count()
        left -= count
        if count<0 or left<0:
            raise ValueError("Too many controls. Focus a smaller view.")
        stack.extend(node.get_child_at_index(i) for i in reversed(range(count)))


def document(window):
    a = api()
    docs = [node for node in walk(window,documents=True) if node.get_role()==a.Role.DOCUMENT_WEB]
    if len(docs)!=1:
        raise ValueError("Focus a single browser tab.")
    return docs[0]


def gmail(doc):
    url = urlsplit(doc.get_document_attribute_value("DocURL") or "")
    return url.scheme=="https" and url.netloc=="mail.google.com" and url.path.startswith("/mail/")


def identity(node):
    return (node.app.bus_name or "")+":"+node.path


def assert_focused(target, guard):
    guard()
    if focused()!=target:
        raise ValueError("Focus changed. Nothing further entered.")


def editable(node, a):
    attrs = node.get_attributes() or {}
    return (node.get_state_set().contains(a.StateType.EDITABLE) and node.get_role()!=a.Role.PASSWORD_TEXT
            and attrs.get("text-input-type","").lower()!="password"
            and not any(str(attrs.get(k,"")).lower() in ("1","true","password")
                        for k in ("protected","password","hidden","aria-hidden")))


def text(node):
    return api().Text.get_text(node,0,-1).replace("\r\n","\n").strip()


def write(node, value, check, *, append=False):
    a = api()
    if not visible(node,a) or not editable(node,a):
        raise ValueError("The field is no longer editable.")
    before = text(node)
    if before and not append:
        raise ValueError("Field already contains text. Kept it unchanged.")
    check()
    if append and before:
        ok = node.insert_text(a.Text.get_character_count(node), " "+value, len((" "+value).encode()))
    else:
        ok = node.set_text_contents(value)
    if ok:
        expected = (before+" "+value).strip()
        for _ in range(15):
            time.sleep(.055)
            if " ".join(text(node).split())==" ".join(expected.split()):
                return
    raise ValueError("Couldn’t verify the text. Check the field.")


def click(node, check):
    a = api()
    if not visible(node,a) or not node.get_state_set().contains(a.StateType.ENABLED):
        raise ValueError("That control is disabled.")
    label = node.get_name()
    for _ in range(10):
        count = node.get_n_actions()
        if count:
            break
        time.sleep(.08)
    actions = [i for i in range(count) if node.get_action_name(i).casefold() in
               {"click","press","activate","jump","select","open"}]
    if len(actions)!=1:
        raise ValueError("No unique click action.")
    check()
    if not visible(node,a) or node.get_name()!=label:
        raise ValueError("The control changed.")
    if not node.do_action(actions[0]):
        raise ValueError("The app refused that click.")
