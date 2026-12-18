"""
Google Gemini provider for A-X-L Cognitive Brain.
Uses the official `google-genai` SDK with Automatic Function Calling (AFC),
ThinkingConfig, sentence-by-sentence streaming, and optional audio STT fallback.
"""

import asyncio
import logging
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

from google import genai
from google.genai import types

from brain.config import get_provider_api_key
from brain.streaming import SentenceStreamSplitter
from tts_engine import detect_language

from .base import (
    BaseLLMProvider,
    ProviderConfigError,
    ProviderPartialStreamError,
    ProviderRateLimitError,
    ProviderResult,
    ProviderUsage,
)

logger = logging.getLogger("AXL-Brain-Gemini")

_PLACEHOLDER_PREFIXES = ("INSERISCI", "YOUR_", "INSERT_", "REPLACE_", "CHANGEME")


def _extract_usage(response: Any) -> ProviderUsage:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return ProviderUsage()
    return ProviderUsage(
        input_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
        output_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
    )


def _is_rate_limit_error(exc: Exception) -> bool:
    err_str = str(exc)
    return "429" in err_str or "503" in err_str or "RESOURCE_EXHAUSTED" in err_str


class GeminiProvider(BaseLLMProvider):
    """Google Gemini API provider (lazy client init so non-Gemini setups don't require a key)."""

    name = "gemini"
    supports_audio_stt = True

    def __init__(self, api_key: Optional[str] = None):
        self._explicit_api_key = api_key
        self._client: Optional[genai.Client] = None

    def _get_client(self) -> genai.Client:
        key = (self._explicit_api_key or get_provider_api_key("gemini")).strip()
        if not key or any(key.upper().startswith(p) for p in _PLACEHOLDER_PREFIXES):
            raise ProviderConfigError(
                "GEMINI_API_KEY is not configured in master_server/.env."
            )
        if self._client is None:
            self._client = genai.Client(api_key=key)
        return self._client

    @staticmethod
    def _build_thinking_config(
        model_name: str,
        thinking_level: Optional[str] = None,
    ) -> Optional[types.ThinkingConfig]:
        level = (thinking_level or "").strip().upper()
        if not level:
            return None
        if model_name == "gemini-flash-lite-latest" or "2.5-flash-lite" in model_name:
            return None
        return types.ThinkingConfig(thinking_level=level)

    @staticmethod
    def _to_gemini_history(messages: List[Dict[str, str]]) -> Optional[List[types.Content]]:
        """Converts neutral history turns (excluding the final user query) to Gemini Content."""
        if len(messages) <= 1:
            return None
        history: List[types.Content] = []
        for msg in messages[:-1]:
            role = "model" if msg.get("role") == "assistant" else "user"
            history.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.get("content", ""))],
                )
            )
        return history or None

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
        client = self._get_client()
        current_prompt = messages[-1]["content"] if messages else ""
        text_part = types.Part.from_text(text=current_prompt)

        config_kwargs: Dict[str, Any] = {
            "system_instruction": system_instruction,
            "tools": tools,
            "temperature": 0.7,
        }
        thinking_cfg = self._build_thinking_config(model, thinking_level=thinking_level)
        if thinking_cfg is not None:
            config_kwargs["thinking_config"] = thinking_cfg

        config = types.GenerateContentConfig(**config_kwargs)
        history = self._to_gemini_history(messages)
        chat = client.aio.chats.create(model=model, config=config, history=history)

        splitter = SentenceStreamSplitter()
        try:
            if on_sentence is None:
                response = await asyncio.wait_for(
                    chat.send_message([text_part]),
                    timeout=timeout,
                )
                raw_output = response.text.strip() if response.text else ""
                return ProviderResult(
                    raw_text=raw_output,
                    model_used=model,
                    usage=_extract_usage(response),
                    emitted_any=False,
                )

            last_chunk = None
            deadline = time.monotonic() + timeout
            stream = await asyncio.wait_for(
                chat.send_message_stream([text_part]),
                timeout=timeout,
            )
            async for chunk in stream:
                last_chunk = chunk
                delta = getattr(chunk, "text", None) or ""
                if delta:
                    await splitter.feed(delta, on_sentence)
                if time.monotonic() > deadline:
                    raise asyncio.TimeoutError("Streaming response exceeded timeout")

            await splitter.flush(on_sentence)
            usage = _extract_usage(last_chunk) if last_chunk is not None else ProviderUsage()
            return ProviderResult(
                raw_text=splitter.raw_output.strip(),
                model_used=model,
                usage=usage,
                emitted_any=splitter.emitted_any,
            )
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError as exc:
            if splitter.emitted_any:
                raise ProviderPartialStreamError(str(exc), splitter.raw_output.strip()) from exc
            raise
        except Exception as exc:
            if splitter.emitted_any:
                raise ProviderPartialStreamError(str(exc), splitter.raw_output.strip()) from exc
            if _is_rate_limit_error(exc):
                raise ProviderRateLimitError(str(exc)) from exc
            raise

    async def transcribe_audio(
        self,
        wav_bytes: bytes,
        candidate_models: List[str],
        timeout: float,
        cooldowns: Dict[str, float],
        cooldown_seconds: float,
        on_usage: Optional[Callable[[str, ProviderUsage], None]] = None,
        on_rate_limit: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Stateless Multimodal Gemini STT fallback when local/Groq STT is unavailable."""
        client = self._get_client()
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

        now_mono = time.monotonic()
        models_to_try = [m for m in candidate_models if now_mono >= cooldowns.get(m, 0.0)]
        last_error: Optional[Exception] = None

        for model_name in models_to_try:
            try:
                stt_config = types.GenerateContentConfig(temperature=0.0, max_output_tokens=160)
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model_name,
                        contents=[audio_part, text_part],
                        config=stt_config,
                    ),
                    timeout=timeout,
                )
                if on_usage:
                    on_usage(model_name, _extract_usage(response))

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

                stripped_ww = re.sub(
                    r"^(?:hey\s+|ehi\s+|ok\s+|ciao\s+)?(?:a[\-\s]?x[\-\s]?l|axl|excel|jarvis)\b[\s,.:;!?]*",
                    "",
                    transcript,
                    flags=re.IGNORECASE,
                ).strip()
                if not stripped_ww:
                    logger.info(f'[GEMINI AUDIO STT] Wake-word only without command ignored: "{transcript}" ({model_name}).')
                    return {"status": "silence", "transcript": "", "route": "silence", "text_response": "", "lang": "it"}

                lang = detect_language(transcript)
                logger.info(f'[GEMINI AUDIO STT] Transcript: "{transcript}" | Lang: {lang.upper()} ({model_name})')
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
                cooldowns[model_name] = time.monotonic() + cooldown_seconds
                logger.warning(f"[AUDIO STT TIMEOUT] '{model_name}' timed out after {timeout:.0f}s")
                continue
            except Exception as exc:
                last_error = exc
                if _is_rate_limit_error(exc):
                    if on_rate_limit:
                        on_rate_limit(model_name)
                    cooldowns[model_name] = time.monotonic() + cooldown_seconds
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
