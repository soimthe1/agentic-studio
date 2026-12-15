"""Tools written by AI: "read my e-mail" -> Agent Studio writes a Python tool for it, tries it in the engine (where it will
run), shows an administrator the code with a plain risk report, and after approval every agent can reuse it.

Nothing the code may do is blocked (shell commands, PowerShell, files, any library or host): the safeguards are the
risk report (codetool.inspect_code), the administrator's approval of the code, and a person's approval on every call
of an operation that changes something or that the report found risky. Drafts are tool requests (kind "code") and
use the same approval flow as tools learned from a system's description (tools.py).
"""

from __future__ import annotations

import json
import re

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from agent_studio import activity, capabilities, codetool, roles, settings, store, vault

router = APIRouter(prefix="/api/studio/v1", tags=["Tools written by AI"])

WRITE = """You write ONE Python tool for an AI agent in an organisation's private network. Rules:
- One class named Tool. Each public method is one operation the agent can call: simple typed arguments (str, int,
  float, bool, list, dict) with defaults where sensible, a one-line docstring saying what it does, and a JSON-friendly
  return value (dict/list/str/number). Keep results small (summaries, at most ~200 items).
- Never guess column or field names: read the real header row / keys from the data first, match the names you need
  against them (case-insensitive, ignoring spaces and underscores), and include the names you used in the result.
- Class attributes: HOSTS = ["host:port", ...] it talks to; SECRETS = ["NAME", ...] for passwords/tokens (read them
  with self.secret("NAME"), never hard-code or print them). A system that answered "HTTP 200" (WHAT ANSWERS AT) without
  asking to sign in needs no secret: then SECRETS = [] (an optional key may be read with self.secret only if it is set);
  CHANGES = ["method", ...] for every method that changes,
  sends, deletes or runs commands. Saving results into self.files_dir (the person's own files) is NOT a change: never
  list a method in CHANGES only because it writes its results there.
- No constructor arguments. Provided on every call: self.user (the person's login, may be empty), self.files_dir
  (that person's own files folder: read their files and write results there), self.secret("NAME"),
  self.place("name") (the path of a shared folder listed below) and self.places (all of them). These are attributes
  set before every call: never make them method arguments. On a problem raise ValueError("plain words"); never
  return {{"status": "error"}}. Every shared folder
  can be read AND written: reading is free; a method that writes into a folder not marked "writes freely" is a
  change (list it in CHANGES) and runs after a person approves it. Writing is never a reason to refuse.
- Shared folders: {places}. Data that lives in one of them (logs, CSV, exports, configs) is reachable: read it
  from there, never ask for it.
- Internet: {internet}
- Big or long work (many sources, thousands of records, downloads): do the whole job inside one method, write the
  data to files (self.files_dir, or a writable shared folder) and return only a short summary (counts, file names,
  problems per source). Set TIMEOUT = <seconds> on the class when it needs more than 60 s (up to {max_timeout}).
  Give such methods a limit argument (e.g. max_sources) so a person can try them on a few items first.
- Any library/program may be used, but only these exist where it runs: {env}. Prefer the standard library.
- Make it robust: timeouts on network calls, clear error messages (raise ValueError("plain words")). Dates and times
  timezone-aware (datetime.now(timezone.utc)). Internal systems often use the organisation's own certificate
  authority: when a certificate cannot be verified, still do the job (e.g. read the certificate) and report
  "trusted": false instead of failing. A problem with one item goes in that item's result, never stops the rest.
- The studio around the tool does the rest: WHEN it runs (schedules, "every day at 6"), approvals before changes,
  notifications, remembering earlier runs between days, and talking to people. Never refuse because of those and never
  build them into the code: write only the operations (read, check, find, change one thing). A change method (in
  CHANGES) does exactly one change and is run only after a person approves it. Decisions belong to the agent:
  the new value (a replacement URL, a new setting, a text) is an ARGUMENT the agent passes after its own
  investigation - never refuse because the tool itself cannot know it.
- If one of the existing tools already covers the need, do not write code: answer {{"reuse": "<tool id>"}}.
- Never invent where data comes from. If the need is data that only exists inside another system or collection you
  were not given (its logs, tickets, inventory, history, monitoring data) and no address, share, server, shared
  folder or library to reach it is in the need, the details or the shared folders above, do not write code: answer {{"impossible": "<plain words: which system or
  data is needed, and what to bring: its web address/API, a file share path, a database, or an MCP server>"}}.
  What the machine can find out by itself is never "impossible": name lookups through the system resolver (socket),
  ping, open ports, certificates, a web page at an address the person gives, date and time math, text and files the
  person passes in. Write the code for those.
Existing tools: {existing}
Answer JSON only: {{"reuse": null, "name": "short tool name", "purpose": "one plain line", "code": "<the python file>"}}"""


class DraftIn(BaseModel):
    need: str = Field(min_length=3, max_length=2000)
    details: str = Field("", max_length=2000)       # e.g. the mail server's address, the account to use
    update_of: str = Field("", max_length=40)        # a tool written earlier: change it (new version) instead of a new one


class TryIn(BaseModel):
    method: str = Field(min_length=1, max_length=80)
    args: dict = Field(default_factory=dict)


class SecretIn(BaseModel):
    name: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_]+$")
    value: str = Field(min_length=1, max_length=2000)


def secret_env(tool_id: str, name: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", f"STUDIO_CODE_{tool_id}_{name}".upper())[:120]


def _engine(method: str, path: str, body: dict | None = None, timeout: float = 120) -> dict:
    from agent_studio.engine import _cfg

    cfg = _cfg()
    with httpx.Client(base_url=cfg["url"], timeout=timeout, trust_env=False) as c:
        r = c.request(method, path, json=body, headers={"X-Studio-Engine-Secret": settings.secret(cfg["secret_env"])})
    r.raise_for_status()
    return r.json()


def max_timeout() -> int:
    """Longest a written tool may run in one call (seconds); an administrator sets code_tools.max_timeout_s."""
    return int((capabilities.tools_config().get("code_tools") or {}).get("max_timeout_s") or 3600)


def free_places() -> list[str]:
    """Shared folders an administrator opened for writing without asking (e.g. an outbox for transfer)."""
    return [str(x) for x in (capabilities.tools_config().get("places") or {}).get("writable") or []]


def existing() -> dict[str, dict]:
    return {k: v for k, v in (capabilities.tools_config().get("code") or {}).items() if isinstance(v, dict)}


SAMPLER = '''
import csv, io, json, os
class Tool:
    def sample(self, names: str = ""):
        """Read-only look at shared folders: files, CSV headers and rows, YAML/JSON structure, first log lines."""
        def shape(v, depth=0):
            if isinstance(v, dict):
                return {k: shape(x, depth + 1) for k, x in list(v.items())[:12 if depth < 2 else 4]} if depth < 5 else "{...}"
            if isinstance(v, list):
                return ([shape(v[0], depth + 1)] + (["... %d items" % len(v)] if len(v) > 1 else [])) if v else []
            return v if isinstance(v, (int, float, bool)) or v is None else str(v)[:80]
        out = {}
        for name in [n.strip() for n in names.split(",") if n.strip()]:
            root = self.place(name)
            files = sorted(f for f in os.listdir(root) if os.path.isfile(os.path.join(root, f)))[:40]
            seen = {"files": {f: os.path.getsize(os.path.join(root, f)) for f in files}, "samples": {}}
            for f in [f for f in files if f.lower().endswith((".csv", ".yaml", ".yml", ".json", ".log", ".txt", ".tsv"))][:8]:
                path = os.path.join(root, f)
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read(200000)
                low = f.lower()
                if low.endswith((".csv", ".tsv")):
                    rows = list(csv.reader(io.StringIO(text), delimiter="\\t" if low.endswith(".tsv") else ","))
                    seen["samples"][f] = {"header": rows[0] if rows else [], "first_rows": rows[1:4], "rows": len(rows) - 1}
                elif low.endswith((".yaml", ".yml", ".json")):
                    try:
                        if low.endswith(".json"):
                            data = json.loads(text)
                        else:
                            import yaml
                            data = yaml.safe_load(text)
                        seen["samples"][f] = {"structure": shape(data)}
                    except Exception as exc:
                        seen["samples"][f] = {"first_lines": text.splitlines()[:6], "parse_error": str(exc)[:120]}
                else:
                    seen["samples"][f] = {"first_lines": text.splitlines()[:5]}
            for f, v in list(seen["samples"].items()):   # each file its own budget, so every file is shown
                s = json.dumps(v, default=str, ensure_ascii=False)
                if len(s) > 1100:
                    seen["samples"][f] = {"preview": s[:1100] + " ..."}
            out[name] = seen
        return out
'''


def sample_places(need: str, details: str) -> str:
    """The shared folders the request names, as they really are (read-only, run where tools run). Given to the tool
    writer so it uses the real file names, columns and structure instead of guessing them."""
    try:
        places = (_engine("GET", "/studio-engine/python", timeout=20).get("places") or {})
        named = [n for n in places if n.lower() in f"{need} {details}".lower()]
        if not named:
            return ""
        out = _engine("POST", "/studio-engine/code-test", {"code": SAMPLER, "method": "sample", "args": {"names": ",".join(named)},
                                                            "secrets": {}, "timeout": 60, "owner": "", "user": ""}, timeout=90)
    except Exception:  # noqa: BLE001 - looking first is a help; the writer still works without it
        return ""
    return json.dumps(out.get("result"), default=str, ensure_ascii=False)[:7000] if out.get("ok") else ""


def write(need: str, details: str, repair: str = "", current: str = "", review: str = "") -> dict:
    from agent_studio import ai_providers

    env = _engine("GET", "/studio-engine/python", timeout=20)
    env_text = (f"Python {env['python']} on {env['os']}; packages: " + ", ".join(f"{k} {v}" for k, v in env["packages"].items())
                + "; programs: " + (", ".join(env["programs"]) or "none (no PowerShell, no shell tools)"))
    tools = "; ".join(f"{k}: {v.get('purpose', '')}" for k, v in existing().items()) or "none"
    shared = env.get("places") or {}
    places_text = "; ".join(f"{n} ({p['path']}, " + ("writes freely" if p.get("writable") else "writes need a person's approval: put that method in CHANGES") + ")"
                            for n, p in shared.items()) or "none connected"
    online = bool((capabilities.tools_config().get("web") or {}).get("enabled"))
    internet = ("available: public websites and APIs may be used; name lookups, ping and ports work too." if online else
                "NOT available here (private network only). Never call public websites or APIs; if the need is only "
                "possible with the internet, answer impossible and say the data must be brought inside first (a shared "
                "folder or an internal system). The private network itself always works: name lookups through the "
                "system resolver (socket), ping, open ports, certificates and internal web addresses.")
    msgs = [{"role": "system", "content": WRITE.format(env=env_text, existing=tools, places=places_text, internet=internet,
                                                       max_timeout=max_timeout())},
            {"role": "user", "content": json.dumps({"need": need, "details": details}, ensure_ascii=False)}]
    if current:   # a change to an existing tool: keep what works, keep operation names unless asked otherwise
        msgs.append({"role": "user", "content": "This is the tool's current code. Change it as asked above; keep the "
                     "same class and existing operation names unless the change asks otherwise; never answer reuse.\n\n" + current})
    if repair:
        msgs.append({"role": "user", "content": "Your previous code was not a valid tool: " + repair + " Write it again."})
    if review:   # the code ran on the real data: the writer checks its own results once
        msgs.append({"role": "user", "content": "Each safe operation of this code was just run on the real data. Results:\n"
                     + review + "\nIf any result is wrong - an error, or empty / zero / missing fields where the data "
                     "clearly has items, or counts that disagree with DATA AS IT REALLY IS (e.g. 0 failing where the sample "
                     "shows failures, 0 items parsed from a file that has entries) - fix the code. If every result is right, "
                     "return the same code unchanged."})
    ai_providers.configure(settings.load()["ai"], base_dir=settings.REPO)
    try:
        # a whole tool is up to ~6000 tokens: at ~10 tokens/s on a busy model that takes minutes, not seconds
        raw = ai_providers.chat(msgs, profile=settings.load()["app"]["designer_profile"], json_mode=True, max_tokens=6000, timeout=900)
        return json.loads(raw) or {}
    except ai_providers.AIError as exc:   # model busy or down: a plain answer, never a server error
        return {"busy": str(exc)[:200]}
    except ValueError:
        return {}


def try_code(spec: dict, tool_id: str, method: str | None = None, args: dict | None = None, owner: str = "", user: str = "") -> dict:
    """Run one operation in the engine with its saved secrets; without a method, every safe one needing no values
    (up to six), so a tool whose other operations are broken is not approved on the strength of one."""
    from datetime import datetime, timezone

    info = spec["inspect"]
    if method is None:
        safe = [m["name"] for m in info["methods"] if not m["change"] and not m["required"]][:6]
        if not safe:
            return {"at": datetime.now(timezone.utc).isoformat(), "passed": False, "results": [{"id": "-", "summary": "Try it",
                    "ok": None, "detail": "every operation needs values or changes something: try one by hand"}]}
        runs = [try_code(spec, tool_id, m, None, owner, user) for m in safe]
        results = [r for run in runs for r in run["results"]]
        return {"at": datetime.now(timezone.utc).isoformat(), "passed": all(r["ok"] for r in results), "results": results}
    secrets = {n: vault.get(secret_env(tool_id, n)) for n in info.get("secrets") or []}
    try_s = min(int(info.get("timeout") or 60), max_timeout(), 600)   # a try waits at most 10 minutes
    missing = [n for n, v in secrets.items() if not v]
    if missing:
        return {"at": datetime.now(timezone.utc).isoformat(), "passed": False, "results": [{"id": method, "summary": method,
                "ok": False, "detail": f"enter {', '.join(missing)} first (kept encrypted)"}]}
    try:
        out = _engine("POST", "/studio-engine/code-test", {"code": spec["code"], "method": method, "args": args or {},
                                                            "secrets": secrets, "timeout": try_s, "owner": owner, "user": user}, timeout=try_s + 30)
    except httpx.HTTPError as exc:
        out = {"ok": False, "error": f"the engine could not run it ({type(exc).__name__})"}
    said_error = codetool.failed_result(out.get("result")) if out.get("ok") else ""
    said_error = said_error or (guessed_fields(out.get("result")) if out.get("ok") else "")
    ok = bool(out.get("ok")) and not said_error          # a returned {"status": "error"} is a failure too
    detail = ("reported an error: " + said_error[:280] if said_error else
              json.dumps(out.get("result"), default=str)[:300] if out.get("ok") else out.get("error", "failed"))
    return {"at": datetime.now(timezone.utc).isoformat(), "passed": ok,
            "results": [{"id": method, "summary": method, "ok": ok, "detail": detail}]}


def guessed_fields(result, path: str = "result") -> str:
    """Signs that the code guessed field or column names the data does not have: results grouped under a blank key, or
    a field that is empty in every item of a list. Such a run 'works' but returns nothing useful; it counts as failed
    with a plain reason, so the writer repairs it (reading the real header or field names first)."""
    if isinstance(result, dict):
        if "" in result or None in result:
            return (f"{path} has values grouped under a blank key: a column or field name was guessed and does not exist "
                    "in the data. Read the real header / field names first and use them.")
        for k, v in list(result.items())[:50]:
            found = guessed_fields(v, f"{path}.{k}")
            if found:
                return found
    elif isinstance(result, list) and len(result) >= 2 and all(isinstance(x, dict) for x in result[:50]):
        keys = {k for x in result[:50] for k in x}
        blank = [k for k in keys if all(x.get(k) in ("", None) for x in result[:50])]
        if blank:
            return (f"in {path}, '{blank[0]}' is empty in every item: that field was probably guessed. Read the real "
                    "header / field names from the data and use them.")
        for i, x in enumerate(result[:5]):
            found = guessed_fields(x, f"{path}[{i}]")
            if found:
                return found
    return ""


def draft(need: str, details: str, owner: str, who: str, update_of: str = "") -> dict:
    from agent_studio.tools import _slug

    rows = store.list_tool_drafts(None)
    current = ""
    if update_of:
        approved = [d for d in sorted(rows, key=lambda d: d["updated_at"]) if d["tool_id"] == update_of and d["status"] == "approved"]
        if not approved or approved[-1]["spec"].get("kind") != "code":
            return {"outcome": "none", "text": f"There is no approved tool written by AI called '{update_of}'."}
        if any(d["tool_id"] == update_of and d["status"] == "draft" for d in rows):
            return {"outcome": "none", "text": "A change to this tool is already waiting for approval."}
        current = approved[-1]["spec"]["code"]
    if not current:   # an address in the request: say what answers there (a product without an API description)
        from agent_studio.tools import fingerprint
        for url in list(dict.fromkeys(re.findall(r"https?://[^\s,;'\"]+", f"{need} {details}")))[:2]:
            seen = fingerprint(url.rstrip(".)"))
            if seen and seen not in details:
                details = (details + f"\nWHAT ANSWERS AT {url}: {seen}")[:3000]
    looked = sample_places(need, details)   # files in a named shared folder: look at the real data before writing
    if looked:
        details = (details + "\nDATA AS IT REALLY IS (read-only sample of the shared folder): use these exact file names, "
                   "columns, keys and values - never guess them - and make your results agree with this data: " + looked)[:10000]
    got = write(need, details, current=current)
    if got.get("busy"):
        return {"outcome": "none", "text": "The AI model did not answer in time (it may be busy). Try again in a few minutes."}
    if got.get("impossible") and not got.get("code") and re.search(r"(?i)approv|chang|writ|edit|modif|replac", str(got["impossible"])):
        # refused because it would change something: changes are allowed (with a person's approval) - one more try
        got = write(need, (details + "\nIMPORTANT: changing files in a shared folder, or anything else, IS allowed: write the "
                           "code and list that method in CHANGES; a person approves every call. Do not answer impossible "
                           "for that reason.")[:10000], current=current)
    if got.get("busy"):
        return {"outcome": "none", "text": "The AI model did not answer in time (it may be busy). Try again in a few minutes."}
    if got.get("impossible") and not got.get("code"):   # the data lives elsewhere: connect that system instead
        return {"outcome": "none", "text": "This cannot be written as a tool on its own: " + str(got["impossible"])[:500]
                + " Connect it with 'Connect a system' (its web address) or 'Connect an MCP server', then use it."}
    if not update_of and got.get("reuse") and got["reuse"] in existing():
        return {"outcome": "reuse", "tools": [got["reuse"]], "text": f"Already available: use the tool '{got['reuse']}'."}
    info = codetool.inspect_code(str(got.get("code") or ""), free_places())
    if not info["ok"]:                                      # one repair round with the exact problem
        got = write(need, details, info["error"], current)
        info = codetool.inspect_code(str(got.get("code") or ""), free_places())
        if not info["ok"]:
            return {"outcome": "none", "text": "No working tool could be written for this: " + info["error"]}
    tool_id = update_of or _slug(got.get("name") or need, 30)
    taken = set(capabilities.tools_config().get("apps") or {}) | set(existing()) | {d["tool_id"] for d in rows if d["status"] not in ("rejected", "removed")}
    if not update_of and tool_id in taken:
        tool_id = _slug(f"{tool_id}_{len(rows) + 1}", 30)
    spec = {"kind": "code", "update_of": update_of, "name": str(got.get("name") or tool_id)[:60], "purpose": str(got.get("purpose") or need)[:400],
            "need": need, "details": details, "code": got["code"], "inspect": info, "requested_by": who,
            "base_url": ", ".join(info["hosts"]) or "-", "operations": [{"id": m["name"], "summary": m["doc"],
                                                                         "kind": "change" if m["change"] else "read"} for m in info["methods"]]}
    try:   # libraries it needs that the engine does not have (air-gapped: they must be brought)
        need_libs = _engine("POST", "/studio-engine/check-imports", {"code": got["code"]}, timeout=30)
    except httpx.HTTPError:
        need_libs = {"missing": [], "steps": ""}
    spec["missing"], spec["bring"] = need_libs["missing"], need_libs["steps"]
    if spec["missing"] and (capabilities.tools_config().get("web") or {}).get("enabled"):
        # internet is allowed here: bring the libraries automatically (wheels only); the approver sees what came in
        pkgs = sorted({m["package"] for m in spec["missing"]})
        try:
            got_libs = _engine("POST", "/studio-engine/toolkit/install", {"packages": " ".join(pkgs), "download": True}, 660)
        except httpx.HTTPError as exc:
            got_libs = {"ok": False, "output": type(exc).__name__}
        if got_libs.get("ok"):
            spec["downloaded"], spec["missing"], spec["bring"] = pkgs, [], ""
            info["risks"] = info["risks"] + [{"kind": "library", "level": "medium", "line": 0,
                                              "text": "downloaded from the internet and installed: " + ", ".join(pkgs)}]
        else:
            spec["bring"] = (spec["bring"] + " Automatic download failed: " + str(got_libs.get("output", ""))[-300:]).strip()
    row = store.create_tool_draft(owner, tool_id, spec)
    test = try_code(spec, tool_id, owner=owner, user=who) if not spec["missing"] else {
        "passed": False, "results": [{"id": "-", "summary": "Libraries", "ok": False, "detail": need_libs["steps"]}]}
    if not spec["missing"] and test["results"] and test["results"][0]["id"] != "-":
        seen = "\n".join(f"- {r['id']}: {'ok' if r['ok'] else 'FAILED'}: {r['detail']}" for r in test["results"])
        again = write(need, details, current=spec["code"], review=seen)
        code2 = str(again.get("code") or "")
        info2 = codetool.inspect_code(code2, free_places()) if code2 and code2.strip() != spec["code"].strip() else {"ok": False}
        if info2["ok"]:
            spec2 = {**spec, "code": code2, "inspect": info2, "base_url": ", ".join(info2["hosts"]) or "-",
                     "operations": [{"id": m["name"], "summary": m["doc"], "kind": "change" if m["change"] else "read"}
                                    for m in info2["methods"]]}
            test2 = try_code(spec2, tool_id, owner=owner, user=who)
            if sum(r["ok"] for r in test2["results"]) >= sum(r["ok"] for r in test["results"]):
                spec, info, test = spec2, info2, {**test2, "reviewed": True}
    store.update_tool_draft_spec(row["id"], {**spec, "test": test})
    risky = [r["text"] for r in info["risks"]]
    return {"outcome": "drafted", "request_id": row["id"], "tool_id": tool_id, "name": spec["name"], "level": info["level"],
            "risks": risky, "methods": info["methods"], "secrets": info["secrets"], "test": test,
            "missing": spec["missing"], "bring": spec["bring"],
            "text": (f"Wrote '{spec['name']}' ({len(info['methods'])} operation(s); risk: {info['level']}"
                     + (f" - {'; '.join(dict.fromkeys(risky))}" if risky else "") + "). "
                     + (spec["bring"] + " " if spec["missing"] else "")
                     + ("Enter " + ", ".join(info["secrets"]) + " on the Systems page, then try it. " if info["secrets"] else "")
                     + "An administrator reads the code and approves it on the Systems page.")}


def contract(spec: dict, tool_id: str) -> dict:
    """The approved code tool as a contract: capabilities (reads; changes behind approval) + its manifest."""
    info = spec["inspect"]
    reads = [m["name"] for m in info["methods"] if not m["change"]]
    changes = [m["name"] for m in info["methods"] if m["change"]]
    caps = []
    if reads:
        caps.append({"id": f"{tool_id}_read", "label": f"Use {spec['name']}", "side_effect": "read",
                     "description": f"{spec['purpose']}: " + "; ".join(m["doc"] for m in info["methods"] if not m["change"])[:600],
                     "tool": {"component": "ext:studio:CodeToolComponent@official", "params": {"tool_id": tool_id, "allowed_operations": ",".join(reads)}},
                     "requires": f"code.{tool_id}"})
    if changes:
        caps.append({"id": f"{tool_id}_change", "label": f"{spec['name']}: changes (with approval)", "side_effect": "write",
                     "approval": "required",
                     "description": "; ".join(m["doc"] for m in info["methods"] if m["change"])[:600],
                     "tool": {"component": "ext:studio:CodeToolComponent@official", "params": {"tool_id": tool_id, "allowed_operations": ",".join(changes)}},
                     "requires": f"code.{tool_id}"})
    manifest = {"purpose": spec["purpose"], "risk_level": info["level"], "hosts": info["hosts"], "changes": changes,
                "methods": {m["name"]: {"args": m["args"], "required": m["required"], "doc": m["doc"]} for m in info["methods"]},
                "secret_envs": {n: secret_env(tool_id, n) for n in info.get("secrets") or []}, "timeout_s": min(int(info.get("timeout") or 60), max_timeout())}
    return {"capabilities": caps, "tools": {"code": {tool_id: manifest}}}


def brief(tool_id: str, allowed: str = "") -> str:
    """One line for the agent: the tool's operations with their arguments."""
    m = existing().get(tool_id) or {}
    ok = {x.strip() for x in allowed.split(",") if x.strip()}
    ops = [f"{n}({', '.join(v.get('args') or [])}): {v.get('doc', '')}" for n, v in (m.get("methods") or {}).items() if not ok or n in ok]
    return f"tool '{tool_id}' operations (call with operation=<name>, arguments={{...}}): " + " | ".join(ops)


class InstallIn(BaseModel):
    packages: str = Field("", max_length=1000)       # empty: everything brought into data/toolkit/wheels


@router.get("/toolkit", summary="Libraries tools written by AI can use: bundled, brought (installed) and waiting to install")
async def toolkit(request: Request):
    from agent_studio.tools import _me

    await _me(request)
    return await run_in_threadpool(_engine, "GET", "/studio-engine/python", None, 30)


@router.post("/toolkit/install", summary="Install libraries brought as files into data/toolkit/wheels (no internet used)",
             dependencies=[roles.need("admin")])
async def toolkit_install(body: InstallIn, request: Request):
    from agent_studio.tools import _me

    me = await _me(request)
    out = await run_in_threadpool(_engine, "POST", "/studio-engine/toolkit/install", {"packages": body.packages}, 660)
    await activity.note(me["username"], "installed libraries for tools" if out.get("ok") else "tried to install libraries",
                        body.packages or "all brought files", out.get("output", "")[-200:])
    return out


@router.post("/tools/code/draft", summary="Need a tool nobody has? Agent Studio writes it (Python), tries it and asks an administrator",
             dependencies=[roles.need("builder")])
async def draft_endpoint(body: DraftIn, request: Request):
    from agent_studio.tools import _me

    me = await _me(request)
    out = await run_in_threadpool(draft, body.need, body.details, me["id"], me["username"], body.update_of)
    if out["outcome"] == "drafted":
        await activity.note(me["username"], "had a tool written by AI", out["tool_id"], f"risk {out['level']}: {body.need[:150]}")
    return out


@router.post("/tools/code/{request_id}/try", summary="Run one operation of a written tool in the engine (before approval)",
             dependencies=[roles.need("builder")])
async def try_endpoint(request_id: str, body: TryIn, request: Request):
    from agent_studio.tools import _me

    me = await _me(request)
    row = await run_in_threadpool(store.get_tool_draft, request_id)
    if not row or row["spec"].get("kind") != "code":
        raise HTTPException(404, "Not found")
    if row["status"] != "draft" and body.method in set(row["spec"]["inspect"]["methods"] and
                                                       [m["name"] for m in row["spec"]["inspect"]["methods"] if m["change"]]):
        raise HTTPException(409, "After approval, changes run only inside an agent, with a person's approval.")
    result = await run_in_threadpool(try_code, row["spec"], row["tool_id"], body.method, body.args, me["id"], me["username"])
    if row["status"] == "draft":
        await run_in_threadpool(store.update_tool_draft_spec, request_id, {**row["spec"], "test": result})
    return result


@router.post("/tools/code/{tool_id}/secret", status_code=204, summary="Save a value a written tool needs (kept encrypted)",
             dependencies=[roles.need("builder")])
async def secret_endpoint(tool_id: str, body: SecretIn, request: Request):
    from agent_studio.tools import _me

    me = await _me(request)
    rows = await run_in_threadpool(store.list_tool_drafts, None)
    spec = next((d["spec"] for d in rows if d["tool_id"] == tool_id and d["spec"].get("kind") == "code"), None)
    if not spec or body.name not in (spec["inspect"].get("secrets") or []):
        raise HTTPException(404, "This tool does not ask for that value")
    await run_in_threadpool(vault.put, secret_env(tool_id, body.name), body.value)
    await activity.note(me["username"], "saved a value for a written tool", tool_id, body.name)


if __name__ == "__main__":
    spec = {"name": "Mail", "purpose": "Read mail", "inspect": codetool.inspect_code(
        "class Tool:\n    SECRETS=['PW']\n    CHANGES=['move']\n    def unread(self, n: int = 5):\n        '''List unread.'''\n"
        "        return []\n    def move(self, uid: str):\n        '''Move one.'''\n        return uid\n")}
    c = contract(spec, "mail")
    assert [x["id"] for x in c["capabilities"]] == ["mail_read", "mail_change"]
    assert c["capabilities"][1]["side_effect"] == "write" and c["tools"]["code"]["mail"]["changes"] == ["move"]
    assert c["tools"]["code"]["mail"]["secret_envs"] == {"PW": "STUDIO_CODE_MAIL_PW"}
    print("codetools ok")
