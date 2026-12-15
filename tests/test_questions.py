"""Question templates: asked only when they apply; defaults shown; answers become preferences and agent rules."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from agent_studio import capabilities, director, questions  # noqa: E402

CAPS = {"iis_health": {"side_effect": "read"}, "sql_health": {"side_effect": "read"}, "document": {"side_effect": "files"},
        "server_action": {"side_effect": "write"}, "notify": {"side_effect": "write"}}


def _setup(monkeypatch):
    monkeypatch.setattr(capabilities, "by_id", lambda: CAPS)
    monkeypatch.setattr(capabilities, "tools_config", lambda: {"places": {"root": "/data/places"}})


def test_a_simple_chat_agent_gets_no_extra_questions(monkeypatch):
    _setup(monkeypatch)
    assert questions.steps({"capabilities": ["iis_health"], "trigger": "chat", "notify": "never"}) == []


def test_a_scheduled_report_asks_only_the_file_type(monkeypatch):
    _setup(monkeypatch)
    prefs = {"capabilities": ["iis_health", "sql_health", "document"], "trigger": "schedule", "notify": "always"}
    items = questions.steps(prefs)
    assert [s["id"] for s in items if s["status"] == "todo"] == ["ask:file_format"]
    assert all(s["how"] == "defaulted" for s in items if s["status"] == "done")
    assert not [s for s in questions.steps(prefs, {"facts": {"formats": ["pdf"]}}) if s["id"] == "ask:file_format"]   # named already
    answered = {**prefs, "answers": {"file_format": "PDF", "depth": "Thorough"}}
    assert "Make the file as PDF." in questions.rules(answered)
    assert questions.prefs_effects(answered) == {"effort": "deep"}


def test_alerts_and_changes_bring_their_own_questions(monkeypatch):
    _setup(monkeypatch)
    ids = {s["id"] for s in questions.steps({"capabilities": ["iis_health", "server_action"], "trigger": "alert", "notify": "never"})}
    assert {"ask:alert_filter", "ask:not_approved", "ask:change_fails"} <= ids


def test_rules_reach_the_agent_instructions():
    text = director.instructions({"instructions": "check"}, {"acts": "read_only", "detail": "short", "notify": "never",
                                                             "rules": ["Make the file as PDF."], "capabilities": []}, [])
    assert "Rules the person agreed" in text and "Make the file as PDF." in text
