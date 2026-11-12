"""Small OpenAI-compatible chat client with environment and ``ml/.env`` config."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ML_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = ML_DIR / ".env"


class LLMConfigurationError(RuntimeError):
    """Raised when endpoint credentials or model settings are missing."""


class LLMRequestError(RuntimeError):
    """Raised when the configured endpoint returns an unusable response."""


def _read_env_file() -> dict[str, str]:
    """Read simple KEY=value entries without printing or exporting secrets."""
    values: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _setting(name: str, default: str | None = None) -> str | None:
    """Prefer process environment values over the private ml/.env file."""
    return os.getenv(name) or _read_env_file().get(name) or default


def _chat_endpoint(base_url: str) -> str:
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return cleaned + "/chat/completions"


def chat_completion(system_prompt: str, user_prompt: str, temperature: float = 0.0) -> str:
    """Call a Chat Completions-compatible API and return its message content."""
    api_key = _setting("LLM_API_KEY")
    base_url = _setting("LLM_BASE_URL", "https://api.openai.com/v1")
    model = _setting("LLM_MODEL")
    timeout_value = _setting("LLM_TIMEOUT_SECONDS", "60")
    if not api_key:
        raise LLMConfigurationError("Set LLM_API_KEY in the environment or ml/.env")
    if not model:
        raise LLMConfigurationError("Set LLM_MODEL in the environment or ml/.env")
    try:
        timeout = float(timeout_value or "60")
    except ValueError as exc:
        raise LLMConfigurationError("LLM_TIMEOUT_SECONDS must be a number") from exc
    if timeout <= 0:
        raise LLMConfigurationError("LLM_TIMEOUT_SECONDS must be positive")

    payload = json.dumps({
        "model": model,
        "temperature": float(temperature),
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }).encode("utf-8")
    request = Request(_chat_endpoint(base_url or ""), data=payload, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            raw_body = response.read()
    except HTTPError as exc:
        detail = exc.read(100).decode("utf-8", errors="replace")
        if api_key:
            detail = detail.replace(api_key, "[redacted]")
        preview = detail[:100]
        raise LLMRequestError(f"HTTP {exc.code}; reply preview: {preview}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
            raise LLMRequestError(f"LLM request timed out after {timeout:g} seconds") from exc
        raise LLMRequestError(f"LLM request failed ({type(exc).__name__})") from exc
    try:
        body: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        preview = raw_body.decode("utf-8", errors="replace")[:100]
        raise LLMRequestError(f"HTTP {status}; reply preview: {preview}") from exc
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMRequestError("LLM response has no chat message content") from exc
    if not isinstance(content, str):
        raise LLMRequestError("LLM response content must be text")
    if _setting("LLM_PRINT_PREVIEW", "0") == "1":
        print(f"HTTP {status}; reply preview: {content[:100]}", flush=True)
    return content


__all__ = ["chat_completion", "LLMConfigurationError", "LLMRequestError"]
