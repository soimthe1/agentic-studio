"""Uniform result envelope (the tool catalog): {ok, data | error{code, message}, source, fetched_at}.

Errors are returned, not raised, so a flow keeps running and an agent sees a clean, secret-free message.
Unexpected exceptions are reduced to their type name (no stack traces or connection strings to the LLM).
"""

from __future__ import annotations

import datetime as _dt
import logging
import re
from typing import Any, Callable

from .errors import ConfigError, NotAllowed, ToolError, ToolTimeout, UpstreamError
from .redact import redact

log = logging.getLogger("studio_tools")

_CODES = [(ToolTimeout, "timeout"), (NotAllowed, "not_allowed"), (ConfigError, "config"),
          (UpstreamError, "upstream")]


def code_for(exc: BaseException) -> str:
    for cls, code in _CODES:
        if isinstance(exc, cls):
            return code
    if type(exc).__name__ == "Unavailable":
        return "unavailable"
    return "error"


def run(fn: Callable[[], Any], *, source: dict[str, Any]) -> dict[str, Any]:
    fetched_at = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    try:
        data = fn()
    except ToolError as exc:
        return {"ok": False, "error": {"code": code_for(exc), "message": str(exc)}, "source": source,
                "fetched_at": fetched_at}
    except Exception as exc:  # noqa: BLE001 - last line of defence; details go to the server log only
        log.exception("studio_tools: unexpected error in %s", source.get("tool"))
        return {"ok": False, "error": {"code": "internal", "message": f"internal error ({type(exc).__name__})"},
                "source": source, "fetched_at": fetched_at}
    return {"ok": True, "data": hide_secrets(data), "source": source, "fetched_at": fetched_at}


_SECRET_KEY = re.compile(r"(?i)password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|connection ?string")


def hide_secrets(value: Any, key: str = "") -> Any:
    """Secrets inside what a system returned (a config's connection string, a token field) never reach the model, so no
    answer can repeat them. Masked, not dropped: the agent still sees that something was there."""
    if isinstance(value, dict):
        return {k: hide_secrets(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [hide_secrets(v, key) for v in value]
    if isinstance(value, str):
        return f"[hidden {key}]" if key and _SECRET_KEY.search(key) and value else redact(value)
    return value
