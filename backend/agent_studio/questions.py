"""Question templates (config/questions.yaml): decisions an agent may need beyond its plan, asked only when they apply.

A template applies when all its `ask_if` conditions hold. The conditions are facts worked out from the plan, the
person's choices and this installation (never from wording). The person's answers live in prefs["answers"]
({template id: option label}); a template not answered uses its default and says so. A chosen option's `rule` goes
into the agent's instructions; its `prefs` set preferences (e.g. effort, time zone).
"""
from __future__ import annotations

import functools

import yaml

from agent_studio import capabilities, settings

FILE_CAPS = {"document", "save_data", "bundle_files"}
HELPERS = {"date", "calculate", "notify"}


@functools.lru_cache(maxsize=1)
def _templates_cached(mtime: float) -> list[dict]:   # noqa: ARG001 - the file's time is the cache key
    data = yaml.safe_load((settings.REPO / "config" / "questions.yaml").read_text(encoding="utf-8")) or {}
    return [t for t in data.get("templates") or [] if t.get("id") and t.get("options")]


def templates() -> list[dict]:
    path = settings.REPO / "config" / "questions.yaml"
    return _templates_cached(path.stat().st_mtime) if path.is_file() else []


def facts(prefs: dict, watch: dict | None = None) -> set[str]:
    """The conditions that hold for this agent, here."""
    caps = capabilities.by_id()
    chosen = set(prefs.get("capabilities") or [])
    trig = prefs.get("trigger") or "chat"
    work = [c for c in chosen if c not in HELPERS]
    writes = [c for c in chosen if c != "notify" and (caps.get(c) or {}).get("side_effect") == "write"]
    out = {trig}
    out |= {"unattended"} if trig != "chat" else set()
    out |= {"schedule_or_watch"} if trig in ("schedule", "watch") else set()
    out |= {"several_tools"} if len(work) >= 2 else set()
    out |= {"makes_files"} if chosen & FILE_CAPS else set()
    out |= {"no_format_named"} if not ((watch or {}).get("facts") or {}).get("formats") else set()
    out |= {"shared_folders"} if (capabilities.tools_config().get("places") or {}).get("root") else set()
    out |= {"posts_results"} if (prefs.get("notify") or "never") != "never" else set()
    out |= {"uses_web"} if "web_read" in chosen else set()
    out |= {"has_changes"} if writes or prefs.get("acts") == "with_approval" else set()
    out |= {"has_helpers"} if prefs.get("sub_agents") else set()
    return out


def applicable(prefs: dict, watch: dict | None = None) -> list[dict]:
    have = facts(prefs, watch)
    return [t for t in templates() if all(c in have for c in t.get("ask_if") or [])]


def chosen_option(t: dict, prefs: dict) -> tuple[dict, bool]:
    """(the option in force, whether the person chose it)."""
    picked = (prefs.get("answers") or {}).get(t["id"])
    for o in t["options"]:
        if o["label"] == picked:
            return o, True
    return t["options"][min(int(t.get("default") or 0), len(t["options"]) - 1)], False


def _resolve(value):
    if value == "$org":
        from agent_studio.director import org_timezone
        return org_timezone()
    return value


def prefs_effects(prefs: dict, watch: dict | None = None) -> dict:
    """Preferences set by the options in force (answered or default)."""
    out: dict = {}
    for t in applicable(prefs, watch):
        o, picked = chosen_option(t, prefs)
        if picked:   # a default never overrides what the plan or the person already set
            out.update({k: _resolve(v) for k, v in (o.get("prefs") or {}).items()})
    return out


def rules(prefs: dict, watch: dict | None = None) -> list[str]:
    """The instructions the agent follows from the options in force."""
    out = []
    for t in applicable(prefs, watch):
        o, picked = chosen_option(t, prefs)
        if o.get("rule") and (picked or not t.get("ask")):   # a question the person must answer never imposes its default
            out.append(o["rule"])
    return out


def steps(prefs: dict, watch: dict | None = None, lang: str = "en") -> list[dict]:
    """Agreement steps: a template the person must choose is 'todo' until answered; the others show their default."""
    out = []
    for t in applicable(prefs, watch):
        o, picked = chosen_option(t, prefs)
        must = bool(t.get("ask")) and not picked
        q = t["question"].get(lang) or t["question"]["en"]
        out.append({"id": f"ask:{t['id']}", "kind": "template", "stage": t.get("stage"), "status": "todo" if must else "done",
                    "how": "explicit" if picked else "unresolved" if must else "defaulted", "title": q,
                    "detail": "" if must else o["label"],
                    "actions": [{"do": "pick", "label": x["label"], "value": {"answers": {t["id"]: x["label"]}}}
                                for x in t["options"]]})
    return out
