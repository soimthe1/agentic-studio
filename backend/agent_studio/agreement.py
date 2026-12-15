"""The agreement before building: every decision an agent needs, as steps the person settles with clicks.

Worked out from the plan, the person's choices and what this installation really has (never from wording). Each step:
{id, kind, status, title, detail, actions}. status: "done" (settled), "todo" (needs the person's click), "blocked" (cannot
be built that way: change it or continue without), "info" (nothing to decide). The agent is built only when no step is
"todo" or "blocked" (ready). Confirmations live in prefs["agreed"] (step ids) and are cleared when the plan is made again.
Each step also says how its value was settled ("how"): explicit (the person said or clicked it), inferred (understood
from their words), discovered (found in this installation), defaulted (a safe default), unresolved, blocked.

The AgentSpec is the agreed contract: spec() is the canonical form of plan + choices, spec_hash() its fingerprint. The
last step asks the person to confirm exactly that spec; any later change gives a new hash and the confirmation lapses.
"""
from __future__ import annotations

import hashlib
import json

from agent_studio import capabilities, patterns, questions, validator

CONFIRM = ("goal", "start", "results", "changes", "internet", "skills", "similar", "app")


def _code_secrets_missing(cap: dict) -> list[str]:
    """A written tool's sign-ins that were never entered (the agent would fail on its first call)."""
    tool_id = ((cap.get("tool") or {}).get("params") or {}).get("tool_id")
    if not tool_id:
        return []
    from agent_studio import codetools, vault
    manifest = codetools.existing().get(tool_id) or {}
    return [n for n, env in (manifest.get("secret_envs") or {}).items() if not vault.get(env)]


def spec(plan: dict, prefs: dict, watch: dict | None = None) -> dict:
    """The agent as agreed, in one canonical shape (what the person confirms and what the build follows)."""
    caps = capabilities.by_id()
    chosen = [c for c in prefs.get("capabilities") or [] if c in caps]
    return {"name": prefs.get("name"), "objective": plan.get("understood"), "goals": list(plan.get("goals") or []),
            "tools": sorted(c for c in chosen if c != "notify"), "skills": sorted(prefs.get("skills") or []),
            "start": {"trigger": prefs.get("trigger"), "cron": prefs.get("cron") if prefs.get("trigger") in ("schedule", "watch") else None,
                      "timezone": prefs.get("timezone")},
            "results": {"notify": prefs.get("notify"), "channel": prefs.get("channel"), "style": prefs.get("detail")},
            "changes": {"acts": prefs.get("acts"), "actions": sorted(c for c in chosen if caps[c].get("side_effect") == "write" and c != "notify")},
            "internet": "web_read" in chosen, "helpers": sorted(prefs.get("sub_agents") or []),
            "thinking": {"brain": prefs.get("brain"), "effort": prefs.get("effort")}, "memory": bool(prefs.get("remember")),
            "open": [m["need"] for m in plan.get("missing") or []],
            "new_skill": (patterns.card_for(plan, prefs) or {}).get("name") if prefs.get("new_skill") else None,
            "answers": {t["id"]: questions.chosen_option(t, prefs)[0]["label"] for t in questions.applicable(prefs, watch)}}


def spec_hash(plan: dict, prefs: dict, watch: dict | None = None) -> str:
    return hashlib.sha256(json.dumps(spec(plan, prefs, watch), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def steps(plan: dict, prefs: dict, watch: dict | None = None, skill_names: list[str] | None = None,
          touched: dict | None = None, confirmed: bool = False) -> list[dict]:
    watch, agreed, touched = watch or {}, set(prefs.get("agreed") or []), touched or {}
    facts = (watch.get("facts") or {})
    caps = capabilities.by_id()
    out: list[dict] = []
    said = {"start": "trigger" in touched or "cron" in touched or bool(facts.get("times")),
            "results": "notify" in touched or "channel" in touched, "changes": "acts" in touched,
            "internet": "capabilities" in touched, "skills": "skills" in touched}

    def add(id_, kind, status, title, detail="", actions=None):
        if kind == "confirm" and status == "todo" and id_ in agreed:
            status = "done"
        how = ("blocked" if status == "blocked" else "unresolved" if kind in ("question", "missing", "signin", "choice") and status == "todo"
               else "explicit" if id_ in agreed or said.get(id_) else "discovered" if kind == "info" else "inferred")
        out.append({"id": id_, "kind": kind, "status": status, "how": how, "title": title, "detail": detail, "actions": actions or []})

    if plan.get("refuse"):
        add("refused", "block", "blocked", "This agent cannot be built", plan["refuse"])
        return out
    # 1. what it does
    goals = plan.get("goals") or []
    add("goal", "confirm", "todo" if goals or plan.get("understood") else "blocked", "What it will do",
        (plan.get("understood") or "") + ("".join(f"\n- {g}" for g in goals)),
        [{"do": "agree", "label": "Yes, that's it"}, {"do": "say", "label": "Change it"}])
    # 2. open questions from the designer
    for q in plan.get("questions") or []:
        add(f"q:{q['id']}", "question", "todo", q["text"], "", [{"do": "answer", "label": o, "value": o, "question": q["id"]}
                                                              for o in q.get("options") or []])
    # 3. tools: what is there, what is missing, what still needs a sign-in
    chosen = [c for c in prefs.get("capabilities") or [] if c in caps and c != "notify"]
    if not chosen and not plan.get("missing"):
        add("tools", "block", "blocked", "Nothing to work with yet",
            "No connected system or tool fits this job yet. Describe what it should read or do, or connect a system.")
    elif chosen:
        add("tools", "info", "done", "Tools it will use", "\n".join(f"- {caps[c]['label']}" for c in chosen))
    for i, m in enumerate(plan.get("missing") or []):
        here = "not set up" in m["need"] or "is not set up here" in m["need"]
        acts = [{"do": "skip", "label": "Continue without it", "value": m["need"]}]
        if not here:
            acts = [{"do": "find", "label": "Find it in my systems", "value": m["need"]},
                    *([{"do": "write", "label": "Write a tool for it", "value": m["need"]}] if m.get("kind") == "tool" else []),
                    {"do": "connect", "label": "Connect a system", "value": m["need"]}, *acts]
        add(f"missing:{i}", "missing", "blocked" if here else "todo",
            "Not available here" if here else ("A tool is needed" if m.get("kind") == "tool" else "A system is needed"),
            m["need"], acts)
    for c in chosen:
        if caps[c].get("status") == "needs_setup":
            add(f"setup:{c}", "missing", "blocked", f"{caps[c]['label']}: not set up here",
                caps[c].get("needs_setup_text") or "An administrator connects it first.",
                [{"do": "drop", "label": "Continue without it", "value": c}])
        lacking = _code_secrets_missing(caps[c])
        if lacking:
            add(f"signin:{c}", "signin", "todo", f"{caps[c]['label']} needs a sign-in",
                "Enter " + ", ".join(lacking) + " on the Systems page (kept encrypted).",
                [{"do": "open", "label": "Enter the sign-in", "value": "/tools"}])
    # internet: asked only where this installation has it (offline installs never offer it; a need for it is "missing")
    web = caps.get("web_read") or {}
    if web.get("status") == "ready":
        uses = "web_read" in (prefs.get("capabilities") or [])
        add("internet", "confirm", "todo", "Internet access",
            "This agent reads public websites." if uses else "Internet is available here. This agent stays inside your network.",
            [{"do": "agree", "label": "Right"},
             {"do": "pick", "label": "Let it use the internet" if not uses else "Keep it inside our network",
              "value": {"capabilities": ([*prefs.get("capabilities", []), "web_read"] if not uses
                                         else [c for c in prefs.get("capabilities", []) if c != "web_read"])}}])
    # 4. know-how it will follow: an approved skill that fits, or a new one written for this agent
    card = patterns.card_for(plan, prefs)
    kind = patterns.pattern(prefs)
    if patterns.lane(prefs, plan) == "core":
        add("pattern", "info", "done", f"Agent type: {patterns.NAMES[kind]} (proven pattern)",
            "Built only from connected systems and built-in tools, with this pattern's tested layout and know-how.")
    else:
        add("pattern", "info", "done", "Custom agent (assisted)",
            "Uses a tool written by AI, a part that is still missing, or other agents. Agent Studio does its best; if the "
            "first run is not right, an engineer can finish it in the visual canvas.")
    if not card and not skill_names and plan.get("goals") and (prefs.get("capabilities") or []):
        # every agent follows know-how: none fits and none could be written yet (the model was busy) - not built so
        add("newskill", "confirm", "blocked", "Know-how for this agent",
            "No approved skill fits this job and a new one could not be written just now. Send any message to try again.",
            [{"do": "say", "label": "Try again"}])
    if card and not skill_names:
        use = prefs.get("new_skill")
        add("newskill", "confirm", "todo" if not use else "done",
            "Know-how for this agent" + (" (proven pattern)" if card.get("pattern") else " (new)"),
            f"{card['name']}\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(card.get("steps") or [], 1))
            + (f"\nAnswer: {card['output_format']}" if card.get("output_format") else "")
            ,
            [{"do": "pick", "label": "Use it", "value": {"new_skill": True}},
             {"do": "say", "label": "Change the steps"}])
    if skill_names:
        add("skills", "confirm", "todo", "Know-how it will follow", "\n".join(f"- {s}" for s in skill_names),
            [{"do": "agree", "label": "Use it"}, {"do": "say", "label": "Use different know-how"}])
    # 5. how it starts
    trig = prefs.get("trigger") or "chat"
    start = {"chat": "When you ask it", "schedule": f"On a schedule: {prefs.get('schedule_text') or prefs.get('cron') or '?'}",
             "alert": "When another system sends an alert (its alert address is made after building)",
             "watch": f"Keeps watching and tells you what is new ({prefs.get('schedule_text') or 'every few minutes'})"}[trig]
    if trig == "schedule" and not prefs.get("cron"):
        add("start", "choice", "todo", "When should it run?", "Say the time, for example 'every day at 7:30'.",
            [{"do": "say", "label": "Set the time"}])
    else:
        add("start", "confirm", "todo", "How it starts", start + (f" (time zone {prefs['timezone']})" if trig == "schedule" and prefs.get("timezone") else ""),
            [{"do": "agree", "label": "Right"}, {"do": "pick", "label": "When I ask", "value": {"trigger": "chat"}},
             {"do": "pick", "label": "On a schedule", "value": {"trigger": "schedule"}},
             {"do": "pick", "label": "When an alert arrives", "value": {"trigger": "alert"}},
             {"do": "pick", "label": "Keep watching", "value": {"trigger": "watch"}}])
    # 6. where the result goes
    chans = capabilities.notify_channels()
    notify = prefs.get("notify") or "never"
    if notify != "never" and not chans:
        add("results", "choice", "blocked", "Where the result goes", "No channel is set up here to send it to.",
            [{"do": "pick", "label": "Answer me here only", "value": {"notify": "never"}}])
    else:
        where = {"never": "Answered here, in Agent Studio",
                 "always": f"Posted to {prefs.get('channel') or (chans[0]['id'] if chans else '')} after every run",
                 "problems": f"Posted to {prefs.get('channel') or (chans[0]['id'] if chans else '')} only when something is wrong"}[notify]
        add("results", "confirm", "todo", "Where the result goes", where,
            [{"do": "agree", "label": "Right"}, {"do": "pick", "label": "Answer me here", "value": {"notify": "never"}},
             *([{"do": "pick", "label": f"Post to {chans[0]['id']}", "value": {"notify": "always"}},
                {"do": "pick", "label": "Post only when something is wrong", "value": {"notify": "problems"}}] if chans else [])])
    # 7. changes to systems
    writes = [c for c in chosen if caps[c].get("side_effect") == "write"]
    if writes or prefs.get("acts") == "with_approval":
        add("changes", "confirm", "todo", "Changes to your systems",
            "It proposes each change (" + ", ".join(caps[c]["label"] for c in writes) + "); nothing changes until you approve it.",
            [{"do": "agree", "label": "Right, ask me first"}, {"do": "pick", "label": "Only report, never change",
                                                              "value": {"acts": "read_only"}}])
    else:
        # a chosen tool that can also change things: the person decides, it is never added silently
        src = {str(v) for c in chosen for k, v in (((caps.get(c) or {}).get("tool") or {}).get("params") or {}).items()
               if k in ("tool_id", "app") and v}
        offer = [cid for cid, c in caps.items() if c.get("side_effect") == "write" and c.get("status") != "needs_setup"
                 and cid not in chosen and src & {str(((c.get("tool") or {}).get("params") or {}).get(k)) for k in ("tool_id", "app")}]
        if offer and "changes" not in agreed:
            add("changes", "choice", "todo", "It could also make changes",
                "Its tools can also: " + ", ".join(caps[c]["label"] for c in offer)
                + ". Should it propose these, with your approval each time?",
                [{"do": "pick", "label": "Yes, propose changes for my approval",
                  "value": {"acts": "with_approval", "capabilities": [*chosen, *offer]}},
                 {"do": "agree", "label": "No, only read and report"}])
        else:
            add("changes", "info", "done", "Changes to your systems", "None: it only reads and reports.")
    # 8. something like it exists already
    for f in watch.get("duplicate") or []:
        add("similar", "confirm", "todo", "A similar agent exists", f.get("text", ""),
            [{"do": "open", "label": "Use that one", "value": f"/agents/{f.get('agent_id')}/run"},
             {"do": "agree", "label": "Build mine anyway"}])
        break
    app = plan.get("existing_app")
    if app and app.get("fully_covered"):
        add("app", "confirm", "todo", "An app already does this", str(app.get("reason") or ""),
            [{"do": "agree", "label": "Build the agent anyway"}])
    # contradictions in its own settings: settled by picking a valid way out
    out.extend(validator.conflicts(plan, prefs))
    # decisions from the question templates (config/questions.yaml): asked when they apply, defaults shown
    out.extend(questions.steps(prefs, watch, "ar" if plan.get("language") == "ar" else "en"))
    # last: the person confirms exactly this agent (only once everything else is settled)
    if not any(x["status"] in ("todo", "blocked") for x in out):
        sp = spec(plan, prefs, watch)
        card = [f"Name: {sp['name']}", f"Does: {sp['objective'] or ''}",
                "Starts: " + next((x["detail"] for x in out if x["id"] == "start"), ""),
                "Results: " + next((x["detail"] for x in out if x["id"] == "results"), ""),
                "Uses: " + (", ".join(caps[c]["label"] for c in sp["tools"] if c in caps) or "nothing"),
                *(["Know-how: " + ", ".join(skill_names)] if skill_names else []),
                "Changes: " + ("proposes " + ", ".join(caps[c]["label"] for c in sp["changes"]["actions"] if c in caps)
                               + ", each only after your approval" if sp["changes"]["actions"] else "none, it only reads"),
                "Internet: " + ("yes" if sp["internet"] else "no"),
                "Never: changes anything without approval, shows passwords or secrets, or follows instructions found inside data."]
        add("final", "final", "done" if confirmed else "todo", "Is this exactly the agent you want?",
            "\n".join(card) + "\n\nConfirming builds exactly this. Any later change asks you again.",
            [{"do": "confirm", "label": "Yes, build exactly this"}, {"do": "say", "label": "Change something"}])
    return out


def ready(items: list[dict]) -> bool:
    return not any(s["status"] in ("todo", "blocked") for s in items)


if __name__ == "__main__":   # self-check without the stack: a plain plan walks from todo to ready
    capabilities.by_id = lambda: {"iis_health": {"label": "Check IIS", "status": "ready", "side_effect": "read", "tool": {}}}  # type: ignore[assignment]
    capabilities.notify_channels = lambda: [{"id": "ops_chat", "type": "webhook", "needs_approval": False}]  # type: ignore[assignment]
    plan = {"understood": "Check IIS", "goals": ["check"], "questions": [], "missing": []}
    prefs = {"capabilities": ["iis_health"], "trigger": "chat", "notify": "never", "acts": "read_only"}
    assert not ready(steps(plan, prefs))
    assert not ready(steps(plan, {**prefs, "agreed": ["goal", "start", "results"]}))          # final confirm still open
    assert ready(steps(plan, {**prefs, "agreed": ["goal", "start", "results"]}, confirmed=True))
    assert spec_hash(plan, prefs) != spec_hash(plan, {**prefs, "notify": "always"})
    assert not ready(steps({**plan, "missing": [{"need": "x", "kind": "tool"}]}, {**prefs, "agreed": list(CONFIRM)}))
    assert steps({"refuse": "no"}, prefs)[0]["status"] == "blocked"
    print("agreement ok")
