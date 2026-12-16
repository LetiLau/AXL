"""
Colored ANSI console logging setup for A-X-L Master Server.
Automatically disables ANSI escape codes when output is not a TTY (e.g. file redirection or systemd),
and leaves LogRecord attributes untouched so optional FileHandlers always receive clean plain text.
"""

import builtins
from datetime import datetime
import logging
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import sys
import zlib
from typing import Callable, Dict, Optional, Tuple

_RESET = "\033[0m"
_DIM = "\033[90m"

_LEVEL_COLORS: Dict[int, str] = {
    logging.DEBUG: "\033[90m",      # Gray
    logging.INFO: "\033[32m",       # Green
    logging.WARNING: "\033[1;93m",  # Bright yellow (A-X-L warnings)
    logging.ERROR: "\033[31m",      # Red
    logging.CRITICAL: "\033[1;91m", # Bold bright red
}
_THIRD_PARTY_WARNING_COLOR = "\033[2;33m"  # Muted/dim yellow for noisy third-party warnings

_MODULE_COLORS: Dict[str, str] = {
    "AXL-Master": "\033[36m",       # Cyan
    "AXL-Brain": "\033[35m",        # Magenta
    "AXL-STT": "\033[94m",          # Bright blue
    "AXL-TTS": "\033[96m",          # Bright cyan
    "AXL-Commands": "\033[95m",     # Bright magenta
    "AXL-Console": "\033[92m",      # Bright green
    "AXL-Audio": "\033[34m",        # Blue
    "AXL-Speaker": "\033[38;5;147m", # Periwinkle (reserved yellow/red for warnings/errors)
    "AXL-Spotify": "\033[32m",      # Green
}

_NOISY_THIRD_PARTY_LOGGERS = (
    "google_genai",
    "httpx",
    "httpcore",
    "websockets",
    "faster_whisper",
)

# Cool/neutral 256-color palette for sub-tags (yellow/orange/red reserved strictly for WARNING/ERROR)
_SUBTAG_256_PALETTE: Tuple[int, ...] = (
    39,   # Deep sky blue
    43,   # Teal
    45,   # Turquoise
    49,   # Spring green
    51,   # Bright cyan
    75,   # Cornflower blue
    81,   # Sky cyan
    84,   # Mint green
    111,  # Light steel blue
    114,  # Soft green
    120,  # Light green
    141,  # Lavender
    147,  # Periwinkle
    159,  # Pale cyan
    177,  # Orchid
    183,  # Soft violet
    219,  # Pink
)

_EXPLICIT_SUBTAG_COLORS: Dict[str, int] = {
    "[SPOTIFY CONNECT]": 48,        # Spotify green (matches AXL-Spotify)
    "[SPOTIFY PLAY]": 49,           # Bright spring green
    "[SPOTIFY ZC]": 43,             # Teal
    "[SPOTIFY MDNS]": 84,           # Mint green
    "[SONOS LAN]": 81,              # Sky cyan
    "[SONOS DIRECT PLAY]": 45,      # Turquoise
    "[AUTO-DUCK]": 219,             # Pink (clearly distinct from Spotify)
    "[WAKEWORD ACTIVATED]": 51,     # Bright cyan
    "[PIPELINE]": 120,              # Light green
    "[MUTE CONTROLLER]": 75,        # Cornflower blue
    "[MUSIC SYNC]": 39,             # Deep sky blue
}

_LEADING_TAG_RE = re.compile(r"^((?:>>>\s*)?\[[^\]]+\])(.*)$", re.DOTALL)


def _colorize_axl_subtag(message: str) -> str:
    """Colors any leading [SUB-TAG] (or >>> [SUB-TAG]) deterministically without yellow/red."""
    match = _LEADING_TAG_RE.match(message)
    if not match:
        return message

    tag, rest = match.group(1), match.group(2)
    normalized = re.sub(r"^>>>\s*", "", tag.strip()).upper()
    color_code = _EXPLICIT_SUBTAG_COLORS.get(normalized)
    if color_code is None:
        color_idx = zlib.crc32(normalized.encode("utf-8")) % len(_SUBTAG_256_PALETTE)
        color_code = _SUBTAG_256_PALETTE[color_idx]
    return f"\033[1;38;5;{color_code}m{tag}{_RESET}{rest}"


class _AnsiColorFormatter(logging.Formatter):
    """Formats log lines with ANSI colors for level, logger name, sub-tag, and timestamp."""

    def __init__(self, use_color: bool = True):
        super().__init__(fmt="%(asctime)s [%(levelname)s] [%(name)s]: %(message)s")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        if not self.use_color:
            return super().format(record)

        asctime = self.formatTime(record, self.datefmt)
        is_third_party = not record.name.startswith("AXL-")
        if record.levelno == logging.WARNING and is_third_party:
            level_color = _THIRD_PARTY_WARNING_COLOR
        else:
            level_color = _LEVEL_COLORS.get(record.levelno, "")
        module_color = _MODULE_COLORS.get(record.name, _DIM if is_third_party else "\033[36m")
        message = record.getMessage()
        if not is_third_party:
            message = _colorize_axl_subtag(message)

        formatted = (
            f"{_DIM}{asctime}{_RESET} "
            f"[{level_color}{record.levelname}{_RESET}] "
            f"[{module_color}{record.name}{_RESET}]: {message}"
        )
        if record.exc_info:
            formatted += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            formatted += "\n" + self.formatStack(record.stack_info)
        return formatted


_ACTIVE_FILE_HANDLER: Optional[logging.Handler] = None


def _prune_old_sessions(log_dir: Path, keep_sessions: int) -> None:
    """Keeps only the newest `keep_sessions` session directories in `log_dir`."""
    session_dirs = [p for p in log_dir.glob("session_*") if p.is_dir()]
    ordered = sorted(session_dirs, key=lambda p: p.stat().st_mtime, reverse=True)
    for old_dir in ordered[keep_sessions:]:
        shutil.rmtree(old_dir, ignore_errors=True)


def _next_session_dir(log_dir: Path) -> Path:
    """Creates and returns a unique timestamped directory for a new server session."""
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    candidate = log_dir / f"session_{stamp}"
    idx = 1
    while candidate.exists():
        candidate = log_dir / f"session_{stamp}_{idx}"
        idx += 1
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def setup_logging(level: int = logging.INFO, log_dir: Optional[Path] = None) -> None:
    """Configures root logging with an ANSI-colored stream handler on TTYs and per-session folder daily rotating logs."""
    global _ACTIVE_FILE_HANDLER
    stream = sys.stderr
    use_color = bool(getattr(stream, "isatty", lambda: False)())

    handler = logging.StreamHandler(stream)
    handler.setFormatter(_AnsiColorFormatter(use_color=use_color))

    root = logging.getLogger()
    env_dir = os.getenv("AXL_LOG_DIR", "").strip()
    resolved_dir = Path(env_dir) if env_dir else log_dir

    existing_file_handler = None
    if resolved_dir is not None:
        base_dir = Path(resolved_dir).resolve()
        existing_file_handler = next(
            (
                h
                for h in root.handlers
                if isinstance(h, TimedRotatingFileHandler)
                and Path(h.baseFilename).parent.parent.resolve() == base_dir
            ),
            None,
        )

    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)

    if resolved_dir is not None:
        if existing_file_handler is not None:
            _ACTIVE_FILE_HANDLER = existing_file_handler
            root.addHandler(existing_file_handler)
        else:
            base_dir = Path(resolved_dir).resolve()
            base_dir.mkdir(parents=True, exist_ok=True)
            max_sessions = max(1, int(os.getenv("AXL_LOG_MAX_SESSIONS", "3")))
            session_backup_days = max(0, int(os.getenv("AXL_LOG_SESSION_BACKUP_DAYS", "1")))
            rotate_days = max(1, int(os.getenv("AXL_LOG_ROTATE_DAYS", "1")))
            _prune_old_sessions(base_dir, max_sessions - 1)
            session_dir = _next_session_dir(base_dir)
            file_handler = TimedRotatingFileHandler(
                filename=str(session_dir / "axl_master.log"),
                when="midnight",
                interval=rotate_days,
                backupCount=session_backup_days,
                encoding="utf-8",
            )
            file_handler.setFormatter(_AnsiColorFormatter(use_color=False))
            _ACTIVE_FILE_HANDLER = file_handler
            root.addHandler(file_handler)
    else:
        _ACTIVE_FILE_HANDLER = None

    for name in _NOISY_THIRD_PARTY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def attach_file_logging_to_uvicorn() -> None:
    """Attaches the active rotating file handler to Uvicorn loggers if configured."""
    if _ACTIVE_FILE_HANDLER is None:
        return
    for logger_name in ("uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        if _ACTIVE_FILE_HANDLER not in uv_logger.handlers:
            uv_logger.addHandler(_ACTIVE_FILE_HANDLER)


_CONSOLE_PREFIX_COLORS: Tuple[Tuple[str, str], ...] = (
    ("[A-X-L Reply]:", "\033[1;96m"),
    ("[A-X-L Stranger Response]:", "\033[1;93m"),
    ("[Console -> A-X-L]:", "\033[1;94m"),
    ("[Console -> Stranger Simulation", "\033[1;93m"),
    ("[Console Error]:", "\033[1;91m"),
    ("[Console]", "\033[92m"),
    ("[Spotify]", "\033[32m"),
    ("[AXL-CONSOLE]", "\033[1;36m"),
)


def colorize_console_text(text: str) -> str:
    """Applies ANSI colors to known A-X-L console tags and banners."""
    if not text:
        return text

    for prefix, color in _CONSOLE_PREFIX_COLORS:
        if text.startswith(prefix):
            return f"{color}{prefix}{_RESET}{text[len(prefix):]}"

    stripped = text.strip()
    if stripped and (set(stripped) <= {"="} or (stripped.startswith("---") and stripped.endswith("---"))):
        return f"\033[36m{text}{_RESET}"

    return text


def make_colored_print() -> Callable[..., None]:
    """Returns a drop-in print replacement that colorizes console output on TTYs."""

    def _colored_print(*args, **kwargs) -> None:
        stream = kwargs.get("file") or sys.stdout
        if not getattr(stream, "isatty", lambda: False)():
            builtins.print(*args, **kwargs)
            return

        sep = kwargs.get("sep", " ")
        joined = sep.join(str(arg) for arg in args)
        colored_lines = "\n".join(colorize_console_text(line) for line in joined.split("\n"))
        new_kwargs = dict(kwargs)
        new_kwargs.pop("sep", None)
        builtins.print(colored_lines, **new_kwargs)

    return _colored_print
