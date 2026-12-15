"""Contradictions in an agent's own settings: found by field rules, settled by a valid choice (never on wording)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from agent_studio import capabilities, validator  # noqa: E402

BASE = {"capabilities": ["iis_health"], "trigger": "chat", "notify": "never", "acts": "read_only"}


def _setup(monkeypatch):
    monkeypatch.setattr(capabilities, "by_id", lambda: {"iis_health": {"label": "Check IIS", "side_effect": "read"},
                                                        "server_action": {"label": "Restart", "side_effect": "write"}})


def test_consistent_settings_have_no_conflicts(monkeypatch):
    _setup(monkeypatch)
    assert validator.conflicts({}, BASE) == []
    assert validator.conflicts({}, {**BASE, "capabilities": ["iis_health", "server_action"], "acts": "with_approval"}) == []


def test_each_contradiction_offers_only_valid_ways_out(monkeypatch):
    _setup(monkeypatch)
    c = validator.conflicts({}, {**BASE, "capabilities": ["iis_health", "server_action"]})[0]
    assert c["id"] == "conflict:writes" and all(a["do"] != "agree" for a in c["actions"])   # unsafe: no "keep it"
    silent = validator.conflicts({}, {**BASE, "trigger": "schedule", "cron": "0 7 * * *"})[0]
    assert silent["id"] == "conflict:silent" and any(a["do"] == "agree" for a in silent["actions"])
    assert validator.conflicts({}, {**BASE, "trigger": "schedule", "cron": "0 7 * * *", "agreed": ["conflict:silent"]}) == []
    assert "conflict:nothing_to_read" in {c["id"] for c in validator.conflicts({}, {**BASE, "trigger": "watch", "capabilities": []})}
    assert validator.conflicts({}, {**BASE, "trigger": "schedule", "cron": "*/2 * * * *", "notify": "always"})[0]["id"] == "conflict:too_often"
