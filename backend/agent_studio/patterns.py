"""Agent patterns: the daily agents are almost always one of six patterns, built only from connected systems and
built-in tools (the core lane). Each has a proven flow (the director's layout for its trigger) and a fixed skill, filled
with the agent's own systems, schedule, format and channel - nothing is invented per agent, so nothing new can break.

Everything else - a tool written by AI, a system not described, a long multi-step job - is the assisted lane: best
effort, labelled honestly, with the visual canvas for an engineer to finish it.

    ask      a person asks, it reads and answers               (chat, read only, no files)
    report   on a schedule it collects and delivers a summary  (schedule)
    watch    it keeps looking and reports only what is new     (watch)
    alert    another system's alert starts it                  (alert)
    act      it proposes a change, a person approves it        (with approval)
    export   it turns data into files                          (files, not on a schedule)
"""
from __future__ import annotations

from agent_studio import capabilities

FILE_CAPS = {"document", "save_data", "bundle_files"}
HELPERS = {"date", "calculate", "notify"}
NAMES = {"ask": "Ask", "report": "Report", "watch": "Watch", "alert": "Alert", "act": "Act with approval", "export": "Export"}


def pattern(prefs: dict) -> str:
    """The pattern of an agent, from its agreed choices (never from wording)."""
    caps = set(prefs.get("capabilities") or [])
    trig = prefs.get("trigger") or "chat"
    if prefs.get("acts") == "with_approval":
        return "act"
    if trig in ("watch", "alert"):
        return trig
    if trig == "schedule":
        return "report"
    return "export" if caps & FILE_CAPS else "ask"


def lane(prefs: dict, plan: dict | None = None) -> str:
    """'core': only connected systems and built-in tools, nothing missing. 'assisted': anything else."""
    caps = capabilities.by_id()
    for c in prefs.get("capabilities") or []:
        params = ((caps.get(c) or {}).get("tool") or {}).get("params") or {}
        if params.get("tool_id"):          # a tool written by AI
            return "assisted"
    if (plan or {}).get("missing") or (prefs.get("sub_agents") or []):
        return "assisted"
    return "core"


def skill_card(prefs: dict) -> dict:
    """The fixed, proven skill of the agent's pattern, filled with its own systems, format and channel."""
    caps = capabilities.by_id()
    chosen = [c for c in prefs.get("capabilities") or [] if c in caps and c not in HELPERS]
    systems = ", ".join(caps[c]["label"] for c in chosen if caps[c].get("side_effect") != "write") or "its tools"
    actions = ", ".join(caps[c]["label"] for c in chosen if caps[c].get("side_effect") == "write") or "the action tool"
    files = bool(set(prefs.get("capabilities") or []) & FILE_CAPS)
    tell = (prefs.get("notify") or "never") != "never"
    p = pattern(prefs)
    common_end = ["Say plainly what you could not check and why; never guess a value."]
    steps = {
        "ask": [f"Read what the question needs from: {systems}. Use the most direct operation first.",
                "Answer the question asked, with the figures and names exactly as the tools returned them."],
        "report": [f"Collect the current state from: {systems}.",
                   "Put problems first (what, where, since when), then a short summary of everything else.",
                   *(["Make the file in the format the person asked for, with the file name they gave (otherwise today's "
                      "date in the name), and name the created file in the answer."] if files else []),
                   *(["Agent Studio sends your answer as agreed: never say you sent or posted it yourself; end with the "
                      "status line."] if tell else [])],
        "watch": [f"Look at: {systems}.",
                  "Compare with what you reported last time and report only items that are new or changed.",
                  "If nothing is new, say so in one line."],
        "alert": ["Read the alert you were given: which system, which item, what happened.",
                  f"Check that item now in: {systems}.",
                  "Explain in a few lines what is going on and how serious it is; problems first."],
        "act": [f"Check the current state in: {systems} before proposing anything.",
                f"If a change is needed, propose exactly one with {actions}: which target, what to do and why.",
                "Wait for the person's approval; after an approved change, check the result and report it."],
        "export": [f"Read the data the person asked for from: {systems}.",
                   "Make the file in exactly the format the person asked for (PDF, Excel, Word, CSV...), with one row per "
                   "item (per server or instance when the data has several) and the same columns for every row; use the "
                   "file name they gave, if any.",
                   "Name the created file in the answer, with how many rows it has."],
    }[p] + common_end
    return {"name": f"{NAMES[p]}: {prefs.get('name') or 'agent'}"[:60], "when_to_use": f"the {NAMES[p].lower()} pattern",
            "steps": steps, "output_format": "", "tools": chosen, "example": "", "pattern": p}


def card_for(plan: dict, prefs: dict) -> dict | None:
    """The skill an agent follows when no approved skill fits: its pattern's proven skill in the core lane, the card
    written for it in the assisted lane (None while that is not written yet)."""
    if plan.get("new_skill_card"):
        return plan["new_skill_card"]
    if lane(prefs, plan) == "core" and plan.get("goals") and [c for c in prefs.get("capabilities") or [] if c not in HELPERS]:
        return skill_card(prefs)
    return None


if __name__ == "__main__":   # self-check without the stack
    capabilities.by_id = lambda: {"iis_health": {"label": "IIS monitor", "side_effect": "read", "tool": {"params": {"app": "iis"}}},  # type: ignore
                                  "server_action": {"label": "Restart a service", "side_effect": "write", "tool": {}},
                                  "document": {"label": "Create a document", "side_effect": "files", "tool": {}},
                                  "x_read": {"label": "Written tool", "side_effect": "read", "tool": {"params": {"tool_id": "x"}}}}
    base = {"capabilities": ["iis_health"], "trigger": "chat", "acts": "read_only", "notify": "never"}
    assert pattern(base) == "ask" and lane(base) == "core"
    assert pattern({**base, "trigger": "schedule"}) == "report"
    assert pattern({**base, "capabilities": ["iis_health", "server_action"], "acts": "with_approval"}) == "act"
    assert pattern({**base, "capabilities": ["iis_health", "document"]}) == "export"
    assert lane({**base, "capabilities": ["x_read"]}) == "assisted"
    assert lane(base, {"missing": [{"need": "x"}]}) == "assisted"
    assert "IIS monitor" in skill_card({**base, "trigger": "watch"})["steps"][0]
    print("patterns ok")
