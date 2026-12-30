"""
Persistent configuration manager for A-X-L Multi-Provider Brain.
Separates secrets (.env API keys) from non-secret preferences (data/brain_config.json)
so both the runtime /brain console and future setup/installer apps can read & write cleanly.
"""

import copy
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Tuple

from dotenv import load_dotenv

logger = logging.getLogger("AXL-Brain-Config")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_PATH = BASE_DIR / ".env"
CONFIG_PATH = BASE_DIR / "data" / "brain_config.json"

SUPPORTED_PROVIDERS: Tuple[str, ...] = ("gemini", "openai", "claude", "local")

DEFAULT_BRAIN_CONFIG: Dict[str, Any] = {
    "active_provider": "gemini",
    "routing_mode": "auto",
    "offline_only": False,
    "cross_provider_fallback": False,
    "fallback_order": [],
    "providers": {
        "gemini": {
            "fast_model": "gemini-3.5-flash-lite",
            "smart_model": "gemini-helium",
            "fast_thinking": "",
            "smart_thinking": "MEDIUM",
            "auto_routing": True,
        },
        "openai": {
            "base_url": "https://api.openai.com/v1",
            "fast_model": "gpt-5.4-mini",
            "smart_model": "gpt-6.1-sol",
            "fast_thinking": "",
            "smart_thinking": "MEDIUM",
            "auto_routing": True,
        },
        "claude": {
            "base_url": "https://api.anthropic.com/v1",
            "fast_model": "claude-haiku-5-5",
            "smart_model": "claude-sonnet-5-6",
            "fast_thinking": "",
            "smart_thinking": "MEDIUM",
            "auto_routing": True,
        },
        "local": {
            "base_url": "http://127.0.0.1:11434/v1",
            "fast_model": "qwen2.5:7b-instruct",
            "smart_model": "",
            "auto_routing": False,
        },
    },
}

_PLACEHOLDER_PREFIXES = ("INSERISCI", "YOUR_", "INSERT_", "REPLACE_", "CHANGEME")


def _parse_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def _is_valid_secret(value: str) -> bool:
    clean = (value or "").strip()
    if not clean:
        return False
    upper = clean.upper()
    return not any(upper.startswith(p) for p in _PLACEHOLDER_PREFIXES)


def get_provider_api_key(provider: str) -> str:
    """Returns the API key for the given provider from environment variables."""
    p = (provider or "").strip().lower()
    if p == "gemini":
        return os.getenv("GEMINI_API_KEY", "").strip()
    if p == "openai":
        return os.getenv("OPENAI_API_KEY", "").strip()
    if p == "claude":
        return os.getenv("ANTHROPIC_API_KEY", "").strip()
    if p == "local":
        return os.getenv("LOCAL_LLM_API_KEY", "ollama").strip()
    return ""


def is_provider_configured(provider: str, cfg: Dict[str, Any]) -> bool:
    """Checks whether a provider has valid credentials (cloud) or endpoint+model (local)."""
    p = (provider or "").strip().lower()
    if p == "local":
        local_cfg = (cfg.get("providers") or {}).get("local") or {}
        return bool(str(local_cfg.get("base_url", "")).strip() and str(local_cfg.get("fast_model", "")).strip())
    if p in ("gemini", "openai", "claude"):
        return _is_valid_secret(get_provider_api_key(p))
    return False


def _defaults_from_env() -> Dict[str, Any]:
    """Builds initial config from defaults plus any .env overrides."""
    cfg = copy.deepcopy(DEFAULT_BRAIN_CONFIG)

    env_provider = os.getenv("AXL_BRAIN_PROVIDER", "").strip().lower()
    if env_provider in SUPPORTED_PROVIDERS:
        cfg["active_provider"] = env_provider

    if os.getenv("AXL_OFFLINE_ONLY") is not None:
        cfg["offline_only"] = _parse_bool(os.getenv("AXL_OFFLINE_ONLY"), default=False)

    if os.getenv("AXL_CROSS_PROVIDER_FALLBACK") is not None:
        cfg["cross_provider_fallback"] = _parse_bool(
            os.getenv("AXL_CROSS_PROVIDER_FALLBACK"), default=False
        )

    raw_fb_order = os.getenv("AXL_FALLBACK_PROVIDERS", "").strip()
    if raw_fb_order:
        cfg["fallback_order"] = [
            p.strip().lower()
            for p in raw_fb_order.split(",")
            if p.strip().lower() in SUPPORTED_PROVIDERS
        ]

    # Gemini env overrides
    g = cfg["providers"]["gemini"]
    if os.getenv("GEMINI_MODEL", "").strip():
        g["fast_model"] = os.getenv("GEMINI_MODEL", "").strip()
    if os.getenv("GEMINI_PRO_MODEL", "").strip():
        g["smart_model"] = os.getenv("GEMINI_PRO_MODEL", "").strip()
    if os.getenv("GEMINI_THINKING_LEVEL") is not None:
        g["fast_thinking"] = os.getenv("GEMINI_THINKING_LEVEL", "").strip().upper()
    if os.getenv("GEMINI_PRO_THINKING_LEVEL") is not None:
        g["smart_thinking"] = os.getenv("GEMINI_PRO_THINKING_LEVEL", "MEDIUM").strip().upper()
    if os.getenv("GEMINI_AUTO_ROUTING") is not None:
        g["auto_routing"] = _parse_bool(os.getenv("GEMINI_AUTO_ROUTING"), default=True)

    # OpenAI env overrides
    o = cfg["providers"]["openai"]
    if os.getenv("OPENAI_BASE_URL", "").strip():
        o["base_url"] = os.getenv("OPENAI_BASE_URL", "").strip().rstrip("/")
    if os.getenv("OPENAI_MODEL", "").strip():
        o["fast_model"] = os.getenv("OPENAI_MODEL", "").strip()
    if os.getenv("OPENAI_SMART_MODEL", "").strip():
        o["smart_model"] = os.getenv("OPENAI_SMART_MODEL", "").strip()
    if os.getenv("OPENAI_THINKING_LEVEL") is not None:
        o["fast_thinking"] = os.getenv("OPENAI_THINKING_LEVEL", "").strip().upper()
    if os.getenv("OPENAI_SMART_THINKING_LEVEL") is not None:
        o["smart_thinking"] = os.getenv("OPENAI_SMART_THINKING_LEVEL", "MEDIUM").strip().upper()
    elif os.getenv("OPENAI_PRO_THINKING_LEVEL") is not None:
        o["smart_thinking"] = os.getenv("OPENAI_PRO_THINKING_LEVEL", "MEDIUM").strip().upper()
    if os.getenv("OPENAI_AUTO_ROUTING") is not None:
        o["auto_routing"] = _parse_bool(os.getenv("OPENAI_AUTO_ROUTING"), default=True)

    # Claude env overrides
    c = cfg["providers"]["claude"]
    if os.getenv("CLAUDE_BASE_URL", "").strip():
        c["base_url"] = os.getenv("CLAUDE_BASE_URL", "").strip().rstrip("/")
    if os.getenv("CLAUDE_MODEL", "").strip():
        c["fast_model"] = os.getenv("CLAUDE_MODEL", "").strip()
    if os.getenv("CLAUDE_SMART_MODEL", "").strip():
        c["smart_model"] = os.getenv("CLAUDE_SMART_MODEL", "").strip()
    if os.getenv("CLAUDE_THINKING_LEVEL") is not None:
        c["fast_thinking"] = os.getenv("CLAUDE_THINKING_LEVEL", "").strip().upper()
    if os.getenv("CLAUDE_SMART_THINKING_LEVEL") is not None:
        c["smart_thinking"] = os.getenv("CLAUDE_SMART_THINKING_LEVEL", "MEDIUM").strip().upper()
    elif os.getenv("CLAUDE_PRO_THINKING_LEVEL") is not None:
        c["smart_thinking"] = os.getenv("CLAUDE_PRO_THINKING_LEVEL", "MEDIUM").strip().upper()
    if os.getenv("CLAUDE_AUTO_ROUTING") is not None:
        c["auto_routing"] = _parse_bool(os.getenv("CLAUDE_AUTO_ROUTING"), default=True)

    # Local LLM env overrides
    loc = cfg["providers"]["local"]
    if os.getenv("LOCAL_LLM_BASE_URL", "").strip():
        loc["base_url"] = os.getenv("LOCAL_LLM_BASE_URL", "").strip().rstrip("/")
    if os.getenv("LOCAL_LLM_MODEL", "").strip():
        loc["fast_model"] = os.getenv("LOCAL_LLM_MODEL", "").strip()
    if os.getenv("LOCAL_SMART_MODEL", "").strip():
        loc["smart_model"] = os.getenv("LOCAL_SMART_MODEL", "").strip()
        loc["auto_routing"] = True

    return cfg


def save_brain_config(cfg: Dict[str, Any], config_path: Path = CONFIG_PATH) -> bool:
    """Atomically writes brain configuration JSON to disk."""
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = config_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, config_path)
        return True
    except Exception as exc:
        logger.warning(f"[BRAIN CONFIG] Could not save {config_path}: {exc}")
        return False


def load_brain_config(
    config_path: Path = CONFIG_PATH,
    env_path: Path = ENV_PATH,
) -> Dict[str, Any]:
    """
    Loads .env secrets and merges persistent data/brain_config.json over defaults.
    Creates data/brain_config.json on first run if missing.
    """
    if env_path.is_file():
        load_dotenv(dotenv_path=env_path)
    else:
        load_dotenv()

    env_defaults = _defaults_from_env()
    if config_path.is_file():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = _deep_merge(env_defaults, raw)
                if merged.get("active_provider") not in SUPPORTED_PROVIDERS:
                    merged["active_provider"] = "gemini"
                return merged
        except Exception as exc:
            logger.warning(f"[BRAIN CONFIG] Invalid JSON in {config_path}: {exc}. Using defaults.")

    # First run: materialize brain_config.json cleanly
    save_brain_config(env_defaults, config_path=config_path)
    return env_defaults
