from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import unquote, urlsplit

from . import accessibility as access, computer, controls, layout, modes, navigation

ROLES = {"browsers": ("x-scheme-handler/https", "WebBrowser"), "managers": ("inode/directory", "FileManager")}


def places():
    from gi.repository import GLib
    result = {"home": Path.home()}
    for name in dir(GLib.UserDirectory):
        if name.startswith("DIRECTORY_"):
            path = GLib.get_user_special_dir(getattr(GLib.UserDirectory, name))
            if path and Path(path).is_dir() and Path(path) != Path.home():
                result[name.removeprefix("DIRECTORY_").lower()] = Path(path)
    return result


def catalog(applications):
    installed = modes.installed(applications)
    if not installed:
        return {}
    import gi
    gi.require_version("GioUnix", "2.0")
    from gi.repository import Gio, GioUnix
    ids = {key.removesuffix(".desktop"): key for key in installed}
    result = {}
    for role, (mime, category) in ROLES.items():
        result[role] = {}
        for handler in Gio.AppInfo.get_all_for_type(mime):
            key = ids.get((handler.get_id() or "").removesuffix(".desktop"))
            if not key or not isinstance(handler, GioUnix.DesktopAppInfo) or not handler.should_show():
                continue
            if category in (handler.get_categories() or "").split(";") and not handler.get_boolean("Terminal"):
                result[role][key] = installed[key]
    result["places"] = sorted(places()) if result["managers"] else []
    return result


def choose(apps, role, requested, origin):
    if requested:
        if requested not in apps:
            raise ValueError("That app can’t open this location.")
        return requested
    if len(apps) == 1:
        return next(iter(apps))
    from gi.repository import Gio
    default = Gio.AppInfo.get_default_for_type(ROLES[role][0], False)
    for key in apps:
        if default and default.get_id() == key.removesuffix(".desktop") + ".desktop":
            return key
    if origin:
        matching = [key for key in apps if origin["class"].casefold() in layout.identities(key)]
        if len(matching) == 1:
            return matching[0]
    raise ValueError("Name an available browser or file manager.")


def launch(identifier, uri):
    launcher = Path(__file__).resolve().parents[1] / "launch-app.py"
    subprocess.run([sys.executable, str(launcher), identifier, "--location"], input=uri,
                   text=True, capture_output=True, check=True, timeout=6)


def observed(identifier, uri, guard):
    from gi.repository import GLib
    classes = layout.identities(identifier)
    requested = urlsplit(uri)
    for _ in range(20):
        time.sleep(.12)
        if not guard():
            raise ValueError("Request cancelled.")
        try:
            target = access.focused(allow_empty=True)
            if not target or target["class"].casefold() not in classes:
                continue
            if requested.scheme == "file":
                if target["title"].split(" - ")[0] == Path(unquote(requested.path)).name:
                    return target
            else:
                doc = access.document(access.frame(target))
                url = urlsplit(doc.get_document_attribute_value("DocURL") or "")
                if (url.scheme == "https" and url.hostname and
                        url.hostname.removeprefix("www.") == requested.hostname.removeprefix("www.") and
                        (not requested.path.strip("/") or requested.path.rstrip("/") == url.path.rstrip("/"))):
                    return target
        except (ValueError, GLib.Error):
            continue
    return None


def tab_state(target):
    a = access.api()
    frame = access.frame(target)
    frame.clear_cache()
    tabs = set()
    fields = []
    for node in access.walk(frame, documents=True):
        if node.get_role() == a.Role.PAGE_TAB and node.get_state_set().contains(a.StateType.SELECTED):
            tabs.add(access.identity(node))
        elif controls.toolbar_field(node,a):
            fields.append(node)
    if len(fields) > 1:
        raise ValueError("Focus a single browser field.")
    return tabs, fields[0] if fields else None


def tab(browser, value, guard):
    from gi.repository import GLib
    computer.check_target(browser, guard)
    before, old_field = tab_state(browser)
    old_id = access.identity(old_field) if old_field else None
    navigation.press("new_tab", lambda: bool(computer.check_target(browser, guard)))
    for _ in range(18):
        time.sleep(.09)
        target = computer.check_target(browser, guard, after_action=True)
        try:
            selected, field = tab_state(target)
        except (access.NoAccessibleWindow, GLib.Error):
            continue
        if field is None or (access.identity(field) == old_id and not selected - before):
            continue
        if not value:
            return "New tab ready.", target

        def check():
            tabs, current = tab_state(target)
            if tabs != selected or not current or access.identity(current) != access.identity(field):
                raise ValueError("The focused field changed. Nothing typed.")
            computer.check_target(target, guard)

        access.write(field, value, check)
        return "Typed in the new tab. Nothing submitted.", target
    raise ValueError("Couldn’t verify an empty browser field. Nothing typed.")


def run(args, caps, origin, guard):
    kind, value = args["kind"], args["value"]
    role = "managers" if kind == "folder" else "browsers"
    apps = caps[role]
    identifier = choose(apps, role, args["id"], origin)
    if kind == "tab":
        from gi.repository import GLib
        try:
            return tab(computer.open_target(identifier, origin, guard), value, guard)
        except GLib.Error:
            raise ValueError("Lost contact with the browser. Check the field.") from None
    if kind == "folder":
        path = places().get(value)
        if value not in caps["places"] or not path:
            raise ValueError("That folder isn’t available.")
        uri = path.as_uri()
    elif kind == "web" and value.startswith("https://"):
        uri = value
    else:
        raise ValueError("Unknown location.")
    if not guard() or access.focused(allow_empty=True) != origin:
        raise ValueError("Focus changed. Nothing opened.")
    launch(identifier, uri)
    target = observed(identifier, uri, guard)
    if not target:
        return f"Sent to {apps[identifier]}. Couldn’t verify the destination.", None
    return f"Opened in {apps[identifier]}.", target
