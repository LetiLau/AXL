"""
Shared sentence-by-sentence streaming splitter for A-X-L Brain providers.
Preserves the exact REPLY: extraction and sentence boundary detection used
by main.py's speak_sentence_queue for low-latency TTS synthesis.
"""

import re
from typing import Awaitable, Callable, List, Optional


class SentenceStreamSplitter:
    """
    Incrementally parses streamed LLM text deltas, strips the leading 'REPLY:' tag,
    and invokes `on_sentence` as soon as each complete sentence (>= 16 chars) is ready.
    """

    def __init__(self):
        self.raw_chunks: List[str] = []
        self.reply_buf: str = ""
        self.reply_started: bool = False
        self.emitted_any: bool = False

    def reset(self) -> None:
        self.raw_chunks.clear()
        self.reply_buf = ""
        self.reply_started = False
        self.emitted_any = False

    @property
    def raw_output(self) -> str:
        return "".join(self.raw_chunks)

    async def feed(
        self,
        delta: str,
        on_sentence: Optional[Callable[[str], Awaitable[None]]],
    ) -> None:
        """Consumes a text delta and emits any newly completed sentences."""
        if not delta:
            return
        self.raw_chunks.append(delta)
        if on_sentence is None:
            return

        joined = "".join(self.raw_chunks)
        if not self.reply_started:
            r_match = re.search(r"REPLY:\s*", joined, re.IGNORECASE)
            if r_match:
                self.reply_started = True
                self.reply_buf = joined[r_match.end():]
            elif len(joined) > 48 and not re.match(r"^\s*TRANSCRIPT:", joined, re.IGNORECASE):
                self.reply_started = True
                self.reply_buf = joined
        else:
            self.reply_buf += delta

        if self.reply_started:
            while True:
                m = re.search(r"(?<!\d)[.!?]+(?:\s+|$)", self.reply_buf)
                if not m or m.end() < 16:
                    break
                sentence = self.reply_buf[:m.end()].strip()
                self.reply_buf = self.reply_buf[m.end():]
                if sentence:
                    self.emitted_any = True
                    await on_sentence(sentence)

    async def flush(
        self,
        on_sentence: Optional[Callable[[str], Awaitable[None]]],
    ) -> None:
        """Emits any trailing sentence fragment when the stream completes."""
        if on_sentence is None:
            return
        raw_out = self.raw_output.strip()
        if not self.reply_started:
            cleaned_tail = re.sub(r"^TRANSCRIPT:\s*.*?\n", "", raw_out, flags=re.IGNORECASE).strip()
            cleaned_tail = re.sub(r"^REPLY:\s*", "", cleaned_tail, flags=re.IGNORECASE).strip()
            self.reply_buf = cleaned_tail
        tail = self.reply_buf.strip()
        if tail:
            self.emitted_any = True
            await on_sentence(tail)
            self.reply_buf = ""

    @staticmethod
    def extract_final_reply(raw_output: str) -> str:
        """Extracts the clean final spoken reply from raw LLM output."""
        raw = (raw_output or "").strip()
        if not raw:
            return ""
        r_match = re.search(r"REPLY:\s*(.*)", raw, re.IGNORECASE | re.DOTALL)
        if r_match:
            return r_match.group(1).strip()
        cleaned = re.sub(r"^TRANSCRIPT:\s*.*?\n", "", raw, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^REPLY:\s*", "", cleaned, flags=re.IGNORECASE).strip()
        return cleaned
