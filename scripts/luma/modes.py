"""User-defined desktop layouts. Only an explicit save changes a definition."""
import json
import os
import re
import tempfile


NAME = r"[\w][\w '’-]{0,47}?"
NUMBER = "zero one two three four five six seven eight nine ten".split()
ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
APP_SCHEMA = {"type": "OBJECT", "properties": {
    "id": {"type": "STRING"}, "workspace": {"type": "INTEGER"}, "background": {"type": "BOOLEAN"}},
    "required": ["id", "workspace", "background"]}
SCHEMA = {"type": "OBJECT", "properties": {
    "apps": {"type": "ARRAY", "items": APP_SCHEMA}, "question": {"type": "STRING"}},
    "required": ["apps", "question"]}


def installed(applications):
    return {app["id"]: app["name"] for app in applications if isinstance(app, dict)
            and isinstance(app.get("name"), str) and isinstance(app.get("id"), str)
            and re.fullmatch(r"[\w.+-]+", app["id"])}


def resolve(spoken, catalog):
    """Prefer an exact entry, then a unique word prefix (including spoken initials)."""
    def key(text):
        return re.sub(r"[\W_]", "", text.casefold())

    needle = key(spoken)
    if not needle:
        return None
    exact, prefixes = set(), set()
    for identifier, name in catalog.items():
        if needle in (key(identifier.removesuffix(".desktop")), key(name)):
            exact.add(identifier)
        words = name.split()
        if len(needle) >= 2 and any(key(" ".join(words[:i])) == needle for i in range(1, len(words))):
            prefixes.add(identifier)
    choices = exact or prefixes
    return next(iter(choices)) if len(choices) == 1 else None


def validate(apps, catalog):
    if not isinstance(apps, list) or not 1 <= len(apps) <= 8:
        raise ValueError("Use one to eight installed applications.")
    seen = set()
    for app in apps:
        if (not isinstance(app, dict) or set(app) != {"id", "workspace", "background"}
                or not isinstance(app["id"], str) or app["id"] not in catalog
                or type(app["workspace"]) is not int or not 0 <= app["workspace"] <= 99
                or type(app["background"]) is not bool or app["id"] in seen):
            raise ValueError("Check the installed apps and workspace numbers in this mode.")
        seen.add(app["id"])


def load(state):
    try:
        saved = json.loads((state / "luma-modes.json").read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise ValueError("Could not read saved modes. Existing layouts were left intact.") from error
    if not isinstance(saved, dict) or not all(re.fullmatch(NAME, name) for name in saved):
        raise ValueError("Invalid saved mode names.")
    return saved


def commit(action, catalog, state):
    name = action["name"]
    if not isinstance(name, str) or not re.fullmatch(NAME, name):
        raise ValueError("Invalid mode name.")
    saved = load(state)
    if action["op"] == "save":
        validate(action["apps"], catalog)
        saved[name] = action["apps"]
    elif action["op"] == "forget" and name in saved:
        del saved[name]
    else:
        raise ValueError("No such mode.")
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=state, delete=False) as stream:
        json.dump(saved, stream, ensure_ascii=False)
    os.replace(stream.name, state / "luma-modes.json")
    return ("Saved " if action["op"] == "save" else "Forgot ") + name + " mode."


def parse_apps(text, catalog, base):
    apps = {app["id"]: app for app in base}
    # Spoken lists commonly lose the comma after the workspace number.
    text = re.sub(r"\b(workspace\s*(?:\d{1,2}|" + "|".join(NUMBER[1:]) +
                  r"))\s+(?!(?:and|with|plus|in|on)\b)(?=\w)", r"\1, ", text)
    for part in re.split(r"\s*(?:[,;]+\s*(?:and\s+)?|\s+(?:and|with|plus)\s+)\s*", text):
        part = re.sub(r"^(?:open|launch|put|add|start)\s+", "", part.strip())
        bg = re.search(r"\s+(?:in (?:the )?)?(?:back|background)$", part)
        if bg:
            part = part[:bg.start()]
        ordinal = re.search(r"\s+(?:on|in|to) (?:the )?(" + "|".join(ORDINAL) + r")(?: workspace)?$", part)
        if ordinal and not resolve(part, catalog):
            part = part[:ordinal.start()] + " on " + str(ORDINAL.index(ordinal[1]) + 1)
        workspace = re.search(r"\s+(?:(?:on|in|to)\s+)?(?:the\s+)?(?:workspace\s*)?(\d{1,2}|"
                              + "|".join(NUMBER[1:]) + r")(?:st|nd|rd|th)?(?: workspace)?$", part)
        number = 0
        if workspace and not resolve(part, catalog):
            number = int(workspace[1]) if workspace[1].isdigit() else NUMBER.index(workspace[1])
            if not number:
                return None
            part = part[:workspace.start()]
        identifier = resolve(part, catalog)
        if not identifier:
            return None
        apps[identifier] = {"id": identifier, "workspace": number, "background": bool(bg)}
    return list(apps.values())


def describe(apps, catalog):
    validate(apps, catalog)
    return " · ".join(catalog[a["id"]] + (f' on {a["workspace"]}' if a["workspace"] else "")
                      + (" in background" if a["background"] else "") for a in apps)


def plan(query, applications, state, generate=None):
    text = " ".join(query.casefold().split()).strip(" .!")
    text = re.sub(r"^(?:please |can you |could you )+", "", text)
    if text.endswith("?"):
        return None
    if not re.search(r"\bmodes?\b", text):
        one_off = re.fullmatch(r"(?:open|launch|put|move|place|start) (.+)", text)
        if not one_off or not re.search(r"\bworkspace\b", text):
            return None
        catalog = installed(applications)
        apps = parse_apps(one_off[1], catalog, [])
        if not apps:
            return {"message": "Which apps and workspaces? Try “Put [app] on workspace one and [app] on two.”"}
        return {"op": "apply", "name": "temporary", "apps": apps, "review": True,
                "label": "Arrange · " + describe(apps, catalog)}
    saved = load(state)
    if re.fullmatch(r"(?:list|show)(?: me)?(?: my| saved)? modes", text):
        return {"message": "Saved modes · " + ", ".join(sorted(saved)) if saved else "No modes saved yet."}
    text = re.sub(r"^(?:when(?:ever)? i say|if i say|let's (?:make|create)) ", "remember ", text)
    match = re.fullmatch(r"(?:(remember|save|define|create|make|update|forget|delete|activate|start|use|run|switch to|enter|open) "
                         r"(?:(?:a|my|the) )?)?(" + NAME + r") mode\b(?:\s*[:,]\s*|\s+)?(.*)", text)
    if not match:
        return None
    verb, name, rest = match.groups()
    name = name.strip()
    if not verb and (re.match(r"(?:what|how|why|when|which|is|can|explain|turn|set|enable|disable|change)\b", name)
                     or len(name.split()) > 4):
        return None
    if name not in saved and name in {"dark", "light", "night", "focus", "airplane", "silent", "power", "sleep",
                                      "do not disturb", "performance", "battery saver", "incognito", "private"}:
        return None
    if verb in {"forget", "delete"}:
        if rest or name not in saved:
            return {"message": "Name one saved mode to forget."}
        return {"op": "forget", "name": name, "apps": [], "label": f"Forget {name} mode"}
    saving = verb in {"remember", "save", "define", "create", "make", "update"}
    rest = re.sub(r"^(?:as |with |means |should |is |but )+", "", rest)
    catalog = installed(applications)
    base = saved.get(name, []) if not saving or verb == "update" else []
    if name in saved and (not saving or verb == "update"):
        validate(base, catalog)
    if not verb and (rest.startswith("?") or name.startswith(("tell me ", "show me "))):
        return None
    if (saving and not rest) or (not saving and not base):
        return {"message": f"Which apps belong in {name} mode? Say “Remember {name} mode, "
                           "open [app] on workspace 1 and [app] on 2.”"}
    if not saving and not verb and rest and not re.match(r"(?:with|but|open|add|put|launch|without|except|instead|and)\b", match[3]):
        return None
    apps = parse_apps(rest, catalog, base) if rest else base
    inferred = False
    if apps is None and generate:
        inferred = True
        result = generate(json.dumps({"request": query, "existing": base, "installed": catalog}), SCHEMA)
        if not isinstance(result, dict):
            raise ValueError("Invalid mode response.")
        apps = result.get("apps")
        if isinstance(result.get("question"), str) and result["question"].strip():
            return {"message": result["question"][:300]}
    if apps is None:
        return {"message": "I couldn't match those apps. Use their launcher names and workspace numbers."}
    verb = ("Replace" if name in saved else "Save") if saving else "Apply"
    return {"op": "save" if saving else "apply", "name": name, "apps": apps,
            "label": f"{verb} {name} mode · " + describe(apps, catalog),
            "review": saving or inferred or bool(rest)}
