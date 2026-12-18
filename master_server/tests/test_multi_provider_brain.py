import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

import httpx

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import brain_gemini
import commands
from brain import AXLBrain, build_system_prompt
from brain.config import load_brain_config, save_brain_config
from brain.prompt_loader import PromptLoader
from brain.providers import ClaudeProvider, OpenAICompatProvider
from brain.streaming import SentenceStreamSplitter
from brain.tool_schema import to_anthropic_tools, to_openai_tools


class TestPromptAndConfig(unittest.TestCase):
    def test_prompt_loader_and_modular_skills(self):
        loader = PromptLoader()
        self.assertIn("A-X-L", loader.persona)

        p_music = build_system_prompt(active_skills=["music"], offline_only=False)
        self.assertIn("SKILL [MUSIC / SPOTIFY / SONOS]", p_music)
        self.assertNotIn("SKILL [WEATHER & AIR QUALITY]", p_music)
        self.assertNotIn("OFFLINE-ONLY MODE ACTIVE", p_music)

        p_off = build_system_prompt(active_skills=["system"], offline_only=True)
        self.assertIn("SKILL [SYSTEM, TELEMETRY", p_off)
        self.assertIn("OFFLINE-ONLY MODE ACTIVE", p_off)

    def test_config_roundtrip_tempdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "brain_config.json"
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")

            cfg = load_brain_config(config_path=cfg_path, env_path=env_path)
            self.assertEqual(cfg["active_provider"], "gemini")
            self.assertTrue(cfg_path.is_file())

            cfg["active_provider"] = "local"
            cfg["offline_only"] = True
            self.assertTrue(save_brain_config(cfg, config_path=cfg_path))

            reloaded = load_brain_config(config_path=cfg_path, env_path=env_path)
            self.assertEqual(reloaded["active_provider"], "local")
            self.assertTrue(reloaded["offline_only"])


class TestToolSchemasAndStreaming(unittest.TestCase):
    def test_all_registered_tools_convert_to_openai_and_anthropic(self):
        openai_tools = to_openai_tools(commands.REGISTERED_TOOLS)
        anthropic_tools = to_anthropic_tools(commands.REGISTERED_TOOLS)

        self.assertEqual(len(openai_tools), len(commands.REGISTERED_TOOLS))
        self.assertEqual(len(anthropic_tools), len(commands.REGISTERED_TOOLS))

        for ot, at in zip(openai_tools, anthropic_tools):
            self.assertEqual(ot["type"], "function")
            fn = ot["function"]
            self.assertTrue(fn["name"])
            self.assertEqual(fn["parameters"]["type"], "object")
            self.assertIn("properties", fn["parameters"])
            self.assertIn("required", fn["parameters"])

            self.assertEqual(at["name"], fn["name"])
            self.assertEqual(at["input_schema"]["type"], "object")

    def test_sentence_stream_splitter(self):
        async def _run():
            splitter = SentenceStreamSplitter()
            emitted = []

            async def _on_sent(s: str):
                emitted.append(s)

            chunks = [
                "REPLY: *bark* Sono ",
                "le 18.30 e fa ",
                "3.5 gradi fuori! ",
                "Vuoi che metta musica?",
            ]
            for c in chunks:
                await splitter.feed(c, _on_sent)
            await splitter.flush(_on_sent)

            self.assertTrue(splitter.emitted_any)
            self.assertEqual(len(emitted), 2)
            self.assertIn("3.5 gradi fuori!", emitted[0])
            self.assertEqual(emitted[1], "Vuoi che metta musica?")
            self.assertEqual(
                SentenceStreamSplitter.extract_final_reply(splitter.raw_output),
                "*bark* Sono le 18.30 e fa 3.5 gradi fuori! Vuoi che metta musica?",
            )

        asyncio.run(_run())


class TestProvidersMockedHTTP(unittest.TestCase):
    def test_openai_local_tool_calling_and_streaming(self):
        call_count = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            if request.url.path.endswith("/models"):
                return httpx.Response(
                    200,
                    json={"data": [{"id": "qwen2.5:7b-instruct"}, {"id": "llama3.1:8b"}]},
                )

            call_count += 1
            body = json.loads(request.content.decode("utf-8"))
            if body.get("stream"):
                if call_count == 1:
                    sse = (
                        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"tc_1","function":{"name":"get_current_time","arguments":"{}"}}]},"finish_reason":null}]}\n\n'
                        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}\n\n'
                        "data: [DONE]\n\n"
                    )
                else:
                    sse = (
                        'data: {"choices":[{"delta":{"content":"REPLY: *pant* Ecco l\'ora esatta dal sistema. "},"finish_reason":null}]}\n\n'
                        'data: {"choices":[{"delta":{"content":"Tutto operativo!"},"finish_reason":"stop"}]}\n\n'
                        "data: [DONE]\n\n"
                    )
                return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "REPLY: *bark* Risposta non streaming."}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )

        async def _run():
            prov = OpenAICompatProvider(
                name="local",
                base_url="http://127.0.0.1:11434/v1",
                api_key="ollama",
                transport=httpx.MockTransport(handler),
            )
            models = await prov.list_models()
            self.assertEqual(models, ["llama3.1:8b", "qwen2.5:7b-instruct"])

            emitted = []

            async def _on_sent(s: str):
                emitted.append(s)

            res = await prov.generate(
                messages=[{"role": "user", "content": "Che ore sono?"}],
                system_instruction="You are A-X-L.",
                tools=[commands.get_current_time],
                model="qwen2.5:7b-instruct",
                timeout=10.0,
                on_sentence=_on_sent,
            )
            self.assertIn("Ecco l'ora esatta", res.raw_text)
            self.assertEqual(len(emitted), 2)
            await prov.aclose()

        asyncio.run(_run())

    def test_local_fallback_when_tools_unsupported(self):
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            body = json.loads(request.content.decode("utf-8"))
            if "tools" in body:
                return httpx.Response(400, json={"error": {"message": "model does not support tools"}})
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "REPLY: *bark* Funziono anche senza tools!"}, "finish_reason": "stop"}]},
            )

        async def _run():
            prov = OpenAICompatProvider(
                name="local",
                base_url="http://127.0.0.1:11434/v1",
                transport=httpx.MockTransport(handler),
            )
            res = await prov.generate(
                messages=[{"role": "user", "content": "Ciao"}],
                system_instruction="You are A-X-L.",
                tools=[commands.get_current_time],
                model="tiny-local",
                timeout=10.0,
            )
            self.assertEqual(attempts, 2)
            self.assertIn("senza tools", res.raw_text)
            await prov.aclose()

        asyncio.run(_run())

    def test_claude_tool_use_and_streaming(self):
        round_num = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal round_num
            round_num += 1
            if round_num == 1:
                sse = (
                    'data: {"type":"message_start","message":{"usage":{"input_tokens":12}}}\n\n'
                    'data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"tu_1","name":"get_current_time"}}\n\n'
                    'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{}"}}\n\n'
                    'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":8}}\n\n'
                )
            else:
                sse = (
                    'data: {"type":"message_start","message":{"usage":{"input_tokens":20}}}\n\n'
                    'data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n'
                    'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"REPLY: *bark* Orologio sincronizzato con successo! "}}\n\n'
                    'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Pronto ai comandi."}}\n\n'
                    'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":14}}\n\n'
                )
            return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

        async def _run():
            prov = ClaudeProvider(
                api_key="sk-ant-test",
                transport=httpx.MockTransport(handler),
            )
            emitted = []

            async def _on_sent(s: str):
                emitted.append(s)

            res = await prov.generate(
                messages=[{"role": "user", "content": "Che ore sono?"}],
                system_instruction="You are A-X-L.",
                tools=[commands.get_current_time],
                model="claude-haiku-4-5",
                timeout=10.0,
                on_sentence=_on_sent,
            )
            self.assertEqual(round_num, 2)
            self.assertEqual(len(emitted), 2)
            self.assertEqual(res.usage.input_tokens, 32)
            self.assertEqual(res.usage.output_tokens, 22)
            await prov.aclose()

        asyncio.run(_run())


class TestOrchestratorAndOfflineMode(unittest.TestCase):
    def test_backwards_compat_and_offline_filter(self):
        self.assertIs(brain_gemini.GeminiBrain, AXLBrain)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "brain_config.json"
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")

            brain = AXLBrain(config_path=cfg_path, env_path=env_path)
            brain.text_history.append({"role": "user", "content": "Ciao"})
            brain.text_history.append({"role": "assistant", "content": "REPLY: *bark* Ciao!"})

            brain.set_provider("local", persist=True)
            self.assertEqual(brain.active_provider, "local")
            self.assertEqual(len(brain.text_history), 2)

            brain.set_offline_only(True, persist=True)
            _, tools = brain.select_skills_and_tools("che tempo fa oggi e metti musica su spotify")
            names = {fn.__name__ for fn in tools}
            self.assertNotIn("web_search", names)
            self.assertNotIn("get_weather", names)
            self.assertNotIn("get_air_quality", names)
            self.assertNotIn("play_music", names)
            self.assertIn("get_current_time", names)

            commands.set_offline_only_mode(True)
            try:
                ws_msg = commands.web_search("ultime notizie")
                self.assertIn("AXL_OFFLINE_ONLY", ws_msg)
            finally:
                commands.set_offline_only_mode(False)

    def test_cross_provider_fallback_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "brain_config.json"
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")

            brain = AXLBrain(config_path=cfg_path, env_path=env_path)
            self.assertFalse(brain.cross_provider_fallback)

            async def _fail_gemini(**kwargs):
                from brain.providers import ProviderRateLimitError
                raise ProviderRateLimitError("429 quota exhausted")

            async def _ok_local(**kwargs):
                from brain.providers import ProviderResult, ProviderUsage
                return ProviderResult(
                    raw_text="REPLY: *bark* Risposta dal modello locale di riserva!",
                    model_used="qwen2.5:7b-instruct",
                    usage=ProviderUsage(input_tokens=10, output_tokens=8),
                )

            brain.providers["gemini"].generate = _fail_gemini
            brain.providers["local"].generate = _ok_local

            # With cross_provider_fallback=False (default), stays on gemini and returns error
            res_single = asyncio.run(brain.process_text_query("Ciao Axl"))
            self.assertEqual(res_single["status"], "error")
            self.assertEqual(res_single["provider_used"], "gemini")

            # Reset cooldowns and enable opt-in cross-provider fallback -> falls back to local
            brain._model_cooldowns.clear()
            brain.set_cross_provider_fallback(True, order=["local"], persist=True)
            res_fb = asyncio.run(brain.process_text_query("Ciao Axl"))
            self.assertEqual(res_fb["status"], "success")
            self.assertEqual(res_fb["provider_used"], "local")
            self.assertIn("riserva", res_fb["text_response"])


if __name__ == "__main__":
    unittest.main()
