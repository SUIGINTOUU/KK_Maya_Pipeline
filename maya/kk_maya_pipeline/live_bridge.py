"""Local HTTP/1.1 Live Bridge client for Koikatsu <-> Maya 2025."""
from __future__ import annotations

import json
from typing import Any, Dict
import urllib.error
import urllib.request


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _request_json(
    path: str,
    method: str = "GET",
    port: int = 17890,
    timeout: float = 3.0,
) -> Dict[str, Any]:
    url = f"http://127.0.0.1:{int(port)}{path}"
    req = urllib.request.Request(url, method=method)
    if method == "POST":
        req.data = b""
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": False, "error": "empty response"}
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"connection failed: {exc.reason}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def check_health(port: int = 17890, timeout: float = 1.5) -> Dict[str, Any]:
    """Ping KK_MayaExporter Live Bridge /health endpoint."""
    return _request_json("/health", method="GET", port=port, timeout=timeout)


def get_scene(port: int = 17890, timeout: float = 3.0) -> Dict[str, Any]:
    """Query active characters and Studio props in the running Koikatsu game."""
    return _request_json("/scene", method="GET", port=port, timeout=timeout)


def pull_character(index: int = 0, port: int = 17890, timeout: float = 120.0) -> Dict[str, Any]:
    """Trigger immediate character export from running game and return exportDir."""
    return _request_json(f"/pull/character?index={int(index)}", method="POST", port=port, timeout=timeout)


def pull_prop(prop_id: int = 0, port: int = 17890, timeout: float = 120.0) -> Dict[str, Any]:
    """Trigger immediate prop export from running game and return exportDir."""
    return _request_json(f"/pull/prop?id={int(prop_id)}", method="POST", port=port, timeout=timeout)
