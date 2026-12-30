"""
Anthropic Claude HTTP provider for A-X-L Cognitive Brain.
Uses `httpx.AsyncClient` against `/v1/messages` with native tool_use loops
and SSE sentence streaming (`on_sentence`).
"""

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from brain.streaming import SentenceStreamSplitter
from brain.tool_schema import execute_tool_callable, to_anthropic_tools

from .base import (
    BaseLLMProvider,
    ProviderConfigError,
    ProviderPartialStreamError,
    ProviderRateLimitError,
    ProviderResult,
    ProviderUsage,
)

logger = logging.getLogger("AXL-Brain-Claude")

_MAX_TOOL_ROUNDS = 5
_ANTHROPIC_VERSION = "2023-06-01"
_PLACEHOLDER_PREFIXES = ("INSERISCI", "YOUR_", "INSERT_", "REPLACE_", "CHANGEME")


class ClaudeProvider(BaseLLMProvider):
    """Anthropic Claude API provider."""

    name = "claude"
    supports_audio_stt = False

    def __init__(
        self,
        base_url: str = "https://api.anthropic.com/v1",
        api_key: str = "",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.base_url = (base_url or "https://api.anthropic.com/v1").strip().rstrip("/")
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

    @staticmethod
    def _is_adaptive_thinking_model(model: str) -> bool:
        m = (model or "").strip().lower()
        return any(
            tok in m
            for tok in ("claude-sonnet-5", "claude-opus-5", "claude-haiku-5", "claude-5")
        )

    @staticmethod
    def _supports_extended_thinking(model: str) -> bool:
        m = (model or "").strip().lower()
        return any(
            tok in m
            for tok in ("claude-sonnet-4", "claude-opus-4", "claude-haiku-4", "claude-4")
        )

    @staticmethod
    def _resolve_adaptive_effort(thinking_level: Optional[str]) -> Optional[str]:
        lvl = (thinking_level or "").strip().upper()
        if not lvl or lvl in ("OFF", "NONE", "DEFAULT"):
            return None
        if lvl in ("MINIMAL", "LOW"):
            return "low"
        if lvl == "MEDIUM":
            return "medium"
        if lvl == "HIGH":
            return "high"
        if lvl in ("XHIGH", "MAX"):
            return "max"
        return None

    @staticmethod
    def _resolve_thinking_budget(thinking_level: Optional[str]) -> Optional[int]:
        lvl = (thinking_level or "").strip().upper()
        if not lvl or lvl in ("OFF", "NONE", "DEFAULT"):
            return None
        if lvl in ("MINIMAL", "LOW"):
            return 1024
        if lvl == "MEDIUM":
            return 2048
        if lvl in ("HIGH", "MAX", "XHIGH"):
            return 4096
        return None

    def _build_headers(self) -> Dict[str, str]:
        if not self.api_key or any(self.api_key.upper().startswith(p) for p in _PLACEHOLDER_PREFIXES):
            raise ProviderConfigError("ANTHROPIC_API_KEY is not configured in master_server/.env.")
        return {
            "x-api-key": self.api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    async def _post_non_streaming(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
        timeout: float,
    ) -> Dict[str, Any]:
        resp = await client.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code in (429, 503, 529):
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
        blocks: Dict[int, Dict[str, Any]] = {}
        stop_reason: Optional[str] = None
        in_tokens = 0
        out_tokens = 0
        deadline = time.monotonic() + timeout

        async with client.stream("POST", url, headers=headers, json=payload, timeout=timeout) as resp:
            if resp.status_code in (429, 503, 529):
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
                if not data_str:
                    continue
                try:
                    ev = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                ev_type = ev.get("type", "")
                if ev_type == "message_start":
                    msg_u = (ev.get("message") or {}).get("usage") or {}
                    in_tokens += int(msg_u.get("input_tokens") or 0)
                elif ev_type == "content_block_start":
                    idx = int(ev.get("index", 0))
                    cb = ev.get("content_block") or {}
                    if cb.get("type") == "tool_use":
                        blocks[idx] = {
                            "type": "tool_use",
                            "id": cb.get("id", ""),
                            "name": cb.get("name", ""),
                            "_input_json": "",
                        }
                    elif cb.get("type") in ("thinking", "redacted_thinking"):
                        blocks[idx] = {"type": cb.get("type"), "thinking": cb.get("thinking", "")}
                    else:
                        blocks[idx] = {"type": "text", "text": cb.get("text", "")}
                elif ev_type == "content_block_delta":
                    idx = int(ev.get("index", 0))
                    delta = ev.get("delta") or {}
                    d_type = delta.get("type", "")
                    if d_type == "text_delta":
                        txt = delta.get("text", "")
                        if idx in blocks and blocks[idx].get("type") == "text":
                            blocks[idx]["text"] += txt
                        if txt and on_sentence is not None and not any(
                            b.get("type") == "tool_use" for b in blocks.values()
                        ):
                            await splitter.feed(txt, on_sentence)
                    elif d_type == "input_json_delta":
                        if idx in blocks and blocks[idx].get("type") == "tool_use":
                            blocks[idx]["_input_json"] += delta.get("partial_json", "")
                elif ev_type == "message_delta":
                    d = ev.get("delta") or {}
                    if d.get("stop_reason"):
                        stop_reason = d["stop_reason"]
                    u = ev.get("usage") or {}
                    out_tokens += int(u.get("output_tokens") or 0)

        content_blocks: List[Dict[str, Any]] = []
        has_tool_use = False
        for idx in sorted(blocks.keys()):
            b = blocks[idx]
            if b.get("type") == "tool_use":
                has_tool_use = True
                raw_json_str = b.pop("_input_json", "").strip()
                try:
                    b["input"] = json.loads(raw_json_str) if raw_json_str else {}
                except json.JSONDecodeError:
                    b["input"] = {}
            content_blocks.append(b)

        if not has_tool_use and on_sentence is not None:
            await splitter.flush(on_sentence)

        return {
            "content": content_blocks,
            "stop_reason": stop_reason,
            "usage": {"input_tokens": in_tokens, "output_tokens": out_tokens},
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
        headers = self._build_headers()
        client = self._get_client()
        url = f"{self.base_url}/messages"

        conv: List[Dict[str, Any]] = [
            {"role": m.get("role", "user"), "content": m.get("content", "")}
            for m in messages
        ]
        func_map = {fn.__name__: fn for fn in (tools or [])}
        anthropic_tools = to_anthropic_tools(tools) if tools else []

        total_in = 0
        total_out = 0
        splitter = SentenceStreamSplitter()
        deadline = time.monotonic() + timeout

        try:
            for _round in range(_MAX_TOOL_ROUNDS):
                remaining = max(1.0, deadline - time.monotonic())
                is_adaptive = self._is_adaptive_thinking_model(model)
                effort = self._resolve_adaptive_effort(thinking_level) if is_adaptive else None
                thinking_budget = (
                    self._resolve_thinking_budget(thinking_level)
                    if (not is_adaptive and self._supports_extended_thinking(model))
                    else None
                )
                payload: Dict[str, Any] = {
                    "model": model,
                    "system": system_instruction,
                    "messages": conv,
                    "max_tokens": (thinking_budget + 1024) if thinking_budget is not None else (2048 if is_adaptive else 1024),
                }
                if is_adaptive:
                    if effort is not None:
                        payload["output_config"] = {"effort": effort}
                elif thinking_budget is not None:
                    payload["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}
                else:
                    payload["temperature"] = 0.7
                if anthropic_tools:
                    payload["tools"] = anthropic_tools

                if on_sentence is not None:
                    payload["stream"] = True
                    res = await self._post_streaming(
                        client, url, headers, payload, remaining, splitter, on_sentence
                    )
                else:
                    payload["stream"] = False
                    res = await self._post_non_streaming(client, url, headers, payload, remaining)

                u = res.get("usage") or {}
                total_in += int(u.get("input_tokens") or 0)
                total_out += int(u.get("output_tokens") or 0)

                content_blocks = res.get("content") or []
                tool_uses = [b for b in content_blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
                if tool_uses or res.get("stop_reason") == "tool_use":
                    splitter.reset()
                    conv.append({"role": "assistant", "content": content_blocks})
                    tool_results: List[Dict[str, Any]] = []
                    for tu in tool_uses:
                        out_str = await execute_tool_callable(
                            func_map,
                            tu.get("name", ""),
                            tu.get("input", {}),
                        )
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tu.get("id", ""),
                            "content": out_str,
                        })
                    conv.append({"role": "user", "content": tool_results})
                    continue

                text_parts = [
                    b.get("text", "")
                    for b in content_blocks
                    if isinstance(b, dict) and b.get("type") == "text"
                ]
                final_raw = (splitter.raw_output if on_sentence is not None else "".join(text_parts)).strip()
                return ProviderResult(
                    raw_text=final_raw,
                    model_used=model,
                    usage=ProviderUsage(input_tokens=total_in, output_tokens=total_out),
                    emitted_any=splitter.emitted_any,
                )

            final_raw = splitter.raw_output.strip() or "REPLY: Troppe chiamate agli strumenti per completare la richiesta."
            return ProviderResult(
                raw_text=final_raw,
                model_used=model,
                usage=ProviderUsage(input_tokens=total_in, output_tokens=total_out),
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

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
