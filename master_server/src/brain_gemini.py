"""
A-X-L Cognitive Brain powered by Google Gemini API.
Automatic Function Calling, Dynamic Model Routing, and Biometric Distrust Protocol.
"""

import asyncio
import datetime
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from google import genai
from google.genai import types

from commands import REGISTERED_TOOLS
from tts_engine import detect_language

logger = logging.getLogger("AXL-Brain")

# Locate and load .env file
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_FLASH_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DEFAULT_PRO_MODEL = os.getenv("GEMINI_PRO_MODEL", "gemini-4-hydrogen")
DEFAULT_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "").strip().upper()
DEFAULT_PRO_THINKING_LEVEL = os.getenv("GEMINI_PRO_THINKING_LEVEL", "MEDIUM").strip().upper()
ENABLE_AUTO_MODEL_ROUTING = os.getenv("GEMINI_AUTO_ROUTING", "true").strip().lower() in ("1", "true", "yes", "on")

SMART_LANE_FALLBACKS = [
    DEFAULT_PRO_MODEL,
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
SMART_MODELS_SET = {
    DEFAULT_PRO_MODEL,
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

# Reference free-tier rate/daily limits per model (tracked locally since Google AI Studio exposes no live usage API)
FREE_TIER_LIMITS: Dict[str, Dict[str, int]] = {
    "gemini-4-hydrogen": {"rpm": 5, "rpd": 20},
    "gemini-3.8-flash": {"rpm": 5, "rpd": 20},
    "gemini-3.7-flash": {"rpm": 5, "rpd": 20},
    "gemini-3.6-flash": {"rpm": 5, "rpd": 20},
    "gemini-3-flash-preview": {"rpm": 5, "rpd": 20},
    "gemini-3.5-flash-lite": {"rpm": 15, "rpd": 500},
    "gemini-3.1-flash-lite-preview": {"rpm": 15, "rpd": 500},
}

# Compiled regex rules for zero-cost Easy vs Deep/Coding/Exam model escalation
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

# Context-aware modular skill matchers (avoid ambiguous bare words like 'loop', 'tempo', 'stop', 'compito')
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
# Explicit hardware/media phrases that still trigger their skill even inside a longer query
_EXPLICIT_TOOL_OVERRIDE_RE = re.compile(
    r"\b(spotify|sonos|telemetria|modalit[aà]\s+(?:paranoic|restrict|friendly)|vai\s+in\s+muto|metti\s+un\s+timer|imposta\s+sveglia)\b",
    re.IGNORECASE,
)

BASE_SYSTEM_PROMPT = """\
You are A-X-L (Adaptive eXecution Logistic): a loyal, high-tech cybernetic guard dog with Tony Stark's JARVIS sarcasm.

CORE RULES:
1. BILINGUAL (IT / EN): ALWAYS reply strictly in the exact same language as the user's query (ignore the wake-word 'Axl'/'Hey Jarvis' when detecting language).
2. TTS DELIVERY & SFX PALETTE:
   - Keep replies concise, witty, sharp, and natural for spoken TTS (avoid long markdown lists unless asked).
   - Use ONLY these 3 hardware sound tags in asterisks: `*bark*` (or `*woof*`), `*growl*` (or `*grrr*`), `*pant*` (or `*whirr*`).
   - NEVER invent other asterisk tags or stage directions (e.g. NO `*sigh*`, `*click*`, `*beep*`, `*sbuffo*`).
3. TOOL INTEGRITY & PROACTIVE SEARCH:
   - When a practical action or live/external information is needed, INVOKE the appropriate tool FIRST in the same turn and report the real result.
   - NEVER output a placeholder/promise reply (e.g. 'Controllo subito...', 'Searching online...') without actually calling the tool first.
   - For ANY live, recent, local, or real-world fact you are not 100% sure of offline, AUTOMATICALLY invoke `web_search(query=...)` without waiting to be asked.
   - NEVER invoke action tools for jokes, metaphors, or technical/coding discussions (e.g. talking about a code 'loop' is NOT a music loop).
4. CLOCK: Use the exact local time/timezone from the telemetry header (or `get_current_time`). For foreign city clock time, convert from telemetry (or `web_search`); NEVER call `get_weather` for clock time.
5. OUTPUT FORMAT: Format your final spoken output as:
   REPLY: <your witty vocal answer>
"""

_SECURITY_FRIENDLY_BLOCK = (
    "\nSECURITY: Mode is FRIENDLY — trust all speakers (including 'friendly_guest') cheerfully without distrust refusals."
)

_SECURITY_STRICT_BLOCK = """\

SECURITY (RESTRICT / PARANOID):
- 'RESTRICT': obey owner and registered friends; reject total strangers with `*growl*` and DO NOT invoke privileged tools.
- 'PARANOID': obey ONLY owner; politely refuse enrolled friends; reject strangers with `*growl*`.
- NEVER attribute a previous unauthorized speaker's words to the OWNER.
"""

SKILL_PROMPTS: Dict[str, str] = {
    "music": (
        "\nSKILL [MUSIC / SPOTIFY / SONOS]:\n"
        "- Play song/artist/playlist: call `play_music(query, target, kind)` (strip 'di'/'by' from '<song> di <artist>' and expand known artist names; leave `query=''` to transfer playback).\n"
        "- Pause/resume/skip/restart/volume/loop: call `media_control(action, target, volume, repeat_mode)`.\n"
        "- Visible speakers: `list_music_devices()`. Current track ('cosa sto ascoltando', 'che canzone è', 'chi canta', even with typos/STT errors): ALWAYS call `get_now_playing()`."
    ),
    "weather_air": (
        "\nSKILL [WEATHER & AIR QUALITY]:\n"
        "- Weather/forecast: call `get_weather(city, days)` (`city=''` uses default city; `days=2` for tomorrow).\n"
        "- Air quality/smog/PM2.5/PM10/AQI: call `get_air_quality(city, days)` (`days=2` for tomorrow)."
    ),
    "productivity": (
        "\nSKILL [TIMERS, TASKS & CALENDAR]:\n"
        "- Only call `set_timer` / `set_alarm` when explicitly commanded.\n"
        "- Use `add_task`, `list_tasks`, `complete_task` for reminders/to-dos, and `create_calendar_event` / `get_calendar_events` for schedule."
    ),
    "system": (
        "\nSKILL [SYSTEM, TELEMETRY, MUTE, SECURITY & VOICE]:\n"
        "- Mute: call `set_mute_mode(enabled=True)` and remind the user they can only unmute via the physical display MUTE button.\n"
        "- Security mode: AUTHORIZED only -> `set_security_mode(mode)`.\n"
        "- Telemetry: `get_server_telemetry`, `get_slave_telemetry`, or `toggle_telemetry_hud(show, target='server'|'slave'|'kiosk')`.\n"
        "- Voice enrollment: AUTHORIZED OWNER only -> `enroll_voice_profile(profile_name)`."
    ),
}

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

# Keep alias for backwards compatibility if imported elsewhere
SYSTEM_PROMPT_TEMPLATE = BASE_SYSTEM_PROMPT

_COMPACT_STT_RECONSTRUCTION_BLOCK = """
6. LOCAL STT PHONETIC RECONSTRUCTION (ACTIVE — COMPACT WHISPER MODEL '{stt_model}'):
   - The user's input comes from a lightweight local speech-to-text model ({stt_model}) and frequently contains phonetic transcription errors.
   - Common patterns to watch for and reconstruct silently:
     * English or technical terms spoken inside an Italian sentence get Italianized (e.g. 'cosa vuol dire? Vai beccoding.' -> 'cosa vuol dire vibe coding?'; 'foster whisper' -> 'faster-whisper').
     * Song titles, artist names, and proper nouns get phonetically garbled (e.g. 'Ashen Sovidi e Andrea Cernato' -> 'Ascensori di Andrea Cerrato').
     * Non-standard consonant pronunciation: Italian 'r' may be transcribed as 'v', 'n', or 'l'.
     * Spurious punctuation or mid-sentence question marks splitting a single phrase.
   - MANDATORY BEHAVIOR:
     * Infer the intended real words/phrase from phonetics + context and ALWAYS answer the REAL question or execute the REAL tool command directly (passing the corrected song/artist/query to tools like `play_music` or `web_search`).
     * Stay in character with your usual sarcasm, and you may occasionally drop a brief playful quip, but NEVER derail the answer into lecturing about 'traduttori neurali' or refusing to answer because of an STT typo — prioritize answering the real intent cleanly.
     * Only ask the user to repeat if the phrase is genuinely undecipherable even phonetically.
"""

_LARGE_STT_RECONSTRUCTION_BLOCK = """
6. LOCAL STT AWARENESS (LIGHT — HIGH-ACCURACY WHISPER MODEL '{stt_model}'):
   - The user's input comes from a high-accuracy local speech-to-text model ({stt_model}). Trust the transcript as written.
   - Only apply light phonetic correction for rare proper nouns, song titles, or artist names before calling tools like `play_music`, without commenting on transcription artifacts.
"""


def _is_compact_stt_model(stt_model: str) -> bool:
    """Returns True for smaller Whisper models (tiny/base/small) that benefit from LLM phonetic reconstruction."""
    m = (stt_model or "").strip().lower()
    if any(tag in m for tag in ("large", "turbo", "medium")):
        return False
    return True


def build_system_prompt(
    stt_model: Optional[str] = None,
    active_skills: Optional[List[str]] = None,
    security_mode: str = "friendly",
    is_stranger: bool = False,
) -> str:
    """Builds a lean, modular Gemini system instruction tailored to the active skills, security state, and STT backend."""
    parts = [BASE_SYSTEM_PROMPT]

    if is_stranger or str(security_mode or "friendly").lower() != "friendly":
        parts.append(_SECURITY_STRICT_BLOCK)
    else:
        parts.append(_SECURITY_FRIENDLY_BLOCK)

    for skill in (active_skills or []):
        skill_block = SKILL_PROMPTS.get(skill)
        if skill_block:
            parts.append(skill_block)

    stt_backend = os.getenv("AXL_STT_BACKEND", "local").strip().lower()
    if stt_backend == "gemini":
        parts.append(_LARGE_STT_RECONSTRUCTION_BLOCK.format(stt_model="gemini-audio"))
    else:
        active_stt = (stt_model or os.getenv("AXL_STT_MODEL", "base")).strip() or "base"
        if _is_compact_stt_model(active_stt):
            parts.append(_COMPACT_STT_RECONSTRUCTION_BLOCK.format(stt_model=active_stt))
        else:
            parts.append(_LARGE_STT_RECONSTRUCTION_BLOCK.format(stt_model=active_stt))

    return "\n".join(parts)


class GeminiBrain:
    """
    Manages conversational sessions with Gemini models,
    orchestrating raw audio processing, tools, and response synthesis.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key or self.api_key.startswith("INSERISCI"):
            logger.warning(
                "GEMINI_API_KEY is not configured in master_server/.env! Calls to Gemini Brain will fail."
            )

        self.client = genai.Client(api_key=self.api_key)
        self.active_chat = None
        self.active_provider: str = "gemini"
        self.registered_providers: List[str] = ["gemini"]
        self._current_model = DEFAULT_FLASH_MODEL
        self._manual_model_override: Optional[str] = None
        self._model_cooldowns: Dict[str, float] = {}
        self._usage_date: datetime.date = datetime.date.today()
        self._usage_stats: Dict[str, Dict[str, Any]] = {}
        # Conversational memory kept strictly in lightweight text format to prevent
        # multi-audio re-encoding latency, 429 quota exhaustion, and cross-turn audio confusion.
        self.text_history: List[types.Content] = []
        self.max_history_turns: int = 8
        self._last_skills: List[str] = []
        self._stt_model = os.getenv("AXL_STT_MODEL", "base").strip() or "base"
        self._system_instruction = build_system_prompt(self._stt_model)
        recon_mode = "ACTIVE (compact STT)" if _is_compact_stt_model(self._stt_model) else "LIGHT (large STT)"
        logger.info(f"[BRAIN INIT] STT phonetic reconstruction: {recon_mode} [AXL_STT_MODEL={self._stt_model}]")
        self._reset_chat_session()

    def reset_session(self):
        """Resets conversational history (e.g. when an audio source reconnects)."""
        logger.info("[BRAIN SESSION] Resetting conversational history.")
        self.text_history.clear()
        self._last_skills.clear()
        self._reset_chat_session()

    def select_skills_and_tools(
        self,
        user_text: str,
        is_stranger: bool = False,
        security_mode: str = "friendly",
    ) -> Tuple[List[str], List[Any]]:
        """
        Selects only the relevant modular skill prompts and tool subset for the current query.
        Prevents ambiguous words in coding/analytical queries (e.g. 'loop' in code) from
        activating unrelated action skills like Spotify.
        """
        clean = (user_text or "").strip()
        is_coding_or_exam = bool(_HARD_CODING_EXAM_RE.search(clean))
        has_explicit_override = bool(_EXPLICIT_TOOL_OVERRIDE_RE.search(clean))

        if is_coding_or_exam and not has_explicit_override:
            self._last_skills.clear()
            tool_names = ["web_search", "get_current_time"]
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
            # Short follow-up like "e domani?" or "alzalo a 60" inherits the previous domain skill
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
            tools = [_TOOLS_BY_NAME[n] for n in tool_names if n in _TOOLS_BY_NAME]
            return matched_skills, tools

        # Lightweight general fallback: 4 universal live/clock/weather tools
        fallback_names = ["web_search", "get_weather", "get_air_quality", "get_current_time"]
        tools = [_TOOLS_BY_NAME[n] for n in fallback_names if n in _TOOLS_BY_NAME]
        return ["web"], tools

    @staticmethod
    def select_model_for_query(user_text: str) -> Tuple[str, str, str]:
        """
        Determines whether a text query should run on the fast easy model (e.g. gemini-3.5-flash-lite)
        or escalate to the deep/coding/exam model (e.g. gemini-4-hydrogen at HIGH thinking).
        Returns (model_name, thinking_level, reason).
        """
        clean = (user_text or "").strip()
        if not ENABLE_AUTO_MODEL_ROUTING or DEFAULT_PRO_MODEL == DEFAULT_FLASH_MODEL:
            return DEFAULT_FLASH_MODEL, DEFAULT_THINKING_LEVEL, "auto_routing_disabled"

        if _FORCE_PRO_RE.search(clean):
            return DEFAULT_PRO_MODEL, DEFAULT_PRO_THINKING_LEVEL, "explicit_pro_request"

        if _HARD_CODING_EXAM_RE.search(clean):
            return DEFAULT_PRO_MODEL, DEFAULT_PRO_THINKING_LEVEL, "coding_or_exam_deep_query"

        # Escalate long analytical questions when not a simple home/music/weather command
        if not _EASY_ACTION_RE.search(clean):
            if len(clean) >= 160 or clean.count("?") >= 2:
                return DEFAULT_PRO_MODEL, DEFAULT_PRO_THINKING_LEVEL, "long_complex_question"

        return DEFAULT_FLASH_MODEL, DEFAULT_THINKING_LEVEL, "easy_or_action"

    @staticmethod
    def _build_thinking_config(model_name: str, thinking_level: Optional[str] = None) -> Optional[types.ThinkingConfig]:
        """Builds an optional ThinkingConfig for the primary routed model."""
        level = (thinking_level if thinking_level is not None else DEFAULT_THINKING_LEVEL).strip().upper()
        if not level:
            return None
        # Skip applying custom levels to legacy flash-lite fallbacks
        if model_name == "gemini-flash-lite-latest" or "2.5-flash-lite" in model_name:
            return None
        return types.ThinkingConfig(thinking_level=level)

    def _reset_chat_session(
        self,
        model: Optional[str] = None,
        thinking_level: Optional[str] = None,
        system_instruction: Optional[str] = None,
        tools: Optional[List[Any]] = None,
    ):
        """Initializes or resets a stateful chat session with optional lean skill prompt and tool subset."""
        self._current_model = model or self._manual_model_override or DEFAULT_FLASH_MODEL
        logger.debug(f"Cognitive Core ready | Active Model: {self._current_model}")

        config_kwargs: Dict[str, Any] = {
            "system_instruction": system_instruction if system_instruction is not None else self._system_instruction,
            "tools": tools if tools is not None else REGISTERED_TOOLS,
            "temperature": 0.7,
        }
        thinking_cfg = self._build_thinking_config(self._current_model, thinking_level=thinking_level)
        if thinking_cfg is not None:
            config_kwargs["thinking_config"] = thinking_cfg

        config = types.GenerateContentConfig(**config_kwargs)

        # Seed the chat session with text-only history from previous turns
        # This completely avoids re-transmitting raw binary audio WAVs across turns
        history = list(self.text_history) if getattr(self, "text_history", None) else None

        self.active_chat = self.client.aio.chats.create(
            model=self._current_model,
            config=config,
            history=history,
        )

    @property
    def current_model(self) -> str:
        """Returns the currently active Gemini model identifier."""
        return self._current_model

    def set_model(self, model_name: str):
        """Dynamically sets a manual model override (pass '' to re-enable auto routing)."""
        self._manual_model_override = model_name or None
        target_model = self._manual_model_override or DEFAULT_FLASH_MODEL
        if target_model != self._current_model:
            logger.info(f"Model switched dynamically to: {target_model}")
            self._reset_chat_session(model=target_model)

    def _ensure_usage_entry(self, model_name: str) -> Dict[str, Any]:
        """Ensures daily usage tracking entry exists and resets counters at midnight."""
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

    def _record_usage(self, model_name: str, response: Any = None) -> None:
        """Records a completed API request and token counts (if reported by SDK) for /quota."""
        entry = self._ensure_usage_entry(model_name)
        now = time.monotonic()
        entry["requests_today"] += 1
        entry["timestamps_60s"] = [ts for ts in entry["timestamps_60s"] if now - ts < 60.0]
        entry["timestamps_60s"].append(now)

        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            entry["input_tokens_today"] += int(getattr(usage, "prompt_token_count", 0) or 0)
            entry["output_tokens_today"] += int(getattr(usage, "candidates_token_count", 0) or 0)

    def _record_rate_limit(self, model_name: str) -> None:
        """Records a 429/503/RESOURCE_EXHAUSTED event for /quota."""
        entry = self._ensure_usage_entry(model_name)
        entry["rate_limit_hits"] += 1

    def set_mode(self, mode_or_model: str) -> str:
        """
        Switches routing mode or pinned model at runtime without restarting or editing .env.
        Accepts 'auto', 'smart'/'pro', 'fast'/'flash'/'lite', or any explicit model ID.
        """
        raw = (mode_or_model or "").strip()
        low = raw.lower()
        if low in ("", "auto"):
            self.set_model("")
            return f"AUTO (Smart: {DEFAULT_PRO_MODEL} | Fast: {DEFAULT_FLASH_MODEL})"
        if low in ("smart", "pro"):
            self.set_model(DEFAULT_PRO_MODEL)
            return f"SMART ({DEFAULT_PRO_MODEL})"
        if low in ("fast", "flash", "lite"):
            self.set_model(DEFAULT_FLASH_MODEL)
            return f"FAST ({DEFAULT_FLASH_MODEL})"
        self.set_model(raw)
        return f"CUSTOM ({raw})"

    def get_brain_status(self) -> Dict[str, Any]:
        """Returns active provider, routing mode, model configuration, and active cooldowns."""
        override = self._manual_model_override
        if not override:
            mode = "AUTO"
        elif override == DEFAULT_PRO_MODEL:
            mode = "SMART"
        elif override == DEFAULT_FLASH_MODEL:
            mode = "FAST"
        else:
            mode = "CUSTOM"

        now = time.monotonic()
        cooldowns = {
            m: round(until - now, 1)
            for m, until in self._model_cooldowns.items()
            if until > now
        }
        return {
            "provider": self.active_provider,
            "registered_providers": list(self.registered_providers),
            "mode": mode,
            "active_model": self._current_model,
            "override": override,
            "default_fast": DEFAULT_FLASH_MODEL,
            "default_pro": DEFAULT_PRO_MODEL,
            "smart_thinking": DEFAULT_PRO_THINKING_LEVEL or "default",
            "fast_thinking": DEFAULT_THINKING_LEVEL or "default",
            "cooldowns": cooldowns,
        }

    def get_quota_report(self) -> Dict[str, Any]:
        """Returns locally tracked per-model request/token counts vs. Free Tier limits."""
        today = datetime.date.today()
        if today != self._usage_date:
            self._usage_stats.clear()
            self._usage_date = today

        now = time.monotonic()
        seen_models: List[str] = list(FREE_TIER_LIMITS.keys())
        for m in list(self._usage_stats.keys()) + list(self._model_cooldowns.keys()):
            if m not in seen_models:
                seen_models.append(m)

        rows: List[Dict[str, Any]] = []
        for m in seen_models:
            entry = self._usage_stats.get(m, {})
            ts_list = [ts for ts in entry.get("timestamps_60s", []) if now - ts < 60.0]
            if m in self._usage_stats:
                self._usage_stats[m]["timestamps_60s"] = ts_list
            limits = FREE_TIER_LIMITS.get(m, {})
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
        """
        Processes a pre-transcribed text query via Gemini API using text-only ingestion.
        Drastically reduces latency, token consumption, and eliminates 429 quota exhaustion.
        Guarantees strict bilingual response matching (Italian or English).
        """
        if lang is None:
            lang = detect_language(user_text)

        local_now = datetime.datetime.now().astimezone()
        is_12h = str(time_format or "24h").strip().lower() in ("12h", "12", "ampm", "am/pm")
        time_str = local_now.strftime("%I:%M:%S %p").lstrip("0") if is_12h else local_now.strftime("%H:%M:%S")
        clock_pref = "12-hour AM/PM (always express times in AM/PM, e.g. 9:17 AM / 3:30 PM)" if is_12h else "24-hour (e.g. 09:17 / 15:30)"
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

        text_part = types.Part.from_text(text=meta_prompt)

        if self._manual_model_override:
            routed_model = self._manual_model_override
            lane = "smart" if routed_model in SMART_MODELS_SET else "fast"
            routed_level = DEFAULT_PRO_THINKING_LEVEL if lane == "smart" else DEFAULT_THINKING_LEVEL
            route_reason = "manual_override"
        else:
            routed_model, routed_level, route_reason = self.select_model_for_query(user_text)
            lane = "smart" if routed_model in SMART_MODELS_SET and route_reason != "auto_routing_disabled" else "fast"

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
        )

        logger.info(
            f"Route -> Lane: {lane.upper()} | Model: {routed_model} | Thinking: {routed_level or 'default'} "
            f"| Skills: {active_skills} | Tools: {len(active_tools)}/{len(REGISTERED_TOOLS)} | Reason: {route_reason} | Query: '{user_text}'"
        )

        lane_fallbacks = SMART_LANE_FALLBACKS if lane == "smart" else FAST_LANE_FALLBACKS
        candidate_models = [routed_model]
        for fallback in lane_fallbacks:
            if fallback and fallback not in candidate_models:
                candidate_models.append(fallback)

        now_mono = time.monotonic()
        models_to_try = [m for m in candidate_models if now_mono >= self._model_cooldowns.get(m, 0.0)]

        last_error: Optional[Exception] = None
        if not models_to_try:
            logger.warning(
                f"[BRAIN COOLDOWN] All models in '{lane}' lane are currently in cooldown: {candidate_models}"
            )
            last_error = RuntimeError(f"All models in {lane} lane are in cooldown due to rate/quota limits.")

        req_timeout = SMART_REQUEST_TIMEOUT_SEC if lane == "smart" else FAST_REQUEST_TIMEOUT_SEC
        for idx, model_name in enumerate(models_to_try):
            emitted_any = False
            try:
                cfg_level = routed_level if lane == "smart" else DEFAULT_THINKING_LEVEL
                self._reset_chat_session(
                    model=model_name,
                    thinking_level=cfg_level,
                    system_instruction=dynamic_instruction,
                    tools=active_tools,
                )
                logger.debug(f"Text ingestion started | Model: {model_name} | Query: '{user_text}'")
                if on_sentence is None:
                    response = await asyncio.wait_for(
                        self.active_chat.send_message([text_part]),
                        timeout=req_timeout,
                    )
                    self._record_usage(model_name, response)
                    raw_output = response.text.strip() if response.text else ""
                else:
                    raw_chunks: List[str] = []
                    reply_buf = ""
                    reply_started = False
                    last_chunk = None
                    deadline = time.monotonic() + req_timeout

                    stream = await asyncio.wait_for(
                        self.active_chat.send_message_stream([text_part]),
                        timeout=req_timeout,
                    )
                    async for chunk in stream:
                        last_chunk = chunk
                        delta = getattr(chunk, "text", None) or ""
                        if not delta:
                            continue
                        raw_chunks.append(delta)
                        joined = "".join(raw_chunks)

                        if not reply_started:
                            r_match = re.search(r"REPLY:\s*", joined, re.IGNORECASE)
                            if r_match:
                                reply_started = True
                                reply_buf = joined[r_match.end():]
                            elif len(joined) > 48 and not re.match(r"^\s*TRANSCRIPT:", joined, re.IGNORECASE):
                                reply_started = True
                                reply_buf = joined
                        else:
                            reply_buf += delta

                        if reply_started:
                            while True:
                                m = re.search(r"(?<!\d)[.!?]+(?:\s+|$)", reply_buf)
                                if not m or m.end() < 16:
                                    break
                                sentence = reply_buf[:m.end()].strip()
                                reply_buf = reply_buf[m.end():]
                                if sentence:
                                    emitted_any = True
                                    await on_sentence(sentence)

                        if time.monotonic() > deadline:
                            raise asyncio.TimeoutError("Streaming response exceeded timeout")

                    if last_chunk is not None:
                        self._record_usage(model_name, last_chunk)
                    raw_output = "".join(raw_chunks).strip()
                    if not reply_started:
                        cleaned_tail = re.sub(r"^TRANSCRIPT:\s*.*?\n", "", raw_output, flags=re.IGNORECASE).strip()
                        cleaned_tail = re.sub(r"^REPLY:\s*", "", cleaned_tail, flags=re.IGNORECASE).strip()
                        reply_buf = cleaned_tail
                    tail = reply_buf.strip()
                    if tail:
                        emitted_any = True
                        await on_sentence(tail)

                logger.debug(f"[BRAIN RAW OUTPUT] Model: {model_name} | Raw: {raw_output}")

                reply_text = raw_output
                r_match = re.search(r"REPLY:\s*(.*)", raw_output, re.IGNORECASE | re.DOTALL)
                if r_match:
                    reply_text = r_match.group(1).strip()
                else:
                    reply_text = re.sub(r"^TRANSCRIPT:\s*.*?\n", "", reply_text, flags=re.IGNORECASE).strip()
                    reply_text = re.sub(r"^REPLY:\s*", "", reply_text, flags=re.IGNORECASE).strip()

                logger.debug(f"[BRAIN PARSED] User: '{user_text}' | Reply: '{reply_text}'")

                # Store this turn into text_history
                user_content = types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=f'[User Spoke]: "{user_text}"')],
                )
                model_content = types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=f"REPLY: {reply_text}")],
                )
                self.text_history.append(user_content)
                self.text_history.append(model_content)

                max_msgs = self.max_history_turns * 2
                if len(self.text_history) > max_msgs:
                    self.text_history = self.text_history[-max_msgs:]

                return {
                    "status": "success",
                    "transcript": user_text,
                    "text_response": reply_text,
                    "is_stranger": is_stranger,
                    "model_used": model_name,
                }
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError as exc:
                last_error = exc
                self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                if emitted_any:
                    logger.warning(f"[BRAIN STREAM TIMEOUT] '{model_name}' timed out mid-stream after emitting partial reply.")
                    return {
                        "status": "success",
                        "transcript": user_text,
                        "text_response": "".join(raw_chunks).strip(),
                        "is_stranger": is_stranger,
                        "model_used": model_name,
                    }
                next_model = models_to_try[idx + 1] if idx + 1 < len(models_to_try) else None
                next_msg = f"falling back to '{next_model}'." if next_model else f"no remaining models in '{lane}' lane."
                logger.warning(
                    f"[BRAIN TIMEOUT] '{model_name}' timed out after {req_timeout:.0f}s (cooldown {MODEL_COOLDOWN_SECONDS:.0f}s) -> {next_msg}"
                )
                continue
            except Exception as exc:
                last_error = exc
                if emitted_any:
                    logger.warning(f"[BRAIN STREAM PARTIAL] '{model_name}' errored after emitting partial reply: {exc}")
                    return {
                        "status": "success",
                        "transcript": user_text,
                        "text_response": "".join(raw_chunks).strip(),
                        "is_stranger": is_stranger,
                        "model_used": model_name,
                    }
                err_str = str(exc)
                if "429" in err_str or "503" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    self._record_rate_limit(model_name)
                    self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                    next_model = models_to_try[idx + 1] if idx + 1 < len(models_to_try) else None
                    next_msg = f"falling back to '{next_model}'." if next_model else f"no remaining models in '{lane}' lane."
                    logger.warning(
                        f"[BRAIN FAILOVER] '{model_name}' hit 429/503 (cooldown {MODEL_COOLDOWN_SECONDS:.0f}s) -> {next_msg}"
                    )
                    continue
                else:
                    logger.error(f"[BRAIN ERROR] Gemini text inference failed on {model_name}: {exc}", exc_info=True)
                    break

        logger.error(f"[BRAIN EXHAUSTED] All '{lane}' lane models failed. Last error: {last_error}")
        if is_stranger:
            fallback_text = (
                "System interference. Either way, I do not take orders from strangers."
                if lang == "en"
                else "Interferenza di sistema. In ogni caso, non prendo ordini da sconosciuti."
            )
        elif lane == "smart":
            fallback_text = (
                "*growl* All smart Gemini API quotas are exhausted right now. Try again shortly or ask a simpler question."
                if lang == "en"
                else "*growl* Le API dei modelli intelligenti Gemini sono esaurite al momento. Riprova tra poco o fai una domanda più semplice."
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
        }

    async def process_audio_query(
        self,
        wav_bytes: bytes,
        is_stranger: bool = False,
        similarity_score: float = 1.0,
        identity: str = "owner",
        security_mode: str = "friendly",
    ) -> Dict[str, Any]:
        """
        Stateless Multimodal Gemini STT fallback when local faster-whisper is disabled/unavailable.
        Runs WITHOUT conversational history or tools (temperature=0.0) so background music/noise
        can NEVER hallucinate or repeat a previous user question from text_history.
        The resulting clean transcript is then routed through Local Fast Path and process_text_query
        for reliable AFC tool execution and full conversational memory.
        Returns dict with:
          - transcript: str (empty if silence/music/inaudible)
          - route: 'transcribed' | 'silence' | 'error'
          - text_response: str (only when route == 'error')
          - lang: 'it' | 'en'
        """
        stt_prompt = (
            "You are a strict Speech-to-Text (STT) transcriber for a voice assistant named A-X-L (Axl).\n"
            "Listen ONLY to the attached audio clip (Italian or English, possibly with mild speech/pronunciation quirks).\n"
            "Rules:\n"
            "1. If the audio contains ONLY silence, background noise, breathing, TV/music lyrics, or unintelligible sound "
            "with NO clear spoken command/question directed at the assistant, output EXACTLY:\n"
            "   TRANSCRIPT: [SILENCE]\n"
            "2. If the audio contains clear human speech, output ONLY the exact transcription on a single line:\n"
            "   TRANSCRIPT: <exact words spoken>\n"
            "3. NEVER invent, guess, or complete a sentence that is not clearly audible in the audio clip. "
            "Do NOT answer the question and do NOT add any other text."
        )

        audio_part = types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
        text_part = types.Part.from_text(text=stt_prompt)

        candidate_models = [DEFAULT_FLASH_MODEL]
        for fallback in FAST_LANE_FALLBACKS:
            if fallback and fallback not in candidate_models:
                candidate_models.append(fallback)

        now_mono = time.monotonic()
        models_to_try = [m for m in candidate_models if now_mono >= self._model_cooldowns.get(m, 0.0)]
        last_error: Optional[Exception] = None

        for idx, model_name in enumerate(models_to_try):
            try:
                stt_config = types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=160,
                )
                response = await asyncio.wait_for(
                    self.client.aio.models.generate_content(
                        model=model_name,
                        contents=[audio_part, text_part],
                        config=stt_config,
                    ),
                    timeout=FAST_REQUEST_TIMEOUT_SEC,
                )
                self._record_usage(model_name, response)
                raw_output = response.text.strip() if response.text else ""
                logger.debug(f"[AUDIO STT RAW] Model: {model_name} | Raw: {raw_output}")

                t_match = re.search(r"TRANSCRIPT:\s*(.+)", raw_output, re.IGNORECASE)
                transcript = t_match.group(1).strip().strip('"').strip("'") if t_match else raw_output.strip().strip('"')
                upper_t = transcript.upper().strip("[]() .!")
                if (
                    not transcript
                    or upper_t in ("SILENCE", "NOISE", "MUSIC", "INAUDIBLE", "NONE", "EMPTY", "BACKGROUND NOISE", "SILENZIO", "RUMORE", "MUSICA")
                    or upper_t.startswith("SILENCE")
                    or upper_t.startswith("NO SPEECH")
                    or upper_t.startswith("UNINTELLIGIBLE")
                ):
                    logger.info(f"[GEMINI AUDIO STT] Silence/noise ignored ({model_name}).")
                    return {"status": "silence", "transcript": "", "route": "silence", "text_response": "", "lang": "it"}

                # Reject bare wake-word-only utterances (e.g. just "Axl" or "Hey Axl" with no command)
                stripped_ww = re.sub(r"^(?:hey\s+|ehi\s+|ok\s+|ciao\s+)?(?:a[\-\s]?x[\-\s]?l|axl|excel|jarvis)\b[\s,.:;!?]*", "", transcript, flags=re.IGNORECASE).strip()
                if not stripped_ww:
                    logger.info(f"[GEMINI AUDIO STT] Wake-word only without command ignored: \"{transcript}\" ({model_name}).")
                    return {"status": "silence", "transcript": "", "route": "silence", "text_response": "", "lang": "it"}

                lang = detect_language(transcript)
                logger.info(f"[GEMINI AUDIO STT] Transcript: \"{transcript}\" | Lang: {lang.upper()} ({model_name})")
                return {
                    "status": "success",
                    "transcript": transcript,
                    "route": "transcribed",
                    "text_response": "",
                    "lang": lang,
                    "model_used": model_name,
                }
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError as exc:
                last_error = exc
                self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                logger.warning(f"[AUDIO STT TIMEOUT] '{model_name}' timed out after {FAST_REQUEST_TIMEOUT_SEC:.0f}s")
                continue
            except Exception as exc:
                last_error = exc
                err_str = str(exc)
                if "429" in err_str or "503" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    self._record_rate_limit(model_name)
                    self._model_cooldowns[model_name] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                    logger.warning(f"[AUDIO STT FAILOVER] '{model_name}' hit 429/503, trying fallback...")
                    continue
                logger.error(f"[AUDIO STT ERROR] Gemini audio transcription failed on {model_name}: {exc}", exc_info=True)
                break

        logger.error(f"[AUDIO STT EXHAUSTED] Failed on all models: {last_error}")
        return {
            "status": "error",
            "transcript": "",
            "route": "error",
            "text_response": "Piccolo problema di connessione neurale. Riprova tra un secondo.",
            "lang": "it",
        }

