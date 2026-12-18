"""
Backwards-compatibility shim for A-X-L Cognitive Brain.
The full multi-provider implementation now lives in `master_server/src/brain/`.
Importing `GeminiBrain` continues to work seamlessly via `AXLBrain`.
"""

from brain import (
    AXLBrain,
    DEFAULT_FLASH_MODEL,
    DEFAULT_PRO_MODEL,
    FREE_TIER_LIMITS,
    SYSTEM_PROMPT_TEMPLATE,
    build_system_prompt,
)

GeminiBrain = AXLBrain

__all__ = [
    "AXLBrain",
    "GeminiBrain",
    "build_system_prompt",
    "SYSTEM_PROMPT_TEMPLATE",
    "FREE_TIER_LIMITS",
    "DEFAULT_FLASH_MODEL",
    "DEFAULT_PRO_MODEL",
]
