"""
OpenAI-compatible HTTP provider for A-X-L Cognitive Brain.
Powers both:
  1. Cloud OpenAI / ChatGPT API (`https://api.openai.com/v1`)
  2. Local offline LLM engines (`http://127.0.0.1:11434/v1` for Ollama,
     LM Studio, llama.cpp server, vLLM — either on localhost or Slave PC in LAN).
Uses `httpx.AsyncClient` directly (no heavy SDK dependency required).
"""

import asyncio
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from brain.streaming import SentenceStreamSplitter
from brain.tool_schema import execute_tool_callable, to_openai_tools

from .base import (
    BaseLLMProvider,
    ProviderConfigError,
    ProviderPartialStreamError,
    ProviderRateLimitError,
    ProviderResult,
    ProviderUsage,
)

logger = logging.getLogger("AXL-Brain-OpenAI")

_MAX_TOOL_ROUNDS = 5
_PLACEHOLDER_PREFIXES = ("INSERISCI", "YOUR_", "INSERT_", "REPLACE_", "CHANGEME")


class OpenAICompatProvider(BaseLLMProvider):
    """Unified provider for OpenAI API and local OpenAI-compatible servers."""

    supports_audio_stt = False

    def __init__(
        self,
        name: str = "openai",
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.name = name
        self.base_url = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None

    def configure(self, base_url: Optional[str] = None, api_key: Optional[str] = None) -> None:
        if base_url is not None:
            self.base_url = base_url.strip().rstrip("/")
        if api_key is not None:
            self.api_key = api_key.strip()

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            kwargs: Dict[str, Any] = {}
            if self._transport is not None:
                kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    def _build_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.name == "openai":
            if not self.api_key or any(self.api_key.upper().startswith(p) for p in _PLACEHOLDER_PREFIXES):
                raise ProviderConfigError("OPENAI_API_KEY is not configured in master_server/.env.")
            headers["Authorization"] = f"Bearer {self.api_key}"
        elif self.api_key and not any(self.api_key.upper().startswith(p) for p in _PLACEHOLDER_PREFIXES):
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _is_reasoning_model(model: str) -> bool:
        m = (model or "").strip().lower()
        return bool(re.match(r"^(o[134](?:-|$)|gpt-[56])", m))

    @staticmethod
    def _resolve_reasoning_effort(thinking_level: Optional[str]) -> Optional[str]:
        lvl = (thinking_level or "").strip().upper()
        if not lvl or lvl in ("OFF", "NONE", "DEFAULT"):
            return None
        if lvl in ("MINIMAL", "LOW"):
            return "low"
        if lvl == "MEDIUM":
            return "medium"
        if lvl in ("HIGH", "MAX", "XHIGH"):
            return "high"
        return None

    @staticmethod
    def _is_tools_unsupported_400(status_code: int, body_text: str) -> bool:
        if status_code != 400:
            return False
        low = (body_text or "").lower()
        return any(tok in low for tok in ("tool", "function", "does not support", "unsupported"))

    async def _post_non_streaming(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
        timeout: float,
    ) -> Dict[str, Any]:
        resp = await client.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code in (429, 503):
            raise ProviderRateLimitError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {resp.status_code}: {resp.text[:400]}",
                request=resp.request,
                response=resp,
            )
        return resp.json()

    async def _post_streaming(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
        timeout: float,
        splitter: SentenceStreamSplitter,
        on_sentence: Optional[Callable[[str], Awaitable[None]]],
    ) -> Dict[str, Any]:
        """
        Streams SSE chunks from `/chat/completions`.
        Note: only feeds `SentenceStreamSplitter` if no tool_calls are active in this round,
        because tool-call rounds don't produce final user speech.
        """
        content_parts: List[str] = []
        tool_calls_by_idx: Dict[int, Dict[str, Any]] = {}
        finish_reason: Optional[str] = None
        usage_dict: Dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0}
        deadline = time.monotonic() + timeout

        async with client.stream("POST", url, headers=headers, json=payload, timeout=timeout) as resp:
            if resp.status_code in (429, 503):
                body = (await resp.aread()).decode("utf-8", errors="replace")
                raise ProviderRateLimitError(f"HTTP {resp.status_code}: {body[:300]}")
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="replace")
                raise httpx.HTTPStatusError(
                    f"HTTP {resp.status_code}: {body[:400]}",
                    request=resp.request,
                    response=resp,
                )

            async for raw_line in resp.aiter_lines():
                if time.monotonic() > deadline:
                    raise asyncio.TimeoutError("Streaming response exceeded timeout")
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if isinstance(chunk.get("usage"), dict):
                    u = chunk["usage"]
                    usage_dict["prompt_tokens"] = int(u.get("prompt_tokens") or usage_dict["prompt_tokens"])
                    usage_dict["completion_tokens"] = int(u.get("completion_tokens") or usage_dict["completion_tokens"])

                choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                if choice.get("finish_reason"):
                    finish_reason = choice["finish_reason"]
                delta = choice.get("delta") or {}

                # Accumulate tool_calls deltas
                for tc in delta.get("tool_calls") or []:
                    idx = int(tc.get("index", 0))
                    entry = tool_calls_by_idx.setdefault(
                        idx,
                        {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if tc.get("id"):
                        entry["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        entry["function"]["name"] += fn["name"]
                    if fn.get("arguments"):
                        entry["function"]["arguments"] += fn["arguments"]

                text_delta = delta.get("content") or ""
                if text_delta:
                    content_parts.append(text_delta)
                    if not tool_calls_by_idx and on_sentence is not None:
                        await splitter.feed(text_delta, on_sentence)

        tool_calls = [tool_calls_by_idx[k] for k in sorted(tool_calls_by_idx.keys())]
        if not tool_calls and on_sentence is not None:
            await splitter.flush(on_sentence)

        return {
            "content": "".join(content_parts),
            "tool_calls": tool_calls,
            "finish_reason": finish_reason,
            "usage": usage_dict,
        }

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
        if not self.base_url:
            raise ProviderConfigError(f"Base URL is not configured for provider '{self.name}'.")
        headers = self._build_headers()
        client = self._get_client()
        url = f"{self.base_url}/chat/completions"

        conv: List[Dict[str, Any]] = [{"role": "system", "content": system_instruction}]
        for m in messages:
            conv.append({"role": m.get("role", "user"), "content": m.get("content", "")})

        func_map = {fn.__name__: fn for fn in (tools or [])}
        openai_tools = to_openai_tools(tools) if tools else []
        use_tools = bool(openai_tools)
        total_in_tokens = 0
        total_out_tokens = 0
        splitter = SentenceStreamSplitter()
        deadline = time.monotonic() + timeout

        try:
            for round_idx in range(_MAX_TOOL_ROUNDS):
                remaining = max(1.0, deadline - time.monotonic())
                payload: Dict[str, Any] = {
                    "model": model,
                    "messages": conv,
                }
                is_reasoning = self.name == "openai" and self._is_reasoning_model(model)
                effort = self._resolve_reasoning_effort(thinking_level) if is_reasoning else None
                if effort is not None:
                    payload["reasoning_effort"] = effort
                if not is_reasoning:
                    payload["temperature"] = 0.7
                if use_tools and openai_tools:
                    payload["tools"] = openai_tools

                if on_sentence is not None:
                    payload["stream"] = True
                    if self.name == "openai":
                        payload["stream_options"] = {"include_usage": True}
                    try:
                        res = await self._post_streaming(
                            client, url, headers, payload, remaining, splitter, on_sentence
                        )
                    except httpx.HTTPStatusError as exc:
                        if round_idx == 0 and use_tools and self._is_tools_unsupported_400(
                            exc.response.status_code, str(exc)
                        ):
                            logger.warning(
                                f"[{self.name.upper()}] Model '{model}' rejected tool calling (HTTP 400); retrying without tools."
                            )
                            use_tools = False
                            splitter.reset()
                            payload.pop("tools", None)
                            res = await self._post_streaming(
                                client, url, headers, payload, remaining, splitter, on_sentence
                            )
                        else:
                            raise
                else:
                    payload["stream"] = False
                    try:
                        raw_json = await self._post_non_streaming(client, url, headers, payload, remaining)
                    except httpx.HTTPStatusError as exc:
                        if round_idx == 0 and use_tools and self._is_tools_unsupported_400(
                            exc.response.status_code, str(exc)
                        ):
                            logger.warning(
                                f"[{self.name.upper()}] Model '{model}' rejected tool calling (HTTP 400); retrying without tools."
                            )
                            use_tools = False
                            payload.pop("tools", None)
                            raw_json = await self._post_non_streaming(client, url, headers, payload, remaining)
                        else:
                            raise
                    choices = raw_json.get("choices") or []
                    msg = (choices[0].get("message") or {}) if choices else {}
                    u = raw_json.get("usage") or {}
                    res = {
                        "content": msg.get("content") or "",
                        "tool_calls": msg.get("tool_calls") or [],
                        "finish_reason": choices[0].get("finish_reason") if choices else None,
                        "usage": {
                            "prompt_tokens": int(u.get("prompt_tokens") or 0),
                            "completion_tokens": int(u.get("completion_tokens") or 0),
                        },
                    }

                total_in_tokens += res["usage"].get("prompt_tokens", 0)
                total_out_tokens += res["usage"].get("completion_tokens", 0)

                tool_calls = res.get("tool_calls") or []
                if tool_calls and use_tools:
                    # Reset splitter in case model emitted pre-tool filler text before calling a tool
                    splitter.reset()
                    conv.append({
                        "role": "assistant",
                        "content": res.get("content") or None,
                        "tool_calls": tool_calls,
                    })
                    for idx, tc in enumerate(tool_calls):
                        tc_id = tc.get("id") or f"call_{round_idx}_{idx}"
                        fn_info = tc.get("function") or {}
                        fn_name = fn_info.get("name", "")
                        fn_args = fn_info.get("arguments", "{}")
                        tool_output = await execute_tool_callable(func_map, fn_name, fn_args)
                        conv.append({
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": tool_output,
                        })
                    continue

                final_raw = (splitter.raw_output if on_sentence is not None else res.get("content", "")).strip()
                return ProviderResult(
                    raw_text=final_raw,
                    model_used=model,
                    usage=ProviderUsage(input_tokens=total_in_tokens, output_tokens=total_out_tokens),
                    emitted_any=splitter.emitted_any,
                )

            # Max tool rounds reached
            final_raw = splitter.raw_output.strip() or "REPLY: Troppe chiamate agli strumenti per completare la richiesta."
            return ProviderResult(
                raw_text=final_raw,
                model_used=model,
                usage=ProviderUsage(input_tokens=total_in_tokens, output_tokens=total_out_tokens),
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
            raise

    async def list_models(self) -> List[str]:
        """Queries `GET {base_url}/models` to discover available local/remote models."""
        if not self.base_url:
            return []
        client = self._get_client()
        headers = {}
        if self.api_key and not any(self.api_key.upper().startswith(p) for p in _PLACEHOLDER_PREFIXES):
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            resp = await client.get(f"{self.base_url}/models", headers=headers, timeout=3.0)
            if resp.status_code != 200:
                return []
            data = resp.json()
            items = data.get("data") if isinstance(data, dict) else None
            if not isinstance(items, list):
                return []
            ids = [str(m["id"]).strip() for m in items if isinstance(m, dict) and m.get("id")]
            return sorted(set(ids))
        except Exception as exc:
            logger.debug(f"[{self.name.upper()}] list_models failed on {self.base_url}: {exc}")
            return []

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
