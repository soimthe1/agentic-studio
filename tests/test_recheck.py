"""System re-check: a connected system's description is compared with what was approved and what was seen before."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from agent_studio import recheck, tools  # noqa: E402

SPEC = {"paths": {"/v1/sources": {"get": {"operationId": "list_sources"}}, "/v1/entities": {"get": {"operationId": "list_entities"}}}}
SYSTEM = {"id": "cat", "name": "Catalog", "contract_url": "http://x/openapi.json", "verify": True,
          "operations": {"GET /v1/sources": "list_sources", "GET /v1/entities": "list_entities"}}


def test_first_check_is_the_baseline(monkeypatch):
    monkeypatch.setattr(tools, "_fetch", lambda url, verify=True, why=None: (url, SPEC))
    r = recheck.check(SYSTEM)
    assert r["status"] == "ok" and not r["new"] and not r["gone"]


def test_only_used_operations_are_guarded(monkeypatch):
    changed = {"paths": {"/v1/sources": {"get": {}}, "/v1/tables": {"get": {"summary": "List tables"}}}}
    monkeypatch.setattr(tools, "_fetch", lambda url, verify=True, why=None: (url, changed))
    monkeypatch.setattr(recheck, "_agents_for", lambda tool_id: ["Weekly catalog summary"], raising=False)
    r = recheck.check(SYSTEM, {"seen": ["GET /v1/sources", "GET /v1/entities"]})
    assert r["status"] == "changed" and r["gone"][0]["call"] == "GET /v1/entities"
    assert "new" not in r or not r["new"]          # unused operations are neither listed nor kept


def test_no_answer_becomes_a_problem_only_after_three_checks(monkeypatch):
    monkeypatch.setattr(tools, "_fetch", lambda url, verify=True, why=None: (why.append("unreachable") if why is not None else None))
    assert recheck.check(SYSTEM, {"fails": 0})["status"] == "no_answer"
    assert recheck.check(SYSTEM, {"fails": 2})["status"] == "unreachable"
