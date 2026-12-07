"""A small client for OpenAI-compatible chat APIs (FreeLLMAPI, OpenRouter, Ollama, LM Studio, ...).

The dashboard's "Plan with AI" button uses it so the app can do an agent's job without an MCP
client. Configure it with LT_LLM_BASE_URL, LT_LLM_API_KEY and LT_LLM_MODEL.
"""

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings, get_settings

Message = dict[str, str]


class LLMError(Exception):
    """The model could not be reached or gave no usable answer."""


class LLMNotConfigured(LLMError):
    """No LT_LLM_BASE_URL is set."""


NOT_CONFIGURED = "No model API is set up. Set LT_LLM_BASE_URL (and LT_LLM_API_KEY) in .env and restart the app."


def chat_url(base_url: str) -> str:
    """The chat completions URL. A bare host gets the usual /v1 prefix."""
    base = base_url.strip().rstrip("/")
    if urlparse(base).path in ("", "/"):
        base += "/v1"
    return base + "/chat/completions"


def status(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    return {"configured": bool(settings.llm_base_url), "model": settings.llm_model if settings.llm_base_url else None}


def chat(
    messages: list[Message],
    *,
    temperature: float = 0.3,
    settings: Settings | None = None,
    client: httpx.Client | None = None,
) -> str:
    """Send a conversation and return the reply's text."""
    settings = settings or get_settings()
    if not settings.llm_base_url:
        raise LLMNotConfigured(NOT_CONFIGURED)
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    body = {"model": settings.llm_model, "messages": messages, "temperature": temperature, "stream": False}
    url = chat_url(settings.llm_base_url)
    own = client is None
    http = client or httpx.Client(timeout=settings.llm_timeout)
    try:
        res = http.post(url, json=body, headers=headers)
    except httpx.TimeoutException as exc:
        raise LLMError(f"The model API did not answer within {settings.llm_timeout:g} s.") from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Could not reach the model API at {url}: {exc}.{connect_hint(url)}") from exc
    finally:
        if own:
            http.close()
    if res.status_code >= 400:
        raise LLMError(f"The model API answered {res.status_code}: {_error_text(res)}")
    try:
        content = res.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("The model API sent a reply without a message.") from exc
    if not isinstance(content, str) or not content.strip():
        raise LLMError("The model sent an empty reply.")
    return content


LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def in_container() -> bool:
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def connect_hint(url: str, container: bool | None = None) -> str:
    """Why a loopback URL fails from inside Docker, and what to use instead."""
    if urlparse(url).hostname not in LOOPBACK or not (in_container() if container is None else container):
        return ""
    fixed = re.sub(r"//(127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])", "//host.docker.internal", url, count=1)
    base = fixed.removesuffix("/chat/completions")
    return (
        " The tracker runs in Docker, where 127.0.0.1 is the container itself, not your computer. "
        f"Set LT_LLM_BASE_URL={base} in .env and run `docker compose up -d`. On Linux the model API "
        "must also listen on all interfaces (not only 127.0.0.1), or run the tracker without Docker."
    )


def _error_text(res: httpx.Response) -> str:
    try:
        err = res.json().get("error", {})
        message = err.get("message") if isinstance(err, dict) else str(err)
        if message:
            return str(message)[:300]
    except (ValueError, AttributeError):
        pass
    return res.text[:300] or res.reason_phrase


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def parse_json(text: str) -> dict[str, Any]:
    """The JSON object in a reply, tolerating code fences and text around it."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    for candidate in candidates:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start == -1 or end <= start:
            continue
        try:
            value = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("the reply is not a JSON object")
