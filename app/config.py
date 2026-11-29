"""Configuration helpers for Zabaani with keyless-startup support."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

# Load .env if present; silently does nothing when missing (keyless startup).
load_dotenv(override=False)

_BASE_DIR = Path(__file__).resolve().parent.parent

_PLACEHOLDER_KEYS = {
    "your_gemini_api_key_here",
    "your-gemini-api-key",
    "your_api_key_here",
    "your-api-key",
    "api_key_here",
    "gemini_api_key_here",
    "changeme",
    "replace_me",
    "none",
    "null",
    "undefined",
}

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB inline audio cap
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB photo import upload cap


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key string (stripped), checking live .env updates."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if is_valid_api_key(env_key):
        return env_key

    if os.getenv("ZABAANI_DISABLE_DOTENV") != "1":
        dotenv_path = _BASE_DIR / ".env"
        if dotenv_path.is_file():
            file_key = (dotenv_values(dotenv_path).get("GEMINI_API_KEY") or "").strip()
            if file_key:
                return file_key
    return env_key


def is_valid_api_key(api_key: str | None) -> bool:
    """Return True when the API key is present and not a template placeholder."""
    if not api_key:
        return False
    cleaned = api_key.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    if lowered in _PLACEHOLDER_KEYS:
        return False
    if lowered.startswith(("your_", "your-", "<", "placeholder", "replace_")):
        return False
    return True


def resolve_gemini_api_key(override_key: str | None = None) -> str:
    """Resolve the active Gemini API key from env/.env first, then optional request override."""
    configured = get_gemini_api_key()
    if is_valid_api_key(configured):
        return configured
    candidate = (override_key or "").strip()
    if is_valid_api_key(candidate):
        return candidate
    return ""


def is_api_key_configured(override_key: str | None = None) -> bool:
    """Check dynamically whether a usable GEMINI_API_KEY is available."""
    return is_valid_api_key(resolve_gemini_api_key(override_key))


def get_gemini_model() -> str:
    """Return the configured Gemini model identifier."""
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"


def get_gemini_tts_model() -> str:
    """Return the configured Gemini text-to-speech model identifier."""
    return os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts").strip() or "gemini-2.5-flash-preview-tts"


def get_database_path() -> Path:
    """Return the resolved SQLite database file path."""
    raw = os.getenv("DATABASE_PATH", "./data/zabaani.db").strip() or "./data/zabaani.db"
    return Path(raw)


def _get_optional_setting(name: str, default: str) -> str:
    """Read an optional setting from env, falling back to .env and then default."""
    val = os.getenv(name, "").strip()
    if val:
        return val
    if os.getenv("ZABAANI_DISABLE_DOTENV") != "1":
        dotenv_path = _BASE_DIR / ".env"
        if dotenv_path.is_file():
            file_val = (dotenv_values(dotenv_path).get(name) or "").strip()
            if file_val:
                return file_val
    return default


def get_shop_upi_id() -> str:
    """Return the merchant's UPI VPA for payment links and QR codes."""
    return _get_optional_setting("SHOP_UPI_ID", "zabaani.shop@upi")


def get_shop_name() -> str:
    """Return the merchant display name for UPI payment links."""
    return _get_optional_setting("SHOP_NAME", "Sharma Kirana Store")


def is_demo_mode() -> bool:
    """Return True when offline demo fixtures mode (DEMO_MODE=1) is enabled."""
    val = _get_optional_setting("DEMO_MODE", "0").strip().lower()
    return val in {"1", "true", "yes", "on"}


def get_shop_pin() -> str:
    """Return optional SHOP_PIN for locking ledger APIs behind cookie auth."""
    return _get_optional_setting("SHOP_PIN", "")


def is_pin_enabled() -> bool:
    """Return True when a non-empty SHOP_PIN is configured."""
    return bool(get_shop_pin())


def get_session_secret() -> str:
    """Return optional SESSION_SECRET used to sign PIN auth cookies."""
    return _get_optional_setting("SESSION_SECRET", "")


def get_default_credit_limit() -> float | None:
    """Return optional global default customer credit limit in INR (DEFAULT_CREDIT_LIMIT)."""
    raw = _get_optional_setting("DEFAULT_CREDIT_LIMIT", "")
    if not raw:
        return None
    try:
        val = float(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def is_handsfree_enabled() -> bool:
    """Return True when experimental continuous hands-free VAD mode (HANDSFREE=1) is enabled."""
    val = _get_optional_setting("HANDSFREE", "0").strip().lower()
    return val in {"1", "true", "yes", "on"}
