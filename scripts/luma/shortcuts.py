"""Share the exact command grammar between text and the already-warm voice worker."""
import importlib.util
from pathlib import Path

from . import freefall, modes
from .actions import validated_action

spec = importlib.util.spec_from_file_location("tasks", Path(__file__).resolve().parents[1] / "luma-tasks.py")
tasks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tasks)


def direct(query, applications):
    if query.rstrip().endswith("?"):
        return None
    commands = tasks.commands(query, applications)
    if not commands or len({item["name"] for item in commands}) != len(commands):
        return None
    actions = [validated_action(item, applications) for item in commands]
    return dict(event="answer", text="\n".join(a["label"] for a in actions), actions=actions,
                localTask=True, intent="desktop", router="local", model="", requests=0)


def proposal(plan, model="", requests=0):
    name = plan["op"] if plan["op"] in {"freefall", "snaps"} else "workspace_mode"
    review = plan.pop("review", True)
    label = plan.pop("label")
    action = {"name": name, "args": plan, "label": label, "status": "pending", "review": review}
    return dict(event="answer", text=label, actions=[action], intent="desktop",
                router="model" if requests else "local", model=model if requests else "",
                requests=requests, localTask=not review)


def spoken(text, applications, state):
    if text.rstrip().endswith("?") or freefall.matches(text):
        return None
    candidate = tasks.spoken_request(text, applications)
    answer = direct(candidate, applications)
    if answer:
        return answer
    plan = modes.plan(candidate, applications, state)
    return proposal(plan) if plan and "op" in plan else None
