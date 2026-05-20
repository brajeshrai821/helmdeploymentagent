"""
Thin wrapper around the Ollama REST API (/api/chat).
Uses `requests` directly so there is no dependency on a specific
version of the `ollama` Python package.
"""
import json
from typing import List, Dict

import requests

from . import config


def chat(messages: List[Dict[str, str]], *, model: str | None = None, host: str | None = None) -> str:
    """
    Send a list of chat messages to Ollama and return the assistant reply.

    Parameters
    ----------
    messages : list of {"role": ..., "content": ...} dicts
    model    : override OLLAMA_MODEL from config
    host     : override OLLAMA_HOST from config
    """
    _model = model or config.OLLAMA_MODEL
    _host = host or config.OLLAMA_HOST

    payload = {
        "model": _model,
        "messages": messages,
        "stream": False,
        "options": config.OLLAMA_OPTIONS,
    }

    try:
        response = requests.post(
            f"{_host}/api/chat",
            json=payload,
            timeout=180,
        )
        response.raise_for_status()
    except requests.exceptions.ConnectionError:
        raise ConnectionError(
            f"Cannot reach Ollama at {_host}. "
            "Make sure Ollama is running: `ollama serve`"
        )
    except requests.exceptions.HTTPError as exc:
        body = exc.response.text[:400] if exc.response else ""
        raise RuntimeError(f"Ollama API error {exc.response.status_code}: {body}") from exc

    return response.json()["message"]["content"]


def list_local_models(host: str | None = None) -> list[str]:
    """Return names of models already pulled into this Ollama instance."""
    _host = host or config.OLLAMA_HOST
    try:
        resp = requests.get(f"{_host}/api/tags", timeout=5)
        resp.raise_for_status()
        return [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        return []


def is_model_available(model: str, host: str | None = None) -> bool:
    """True if *model* is present in the local Ollama library."""
    models = list_local_models(host)
    return any(m == model or m.startswith(model.split(":")[0] + ":") for m in models)
