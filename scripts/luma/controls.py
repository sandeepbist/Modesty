import re
import subprocess
import time
import unicodedata

from . import accessibility as access
from .navigation import _BROWSERS


_CLICK_ROLES = {
    "button", "push button", "push button menu", "toggle button", "link", "page tab",
    "menu item", "check menu item", "radio menu item", "check box",
    "radio button", "combo box", "tree item", "list item",
}
_CLICK_ACTIONS = {"activate", "check", "click", "collapse", "expand", "jump", "open",
                  "press", "select", "switch", "toggle", "uncheck"}
_MAX_CONTROLS = 64
_EDITOR_SLOTS = 6
_TERMINAL = re.compile(
    r"\b(?:terminal|console|kitty|alacritty|foot|ghostty|konsole|wezterm|xterm|"
    r"terminator|tilix|blackbox|guake|yakuake|tmux|shell|repl|devtools|source code|code editor|"
    r"code runner|online compiler|debugger|notebook cell|monaco editor|code mirror)\b", re.I
)
_PRIVATE = re.compile(
    r"\b(?:pass ?(?:word|code|phrase|key)|pin(?:entry)?|otp|one.time (?:code|password)|"
    r"verification code|security code|api key|access token|secret|recovery code|"
    r"credit card|card number|cardholder|cvv|cvc|iban|routing number|ssn|"
    r"bitwarden|keepass\w*|1password)\b", re.I
)
_RISK = re.compile(
    r"\b(?:send|submit|post|publish|broadcast|forward|reply|share|invite|upload|"
    r"pay|payment|purchase|buy|checkout|donate|transfer|subscribe|order|"
    r"delete|remove|erase|discard|destroy|trash|wipe|reset|revoke|uninstall|"
    r"run|execute|execution|eval(?:uate)?|debug|install|deploy|shutdown|allow|authori[sz]e|confirm|"
    r"javascript|command|paper plane)(?:s|ed|ing)?\b"
    r"|^(?:ok|yes|done|continue|proceed|finish|go ahead|do it)$", re.I
)


class _Limit(ValueError):
    pass


class _Loading(ValueError):
    pass


class StaleControl(ValueError):
    """The control moved before the app received any input."""


class _Budget:
    def __init__(self):
        self.deadline = time.monotonic() + 2
        self.remaining = 1200

    def check(self):
        if time.monotonic() >= self.deadline:
            raise _Limit("Accessible controls took too long.")

    def visit(self, depth):
        self.check()
        self.remaining -= 1
        if self.remaining < 0 or depth > 48:
            raise _Limit("Too many accessible controls. Focus a smaller view.")


def _words(value):
    value = unicodedata.normalize("NFKC", value)
    value = "".join(c for c in value if unicodedata.category(c) != "Cf")
    return re.sub(r"[^\w]+|_", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value)).strip()


def blocked(value):
    words = _words(value)
    return _PRIVATE.search(words) or _TERMINAL.search(words) or _RISK.search(words)


def _protected_field(value):
    words = _words(value)
    return _PRIVATE.search(words) or _TERMINAL.search(words)


def _exposed(node, a, *, editor_path=False):
    if node is None or not access.visible(node, a):
        return None
    role = node.get_role()
    attrs = node.get_attributes() or {}
    flags = ("hidden", "aria-hidden", "invisible", "protected", "password")
    if (role == a.Role.TERMINAL
            or any(str(attrs.get(k, "")).casefold() in {"1", "true", "yes", "password"} for k in flags)
            or any(_PRIVATE.search(_words(attrs.get(k, "")))
                   for k in ("text-input-type", "input-type", "autocomplete"))
            or attrs.get("autocomplete", "").casefold().startswith("cc-")
            or attrs.get("text-input-type", "").casefold() in {"file", "password"}
            or any(_TERMINAL.search(_words(attrs.get(k, ""))) for k in ("id", "class"))):
        return None
    if role in {a.Role.DIALOG, a.Role.ALERT, a.Role.FORM}:
        reject = _protected_field if editor_path and role==a.Role.FORM else blocked
        if reject(node.get_name() or ""):
            return None
    return role, attrs


def _walk(node, a, budget, path=(), *, find_documents=False, editors_only=False):
    budget.visit(len(path))
    details = _exposed(node, a, editor_path=True)
    if details is None:
        return
    role, _ = details
    if path and role in {a.Role.FRAME, a.Role.WINDOW}:
        return
    if path and role == a.Role.DOCUMENT_WEB:
        if find_documents and not editors_only:
            yield node, path, details
        return
    if role==a.Role.FORM and blocked(node.get_name() or ""):
        editors_only = True
    if not editors_only or (access.editable(node,a) and "Text" in node.get_interfaces()):
        yield node, path, details
    if path and node.get_state_set().contains(a.StateType.EDITABLE):
        return
    count = node.get_child_count()
    if type(count) is not int or count < 0:
        raise ValueError("Invalid accessible control tree.")
    for index in range(count):
        budget.check()
        child = node.get_child_at_index(index)
        if child is None:
            raise _Loading("The accessible control tree changed.")
        edge = index, access.identity(child)
        yield from _walk(child, a, budget, (*path, edge), find_documents=find_documents, editors_only=editors_only)


def toolbar_field(node, a):
    if (not node.get_state_set().contains(a.StateType.FOCUSED) or not access.editable(node,a)
            or not {"Text","EditableText"}.issubset(node.get_interfaces()) or access.text(node)):
        return False
    toolbar = False
    for _ in range(48):
        if not node or _exposed(node,a) is None:
            return False
        role = node.get_role()
        if role == a.Role.FRAME or role == a.Role.WINDOW:
            return toolbar
        if role in (a.Role.DOCUMENT_WEB, a.Role.DIALOG, a.Role.ALERT, a.Role.FORM):
            return False
        toolbar |= role == a.Role.TOOL_BAR
        node = node.get_parent()
    return False


def _scope(target, a, budget):
    if access.focused() != target:
        raise ValueError("The focused window changed.")
    app = target["class"]
    if _TERMINAL.search(_words(app)) or _PRIVATE.search(_words(app)):
        raise ValueError("This application is unavailable for window control.")
    frame = access.frame(target)
    frame.clear_cache()
    if frame.get_name() != target["title"] or _exposed(frame, a) is None:
        raise ValueError("The accessible window changed.")
    native = []
    fields = []
    doc, doc_path = None, ()
    for node, path, details in _walk(frame, a, budget, find_documents=True):
        if details[0] == a.Role.DOCUMENT_WEB:
            if doc is not None:
                raise ValueError("Focus a single visible document.")
            doc, doc_path = node, path
        elif app.casefold() in _BROWSERS and toolbar_field(node,a):
            fields.append((node,path,details))
        elif doc is None:
            native.append((node, path, details))
    if len(fields) == 1:
        return frame, (access.identity(frame),), (), fields
    if doc is None:
        if app.casefold() in _BROWSERS:
            raise _Loading("Focus a single visible document.")
        return frame, (access.identity(frame),), (), native
    scope = access.identity(frame), access.identity(doc), doc.get_document_attribute_value("DocURL")
    return frame, scope, doc_path, _walk(doc, a, budget)


def _control(node, a, details):
    _, attrs = details
    state = node.get_state_set()
    # GTK 4 exposes SENSITIVE without ENABLED for operable widgets.
    if not state.contains(a.StateType.SENSITIVE) or (
            not state.contains(a.StateType.ENABLED) and attrs.get("toolkit")!="GTK"):
        return None
    role = node.get_role_name()
    editable = (
        state.contains(a.StateType.EDITABLE)
        and access.editable(node, a)
        and "Text" in node.get_interfaces()
    )
    if not editable and role not in _CLICK_ROLES:
        return None
    name = node.get_name() or (attrs.get("placeholder-text","") if editable else "")
    label = " ".join(name.split())
    reject = _protected_field if editable else blocked
    if (len(name) > 120 or reject(name) or reject(attrs.get("id", "")) or re.search(r"\S+@\S+|\d(?:[ -]?\d){11,}", name)
            or any(blocked(attrs.get(k, "")) for k in ("action", "href", "type", "html-type"))):
        return None
    click = None
    if not editable and label and "Action" in node.get_interfaces():
        count = node.get_n_actions()
        if count == 0 and role in {"check box","toggle button","radio button"}:
            click = (None, "toggle")
        if 0 < count <= 8:
            actions = [(index, node.get_action_name(index).casefold()) for index in range(count)]
            if any(blocked(action) for _, action in actions):
                return None
            clicks = [(index, action) for index, action in actions if action in _CLICK_ACTIONS]
            if len(clicks) == 1:
                click = clicks[0]
                if blocked(node.get_action_description(click[0]) or ""):
                    return None
    if click is None and not editable:
        return None
    item = {"role": role, "label": label, "editable": editable, "clickable": click is not None,
            "focused": state.contains(a.StateType.FOCUSED)}
    if state.contains(a.StateType.CHECKABLE) or role in {"check box", "toggle button", "radio button"}:
        item["checked"] = state.contains(a.StateType.CHECKED)
    if state.contains(a.StateType.SELECTABLE):
        item["selected"] = state.contains(a.StateType.SELECTED)
    return name, click, item


def _raw_text(node, a):
    length = a.Text.get_character_count(node)
    if type(length) is not int or not 0 <= length <= 65536:
        raise ValueError("Could not verify the field length.")
    value = a.Text.get_text(node,0,length) if length else ""
    if not isinstance(value,str) or len(value)!=length:
        raise ValueError("Could not verify the field contents.")
    return value


def _field(node, a, *, keyboard=False):
    value = _raw_text(node,a)
    if keyboard and node.get_n_selections()!=0:
        raise ValueError("Clear the selection before dictating.")
    if "\ufffc" not in value:
        if keyboard and node.get_caret_offset()!=len(value):
            raise ValueError("Place the caret at the end before dictating.")
        return value
    # Web editors can expose a single object character per paragraph.
    if len(value)>128 or value.strip("\ufffc") or node.get_child_count()!=len(value):
        raise ValueError("Couldn’t verify embedded field content.")
    lines = []
    for index in range(len(value)):
        child = node.get_child_at_index(index)
        if (_exposed(child,a) is None or child.get_role_name()!="paragraph"
                or not access.editable(child,a) or "Text" not in child.get_interfaces()):
            raise ValueError("Couldn’t verify this paragraph.")
        line = _raw_text(child,a)
        if "\ufffc" in line:
            raise ValueError("Couldn’t verify embedded paragraph content.")
        lines.append("" if line=="\n" else line)
        if keyboard and child.get_n_selections()!=0:
            raise ValueError("Clear the selection before dictating.")
    if keyboard and (node.get_caret_offset()!=len(lines)-1 or
                     (lines[-1] and child.get_caret_offset()!=len(lines[-1]))):
        raise ValueError("Place the caret at the end of the last paragraph.")
    return "\n".join(lines)


def _receipt(node, a, expected, check):
    for _ in range(30):
        check()
        node.clear_cache()
        if _exposed(node,a) is None:
            break
        if isinstance(expected,bool):
            if node.get_state_set().contains(a.StateType.CHECKED)==expected:
                return "Checked" if expected else "Unchecked"
        elif access.editable(node,a) and _field(node,a)==expected:
            return "Text verified"
        time.sleep(.04)
    raise ValueError("The app did not confirm the edit. Check the field before continuing.")


def _click_toggle(node, frame, a, check, still_bound):
    from . import pointer

    def locate():
        box = node.get_extents(a.CoordType.WINDOW)
        size = frame.get_size()
        if min(box.width,box.height)<=0:
            raise ValueError("The toggle is not visible.")
        return (size.x,size.y),(box.x+box.width//2,box.y+box.height//2)

    size, point = locate()

    def current():
        if not check():
            raise ValueError("Window control permission was revoked.")
        node.clear_cache()
        if not still_bound() or locate()!=(size,point):
            raise StaleControl("The toggle changed.")
        hit = frame.get_accessible_at_point(*point,a.CoordType.WINDOW)
        for _ in range(48):
            if not hit or hit==frame or _exposed(hit,a) is None:
                break
            if access.identity(hit)==access.identity(node):
                return True
            if hit.get_role_name() in _CLICK_ROLES or hit.get_state_set().contains(a.StateType.EDITABLE):
                break
            hit = hit.get_parent()
        raise StaleControl("The toggle is covered.")

    pointer.click_control(size,point,check,current)


class _Snapshot:
    def __init__(self, target, scope):
        self._target = dict(target)
        self.scope = scope
        self._controls = {}
        self.items = []

    def control_key(self, identifier):
        path, _, _ = self._controls[identifier]
        return self.scope, path[-1][1]

    def same_control(self, other, identifier):
        if self._target!=other._target or self.scope!=other.scope:
            return False
        def identity(view):
            path, (name,click,item), stamp = view._controls[identifier]
            return path,name,click,dict(item,focused=False),stamp
        return (identifier in self._controls and identifier in other._controls
                and identity(self)==identity(other))

    def check_point(self,x,y):
        a = access.api()
        try:
            frame = access.frame(self._target)
            if access.identity(frame)!=self.scope[0]:
                raise ValueError("The visible window changed.")
            size = frame.get_size()
            if size.x<=0 or size.y<=0:
                raise ValueError("Window dimensions unavailable.")
            node = frame.get_accessible_at_point(size.x*x//1000,size.y*y//1000,a.CoordType.WINDOW)
            budget = _Budget()
            doc = None
            while node and node!=frame:
                budget.visit(1)
                details = _exposed(node,a)
                if details is None:
                    raise ValueError("This control is protected.")
                if node.get_role()==a.Role.DOCUMENT_WEB:
                    doc = access.identity(node),node.get_document_attribute_value("DocURL")
                elif (node.get_role_name() in _CLICK_ROLES or node.get_state_set().contains(a.StateType.EDITABLE)
                      or blocked(node.get_name() or "") or any(blocked(details[1].get(k,"")) for k in ("id","action","href"))):
                    raise ValueError("Use the named control for this action.")
                node = node.get_parent()
            if node!=frame or doc!= (self.scope[1:] or None):
                raise ValueError("Couldn’t verify the control in this window.")
        except ValueError:
            raise
        except Exception:
            raise ValueError("Couldn’t verify the control in this window.") from None

    def _resolve(self, frame, a, doc_path, path, typing, budget):
        node = frame
        node.clear_cache()
        if node.get_name() != self._target["title"] or _exposed(node, a) is None:
            raise ValueError("The accessible window changed.")
        for depth, (index, identity) in enumerate(doc_path + path, 1):
            budget.check()
            node = node.get_child_at_index(index)
            if node is not None:
                node.clear_cache()
            details = _exposed(node, a, editor_path=typing)
            if (details is None or access.identity(node) != identity
                    or details[0] in {a.Role.FRAME, a.Role.WINDOW}
                    or (details[0] == a.Role.DOCUMENT_WEB) != (depth == len(doc_path))):
                if depth <= len(doc_path):
                    raise ValueError("The visible document changed.")
                raise StaleControl("The control changed.")
            if depth == len(doc_path) and node.get_document_attribute_value("DocURL") != self.scope[2]:
                raise ValueError("The visible document changed.")
        return node, details

    def _keyboard(self, node, a, identifier, text, before, authorized, frame, doc_path):
        if not text.isprintable():
            raise ValueError("Keyboard input requires printable text on one line.")
        focused = a.StateType.FOCUSED
        if not node.get_state_set().contains(focused):
            authorized()
            if not node.grab_focus():
                raise ValueError("Couldn’t focus the text field.")
            for _ in range(6):
                time.sleep(.04)
                authorized()
                node.clear_cache()
                if node.get_state_set().contains(focused):
                    break
        current = snapshot(self._target)
        if not self.same_control(current,identifier):
            raise StaleControl("The field changed while taking focus.")
        path, observed, _ = current._controls[identifier]

        def verify_editor():
            access.assert_focused(self._target,authorized)
            try:
                field, details = self._resolve(frame,a,doc_path,path,True,_Budget())
            except StaleControl:
                raise ValueError("The field changed. Check it before continuing.") from None
            if not field.get_state_set().contains(focused) or _control(field,a,details)!=observed:
                raise ValueError("The focused field changed. Check it before continuing.")
            authorized()

        for index in range(0,len(text),48):
            chunk = text[index:index+48]
            verify_editor()
            if _field(node,a,keyboard=True)!=before:
                raise ValueError("The text changed. Check the field before continuing.")
            authorized()
            try:
                subprocess.run(["wtype","-"],input=chunk.encode(),check=True,timeout=3,capture_output=True)
            except (OSError,subprocess.SubprocessError):
                raise ValueError("Keyboard input failed. Check the field before continuing.") from None
            before += chunk
            receipt = _receipt(node,a,before,verify_editor)
        return receipt

    def apply(self, action, id, text, check):
        if action not in ("click", "type", "check") or type(id) is not int or id not in self._controls:
            raise ValueError("Choose an observed control and action.")
        if action == "type" and (not isinstance(text, str) or not text or len(text) > 6000
                                 or any(ord(c) < 32 and c not in "\n\t" for c in text)):
            raise ValueError("Provide literal text for the field.")
        path, observed, stamp = self._controls[id]
        item = observed[2]
        if action=="check" and (text not in ("on","off") or "checked" not in item
                or text=="off" and item["role"]=="radio button"):
            raise ValueError("Choose a valid toggle state.")
        if not item["editable" if action=="type" else "clickable"]:
            raise ValueError("That control does not support this action.")

        def authorized():
            if check() is not True:
                raise ValueError("Window control permission was revoked.")

        try:
            authorized()
            a = access.api()
            budget = _Budget()
            node, scope, doc_path, _ = _scope(self._target, a, budget)
            frame = node
            if scope != self.scope:
                raise ValueError("The visible document changed.")
            access.assert_focused(self._target, authorized)
            node, details = self._resolve(frame, a, doc_path, path, action=="type", budget)
            if _control(node, a, details) != observed:
                raise StaleControl("The control changed.")
            expected = None
            if action == "type":
                before = _field(node,a)
                if hash(before)!=stamp:
                    raise StaleControl("Field contents changed.")
                expected = before+text
                if len(expected)>65536:
                    raise ValueError("The field is too long to verify.")
                authorized()
                budget.check()
                if "EditableText" not in node.get_interfaces():
                    return self._keyboard(node,a,id,text,before,authorized,frame,doc_path)
                ok = node.insert_text(a.Text.get_character_count(node),text,len(text.encode("utf-8")))
            else:
                if action=="check":
                    expected = text=="on"
                    if item["checked"]==expected:
                        authorized()
                        return "Already on" if expected else "Already off"
                authorized()
                budget.check()
                if observed[1][0] is None:
                    _click_toggle(node,frame,a,check,lambda: self.same_control(snapshot(self._target),id))
                    ok = True
                else:
                    ok = node.do_action(observed[1][0])
            if not ok:
                raise ValueError("The app refused the control action.")
            if expected is not None:
                return _receipt(node,a,expected,authorized)
        except ValueError:
            raise
        except Exception:
            raise ValueError("Could not complete the accessible control action.") from None


def snapshot(target):
    try:
        return _snapshot(target)
    except _Loading:
        time.sleep(.12)
        return _snapshot(target)


def _snapshot(target):
    try:
        a = access.api()
        budget = _Budget()
        _, scope, _, nodes = _scope(target, a, budget)
        result = _Snapshot(target, scope)
        editors = 0
        has_focus = False
        try:
            for node, path, details in nodes:
                if not path:
                    continue
                full = len(result.items)==_MAX_CONTROLS
                if full:
                    state = node.get_state_set()
                    if not state.contains(a.StateType.EDITABLE):
                        continue
                    if editors>=_EDITOR_SLOTS and not state.contains(a.StateType.FOCUSED):
                        continue
                record = _control(node, a, details)
                if not record or (full and not record[2]["editable"]):
                    continue
                identifier = len(result.items)+1
                if full:
                    identifier = next((i["id"] for i in reversed(result.items)
                                       if not i["editable"] and not i["focused"]), _MAX_CONTROLS)
                item = {"id": identifier, **record[2]}
                stamp = None
                if item["editable"]:
                    try:
                        value = _field(node,a)
                    except ValueError:
                        continue
                    stamp = hash(value)
                    item["empty"] = not value
                    if item["label"] and item["label"] in " ".join(value.split()):
                        item["label"] = ""
                    editors += 1
                    has_focus |= item["focused"]
                result._controls[identifier] = path, record, stamp
                if full:
                    result.items[identifier-1] = item
                else:
                    result.items.append(item)
                if len(result.items)==_MAX_CONTROLS and editors>=_EDITOR_SLOTS and has_focus:
                    break
        except _Limit:
            if not result.items:
                raise
        if access.focused() != target:
            raise ValueError("The focused window changed.")
        return result
    except ValueError:
        raise
    except Exception:
        raise ValueError("Could not read the accessible controls.") from None


def _search_pair(target):
    a = access.api()
    _, scope, _, nodes = _scope(target, a, _Budget())
    fields, buttons = [], []
    containers = set()
    for node, path, details in nodes:
        role, attrs = details
        if role == a.Role.FORM or attrs.get("tag") == "form" or attrs.get("xml-roles") == "search":
            containers.add(path)
        if not path or role == a.Role.DOCUMENT_WEB:
            continue
        group = next((path[:i] for i in range(len(path)-1,0,-1) if path[:i] in containers), None)
        if not group:
            continue
        control = _control(node, a, details)
        if not control:
            continue
        name, click, item = control
        label = _words(name).casefold()
        if item["editable"] and "EditableText" in node.get_interfaces() and (attrs.get("text-input-type") == "search"
                or attrs.get("xml-roles") == "searchbox" or label == "search"):
            fields.append((node,group))
        elif click and item["role"] in {"button","push button"} and label == "search":
            buttons.append((node,group,click))
    if len(fields) != 1:
        return None
    field, group = fields[0]
    related = [(button, action) for button, parent, action in buttons if parent == group]
    if len(related)!=1:
        return None
    button, action = related[0]
    return (scope,group,access.identity(field),access.identity(button),action), field, button


def search(target, text, check, report):
    try:
        pair = _search_pair(target)
    except (ValueError, RuntimeError):
        return False
    if pair is None:
        return False
    signature, field, _ = pair
    if not check():
        raise ValueError("Search cancelled.")
    if not field.set_text_contents(text):
        raise ValueError("The search field refused the text.")
    report("type")
    for _ in range(10):
        time.sleep(.06)
        if not check():
            raise ValueError("Search cancelled.")
        if access.text(field) == text:
            break
    current = _search_pair(target)
    if not current or current[0]!=signature or access.text(current[1])!=text or not check():
        raise ValueError("Search field changed. Nothing submitted.")
    if not current[2].do_action(signature[-1][0]):
        raise ValueError("The search button didn’t respond.")
    report("click")
    return True
