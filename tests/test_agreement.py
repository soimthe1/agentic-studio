"""The agreement before building: steps come from the plan and what is set up; Build opens only when all are settled."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from agent_studio import agreement, capabilities  # noqa: E402

CAPS = {"iis_health": {"label": "Check IIS", "status": "ready", "side_effect": "read", "tool": {}},
        "server_action": {"label": "Restart a service", "status": "ready", "side_effect": "write", "tool": {}},
        "web_read": {"label": "Read web pages", "status": "ready", "side_effect": "read", "tool": {}}}
CARD = {"name": "IIS check", "steps": ["Check each node", "Report problems first"]}
PLAN = {"understood": "Check IIS", "goals": ["check"], "questions": [], "missing": [], "new_skill_card": CARD}
PREFS = {"capabilities": ["iis_health"], "trigger": "chat", "notify": "never", "acts": "read_only", "new_skill": True}


def _setup(monkeypatch, web=True):
    caps = dict(CAPS) if web else {k: v for k, v in CAPS.items() if k != "web_read"}
    monkeypatch.setattr(capabilities, "by_id", lambda: caps)
    monkeypatch.setattr(capabilities, "notify_channels", lambda: [{"id": "ops_chat", "type": "webhook", "needs_approval": False}])


def test_build_opens_only_when_every_step_is_settled(monkeypatch):
    _setup(monkeypatch)
    assert not agreement.ready(agreement.steps(PLAN, PREFS))
    settled = agreement.steps(PLAN, {**PREFS, "agreed": list(agreement.CONFIRM)})
    assert settled[-1]["id"] == "final" and not agreement.ready(settled)          # the spec itself is confirmed last
    assert "Changes: none" in settled[-1]["detail"]
    assert agreement.ready(agreement.steps(PLAN, {**PREFS, "agreed": list(agreement.CONFIRM)}, confirmed=True))


def test_any_change_gives_a_new_spec_to_confirm(monkeypatch):
    _setup(monkeypatch)
    h = agreement.spec_hash(PLAN, PREFS)
    assert h == agreement.spec_hash(PLAN, dict(PREFS))
    assert h != agreement.spec_hash(PLAN, {**PREFS, "trigger": "schedule", "cron": "0 7 * * *"})
    assert h == agreement.spec_hash(PLAN, {**PREFS, "agreed": ["goal"]})       # clicking "Right" is not a change


def test_missing_tool_offers_find_write_connect_or_skip(monkeypatch):
    _setup(monkeypatch)
    items = agreement.steps({**PLAN, "missing": [{"need": "read the CSV logs", "kind": "tool"}]}, {**PREFS, "agreed": list(agreement.CONFIRM)})
    step = next(s for s in items if s["id"] == "missing:0")
    assert step["status"] == "todo" and [a["do"] for a in step["actions"]] == ["find", "write", "connect", "skip"]
    assert not agreement.ready(items)


def test_changes_internet_and_schedule_are_asked(monkeypatch):
    _setup(monkeypatch)
    items = {s["id"]: s for s in agreement.steps(PLAN, {**PREFS, "capabilities": ["iis_health", "server_action"], "trigger": "schedule", "cron": None})}
    assert items["changes"]["status"] == "todo" and items["internet"]["status"] == "todo"
    assert items["start"]["title"] == "When should it run?"
    _setup(monkeypatch, web=False)
    assert "internet" not in {s["id"] for s in agreement.steps(PLAN, PREFS)}   # offline installs never offer it


def test_refusal_blocks_everything(monkeypatch):
    _setup(monkeypatch)
    items = agreement.steps({"refuse": "private data"}, PREFS)
    assert len(items) == 1 and items[0]["status"] == "blocked" and not agreement.ready(items)


def test_a_new_skill_is_offered_when_none_fits(monkeypatch):
    _setup(monkeypatch)
    card = {"name": "News source health check", "steps": ["Read the health logs", "List failing sources"], "output_format": "a table"}
    plan = {**PLAN, "new_skill_card": card}
    step = next(s for s in agreement.steps(plan, {**PREFS, "new_skill": None}) if s["id"] == "newskill")
    assert step["status"] == "todo" and "1. Read the health logs" in step["detail"]
    assert next(s for s in agreement.steps(plan, {**PREFS, "new_skill": True}) if s["id"] == "newskill")["status"] == "done"
    assert agreement.spec(plan, {**PREFS, "new_skill": True})["new_skill"] == "News source health check"
    assert agreement.spec(plan, {**PREFS, "new_skill": None})["new_skill"] is None


def test_no_agent_without_know_how(monkeypatch):
    _setup(monkeypatch)
    assisted = {**PLAN, "new_skill_card": None, "missing": [{"need": "read the logs", "kind": "tool"}]}   # assisted lane
    items = agreement.steps(assisted, {**PREFS, "agreed": list(agreement.CONFIRM)}, confirmed=True)
    assert next(s for s in items if s["id"] == "newskill")["status"] == "blocked" and not agreement.ready(items)


def test_a_core_agent_gets_its_patterns_proven_skill(monkeypatch):
    _setup(monkeypatch)
    plan = {**PLAN, "new_skill_card": None}
    items = {x["id"]: x for x in agreement.steps(plan, {**PREFS, "trigger": "schedule", "cron": "0 7 * * *", "new_skill": None})}
    assert items["pattern"]["title"].startswith("Agent type: Report")
    assert "proven pattern" in items["newskill"]["title"] and "Check IIS" in items["newskill"]["detail"]
    assert agreement.spec(plan, {**PREFS, "trigger": "schedule", "new_skill": True})["new_skill"].startswith("Report:")
