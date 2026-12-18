"""
A-X-L Multi-Provider Cognitive Brain package.
"""

from brain.orchestrator import (
    AXLBrain,
    DEFAULT_FLASH_MODEL,
    DEFAULT_PRO_MODEL,
    FREE_TIER_LIMITS,
)
from brain.prompt_loader import build_system_prompt

SYSTEM_PROMPT_TEMPLATE = build_system_prompt()

__all__ = [
    "AXLBrain",
    "build_system_prompt",
    "SYSTEM_PROMPT_TEMPLATE",
    "FREE_TIER_LIMITS",
    "DEFAULT_FLASH_MODEL",
    "DEFAULT_PRO_MODEL",
]
