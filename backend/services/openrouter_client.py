import hashlib
import json
import time
from typing import Any, Dict, Optional

import requests

from .llm_cache import cache_content, get_cached_content
from .llm_config import LLMConfig, load_config

RETRY_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 1.5


class OpenRouterError(RuntimeError):
    """Raised when an OpenRouter chat-completions request cannot be satisfied."""


def _headers(config: LLMConfig) -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    if config.app_url:
        headers["HTTP-Referer"] = config.app_url
    if config.app_title:
        headers["X-Title"] = config.app_title
    return headers


def _build_payload(prompt_text: str, config: LLMConfig) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": config.model,
        "messages": [{"role": "user", "content": prompt_text}],
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
    }
    if config.reasoning_effort:
        # GLM 5.3 always reasons; this controls how many tokens it spends doing so.
        payload["reasoning"] = {"effort": config.reasoning_effort}
    return payload


def _cache_key(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _error_detail(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text.strip()[:300]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        message = error.get("message") or error.get("code")
        if message:
            return str(message)[:300]
    return response.text.strip()[:300]


def _extract_content(body: Dict[str, Any]) -> str:
    choices = body.get("choices") or []
    if not choices:
        message = ""
        if isinstance(body.get("error"), dict):
            message = str(body["error"].get("message") or "")
        raise OpenRouterError(f"OpenRouter returned no choices: {message or 'unknown error'}")

    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        parts = [str(part.get("text", "")) for part in content if isinstance(part, dict)]
        content = "".join(parts)
    return str(content or "").strip()


def _post(config: LLMConfig, payload: Dict[str, Any]) -> requests.Response:
    url = f"{config.base_url}/chat/completions"
    last_error = ""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.post(
                url,
                headers=_headers(config),
                json=payload,
                timeout=config.timeout_seconds,
            )
        except requests.RequestException as exc:
            last_error = f"{exc.__class__.__name__}: {str(exc).strip() or 'request failed'}"
        else:
            if response.status_code < 400:
                return response
            detail = _error_detail(response)
            last_error = f"HTTP {response.status_code}: {detail}"
            if response.status_code not in RETRY_STATUS_CODES or attempt == MAX_ATTEMPTS:
                raise OpenRouterError(last_error)

        if attempt < MAX_ATTEMPTS:
            time.sleep(BACKOFF_SECONDS * attempt)

    raise OpenRouterError(last_error or "OpenRouter request failed")


def complete(prompt_text: str, config: Optional[LLMConfig] = None) -> str:
    """Send one chat-completions request and return the assistant content."""
    config = config or load_config()
    if not config.api_key:
        raise OpenRouterError("OPENROUTER_API_KEY is not configured")

    payload = _build_payload(prompt_text, config)
    key = _cache_key(payload)
    cached = get_cached_content(key)
    if cached is not None:
        return cached

    response = _post(config, payload)
    try:
        body = response.json()
    except ValueError as exc:
        raise OpenRouterError("OpenRouter returned a non-JSON response body") from exc

    content = _extract_content(body)
    if not content:
        raise OpenRouterError("OpenRouter returned an empty completion")

    cache_content(key, content, config.cache_ttl_seconds)
    return content
