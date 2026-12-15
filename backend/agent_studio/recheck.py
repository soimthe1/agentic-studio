"""System re-check: the operations agents really use are checked on a schedule (read-only), so a system that changed
is noticed before its agents fail.

Only what is used is guarded: a system's other operations are not listed or kept (they are read fresh, and only the
ones a job needs are added, when an agent needs them). An approved operation that is gone is flagged with the agents
that use it; a system that does not answer counts as a problem only after 3 checks in a row. Results: GET
/tools/recheck and on the Systems page. config: app.recheck_hours (default 24; 0 = off).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone

import yaml
from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from agent_studio import capabilities, roles, settings

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/studio/v1", tags=["Tools"])
LEARNED = re.compile(r"learned from (\S+)")


def _state_file():
    return capabilities.contracts_dir() / ".recheck.json"


def results() -> dict[str, dict]:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def systems() -> list[dict]:
    """Connected systems learned from a published description: [{id, name, contract_url, verify, operations}]."""
    out = []
    for f in sorted(capabilities.contracts_dir().glob("*.yaml")):
        text = f.read_text(encoding="utf-8")
        m = LEARNED.search(text.split("\n", 2)[0] if text.startswith("#") else "")
        doc = yaml.safe_load(text) or {}
        for app_id, app in ((doc.get("tools") or {}).get("apps") or {}).items():
            if not isinstance(app, dict) or app.get("mock"):
                continue
            name = next((a.get("name") for a in doc.get("apps") or [] if a.get("id") == app_id), app_id)
            out.append({"id": app_id, "name": name, "contract_url": m.group(1) if m else None,
                        "verify": app.get("verify", True) is not False,
                        "operations": {f"{str(o.get('method', 'GET')).upper()} {o.get('path')}": k
                                       for k, o in (app.get("operations") or {}).items() if isinstance(o, dict)}})
    return out


def check(system: dict, before: dict | None = None) -> dict:
    """Read one system's description again and compare it with the approved operations."""
    from agent_studio import tools
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rec = {"id": system["id"], "name": system["name"], "checked_at": now, "new": [], "gone": [], "status": "ok"}
    if not system.get("contract_url"):
        rec["status"] = "not_described"   # connected without a published description: nothing to compare
        return rec
    why: list = []
    got = tools._fetch(system["contract_url"], verify=system["verify"], why=why)
    if not got:
        fails = int((before or {}).get("fails") or 0) + 1
        return {**rec, "status": "unreachable" if fails >= 3 else "no_answer", "fails": fails,
                "detail": "the system did not answer" if "unreachable" in why else "its description could not be read"}
    _, data = got
    ops = tools._from_openapi(data) if "paths" in data else tools._from_contract_yaml(data)
    now_ops = {f"{o['method']} {o['path']}": o for o in ops}
    approved = system["operations"]
    rec["gone"] = [{"operation": approved[k], "call": k} for k in approved if k not in now_ops]
    if rec["gone"]:
        rec["status"] = "changed"
        from agent_studio import store
        rec["agents"] = [a["name"] for a in store.agents_using(tools.caps_of(system["id"]))][:20]   # who would break
    return rec


def run_all() -> dict[str, dict]:
    before = results()
    out = {s["id"]: check(s, before.get(s["id"])) for s in systems()}
    _state_file().write_text(json.dumps(out, indent=1), encoding="utf-8")
    for r in out.values():
        if r["status"] != before.get(r["id"], {}).get("status") and r["status"] in ("changed", "unreachable"):
            text = {"changed": f"{len(r['gone'])} approved operation(s) are gone", "unreachable": "does not answer (3 checks in a row)"}[r["status"]]
            log.warning("system re-check: %s %s", r["name"], text)
            try:
                from agent_studio import store
                store.add_activity("agent-studio", f"system re-check: {r['name']} {text}", r["id"], ", ".join(r.get("agents") or []))
            except Exception:  # noqa: BLE001 - recording never stops the check
                pass
    return out


async def loop() -> None:
    hours = float(settings.load()["app"].get("recheck_hours", 24) or 0)
    if hours <= 0:
        return
    await asyncio.sleep(120)   # let the app start first
    while True:
        try:
            await run_in_threadpool(run_all)
        except Exception:  # noqa: BLE001 - a failed round never stops the next one
            log.exception("system re-check failed")
        await asyncio.sleep(hours * 3600)


@router.get("/tools/recheck", summary="What the last re-check of connected systems found")
async def recheck_results(request: Request):
    return {"results": list((await run_in_threadpool(results)).values()),
            "every_hours": float(settings.load()["app"].get("recheck_hours", 24) or 0)}


@router.post("/tools/recheck", summary="Re-check every connected system now (administrators)", dependencies=[roles.need("admin")])
async def recheck_now(request: Request):
    return {"results": list((await run_in_threadpool(run_all)).values())}
