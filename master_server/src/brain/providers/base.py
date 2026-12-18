"""
Base interfaces and shared data types for A-X-L Brain LLM providers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Dict, List, Optional


class ProviderRateLimitError(Exception):
    """Raised when an upstream LLM API returns 429 / 503 / 529 / RESOURCE_EXHAUSTED."""


class ProviderConfigError(Exception):
    """Raised when a provider is missing required credentials or endpoint config."""


class ProviderPartialStreamError(Exception):
    """Wraps an error/timeout that occurred after partial sentences were already emitted."""

    def __init__(self, message: str, partial_text: str):
        super().__init__(message)
        self.partial_text = partial_text


@dataclass
class ProviderUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ProviderResult:
    raw_text: str
    model_used: str
    usage: ProviderUsage = field(default_factory=ProviderUsage)
    emitted_any: bool = False


class BaseLLMProvider(ABC):
    """Abstract base class for A-X-L Cognitive Brain providers."""

    name: str = "base"
    supports_audio_stt: bool = False

    @abstractmethod
    async def generate(
        self,
        messages: List[Dict[str, str]],
        system_instruction: str,
        tools: List[Callable],
        model: str,
        timeout: float,
        thinking_level: Optional[str] = None,
        on_sentence: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> ProviderResult:
        """Runs text generation (with optional tool calling and sentence streaming)."""

    async def list_models(self) -> List[str]:
        """Returns discovered model IDs if the provider supports model listing."""
        return []

    async def aclose(self) -> None:
        """Releases any underlying HTTP client resources."""
        return None
