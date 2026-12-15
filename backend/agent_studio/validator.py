"""Contradictions in the agent's own settings, found by rules on its fields (never on wording).

Each conflict is an agreement step the person settles by picking one of the valid ways out; "keep it" is offered only
where keeping it is safe. A setting that would break a safety rule is never offered.
"""
from __future__ import annotations

from agent_studio import capabilities

READERS_EXCLUDED = {"date", "calculate", "notify"}


def _minutes_between(cron: str | None) -> int | None:
    """Rough minutes between runs for '*/k ...' or '* ...' minute fields (None when it runs at most hourly)."""
    parts = (cron or "").split()
    if len(parts) != 5 or parts[1] != "*":
        return None
    m = parts[0]
    if m == "*":
        return 1
    if m.startswith("*/") and m[2:].isdigit():
        return int(m[2:])
    if "," in m:
        return 60 // max(1, len(m.split(",")))
    return None


def conflicts(plan: dict, prefs: dict) -> list[dict]:
    caps = capabilities.by_id()
    chosen = [c for c in prefs.get("capabilities") or [] if c in caps]
    writes = [c for c in chosen if c != "notify" and caps[c].get("side_effect") == "write"]
    readers = [c for c in chosen if c not in READERS_EXCLUDED]
    trig, notify, acts = prefs.get("trigger") or "chat", prefs.get("notify") or "never", prefs.get("acts") or "read_only"
    agreed = set(prefs.get("agreed") or [])
    out: list[dict] = []

    def add(cid, title, detail, actions, keep=None):
        if cid in agreed:
            return
        acts_ = list(actions) + ([{"do": "agree", "label": keep}] if keep else [])
        out.append({"id": cid, "kind": "conflict", "status": "todo", "how": "contradictory", "title": title,
                    "detail": detail, "actions": acts_})

    if writes and acts == "read_only":
        add("conflict:writes", "It can change systems, but is set to only report",
            "It has " + ", ".join(caps[c]["label"] for c in writes) + " but may not change anything. Which one is right?",
            [{"do": "pick", "label": "Only report (remove the changes)", "value": {"capabilities": [c for c in chosen if c not in writes]}},
             {"do": "pick", "label": "Propose changes, I approve each", "value": {"acts": "with_approval"}}])
    if acts == "with_approval" and not writes:
        add("conflict:nothing_to_change", "It asks for approval, but has nothing that changes a system",
            "No connected action can make a change for it.",
            [{"do": "pick", "label": "Only report", "value": {"acts": "read_only"}}],
            keep="Keep it: I will connect an action later")
    if trig != "chat" and notify == "never":
        add("conflict:silent", "It runs by itself, but tells nobody",
            "Its results would only be seen in its run history.",
            [{"do": "pick", "label": "Post every result", "value": {"notify": "always"}},
             {"do": "pick", "label": "Post only when something is wrong", "value": {"notify": "problems"}}],
            keep="Keep it: I will look at its history")
    if trig in ("watch", "alert") and not readers:
        add("conflict:nothing_to_read", "It watches, but has nothing to look at",
            "Starting on new items or alerts needs at least one system to read.",
            [{"do": "say", "label": "Tell it what to read"}, {"do": "pick", "label": "Start it when I ask instead", "value": {"trigger": "chat"}}])
    every = _minutes_between(prefs.get("cron")) if trig in ("schedule", "watch") else None
    if every is not None and every < 5:
        add("conflict:too_often", f"It would run every {every} minute{'s' if every != 1 else ''}",
            "A run can take longer than that, so runs would pile up and use the model all the time.",
            [{"do": "pick", "label": "Every 15 minutes", "value": {"cron": "*/15 * * * *", "schedule_text": "every 15 minutes"}},
             {"do": "pick", "label": "Every hour", "value": {"cron": "0 * * * *", "schedule_text": "every hour"}}],
            keep="Keep it this often")
    if prefs.get("remember") and trig != "chat":
        add("conflict:memory", "Chat memory is on, but nobody chats with it",
            "It runs by itself; chat memory only helps agents people talk to.",
            [{"do": "pick", "label": "Turn chat memory off", "value": {"remember": False}}], keep="Keep it on")
    return out


if __name__ == "__main__":   # self-check without the stack
    capabilities.by_id = lambda: {"iis_health": {"label": "Check IIS", "side_effect": "read"},  # type: ignore[assignment]
                                  "server_action": {"label": "Restart", "side_effect": "write"}}
    base = {"capabilities": ["iis_health"], "trigger": "chat", "notify": "never", "acts": "read_only"}
    assert conflicts({}, base) == []
    assert conflicts({}, {**base, "capabilities": ["iis_health", "server_action"]})[0]["id"] == "conflict:writes"
    assert conflicts({}, {**base, "trigger": "schedule", "cron": "0 7 * * *"})[0]["id"] == "conflict:silent"
    assert conflicts({}, {**base, "trigger": "schedule", "cron": "0 7 * * *", "agreed": ["conflict:silent"]}) == []
    assert [c["id"] for c in conflicts({}, {**base, "trigger": "schedule", "cron": "* * * * *", "notify": "always"})] == ["conflict:too_often"]
    print("validator ok")
