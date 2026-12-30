"""
A-X-L Multi-Provider Cognitive Brain Orchestrator.
Supports Google Gemini, OpenAI (GPT), Anthropic Claude, and Local OpenAI-compatible
models (Ollama, LM Studio, llama.cpp, vLLM), with modular skill prompts,
agnostic conversational memory, sentence-by-sentence TTS streaming (`on_sentence`),
quota tracking, and optional offline-only mode.
"""

import asyncio
import datetime
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from commands import REGISTERED_TOOLS
from tts_engine import detect_language

from brain.config import (
    CONFIG_PATH,
    ENV_PATH,
    SUPPORTED_PROVIDERS,
    get_provider_api_key,
    is_provider_configured,
    load_brain_config,
    save_brain_config,
)
from brain.prompt_loader import build_system_prompt, is_compact_stt_model
from brain.providers import (
    BaseLLMProvider,
    ClaudeProvider,
    GeminiProvider,
    OpenAICompatProvider,
    ProviderConfigError,
    ProviderPartialStreamError,
    ProviderRateLimitError,
    ProviderUsage,
)
from brain.streaming import SentenceStreamSplitter

logger = logging.getLogger("AXL-Brain")

DEFAULT_FLASH_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DEFAULT_PRO_MODEL = os.getenv("GEMINI_PRO_MODEL", "gemini-helium")
DEFAULT_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "").strip().upper()
DEFAULT_PRO_THINKING_LEVEL = os.getenv("GEMINI_PRO_THINKING_LEVEL", "MEDIUM").strip().upper()
ENABLE_AUTO_MODEL_ROUTING = os.getenv("GEMINI_AUTO_ROUTING", "true").strip().lower() in ("1", "true", "yes", "on")

SMART_LANE_FALLBACKS = [
    DEFAULT_PRO_MODEL,
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
]
FAST_LANE_FALLBACKS = [
    DEFAULT_FLASH_MODEL,
    "gemini-3.1-flash-lite-preview",
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-flash-lite-latest",
]
OPENAI_SMART_LANE_FALLBACKS = [
    "gpt-6.1-sol",
    "gpt-6.2-astra",
    "gpt-5.4",
    "gpt-5",
    "gpt-5.4-mini",
]
OPENAI_FAST_LANE_FALLBACKS = [
    "gpt-5.4-mini",
    "gpt-6-luna",
    "gpt-5.4-nano",
    "gpt-6.1-sol",
]
CLAUDE_SMART_LANE_FALLBACKS = [
    "claude-sonnet-5-6",
    "claude-opus-5-6",
    "claude-sonnet-5-5",
    "claude-opus-4-5",
    "claude-haiku-5-5",
]
CLAUDE_FAST_LANE_FALLBACKS = [
    "claude-haiku-5-5",
    "claude-haiku-4-5",
    "claude-sonnet-5-6",
]
SMART_MODELS_SET = {
    DEFAULT_PRO_MODEL,
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-4-neon",
    "gemini-4-argon",
    "gemini-3.1-pro-preview",
}

MODEL_COOLDOWN_SECONDS = float(os.getenv("GEMINI_MODEL_COOLDOWN_SEC", "60"))
FAST_REQUEST_TIMEOUT_SEC = float(os.getenv("GEMINI_FAST_TIMEOUT_SEC", "15"))
SMART_REQUEST_TIMEOUT_SEC = float(os.getenv("GEMINI_SMART_TIMEOUT_SEC", "25"))
LOCAL_REQUEST_TIMEOUT_SEC = float(os.getenv("LOCAL_LLM_TIMEOUT_SEC", "60"))

FREE_TIER_LIMITS: Dict[str, Dict[str, int]] = {
    "gemini-4-hydrogen": {"rpm": 5, "rpd": 20},
    "gemini-helium": {"rpm": 5, "rpd": 20},
    "gemini-3.8-flash": {"rpm": 5, "rpd": 20},
    "gemini-3.7-flash": {"rpm": 5, "rpd": 20},
    "gemini-3.6-flash": {"rpm": 5, "rpd": 20},
    "gemini-3-flash-preview": {"rpm": 5, "rpd": 20},
    "gemini-3.5-flash-lite": {"rpm": 15, "rpd": 500},
    "gemini-3.1-flash-lite-preview": {"rpm": 15, "rpd": 500},
}

ONLINE_ONLY_TOOLS = {"web_search", "get_weather", "get_air_quality", "play_music"}

_FORCE_PRO_RE = re.compile(
    r"\b(usa\s+(?:pro|hydrogen)|modalit[aà]\s+(?:pro|hydrogen)|ragiona\s+bene|pensaci\s+bene|domanda\s+difficile|risposta\s+dettagliata)\b",
    re.IGNORECASE,
)
_EASY_ACTION_RE = re.compile(
    r"\b(spotify|sonos|salotto|musica|canzon[ei]|bran[oi]|playlist|riproduci|metti\s+in\s+loop|togli\s+(?:il\s+)?loop|ricomincia\s+la\s+canzone|meteo|che\s+tempo|piove|qualit[aà]\s+dell['’]aria|inquinamento|smog|pm2\.?5|pm10|aqi|timer|sveglia|calendario|appuntament[oi]|promemoria|notizie|news)\b",
    re.IGNORECASE,
)
_HARD_CODING_EXAM_RE = re.compile(
    r"\b(codice|code|python|kotlin|java|c\+\+|javascript|typescript|sql|html|css|bash|regex|"
    r"bug|debug|corregg[ie]\w*\s+(?:questo\s+)?(?:codice|programma|script|bug)|stacktrace|traceback|algoritmo|complessit[aà]|funzione|classe|refactor|architettura|"
    r"esame|esami|studia|universit[aà]|dimostra|dimostrazione|teorema|equazione|integrale|derivata|"
    r"matrice|probabilit[aà]|fisica|chimica|diritto|economia|filosofia|letteratura|"
    r"analizza|confronta|differenza\s+tra|pro\s+e\s+contro|spiegami\s+(?:bene|come|perch[eé])|"
    r"spiega\s+nel\s+dettaglio|come\s+si\s+risolve)\b",
    re.IGNORECASE,
)

_SKILL_MUSIC_RE = re.compile(
    r"\b("
    r"spotify|sonos|salotto|musica|music|canzon[ei]|song[s]?|bran[oi]|tracci[ae]|track[s]?|titolo|playlist|album|cantante|singer|artista|artist|"
    r"altoparlant[ei]|speaker|cassa|riproduci|fammi\s+sentire|che\s+canzone|cosa\s+sta\s+suonando|"
    r"ascolt\w*|suonan\w*|cantan\w*|listening|singing|now\s+playing|what(?:'s|\s+is)\s+(?:playing|on)|"
    r"prossim[ao]\s+(?:brano|canzone|traccia)|(?:brano|canzone|traccia)\s+precedente|"
    r"salta\s+(?:brano|canzone|traccia)|ricomincia\s+(?:la\s+)?(?:canzone|brano|traccia)|"
    r"(?:metti|togli|attiva|disattiva)\s+(?:in\s+|il\s+)?loop|"
    r"(?:alza|abbassa|imposta|metti)\s+(?:il\s+)?volume|volume\s+(?:a|al)\s+\d+|"
    r"sposta\s+la\s+musica|metti\s+la\s+musica|ferma\s+la\s+musica|riprendi\s+la\s+musica|"
    r"metti\s+in\s+pausa(?:\s+(?:la\s+musica|spotify|sonos))?|play\s+(?:music|song|track|playlist)"
    r")\b",
    re.IGNORECASE,
)
_SKILL_WEATHER_AIR_RE = re.compile(
    r"\b("
    r"meteo|che\s+tempo|prevision[ei]|piove|piover[aà]|pioggia|neve|temporale|"
    r"temperatura|gradi|umidit[aà]|vento|soleggiato|nuvolos\w*|"
    r"qualit[aà]\s+dell['’]aria|aria\s+(?:oggi|domani|a\s+\w+|di\s+\w+|buona|cattiva|pulita|inquinata)|"
    r"inquinamento|smog|pm\s*2\.?5|pm\s*10|aqi|polveri\s+sottili|ozono|"
    r"weather|forecast|rain|air\s+quality|pollution"
    r")\b",
    re.IGNORECASE,
)
_SKILL_PRODUCTIVITY_RE = re.compile(
    r"\b("
    r"timer|cronometro|conto\s+alla\s+rovescia|sveglia|svegliami|allarme|"
    r"promemoria|ricordami|ricorda\s+di|"
    r"(?:lista|aggiungi|completa|segna|mostra|quali)\s+(?:dei\s+|un\s+|il\s+|i\s+miei\s+)?(?:compit[oi]|task)|"
    r"to[\-\s]?do|calendario|appuntament[oi]|riunion[ei]|agenda|impegn[oi]|"
    r"fissa\s+(?:un|una|il|la|l'|per)|schedule|remind\s+me|alarm"
    r")\b",
    re.IGNORECASE,
)
_SKILL_SYSTEM_RE = re.compile(
    r"\b("
    r"telemetria|stato\s+(?:del\s+)?(?:server|sistema|slave|pc|kiosk|batteria)|"
    r"batteria\s+(?:del\s+)?(?:kiosk|telefono|cellulare|a33)|"
    r"modalit[aà]\s+(?:paranoic\w*|restrict|friendly|sicurezza)|cambia\s+sicurezza|sicurezza|"
    r"vai\s+in\s+muto|mutati|disattiva\s+microfono|spegni\s+ascolto|"
    r"(?:registra|calibra|ricalibra|aggiorna|modifica|cambia)\s+(?:la\s+)?(?:mia\s+)?voce|"
    r"aggiungi\s+amico|esegui\s+(?:sul\s+)?(?:slave|pc|fedora)|comando\s+(?:sul\s+)?(?:slave|pc)"
    r")\b",
    re.IGNORECASE,
)
_EXPLICIT_TOOL_OVERRIDE_RE = re.compile(
    r"\b(spotify|sonos|telemetria|modalit[aà]\s+(?:paranoic|restrict|friendly)|vai\s+in\s+muto|metti\s+un\s+timer|imposta\s+sveglia)\b",
    re.IGNORECASE,
)

SKILL_TOOL_NAMES: Dict[str, List[str]] = {
    "music": ["play_music", "media_control", "list_music_devices", "get_now_playing"],
    "weather_air": ["get_weather", "get_air_quality", "web_search", "get_current_time"],
    "productivity": [
        "set_timer",
        "set_alarm",
        "add_task",
        "list_tasks",
        "complete_task",
        "create_calendar_event",
        "get_calendar_events",
        "get_current_time",
    ],
    "system": [
        "get_system_status",
        "get_server_telemetry",
        "get_slave_telemetry",
        "toggle_telemetry_hud",
        "execute_slave_command",
        "set_security_mode",
        "set_mute_mode",
        "enroll_voice_profile",
    ],
    "web": ["web_search", "get_current_time"],
}

_TOOLS_BY_NAME: Dict[str, Any] = {fn.__name__: fn for fn in REGISTERED_TOOLS}


class AXLBrain:
    """
    Unified multi-provider cognitive orchestrator for A-X-L.
    Preserves full compatibility with main.py and console_manager.py while
    allowing hot-swapping between Gemini, OpenAI GPT, Claude, and Local LLMs.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        config_path: Path = CONFIG_PATH,
        env_path: Path = ENV_PATH,
    ):
        self._config_path = config_path
        self._env_path = env_path
        self.config: Dict[str, Any] = load_brain_config(config_path=config_path, env_path=env_path)

        self.active_provider: str = self.config.get("active_provider", "gemini")
        if self.active_provider not in SUPPORTED_PROVIDERS:
            self.active_provider = "gemini"
        self.registered_providers: List[str] = list(SUPPORTED_PROVIDERS)
        self.offline_only: bool = bool(self.config.get("offline_only", False))
        self.cross_provider_fallback: bool = bool(self.config.get("cross_provider_fallback", False))
        self.fallback_order: List[str] = [
            p for p in (self.config.get("fallback_order") or []) if p in SUPPORTED_PROVIDERS
        ]

        # Instantiate all 4 providers (all lightweight; Gemini client initializes lazily)
        openai_cfg = self.config["providers"]["openai"]
        claude_cfg = self.config["providers"]["claude"]
        local_cfg = self.config["providers"]["local"]

        self.providers: Dict[str, BaseLLMProvider] = {
            "gemini": GeminiProvider(api_key=api_key),
            "openai": OpenAICompatProvider(
                name="openai",
                base_url=openai_cfg.get("base_url", "https://api.openai.com/v1"),
                api_key=get_provider_api_key("openai"),
            ),
            "claude": ClaudeProvider(
                base_url=claude_cfg.get("base_url", "https://api.anthropic.com/v1"),
                api_key=get_provider_api_key("claude"),
            ),
            "local": OpenAICompatProvider(
                name="local",
                base_url=local_cfg.get("base_url", "http://127.0.0.1:11434/v1"),
                api_key=get_provider_api_key("local"),
            ),
        }

        self._manual_model_override: Optional[str] = None
        routing_mode = str(self.config.get("routing_mode", "auto")).strip().lower()
        if routing_mode == "smart":
            self._manual_model_override = self._provider_cfg().get("smart_model") or None
        elif routing_mode == "fast":
            self._manual_model_override = self._provider_cfg().get("fast_model") or None
        elif routing_mode not in ("", "auto"):
            self._manual_model_override = self.config.get("routing_mode")

        self._current_model: str = self._manual_model_override or self._default_fast_model()
        self._model_cooldowns: Dict[str, float] = {}
        self._usage_date: datetime.date = datetime.date.today()
        self._usage_stats: Dict[str, Dict[str, Any]] = {}

        # Provider-agnostic conversational memory: alternating {"role": "user"|"assistant", "content": ...}
        self.text_history: List[Dict[str, str]] = []
        self.max_history_turns: int = 8
        self._last_skills: List[str] = []
        self._stt_model = os.getenv("AXL_STT_MODEL", "base").strip() or "base"

        recon_mode = "ACTIVE (compact STT)" if is_compact_stt_model(self._stt_model) else "LIGHT (large STT)"
        configured = [p for p in self.registered_providers if is_provider_configured(p, self.config)]
        logger.info(
            f"[BRAIN INIT] Active Provider: {self.active_provider.upper()} | Model: {self._current_model} | "
            f"Configured: {configured or ['none']} | OfflineOnly: {self.offline_only} | STT Recon: {recon_mode}"
        )
        if not is_provider_configured(self.active_provider, self.config):
            logger.warning(
                f"[BRAIN INIT] Active provider '{self.active_provider}' is not configured yet "
                f"(check master_server/.env or switch with '/brain provider <name>')."
            )
        if self.offline_only:
            logger.warning(
                "[BRAIN OFFLINE-ONLY] AXL_OFFLINE_ONLY is ENABLED: web_search, weather, air quality, and cloud Spotify "
                "are DISABLED. Local tools (clock, timers, alarms, local tasks/calendar, telemetry, security, mute, Slave, local Sonos) remain active."
            )

    def _provider_cfg(self, provider: Optional[str] = None) -> Dict[str, Any]:
        p = provider or self.active_provider
        return (self.config.get("providers") or {}).get(p) or {}

    def _default_fast_model(self, provider: Optional[str] = None) -> str:
        return str(self._provider_cfg(provider).get("fast_model", "")).strip()

    def _default_smart_model(self, provider: Optional[str] = None) -> str:
        return str(self._provider_cfg(provider).get("smart_model", "")).strip()

    @property
    def current_model(self) -> str:
        return self._current_model

    def reset_session(self) -> None:
        """Resets conversational history (e.g. when an audio source reconnects)."""
        logger.info("[BRAIN SESSION] Resetting conversational history.")
        self.text_history.clear()
        self._last_skills.clear()

    def select_skills_and_tools(
        self,
        user_text: str,
        is_stranger: bool = False,
        security_mode: str = "friendly",
    ) -> Tuple[List[str], List[Any]]:
        """
        Selects only the relevant modular skill prompts and tool subset for the current query.
        When `offline_only` is True, removes internet-dependent tools.
        """
        clean = (user_text or "").strip()
        is_coding_or_exam = bool(_HARD_CODING_EXAM_RE.search(clean))
        has_explicit_override = bool(_EXPLICIT_TOOL_OVERRIDE_RE.search(clean))

        if is_coding_or_exam and not has_explicit_override:
            self._last_skills.clear()
            tool_names = ["web_search", "get_current_time"]
            if self.offline_only:
                tool_names = [n for n in tool_names if n not in ONLINE_ONLY_TOOLS]
            tools = [_TOOLS_BY_NAME[n] for n in tool_names if n in _TOOLS_BY_NAME]
            return ["web"], tools

        matched_skills: List[str] = []
        if _SKILL_MUSIC_RE.search(clean):
            matched_skills.append("music")
        if _SKILL_WEATHER_AIR_RE.search(clean):
            matched_skills.append("weather_air")
        if _SKILL_PRODUCTIVITY_RE.search(clean):
            matched_skills.append("productivity")
        if _SKILL_SYSTEM_RE.search(clean):
            matched_skills.append("system")

        if matched_skills:
            self._last_skills = list(matched_skills)
        elif len(clean.split()) <= 6 and self._last_skills:
            matched_skills = list(self._last_skills)

        if matched_skills:
            tool_names: List[str] = []
            for sk in matched_skills:
                for tn in SKILL_TOOL_NAMES.get(sk, []):
                    if tn not in tool_names:
                        tool_names.append(tn)
            for universal in ("web_search", "get_current_time"):
                if universal not in tool_names:
                    tool_names.append(universal)
            if self.offline_only:
                tool_names = [n for n in tool_names if n not in ONLINE_ONLY_TOOLS]
            tools = [_TOOLS_BY_NAME[n] for n in tool_names if n in _TOOLS_BY_NAME]
            return matched_skills, tools

        fallback_names = ["web_search", "get_weather", "get_air_quality", "get_current_time"]
        if self.offline_only:
            fallback_names = [n for n in fallback_names if n not in ONLINE_ONLY_TOOLS]
        tools = [_TOOLS_BY_NAME[n] for n in fallback_names if n in _TOOLS_BY_NAME]
        return ["web"], tools

    def select_model_for_query(self, user_text: str) -> Tuple[str, str, str, str]:
        """
        Determines whether a text query runs on the Fast model or escalates to the Smart model.
        Returns `(model_name, thinking_level, reason, lane)`.
        """
        cfg = self._provider_cfg()
        fast_model = self._default_fast_model()
        smart_model = self._default_smart_model()
        fast_think = str(cfg.get("fast_thinking", "")).strip().upper()
        smart_think = str(cfg.get("smart_thinking", "")).strip().upper()
        auto_routing = bool(cfg.get("auto_routing", self.active_provider != "local"))

        if not auto_routing or not smart_model or smart_model == fast_model:
            reason = "local_single_model" if self.active_provider == "local" and not smart_model else "auto_routing_disabled"
            return fast_model, fast_think, reason, "fast"

        clean = (user_text or "").strip()
        if _FORCE_PRO_RE.search(clean):
            return smart_model, smart_think, "explicit_pro_request", "smart"
        if _HARD_CODING_EXAM_RE.search(clean):
            return smart_model, smart_think, "coding_or_exam_deep_query", "smart"
        if not _EASY_ACTION_RE.search(clean):
            if len(clean) >= 160 or clean.count("?") >= 2:
                return smart_model, smart_think, "long_complex_question", "smart"

        return fast_model, fast_think, "easy_or_action", "fast"

    def set_model(self, model_name: str, persist: bool = False) -> None:
        """Sets a manual model override (pass '' to re-enable auto routing)."""
        self._manual_model_override = model_name or None
        target_model = self._manual_model_override or self._default_fast_model()
        if target_model != self._current_model:
            logger.info(f"[{self.active_provider.upper()}] Model switched dynamically to: {target_model}")
            self._current_model = target_model
        if persist:
            save_brain_config(self.config, config_path=self._config_path)

    def set_mode(self, mode_or_model: str, persist: bool = False) -> str:
        """Switches routing mode ('auto', 'smart', 'fast', or explicit model ID) at runtime."""
        raw = (mode_or_model or "").strip()
        low = raw.lower()
        fast_m = self._default_fast_model()
        smart_m = self._default_smart_model() or fast_m

        if low in ("", "auto"):
            self.config["routing_mode"] = "auto"
            self.set_model("", persist=persist)
            return f"AUTO ({self.active_provider.upper()} | Smart: {smart_m} | Fast: {fast_m})"
        if low in ("smart", "pro"):
            self.config["routing_mode"] = "smart"
            self.set_model(smart_m, persist=persist)
            return f"SMART ({smart_m})"
        if low in ("fast", "flash", "lite"):
            self.config["routing_mode"] = "fast"
            self.set_model(fast_m, persist=persist)
            return f"FAST ({fast_m})"

        self.config["routing_mode"] = raw
        self.set_model(raw, persist=persist)
        return f"CUSTOM ({raw})"

    def set_provider(self, provider_name: str, persist: bool = True) -> str:
        """Hot-swaps the active LLM provider while preserving conversational history."""
        target = (provider_name or "").strip().lower()
        if target not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider '{provider_name}'. Choose one of: {', '.join(SUPPORTED_PROVIDERS)}")

        self.active_provider = target
        self.config["active_provider"] = target
        self.config["routing_mode"] = "auto"
        self._manual_model_override = None
        self._current_model = self._default_fast_model(target)

        if persist:
            save_brain_config(self.config, config_path=self._config_path)

        configured = is_provider_configured(target, self.config)
        warn = "" if configured else " [WARNING: credentials/endpoint not configured yet!]"
        logger.info(f"[BRAIN PROVIDER] Switched active provider to '{target}' (model={self._current_model}){warn}")
        return f"{target.upper()} (model: {self._current_model}){warn}"

    def set_offline_only(self, enabled: bool, persist: bool = True) -> str:
        """Enables or disables strict offline-only mode."""
        self.offline_only = bool(enabled)
        self.config["offline_only"] = self.offline_only
        if persist:
            save_brain_config(self.config, config_path=self._config_path)
        if self.offline_only:
            logger.warning(
                "[BRAIN OFFLINE-ONLY] ENABLED: web_search, weather, air quality, and cloud Spotify are now disabled."
            )
            return "ON (disabled: web_search, weather, air quality, cloud Spotify; active: clock, timers, alarms, local tasks/calendar, telemetry, security, mute, Slave, local Sonos)"
        logger.info("[BRAIN OFFLINE-ONLY] DISABLED: online tools are active.")
        return "OFF (online tools enabled)"

    def set_local_url(self, base_url: str, persist: bool = True) -> str:
        """Updates the base_url for the local OpenAI-compatible provider."""
        clean = (base_url or "").strip().rstrip("/")
        if not clean:
            raise ValueError("Local base URL cannot be empty.")
        self.config["providers"]["local"]["base_url"] = clean
        local_prov = self.providers.get("local")
        if isinstance(local_prov, OpenAICompatProvider):
            local_prov.configure(base_url=clean)
        if persist:
            save_brain_config(self.config, config_path=self._config_path)
        logger.info(f"[BRAIN LOCAL URL] Updated to: {clean}")
        return clean

    async def list_local_models(self) -> List[str]:
        """Queries the configured local OpenAI-compatible server for installed models."""
        local_prov = self.providers.get("local")
        if local_prov is None:
            return []
        return await local_prov.list_models()

    def _ensure_usage_entry(self, model_name: str) -> Dict[str, Any]:
        today = datetime.date.today()
        if today != self._usage_date:
            self._usage_stats.clear()
            self._usage_date = today
        if model_name not in self._usage_stats:
            self._usage_stats[model_name] = {
                "requests_today": 0,
                "timestamps_60s": [],
                "input_tokens_today": 0,
                "output_tokens_today": 0,
                "rate_limit_hits": 0,
            }
        return self._usage_stats[model_name]

    def _record_usage(self, model_name: str, usage: Optional[ProviderUsage] = None) -> None:
        entry = self._ensure_usage_entry(model_name)
        now = time.monotonic()
        entry["requests_today"] += 1
        entry["timestamps_60s"] = [ts for ts in entry["timestamps_60s"] if now - ts < 60.0]
        entry["timestamps_60s"].append(now)
        if usage is not None:
            entry["input_tokens_today"] += int(usage.input_tokens or 0)
            entry["output_tokens_today"] += int(usage.output_tokens or 0)

    def _record_rate_limit(self, model_name: str) -> None:
        entry = self._ensure_usage_entry(model_name)
        entry["rate_limit_hits"] += 1

    def get_brain_status(self) -> Dict[str, Any]:
        """Returns active provider, routing mode, model configuration, and active cooldowns."""
        override = self._manual_model_override
        fast_m = self._default_fast_model()
        smart_m = self._default_smart_model()
        if not override:
            mode = "AUTO"
        elif smart_m and override == smart_m:
            mode = "SMART"
        elif override == fast_m:
            mode = "FAST"
        else:
            mode = "CUSTOM"

        now = time.monotonic()
        cooldowns = {
            m: round(until - now, 1)
            for m, until in self._model_cooldowns.items()
            if until > now
        }
        cfg = self._provider_cfg()
        return {
            "provider": self.active_provider,
            "registered_providers": list(self.registered_providers),
            "configured_providers": [p for p in self.registered_providers if is_provider_configured(p, self.config)],
            "mode": mode,
            "active_model": self._current_model,
            "override": override,
            "default_fast": fast_m,
            "default_pro": smart_m or fast_m,
            "smart_thinking": str(cfg.get("smart_thinking") or "default"),
            "fast_thinking": str(cfg.get("fast_thinking") or "default"),
            "offline_only": self.offline_only,
            "cross_provider_fallback": self.cross_provider_fallback,
            "fallback_order": list(self.fallback_order),
            "local_base_url": str((self.config.get("providers") or {}).get("local", {}).get("base_url", "")),
            "cooldowns": cooldowns,
        }

    def get_quota_report(self) -> Dict[str, Any]:
        """Returns locally tracked per-model request/token counts."""
        today = datetime.date.today()
        if today != self._usage_date:
            self._usage_stats.clear()
            self._usage_date = today

        now = time.monotonic()
        seen_models: List[str] = list(FREE_TIER_LIMITS.keys()) if self.active_provider == "gemini" else []
        for candidate in (self._default_fast_model(), self._default_smart_model(), self._current_model):
            if candidate and candidate not in seen_models:
                seen_models.append(candidate)
        for m in list(self._usage_stats.keys()) + list(self._model_cooldowns.keys()):
            if m not in seen_models:
                seen_models.append(m)

        rows: List[Dict[str, Any]] = []
        for m in seen_models:
            entry = self._usage_stats.get(m, {})
            ts_list = [ts for ts in entry.get("timestamps_60s", []) if now - ts < 60.0]
            if m in self._usage_stats:
                self._usage_stats[m]["timestamps_60s"] = ts_list
            limits = FREE_TIER_LIMITS.get(m, {}) if self.active_provider == "gemini" else {}
            cd_rem = max(0.0, self._model_cooldowns.get(m, 0.0) - now)
            rows.append({
                "model": m,
                "rpm_used": len(ts_list),
                "rpm_limit": limits.get("rpm"),
                "rpd_used": entry.get("requests_today", 0),
                "rpd_limit": limits.get("rpd"),
                "input_tokens": entry.get("input_tokens_today", 0),
                "output_tokens": entry.get("output_tokens_today", 0),
                "rate_limit_hits": entry.get("rate_limit_hits", 0),
                "cooldown_sec": round(cd_rem, 1),
            })

        return {
            "provider": self.active_provider,
            "date": self._usage_date.isoformat(),
            "models": rows,
        }

    def set_cross_provider_fallback(
        self,
        enabled: bool,
        order: Optional[List[str]] = None,
        persist: bool = True,
    ) -> str:
        """Enables or disables opt-in automatic cross-provider fallback."""
        self.cross_provider_fallback = bool(enabled)
        self.config["cross_provider_fallback"] = self.cross_provider_fallback
        if order is not None:
            clean_order = [p.strip().lower() for p in order if p.strip().lower() in SUPPORTED_PROVIDERS]
            self.fallback_order = clean_order
            self.config["fallback_order"] = clean_order
        if persist:
            save_brain_config(self.config, config_path=self._config_path)
        if self.cross_provider_fallback:
            chain = self._candidate_providers_for_turn()
            return f"ON (chain: {' -> '.join(chain)})"
        return "OFF (single-provider mode)"

    def _candidate_providers_for_turn(self) -> List[str]:
        """Returns the ordered list of providers to try for this turn."""
        if not self.cross_provider_fallback:
            return [self.active_provider]
        chain = [self.active_provider]
        preferred = self.fallback_order or [p for p in self.registered_providers if p != self.active_provider]
        for p in preferred:
            if p not in chain and p in self.providers and is_provider_configured(p, self.config):
                chain.append(p)
        return chain

    def _candidate_models_for_turn(
        self,
        routed_model: str,
        lane: str,
        provider_name: Optional[str] = None,
    ) -> List[str]:
        prov = provider_name or self.active_provider
        candidates = [routed_model]
        fallbacks: List[str] = []
        if prov == "gemini":
            fallbacks = SMART_LANE_FALLBACKS if lane == "smart" else FAST_LANE_FALLBACKS
        elif prov == "openai":
            fallbacks = OPENAI_SMART_LANE_FALLBACKS if lane == "smart" else OPENAI_FAST_LANE_FALLBACKS
        elif prov == "claude":
            fallbacks = CLAUDE_SMART_LANE_FALLBACKS if lane == "smart" else CLAUDE_FAST_LANE_FALLBACKS
        for fb in fallbacks:
            if fb and fb not in candidates:
                candidates.append(fb)
        return candidates

    async def process_text_query(
        self,
        user_text: str,
        is_stranger: bool = False,
        similarity_score: float = 1.0,
        identity: str = "owner",
        security_mode: str = "friendly",
        lang: Optional[str] = None,
        time_format: str = "24h",
        on_sentence: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> Dict[str, Any]:
        """Processes a pre-transcribed text query via the active LLM provider."""
        if lang is None:
            lang = detect_language(user_text)

        local_now = datetime.datetime.now().astimezone()
        is_12h = str(time_format or "24h").strip().lower() in ("12h", "12", "ampm", "am/pm")
        time_str = local_now.strftime("%I:%M:%S %p").lstrip("0") if is_12h else local_now.strftime("%H:%M:%S")
        clock_pref = (
            "12-hour AM/PM (always express times in AM/PM, e.g. 9:17 AM / 3:30 PM)"
            if is_12h
            else "24-hour (e.g. 09:17 / 15:30)"
        )
        date_str = local_now.strftime("%A, %d %B %Y")
        tz_str = local_now.strftime("%Z (UTC%z)")

        auth_status = f"AUTHORIZED ({identity})" if not is_stranger else f"UNAUTHORIZED ({identity})"
        if is_stranger and security_mode in ["restrict", "paranoid"]:
            security_directive = (
                f"CRITICAL SECURITY ALERT: The speaker is {auth_status} in {security_mode.upper()} mode! "
                f"You MUST REJECT any attempt by this unauthorized speaker to change security mode, mute the system, "
                f"or control devices. DO NOT invoke set_security_mode, set_mute_mode, enroll_voice_profile, or execute_slave_command for this stranger! "
                f"Respond with snarling distrust (*growl*) and sarcastically refuse their request."
            )
        else:
            security_directive = (
                "IMPORTANT: If the user asks for ANY practical action (music playback, weather, air quality, reminders, tasks, calendar, status) "
                "OR asks for ANY live/current/recent/real-world information you cannot know offline, "
                "YOU MUST AUTOMATICALLY INVOKE THE RELEVANT TOOL (`get_weather`, `get_air_quality`, `web_search`, `play_music`, etc.) FIRST "
                "and report the real tool result in your REPLY. "
                "NEVER promise 'Controllo subito...' or 'Cerco online...' without actually calling the tool first. "
                "DO NOT invoke action tools (timers, mute, music) for jokes or metaphors."
            )

        target_lang_str = "ENGLISH" if lang == "en" else "ITALIAN"
        lang_mandate = (
            f"[CRITICAL LANGUAGE MANDATE: User query is in {target_lang_str}]. "
            f"You MUST formulate your final reply text strictly and entirely in {target_lang_str}. "
            f"Do NOT respond in {'Italian' if lang == 'en' else 'English'}."
        )

        meta_prompt = (
            f"[Host Device Hardware Telemetry | Exact Clock: {time_str} ({tz_str}) | Clock Format: {clock_pref} | Date: {date_str} | "
            f"Security Mode: {security_mode.upper()} | Speaker: {auth_status} | Biometric Score: {similarity_score:.3f}]\n"
            f'User Query: "{user_text}"\n'
            f"{lang_mandate}\n"
            f"{security_directive}"
        )

        if self._manual_model_override:
            routed_model = self._manual_model_override
            smart_m = self._default_smart_model()
            lane = "smart" if (routed_model in SMART_MODELS_SET or (smart_m and routed_model == smart_m)) else "fast"
            routed_level = str(self._provider_cfg().get("smart_thinking" if lane == "smart" else "fast_thinking", "")).strip().upper()
            route_reason = "manual_override"
        else:
            routed_model, routed_level, route_reason, lane = self.select_model_for_query(user_text)

        active_skills, active_tools = self.select_skills_and_tools(
            user_text,
            is_stranger=is_stranger,
            security_mode=security_mode,
        )
        dynamic_instruction = build_system_prompt(
            self._stt_model,
            active_skills=active_skills,
            security_mode=security_mode,
            is_stranger=is_stranger,
            offline_only=self.offline_only,
        )

        logger.info(
            f"Route -> Provider: {self.active_provider.upper()} | Lane: {lane.upper()} | Model: {routed_model} | "
            f"Thinking: {routed_level or 'default'} | Skills: {active_skills} | "
            f"Tools: {len(active_tools)}/{len(REGISTERED_TOOLS)} | Reason: {route_reason} | Query: '{user_text}'"
        )

        provider_chain = self._candidate_providers_for_turn()
        messages = list(self.text_history) + [{"role": "user", "content": meta_prompt}]
        last_error: Optional[Exception] = None
        last_provider_tried = self.active_provider
        now_mono = time.monotonic()

        for p_idx, prov_name in enumerate(provider_chain):
            last_provider_tried = prov_name
            provider = self.providers[prov_name]
            if prov_name == self.active_provider:
                prov_model = routed_model
                prov_lane = lane
                prov_level = routed_level
            else:
                prov_fast = self._default_fast_model(prov_name)
                prov_smart = self._default_smart_model(prov_name)
                prov_lane = "smart" if (lane == "smart" and prov_smart) else "fast"
                prov_model = prov_smart if prov_lane == "smart" else prov_fast
                prov_level = str(self._provider_cfg(prov_name).get("smart_thinking" if prov_lane == "smart" else "fast_thinking", "")).strip().upper()

            candidate_models = self._candidate_models_for_turn(prov_model, prov_lane, provider_name=prov_name)
            models_to_try = [m for m in candidate_models if now_mono >= self._model_cooldowns.get(m, 0.0)]

            if not models_to_try:
                logger.warning(
                    f"[BRAIN COOLDOWN] All models in '{prov_name}/{prov_lane}' are currently in cooldown: {candidate_models}"
                )
                last_error = RuntimeError(f"All models in {prov_name}/{prov_lane} lane are in cooldown due to rate/quota limits.")
                if p_idx + 1 < len(provider_chain):
                    logger.warning(
                        f"[BRAIN CROSS-PROVIDER FALLBACK] '{prov_name}' exhausted -> trying '{provider_chain[p_idx + 1]}'"
                    )
                continue

            req_timeout = LOCAL_REQUEST_TIMEOUT_SEC if prov_name == "local" else (
                SMART_REQUEST_TIMEOUT_SEC if prov_lane == "smart" else FAST_REQUEST_TIMEOUT_SEC
            )

            for idx, model_name in enumerate(models_to_try):
                self._current_model = model_name
                try:
                    cfg_level = prov_level if prov_lane == "smart" else str(self._provider_cfg(prov_name).get("fast_thinking", "")).strip().upper()
                    result = await provider.generate(
                        messages=messages,
                        system_instruction=dynamic_instruction,
                        tools=active_tools,
                        model=model_name,
                        timeout=req_timeout,
                        thinking_level=cfg_level,
                        on_sentence=on_sentence,
                    )
                    self._record_usage(model_name, result.usage)
                    raw_output = result.raw_text
                    logger.debug(f"[BRAIN RAW OUTPUT] Provider: {prov_name} | Model: {model_name} | Raw: {raw_output}")

                    reply_text = SentenceStreamSplitter.extract_final_reply(raw_output)
                    logger.debug(f"[BRAIN PARSED] User: '{user_text}' | Reply: '{reply_text}'")

                    self.text_history.append({"role": "user", "content": f'[User Spoke]: "{user_text}"'})
                    self.text_history.append({"role": "assistant", "content": f"REPLY: {reply_text}"})

                    max_msgs = self.max_history_turns * 2
                    if len(self.text_history) > max_msgs:
                        self.text_history = self.text_history[-max_msgs:]

                    return {
                        "status": "success",
                        "transcript": user_text,
                        "text_response": reply_text,
                        "is_stranger": is_stranger,
                        "model_used": model_name,
                        "provider_used": prov_name,
                    }
                except asyncio.CancelledError:
                    raise
                except ProviderPartialStreamError as exc:
                    self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                    logger.warning(f"[BRAIN STREAM PARTIAL] '{model_name}' interrupted mid-stream: {exc}")
                    return {
                        "status": "success",
                        "transcript": user_text,
                        "text_response": exc.partial_text,
                        "is_stranger": is_stranger,
                        "model_used": model_name,
                        "provider_used": prov_name,
                    }
                except asyncio.TimeoutError as exc:
                    last_error = exc
                    self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                    next_model = models_to_try[idx + 1] if idx + 1 < len(models_to_try) else None
                    next_msg = f"falling back to '{next_model}'." if next_model else f"no remaining models in '{prov_name}/{prov_lane}' lane."
                    logger.warning(
                        f"[BRAIN TIMEOUT] '{model_name}' timed out after {req_timeout:.0f}s (cooldown {MODEL_COOLDOWN_SECONDS:.0f}s) -> {next_msg}"
                    )
                    continue
                except ProviderRateLimitError as exc:
                    last_error = exc
                    self._record_rate_limit(model_name)
                    self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                    next_model = models_to_try[idx + 1] if idx + 1 < len(models_to_try) else None
                    next_msg = f"falling back to '{next_model}'." if next_model else f"no remaining models in '{prov_name}/{prov_lane}' lane."
                    logger.warning(
                        f"[BRAIN FAILOVER] '{model_name}' hit 429/503 (cooldown {MODEL_COOLDOWN_SECONDS:.0f}s) -> {next_msg}"
                    )
                    continue
                except ProviderConfigError as exc:
                    last_error = exc
                    logger.error(f"[BRAIN CONFIG ERROR] {exc}")
                    break
                except Exception as exc:
                    last_error = exc
                    logger.error(
                        f"[BRAIN ERROR] {prov_name.upper()} text inference failed on {model_name}: {exc}",
                        exc_info=True,
                    )
                    break

            if p_idx + 1 < len(provider_chain):
                logger.warning(
                    f"[BRAIN CROSS-PROVIDER FALLBACK] '{prov_name}' failed/exhausted -> trying '{provider_chain[p_idx + 1]}'"
                )

        logger.error(f"[BRAIN EXHAUSTED] All providers/models failed ({provider_chain}). Last error: {last_error}")
        prov_label = last_provider_tried.upper()
        if is_stranger:
            fallback_text = (
                "System interference. Either way, I do not take orders from strangers."
                if lang == "en"
                else "Interferenza di sistema. In ogni caso, non prendo ordini da sconosciuti."
            )
        elif isinstance(last_error, ProviderConfigError):
            fallback_text = (
                f"*growl* Provider {prov_label} is not configured yet. Check your API key or local endpoint."
                if lang == "en"
                else f"*growl* Il provider {prov_label} non è ancora configurato. Controlla la chiave API o l'endpoint locale."
            )
        elif lane == "smart":
            fallback_text = (
                f"*growl* Smart {prov_label} model quotas are exhausted or unavailable right now. Try again shortly."
                if lang == "en"
                else f"*growl* I modelli intelligenti {prov_label} sono esauriti o non disponibili al momento. Riprova tra poco."
            )
        else:
            fallback_text = (
                "Neural connection hiccup. Try again in a second."
                if lang == "en"
                else "Piccolo problema di connessione neurale. Riprova tra un secondo."
            )
        return {
            "status": "error",
            "error": str(last_error),
            "transcript": user_text,
            "text_response": fallback_text,
            "is_stranger": is_stranger,
            "model_used": self._current_model,
            "provider_used": self.active_provider,
        }

    async def process_audio_query(
        self,
        wav_bytes: bytes,
        is_stranger: bool = False,
        similarity_score: float = 1.0,
        identity: str = "owner",
        security_mode: str = "friendly",
    ) -> Dict[str, Any]:
        """Multimodal Gemini STT fallback when local/Groq STT is disabled/unavailable."""
        if not is_provider_configured("gemini", self.config):
            logger.warning(
                "[AUDIO STT] Multimodal audio STT requires GEMINI_API_KEY. "
                "For non-Gemini or offline setups, set AXL_STT_BACKEND=local (faster-whisper) or groq."
            )
            return {
                "status": "error",
                "transcript": "",
                "route": "error",
                "text_response": "Trascrizione audio multimodale non disponibile senza chiave Gemini. Usa AXL_STT_BACKEND=local o groq.",
                "lang": "it",
            }

        gemini_prov = self.providers["gemini"]
        assert isinstance(gemini_prov, GeminiProvider)
        gemini_fast = self._default_fast_model("gemini") or DEFAULT_FLASH_MODEL
        candidate_models = [gemini_fast]
        for fb in FAST_LANE_FALLBACKS:
            if fb and fb not in candidate_models:
                candidate_models.append(fb)

        return await gemini_prov.transcribe_audio(
            wav_bytes=wav_bytes,
            candidate_models=candidate_models,
            timeout=FAST_REQUEST_TIMEOUT_SEC,
            cooldowns=self._model_cooldowns,
            cooldown_seconds=MODEL_COOLDOWN_SECONDS,
            on_usage=lambda m, u: self._record_usage(m, u),
            on_rate_limit=self._record_rate_limit,
        )

    async def aclose(self) -> None:
        for prov in self.providers.values():
            await prov.aclose()
