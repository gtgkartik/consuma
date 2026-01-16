from __future__ import annotations

import datetime as dt
from typing import Any

import httpx


def classify_httpx_error(exc: Exception) -> str:
    """
    Map httpx/httpcore exceptions into the required error classes.
    """
    if isinstance(exc, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.PoolTimeout, httpx.WriteTimeout, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.ConnectError):
        # Heuristic: DNS failures usually bubble up as socket.gaierror in __cause__.
        cause = getattr(exc, "__cause__", None)
        if cause is not None and cause.__class__.__name__ == "gaierror":
            return "dns"
        return "connection"
    if isinstance(exc, httpx.NetworkError):
        return "connection"
    return "unknown"


def render_body_template(template: str, context: dict[str, Any]) -> str:
    """
    Minimal templating using Python's str.format_map to avoid extra dependencies.

    Example template:
      {"run_id": "{run_id}", "scheduled_for": "{scheduled_for_iso}"}
    """
    safe_context = dict(context)
    if "scheduled_for" in safe_context and isinstance(safe_context["scheduled_for"], dt.datetime):
        safe_context["scheduled_for_iso"] = safe_context["scheduled_for"].isoformat()
    if "now" in safe_context and isinstance(safe_context["now"], dt.datetime):
        safe_context["now_iso"] = safe_context["now"].isoformat()
    return template.format_map(safe_context)

