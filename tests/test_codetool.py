"""Tools written by AI (no stack needed): nothing is blocked, risks are named in plain words, changes and risky
operations ask a person on every call, tools run in their own process with a time limit."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agent_studio import codetool, codetools  # noqa: E402

POWERSHELL_TOOL = '''
import subprocess
class Tool:
    HOSTS = ["srv01:5985"]
    SECRETS = ["ADMIN_PW"]
    CHANGES = ["restart_service"]
    def services(self, host: str) -> str:
        """List services on a Windows server."""
        return "ok"
    def run_ps(self, script: str) -> str:
        """Run a PowerShell script."""
        return subprocess.run(["powershell", "-Command", script], capture_output=True, text=True).stdout
    def restart_service(self, name: str) -> str:
        """Restart one service."""
        return name
'''


def test_nothing_is_blocked_but_every_risk_is_named():
    info = codetool.inspect_code(POWERSHELL_TOOL)
    assert info["ok"], "PowerShell / subprocess tools are allowed (the approver decides)"
    assert info["level"] == "high" and any(r["text"] == "runs PowerShell commands" for r in info["risks"])
    by = {m["name"]: m for m in info["methods"]}
    assert not by["services"]["change"]
    assert by["run_ps"]["change"], "a risky operation asks a person on every call"
    assert by["restart_service"]["change"], "a declared change asks a person on every call"


def test_contract_puts_changes_behind_approval():
    spec = {"name": "Win", "purpose": "Windows servers", "inspect": codetool.inspect_code(POWERSHELL_TOOL)}
    c = codetools.contract(spec, "win")
    caps = {x["id"]: x for x in c["capabilities"]}
    assert caps["win_read"]["side_effect"] == "read" and caps["win_change"]["side_effect"] == "write"
    assert set(c["tools"]["code"]["win"]["changes"]) == {"run_ps", "restart_service"}
    assert c["tools"]["code"]["win"]["secret_envs"] == {"ADMIN_PW": "STUDIO_CODE_WIN_ADMIN_PW"}


def test_runs_isolated_with_time_limit():
    code = "import time\nclass Tool:\n    def n(self, x: int = 2):\n        '''Echo.'''\n        return x * 2\n    def hang(self):\n        '''Hang.'''\n        time.sleep(9)\n"
    assert codetool.run(code, "n", {"x": 4}) == {"ok": True, "result": 8}
    assert "stopped" in codetool.run(code, "hang", timeout=1)["error"]


def test_engine_copy_is_identical():
    a = (ROOT / "backend" / "agent_studio" / "codetool.py").read_text(encoding="utf-8")
    b = (ROOT / "tools" / "studio_tools" / "studio_tools" / "core" / "codetool.py").read_text(encoding="utf-8")
    assert a == b, "tools/studio_tools/studio_tools/core/codetool.py must be an exact copy of backend/agent_studio/codetool.py"


def test_shipped_tools_config_loads_in_the_engine():
    # every section tools.yaml ships must be known to the engine side, or every tool fails at run time
    sys.path.insert(0, str(ROOT / "tools" / "studio_tools"))
    from studio_tools.core.config import load_config, places
    cfg = load_config(ROOT / "config" / "tools.yaml")
    assert "places" in cfg and "code_tools" in cfg
    assert isinstance(places(cfg), dict)


def test_writer_instructions_fill_without_errors():
    # a stray { } in the instructions breaks every tool request with a server error
    text = codetools.WRITE.format(env="e", existing="x", places="p", internet="i", max_timeout=60)
    assert '{"status": "error"}' in text and "{env}" not in text


def test_guessed_field_names_count_as_a_failed_try():
    import sys
    sys.path.insert(0, "backend")
    from agent_studio.codetools import guessed_fields
    assert "blank key" in guessed_fields({"rss": {"failing": {"": {"total_runs": 278}}}})
    assert "empty in every item" in guessed_fields([{"name": "", "url": "a"}, {"name": "", "url": "b"}])
    assert guessed_fields({"rss": {"failing": {"bbc": {"runs": 3}}}, "items": [{"name": "x"}, {"name": "y"}]}) == ""


def test_the_writer_looks_at_the_named_shared_folder_first(monkeypatch):
    import sys
    sys.path.insert(0, "backend")
    from agent_studio import codetools
    calls = []

    def fake_engine(method, path, body=None, timeout=120):
        calls.append(path)
        if path == "/studio-engine/python":
            return {"places": {"news-aggregator": {"path": "/data/places/news-aggregator"}, "reports": {"path": "/x"}}}
        return {"ok": True, "result": {"news-aggregator": {"samples": {"rss_health.csv": {"header": ["name", "success"]}}}}}
    monkeypatch.setattr(codetools, "_engine", fake_engine)
    seen = codetools.sample_places("check the health logs in the shared folder news-aggregator", "")
    assert '"header": ["name", "success"]' in seen and calls[-1] == "/studio-engine/code-test"
    assert codetools.sample_places("check SQL health", "") == ""          # no folder named: nothing read
