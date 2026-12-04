"""Find out which foundation model sits behind the course endpoint.

The app calls the model by the alias "simonbb". OpenAI-compatible servers
(for example vLLM) list their models at GET {OPENAI_BASE_URL}/models; vLLM
also reports the underlying model path in the "root" field. This module
reads that list so the app and the preflight script can show the real model
name. It never prints or returns the API key, and it fails safely (returns
None) when the endpoint is unreachable.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(Path.home() / ".env", override=False)
    load_dotenv(override=False)


def get_model_info(timeout: float = 5.0) -> list[dict] | None:
    """Return [{'id', 'root', 'owned_by'}, ...] from the /models endpoint, or None."""
    _load_env()
    base, key = os.getenv("OPENAI_BASE_URL"), os.getenv("OPENAI_API_KEY")
    if not (base and key):
        return None
    req = urllib.request.Request(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL comes from course config)
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:  # network, auth or format problems -> unknown
        return None
    models = payload.get("data", []) if isinstance(payload, dict) else []
    return [{"id": m.get("id"), "root": m.get("root"), "owned_by": m.get("owned_by")} for m in models]


def describe_model(alias: str | None = None, timeout: float = 5.0) -> str:
    """Human-readable description, e.g. "simonbb (underlying: Qwen/Qwen3-32B)"."""
    alias = alias or os.getenv("CLINICOPS_MODEL", "simonbb")
    info = get_model_info(timeout)
    if not info:
        return f"{alias} (underlying model not reported by the endpoint)"
    match = next((m for m in info if m["id"] == alias), info[0])
    root = match.get("root")
    if root and root != match["id"]:
        return f"{match['id']} (underlying: {root})"
    return str(match["id"])
