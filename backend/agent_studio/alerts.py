"""Alerts: how another system starts an agent made for "when an alert arrives".

The engine runs such an agent from its own signed webhook (HMAC over the body, a rotatable secret). Most in-house
systems can only call a plain URL, so Agent Studio gives each alert agent a relay address with its own key:

  POST /api/studio/v1/alerts/{agent_id}/{key}   (any JSON body, no sign-in; the key is the permission)

Agent Studio checks the key, signs the body the engine's way and hands it over. The owner sees the address (and can
make a new key, which stops the old one at once) on the agent's page. Keys and the engine secret live in the vault.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from agent_studio import activity, roles, settings, vault
from agent_studio.engine import Engine, _cfg

router = APIRouter(prefix="/api/studio/v1", tags=["Alerts"])
MAX_BODY = 256_000   # alerts are small; the relay is open to the network


def _names(agent_id: str) -> tuple[str, str, str]:
    base = "STUDIO_ALERT_" + agent_id.replace("-", "").upper()
    return base + "_KEY", base + "_SECRET", base + "_PATH"


def relay_url(request: Request, agent_id: str, key: str) -> str:
    public = (settings.load()["app"].get("public_url") or str(request.base_url)).rstrip("/")
    return f"{public}/api/studio/v1/alerts/{agent_id}/{key}"


async def _trigger(e: Engine, agent_id: str) -> dict:
    rows = await e._call("GET", "/api/v1/triggers", params={"flow_id": agent_id})
    hook = next((r for r in rows or [] if r.get("kind") == "inbound_webhook" or r.get("provider") == "webhook"), None)
    if not hook:
        raise HTTPException(404, "This agent does not start from alerts. Only agents made for 'when an alert arrives' have an alert address.")
    return hook


@router.get("/agents/{agent_id}/alerts", summary="The address another system calls to start this alert agent")
async def alert_address(agent_id: str, request: Request):
    async with Engine(request) as e:
        await _trigger(e, agent_id)
    key_name, _, _ = _names(agent_id)
    key = await run_in_threadpool(vault.get, key_name)
    return {"ready": bool(key), "url": relay_url(request, agent_id, key) if key else None}


@router.post("/agents/{agent_id}/alerts/key", summary="Make the alert address (or a new key: the old one stops at once)",
             dependencies=[roles.need("builder")])
async def new_alert_key(agent_id: str, request: Request):
    async with Engine(request) as e:
        hook = await _trigger(e, agent_id)
        minted = await e._call("POST", f"/api/v1/triggers/{hook['id']}/signing-secret")
        me = await e.me()
    key_name, secret_name, path_name = _names(agent_id)
    key = secrets.token_urlsafe(24)
    path = urlparse(minted["ingress_url"]).path            # forwarded to the engine's own address, inside the network
    for name, value in ((key_name, key), (secret_name, minted["signing_secret"]), (path_name, path)):
        await run_in_threadpool(vault.put, name, value)
    await activity.note(me["username"], "made an alert address", agent_id)
    return {"ready": True, "url": relay_url(request, agent_id, key)}


@router.post("/alerts/{agent_id}/{key}", status_code=202, summary="Another system sends an alert (no sign-in; the key in the address is the permission)")
async def receive_alert(agent_id: str, key: str, request: Request):
    key_name, secret_name, path_name = _names(agent_id)
    stored = await run_in_threadpool(vault.get, key_name)
    if not stored or not hmac.compare_digest(stored.encode(), key.encode()):
        raise HTTPException(404, "Not found")                # same answer for a wrong key and an unknown agent
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413, "The alert is too large")
    if not body.strip():
        body = b"{}"
    secret, path = await run_in_threadpool(vault.get, secret_name), await run_in_threadpool(vault.get, path_name)
    async with httpx.AsyncClient(base_url=_cfg()["url"], timeout=15, trust_env=False) as c:
        for attempt in range(15):    # a just-made address takes the engine a while to open (404 until then; ~30 s under load)
            ts = str(int(time.time()))
            sig = "v1=" + hmac.new(secret.encode(), f"v1:{ts}:".encode() + body, hashlib.sha256).hexdigest()
            try:
                r = await c.post(path, content=body, headers={"Content-Type": "application/json", "X-Langflow-Signature": sig,
                                                              "X-Langflow-Timestamp": ts})
            except httpx.TransportError:   # the engine dropped the connection (busy or restarting): try again
                if attempt == 14:
                    raise HTTPException(502, "The agent engine did not answer; the alert was not delivered") from None
                await asyncio.sleep(2)
                continue
            if r.status_code != 404 or attempt == 14:
                break
            await asyncio.sleep(2)
    if r.status_code >= 300:
        raise HTTPException(502, "The agent engine did not accept the alert; ask the agent's owner to make a new alert address")
    return {"accepted": True}
