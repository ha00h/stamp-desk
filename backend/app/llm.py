"""Local LLM client (Kapitsa / Ollama, OpenAI-compatible) with schema-forced JSON.

Default path is local. External API switch comes later via env:
  LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
If the server is unreachable, callers fall back to rule-based logic so the
pipeline never stops (same fallback pattern as the boardgame project).
"""
import json, os, urllib.request
from typing import Iterator, Optional

BASE_URL = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:8011/v1")
MODEL = os.environ.get("LLM_MODEL", "qwen3.5-9b")

# Kapitsa 9B structured output can exceed 30s on cold start; keep a hard ceiling.
DEFAULT_LLM_TIMEOUT = int(os.environ.get("LLM_TIMEOUT", "45"))

def _headers():
    return {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "local"),
    }


def chat_json(system, user, schema, timeout=None):
    """Returns parsed dict, or None if LLM unavailable / output invalid / timed out."""
    timeout = DEFAULT_LLM_TIMEOUT if timeout is None else timeout
    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "out", "schema": schema, "strict": True}},
        "reasoning_effort": "none",
    }
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers=_headers(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        return json.loads(data["choices"][0]["message"]["content"])
    except Exception:
        return None


def chat_text(system: str, user: str, timeout=None) -> Optional[str]:
    """Plain-text completion. Returns None if unavailable."""
    timeout = DEFAULT_LLM_TIMEOUT if timeout is None else timeout
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "reasoning_effort": "none",
    }
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers=_headers(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        content = data["choices"][0]["message"]["content"]
        return content if isinstance(content, str) else None
    except Exception:
        return None


def iter_text_chunks(text: str, size: int = 2) -> Iterator[str]:
    """Yield small Unicode chunks for SSE typewriter when LLM stream is unavailable."""
    if not text:
        return
    i = 0
    n = len(text)
    while i < n:
        yield text[i : i + size]
        i += size
