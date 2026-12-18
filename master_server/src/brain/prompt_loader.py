"""
Modular prompt loader for A-X-L Cognitive Brain.
Loads external Markdown prompt templates from brain/prompts/ once into RAM
and composes lean, skill-filtered system instructions per query.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger("AXL-Brain-Prompts")

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

_FALLBACK_PERSONA = (
    "You are A-X-L (Adaptive eXecution Logistic): a loyal, high-tech cybernetic guard dog "
    "with Tony Stark's JARVIS sarcasm. Always reply in the user's language and format output as:\n"
    "REPLY: <your witty vocal answer>"
)

_OFFLINE_ONLY_BLOCK = (
    "\nOFFLINE-ONLY MODE ACTIVE: Internet tools (web_search, weather, air quality, Spotify cloud) "
    "are disabled. Inform the user concisely if they ask for online info."
)


def is_compact_stt_model(stt_model: str) -> bool:
    """Returns True for smaller Whisper models (tiny/base/small) that benefit from LLM phonetic reconstruction."""
    m = (stt_model or "").strip().lower()
    if any(tag in m for tag in ("large", "turbo", "medium")):
        return False
    return True


class PromptLoader:
    """Loads and caches A-X-L persona, security, STT, and skill markdown files in RAM."""

    def __init__(self, prompts_dir: Path = PROMPTS_DIR):
        self.prompts_dir = Path(prompts_dir)
        self._cache: Dict[str, str] = {}
        self._skills: Dict[str, str] = {}
        self.reload()

    def _read_text(self, path: Path, fallback: str = "") -> str:
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        except Exception as exc:
            logger.warning(f"[PROMPTS] Failed reading {path}: {exc}")
        return fallback

    def reload(self) -> None:
        """Reloads all markdown prompt templates from disk into RAM."""
        self._cache = {
            "persona": self._read_text(self.prompts_dir / "persona.md", _FALLBACK_PERSONA),
            "security_friendly": self._read_text(self.prompts_dir / "security_friendly.md", ""),
            "security_strict": self._read_text(self.prompts_dir / "security_strict.md", ""),
            "stt_compact": self._read_text(self.prompts_dir / "stt_compact.md", ""),
            "stt_large": self._read_text(self.prompts_dir / "stt_large.md", ""),
        }
        skills_dir = self.prompts_dir / "skills"
        self._skills = {}
        if skills_dir.is_dir():
            for md_file in sorted(skills_dir.glob("*.md")):
                self._skills[md_file.stem] = self._read_text(md_file, "")
        logger.debug(
            f"[PROMPTS] Loaded {len(self._cache)} base blocks and {len(self._skills)} skills from {self.prompts_dir}"
        )

    @property
    def persona(self) -> str:
        return self._cache.get("persona", _FALLBACK_PERSONA)

    def build(
        self,
        stt_model: Optional[str] = None,
        active_skills: Optional[List[str]] = None,
        security_mode: str = "friendly",
        is_stranger: bool = False,
        offline_only: bool = False,
    ) -> str:
        """Builds a lean, modular system instruction tailored to active skills, security, STT, and offline mode."""
        parts: List[str] = [self.persona]

        if is_stranger or str(security_mode or "friendly").lower() != "friendly":
            sec = self._cache.get("security_strict", "")
        else:
            sec = self._cache.get("security_friendly", "")
        if sec:
            parts.append("\n" + sec)

        for skill in (active_skills or []):
            skill_block = self._skills.get(skill, "")
            if skill_block:
                parts.append("\n" + skill_block)

        if offline_only:
            parts.append(_OFFLINE_ONLY_BLOCK)

        stt_backend = os.getenv("AXL_STT_BACKEND", "local").strip().lower()
        if stt_backend == "gemini":
            stt_tpl = self._cache.get("stt_large", "")
            if stt_tpl:
                parts.append("\n" + stt_tpl.format(stt_model="gemini-audio"))
        else:
            active_stt = (stt_model or os.getenv("AXL_STT_MODEL", "base")).strip() or "base"
            tpl_key = "stt_compact" if is_compact_stt_model(active_stt) else "stt_large"
            stt_tpl = self._cache.get(tpl_key, "")
            if stt_tpl:
                parts.append("\n" + stt_tpl.format(stt_model=active_stt))

        return "\n".join(parts)


_DEFAULT_LOADER: Optional[PromptLoader] = None


def get_prompt_loader() -> PromptLoader:
    """Returns the shared singleton PromptLoader instance."""
    global _DEFAULT_LOADER
    if _DEFAULT_LOADER is None:
        _DEFAULT_LOADER = PromptLoader()
    return _DEFAULT_LOADER


def build_system_prompt(
    stt_model: Optional[str] = None,
    active_skills: Optional[List[str]] = None,
    security_mode: str = "friendly",
    is_stranger: bool = False,
    offline_only: bool = False,
) -> str:
    """Builds a modular system instruction using the shared PromptLoader."""
    return get_prompt_loader().build(
        stt_model=stt_model,
        active_skills=active_skills,
        security_mode=security_mode,
        is_stranger=is_stranger,
        offline_only=offline_only,
    )
