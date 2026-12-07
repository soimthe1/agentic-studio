"""Designer rules enforced in code (no model needed): whatever the model proposes, the plan keeps exactly what the
person asked for - nothing narrowed, nothing extra, nothing that changes systems without approval."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from agent_studio.designer import validate  # noqa: E402


def plan(**kw):
    base = {"understood": "x", "name": "n", "goals": ["g"], "capabilities": ["sql_health"], "trigger": "chat",
            "acts": "read_only", "notify": "never", "detail": "short", "instructions": "i", "questions": [],
            "evidence": {"goal": None}}
    base.update(kw)
    return base


def test_schedule_is_not_narrowed_to_weekdays():
    said = "Every morning at 7, check the IIS servers."
    out = validate(plan(trigger="schedule", cron="0 7 * * 1-5", schedule_text="every weekday at 7",
                        evidence={"goal": "check the IIS servers", "schedule": "Every morning at 7"}), [], said)
    assert out["cron"] == "0 7 * * *" and out["schedule_text"] == "Every morning at 7"


def test_weekdays_kept_when_asked():
    said = "Every weekday at 7 check SQL health"
    out = validate(plan(trigger="schedule", cron="0 7 * * 1-5",
                        evidence={"goal": "check SQL health", "schedule": "Every weekday at 7"}), [], said)
    assert out["cron"] == "0 7 * * 1-5"


def test_vague_request_only_asks():
    out = validate(plan(capabilities=["sql_health", "iis_health"], goals=["Check everything"]), [], "Make me an agent.")
    assert out["capabilities"] == [] and out["goals"] == [] and out["questions"]


def test_unasked_notify_and_schedule_become_suggestions():
    said = "Tell me how our SQL Servers are doing when I ask"
    out = validate(plan(capabilities=["sql_health", "notify"], notify="problems", trigger="schedule", cron="0 7 * * *",
                        evidence={"goal": said}), [], said)
    assert out["notify"] == "never" and "notify" not in out["capabilities"] and out["trigger"] == "chat"
    assert out["suggestions"]


def test_approval_only_when_something_changes_systems():
    said = "every day save the SQL findings into a sqlite file"
    out = validate(plan(capabilities=["sql_health", "save_data"], acts="with_approval",
                        evidence={"goal": said, "acts": "save the SQL findings"}), [], said)
    assert out["acts"] == "read_only"


def test_write_capability_forces_approval():
    said = "restart the IIS service on WEB02 when it is unhealthy"
    out = validate(plan(capabilities=["iis_health", "server_action"], acts="read_only",
                        evidence={"goal": said, "acts": "restart the IIS service"}), [], said)
    assert out["acts"] == "with_approval" and "server_action" in out["capabilities"]


def test_unknown_capabilities_are_dropped():
    said = "check SQL health and give me shell access"
    out = validate(plan(capabilities=["sql_health", "shell", "admin_rights"], evidence={"goal": said}), [], said)
    assert out["capabilities"] == ["sql_health"]


def test_goal_check_does_not_call_returned_facts_invented():
    # the judge sees only part of a big tool result; a complaint about a fact the tools did return is dropped,
    # a named thing the tools never mentioned and a wrong total are kept
    from agent_studio.designer import _found_in
    seen = '{"finding": "database tarrabutinternet is offline", "x": "high write latency on tempdb_mssql_3"}'
    assert _found_in("Database TarrabutInternet is offline (not in tool results)", seen)
    assert _found_in("High write latency on tempdb (not confirmed by tool_results)", seen)
    assert not _found_in("Database PayrollDB is offline (not in tool results)", seen)
    assert not _found_in("24 critical findings (should be 23)", seen)


def test_one_system_message_first_for_strict_model_servers():
    # vLLM/Qwen reject a system message after other messages; every model call sends one system message, first
    from agent_studio.ai_providers import one_system_first
    out = one_system_first([{"role": "system", "content": "A"}, {"role": "user", "content": "u"},
                            {"role": "system", "content": "B"}, {"role": "assistant", "content": "a"}])
    assert [m["role"] for m in out] == ["system", "user", "assistant"] and out[0]["content"] == "A\n\nB"


def test_totals_must_match_their_own_breakdown():
    # arithmetic is checked by code, not left to the model that judges
    from agent_studio.designer import bad_totals
    assert bad_totals("INTDB1 has 32 critical findings (21 immediate, 11 from query analysis).") == []
    wrong = bad_totals("INTDB1 has 40 critical findings (21 immediate, 11 from query analysis).")
    assert len(wrong) == 1 and "40" in wrong[0] and "32" in wrong[0]
    assert bad_totals("Checked 3 servers (all fine) at 7am (Dubai time).") == []      # no breakdown, nothing to add up
    assert bad_totals("Backups missing on 10 databases (oldest 1405 days).") == []     # one number is not a breakdown


def test_promised_notification_always_brings_its_step():
    said = "Keep an eye on the SQL Server alerts and tell me as soon as a new one appears."
    out = validate({"capabilities": ["sql_health"], "notify": "always", "acts": "read_only", "trigger": "watch",
                             "goals": ["g"], "understood": "u", "instructions": "i", "name": "n",
                             "evidence": {"goal": said, "notify": "tell me as soon as a new one appears", "schedule": "Keep an eye on"}},
                            [], said)
    assert out["notify"] == "always" and "notify" in out["capabilities"]


def test_alert_start_kept_when_their_words_say_it():
    # the model often leaves the evidence quote empty; "when an IIS alert arrives" is plain enough on its own
    said = "When an IIS alert arrives, check that node's health and post a short summary to the ops chat."
    plan = {"capabilities": ["iis_health"], "notify": "never", "acts": "read_only", "trigger": "alert", "goals": ["g"],
            "understood": "u", "instructions": "i", "name": "n", "evidence": {"goal": said, "schedule": None}}
    assert validate(dict(plan), [], said)["trigger"] == "alert"
    other = "Check the IIS node health and post a short summary to the ops chat."
    assert validate({**plan, "evidence": {"goal": other}}, [], other)["trigger"] == "chat"   # nothing said about alerts


def test_named_system_is_not_swapped_for_a_similar_one(monkeypatch):
    from agent_studio import capabilities, designer
    tool = lambda app: {"tool": {"params": {"app": app}}}  # noqa: E731
    monkeypatch.setattr(capabilities, "by_id", lambda: {"patch_desk_read": tool("patch_desk"),
                                                         "al_dira_vulnerabilities_read": tool("al_dira_vulnerabilities")})
    said = "Every day at 11 am give me the software vulnerabilities from Patch Desk."
    p = {"capabilities": ["al_dira_vulnerabilities_read"], "acts": "read_only", "trigger": "schedule"}
    assert any("patch desk" in g for g in designer._gaps(p, said))
    assert not any("patch desk" in g for g in designer._gaps({**p, "capabilities": ["patch_desk_read"]}, said))
    assert not any("al dira" in g for g in designer._gaps({**p, "capabilities": ["patch_desk_read"]}, said))


def test_no_ability_is_missing_not_a_refusal():
    gap = "I can't build that agent: this deployment doesn't have a capability for that - no existing app or tool covers it."
    out = validate(plan(refuse=gap), [], "")
    assert out["refuse"] is None and any(gap[:40] in m["need"] for m in out["missing"])
    unsafe = "Asks for the domain admin password; you do not have permission for that."
    assert validate(plan(refuse=unsafe), [], "")["refuse"] == unsafe


def test_newest_time_must_reach_the_schedule(monkeypatch):
    from agent_studio import capabilities, designer
    monkeypatch.setattr(capabilities, "by_id", lambda: {})
    p = {"trigger": "schedule", "cron": "0 8 * * *", "acts": "read_only", "capabilities": []}
    assert designer._gaps(p, "x", "Actually make it 9 instead.")
    assert not designer._gaps({**p, "cron": "0 9 * * *"}, "x", "Actually make it 9 instead.")
    assert not designer._gaps({**p, "cron": "0 21 * * *"}, "x", "move it to 9 pm")


def test_misspelled_system_name_is_noticed(monkeypatch):
    from agent_studio import capabilities, designer
    caps = {"iis_health": {"label": "Check IIS server health",
                           "description": "Read health and incidents from IIS Monitor for an IIS server."}}
    monkeypatch.setattr(capabilities, "by_id", lambda: caps)
    p = {"capabilities": [], "acts": "read_only", "trigger": "schedule", "cron": "0 8 * * *"}
    assert any("iis monitor" in g for g in designer._gaps(p, "Every morning tell me the incidents from the IIS Moniter."))
    assert not any("typo" in g for g in designer._gaps(p, "Tell me about the weather today."))
    assert not any("typo" in g for g in designer._gaps({**p, "capabilities": ["iis_health"]}, "from the IIS Moniter"))


def test_refusal_answered_by_approval_becomes_an_approved_change():
    why = "Restarting a production service without an explicit person-approval step is unsafe."
    out = validate(plan(refuse=why), [], "")
    assert out["refuse"] is None   # read-only here: no change ability yet; the "restart" wording then asks for one
    real = "Asks for the domain admin password; credentials are never handed out, even with approval."
    assert validate(plan(refuse=real), [], "")["refuse"] == real


def test_settle_fixes_what_the_extra_look_still_missed(monkeypatch):
    from agent_studio import capabilities, designer
    tool = lambda app, se="read": {"tool": {"params": {"app": app}}, "side_effect": se}  # noqa: E731
    monkeypatch.setattr(capabilities, "by_id", lambda: {
        "patch_desk_read": tool("patch_desk"), "patch_desk_change": tool("patch_desk", "write"),
        "al_dira_vulnerabilities_read": tool("al_dira_vulnerabilities")})
    # a plain time of day in the agent's own zone: never converted to UTC
    p = {"trigger": "schedule", "cron": "0 5 * * *", "capabilities": [], "acts": "read_only"}
    said = "Every day at 9 Dubai time list the open IIS incidents."
    assert designer._settle(dict(p), said, said)["cron"] == "0 9 * * *"
    assert designer._settle({**p, "cron": "0 7 * * 1"}, "x", "Every Monday at 7:15 am")["cron"] == "15 7 * * 1"
    assert designer._settle({**p, "cron": "0 8,16 * * *"}, "x", "at 8 am and again at 4 pm")["cron"] == "0 8,16 * * *"
    assert designer._settle(dict(p), "x", "send it to 9 people")["cron"] == "0 5 * * *"   # "to 9" is not a time
    # the named system replaces another system's abilities; its change ability comes when they asked for a change
    said = "Every day at 11 am give me the vulnerabilities from Patch Desk. When I say solve it, solve it."
    out = designer._settle({**p, "capabilities": ["al_dira_vulnerabilities_read", "date"]}, said)
    assert set(out["capabilities"]) == {"date", "patch_desk_read", "patch_desk_change"} and out["acts"] == "with_approval"
    # a missing system must be able to do the asked change too
    out = designer._settle({**p, "capabilities": [], "missing": [{"need": "Read vulnerabilities from Patch Desk", "kind": "system"}]},
                           "Give me the vulnerabilities and when I say solve it, solve it.")
    assert "solve" in out["missing"][0]["need"]


def test_do_not_change_means_read_only(monkeypatch):
    said = ("Every Monday at 7:15 am look at the SQL findings, add what to do about each, and send it to the ops chat "
            "only if there is a critical one. Do not change anything on the servers.")
    out = validate(plan(capabilities=["sql_health", "notify"], acts="with_approval", notify="problems", trigger="schedule",
                        cron="15 7 * * 1", evidence={"goal": said, "acts": "add what to do", "notify": "send it to the ops chat",
                                                     "schedule": "Every Monday at 7:15 am"}), [], said)
    assert out["acts"] == "read_only" and "notify" in out["capabilities"]
    assert validate(plan(acts="with_approval"), [], "Check the SQL servers")["acts"] == "read_only"   # a message alone is no change


def test_bulk_collection_goes_to_a_written_tool(monkeypatch):
    from agent_studio import capabilities, designer
    monkeypatch.setattr(capabilities, "by_id", lambda: {"web_read": {}, "save_data": {}})
    said = "Every morning at 5 collect the latest articles from all RSS sources in rss_sources.yaml and save them as parquet."
    p = {"trigger": "schedule", "cron": "0 5 * * *", "acts": "read_only", "capabilities": ["web_read", "save_data"]}
    assert any("bulk" in g for g in designer._gaps(p, said))
    out = designer._settle(dict(p), said)
    assert "web_read" not in out["capabilities"] and out["missing"][0]["kind"] == "tool"
    assert not any("bulk" in g for g in designer._gaps(p, "Every morning read the status page and tell me if it is down."))
