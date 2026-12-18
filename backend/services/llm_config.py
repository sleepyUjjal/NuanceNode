import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DEFAULT_MODEL = "z-ai/glm-5.3"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_APP_TITLE = "NuanceNode"
VALID_REASONING_EFFORTS = ("minimal", "low", "medium", "high", "max")
DISABLED_REASONING_VALUES = ("off", "none", "disabled")


@dataclass(frozen=True)
class LLMConfig:
    """Runtime settings for the OpenRouter chat-completions client."""

    api_key: str
    model: str
    base_url: str
    temperature: float
    timeout_seconds: int
    max_tokens: int
    reasoning_effort: str
    cache_ttl_seconds: int
    app_url: str
    app_title: str


def _parse_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _parse_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _parse_reasoning_effort() -> str:
    raw = (os.getenv("OPENROUTER_REASONING_EFFORT") or "low").strip().lower()
    if not raw or raw in DISABLED_REASONING_VALUES:
        return ""
    return raw if raw in VALID_REASONING_EFFORTS else "low"


def load_config() -> LLMConfig:
    return LLMConfig(
        api_key=(os.getenv("OPENROUTER_API_KEY") or "").strip(),
        model=(os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL).strip(),
        base_url=(os.getenv("OPENROUTER_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/"),
        temperature=_parse_float("OPENROUTER_TEMPERATURE", 0.1),
        timeout_seconds=_parse_int("OPENROUTER_TIMEOUT", 120, minimum=5),
        max_tokens=_parse_int("OPENROUTER_MAX_TOKENS", 8000, minimum=256),
        reasoning_effort=_parse_reasoning_effort(),
        cache_ttl_seconds=_parse_int("OPENROUTER_CACHE_TTL_SECONDS", 3600),
        app_url=(os.getenv("OPENROUTER_APP_URL") or "").strip(),
        app_title=(os.getenv("OPENROUTER_APP_TITLE") or DEFAULT_APP_TITLE).strip(),
    )
