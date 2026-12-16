# A-X-L System Architecture

A-X-L (**A**daptive e**X**ecution **L**ogistic) is built on a decoupled, event-driven Master-Slave architecture designed to run real-time edge audio inference on modest x86_64 hardware (reference target: Lenovo ThinkPad i5-4300U, 8 GB DDR3 RAM, Debian 12 LTS) while delegating high-level reasoning to the Gemini API and native device actions to lightweight peripherals.

---

## 1. High-Level Topology

```mermaid
flowchart LR
    subgraph Peripherals["I/O Peripherals"]
        A33["Android Kiosk (Galaxy A33)<br/>AudioRecord / AudioTrack / WebView"]
        Mic["PC Test Client<br/>tools/test_mic_client.py"]
    end

    subgraph Master["Master Server (master_server/)"]
        WS["FastAPI + Uvicorn<br/>/ws/audio & /ws/ui"]
        VAD["Silero VAD v5<br/>+ RingBuffer"]
        KWS["openWakeWord<br/>(axl.onnx)"]
        SPK["CAM++ Speaker ID<br/>(sherpa-onnx)"]
        STT["STT Engine<br/>Groq / faster-whisper / Gemini"]
        FP["Local Fast-Path<br/>(&lt; 5 ms)"]
        LLM["Multi-Provider Brain<br/>Gemini / Claude / GPT / Local"]
        TTS["Hybrid TTS + SFX<br/>Edge-TTS / Pocket / Piper"]
    end

    subgraph Slaves["Execution Nodes"]
        Slave["Workstation Slave Daemon<br/>slave_node/slave_daemon.py (:8001)"]
        Sonos["Spotify Connect &<br/>Sonos LAN (SSDP/UPnP)"]
    end

    A33 <-->|"16kHz 16-bit PCM + JSON"| WS
    Mic <-->|"16kHz 16-bit PCM"| WS
    WS --> VAD --> KWS --> SPK --> STT
    STT --> FP
    STT --> LLM
    FP --> TTS
    LLM --> TTS
    TTS -->|"PCM Audio + UI State"| WS
    LLM -->|"REST /execute & /telemetry"| Slave
    LLM -->|"Web API / UPnP"| Sonos
    FP -->|"INTENT frames"| WS
```

### Core Components
1. **Master Server (`master_server/`):** Asynchronous Python (`FastAPI`, `asyncio`, `uvicorn`) acting as the system's brain. Control plane logic runs in Python, while DSP and tensor inference run in native C++ SIMD (AVX2/FMA) via **ONNX Runtime** and **sherpa-onnx** (with an optional Rust native extension [`axl_audio_core`](../master_server/axl_audio_core/README.md) for `RingBuffer` and WAV/DSP utilities).
2. **Workstation Slave Daemon (`slave_node/slave_daemon.py`):** Lightweight `FastAPI` + `psutil` daemon running on port `8001` on Fedora or Windows workstations. Exposes live hardware telemetry (CPU, RAM, storage, thermals, multi-GPU, battery) and executes remote OS automation (`/execute`) such as `lock_screen`, `sleep`, `mute`, and application launches.
3. **Standalone Co-Location Mode:** Master and Slave can run on the same laptop simultaneously, communicating over loopback (`127.0.0.1`). The Master treats `127.0.0.1` like any other network node, keeping the codebase agnostic to deployment topology.

---

## 2. Control Plane vs. Data Plane Design

Instead of writing custom C++ for the entire server (which adds development overhead) or importing heavy frameworks like full PyTorch/TensorFlow (which exceed RAM budgets on older hardware), A-X-L splits responsibilities:

- **Control Plane (Python `asyncio`):** State machine, WebSocket routing, JSON payload dispatching, Fast-Path regex/intent routing, and Gemini API orchestration. Interpreter overhead is negligible (microseconds).
- **Data Plane (C++ / ONNX Runtime / Optional Rust):** All continuous tensor inference (VAD, wake-word, speaker embeddings, local STT/TTS) runs in precompiled C++ SIMD backends with zero Python GIL bottleneck.

| Stage | Engine / Library | Why It Was Chosen |
|---|---|---|
| **VAD** | `silero_vad.onnx` (ONNX Runtime) | ~2 MB model, &lt;1% CPU on Haswell, processes 30 ms chunks in sub-millisecond time. |
| **Wake-Word** | `openWakeWord` (`axl.onnx`, ONNX) | Built-in Mel/feature extraction, runs only when VAD detects speech. |
| **Speaker ID** | `sherpa-onnx` + CAM++ (`speaker_id.onnx`) | Pure C++ core, extracts L2-normalized embeddings and computes Cosine Similarity in &lt;15 ms. |
| **STT** | Groq Whisper / `faster-whisper` (CTranslate2 INT8) | Zero local RAM with Groq Cloud (`whisper-large-v3-turbo`), or ~400–500 ms CPU inference offline. |
| **Cognitive Brain** | `brain/` (`google-genai` + `httpx`) | Multi-provider orchestrator supporting **Gemini**, **OpenAI GPT**, **Anthropic Claude**, and **Local LLMs** (Ollama, LM Studio, llama.cpp, vLLM) with modular `.md` prompts and sentence streaming (`on_sentence`). |
| **TTS** | `edge-tts` + `pocket-tts` + `piper-tts` | Studio-grade neural voices online with lazy-loaded, auto-evicted offline fallbacks. |

---

## 3. Audio & Cognitive Pipeline

### 3.1 Wake-Word & Command Capture (`audio_pipeline.py`)
Audio arrives as raw 16 kHz, 16-bit mono PCM and passes through a state accumulator with time hysteresis:
1. **`IDLE`:** Silero VAD inspects frames and discards silence. `openWakeWord` does **not** run inference, preserving CPU cycles.
2. **`SPEECH_START`:** Speech start is marked in `RingBuffer` with a **~300 ms pre-roll** to prevent clipping initial consonants. Audio begins flowing to `openWakeWord`.
3. **`COLLECTING_COMMAND`:** Once *"AXL"* (`ÀK-səl`) is detected above `AXL_WAKEWORD_THRESHOLD`, the pipeline collects the full utterance while the user continues speaking.
4. **`SPEECH_END` (Hangover):** After **600–700 ms** of continuous silence (preventing premature cutoffs during natural pauses), the full PCM block (from pre-roll to hangover end) is extracted for Speaker Verification and STT.

### 3.2 Biometric Verification (`speaker_verifier.py`)
The extracted audio is passed to `speaker_id.onnx` (CAM++). L2-normalized embeddings are compared against enrolled `.npy` centroids in `master_server/models/profiles/` using Cosine Similarity, enforcing `friendly`, `restrict`, or `paranoid` access rules. See [Security & Voice Enrollment](biometrics.md) for details.

### 3.3 Pluggable Speech-to-Text (`stt_engine.py`)
Configured via `AXL_STT_BACKEND`:
- **`groq` (default):** Uses Groq Cloud (`whisper-large-v3-turbo`) over HTTP — zero local Whisper RAM usage and fast turnaround.
- **`local`:** Uses `faster-whisper` (CTranslate2 INT8 AVX2) on CPU. Supports `AXL_STT_LANGUAGE=auto` constrained strictly to `it` or `en` via `detect_language` probability filtering so short words (*"stop"*, *"timer"*) are not misclassified into other languages.
- **`gemini`:** Bypasses standalone STT and sends normalized audio directly to Gemini.
- **`auto`:** Tries Groq (if `GROQ_API_KEY` is set) → local `faster-whisper` → Gemini multimodal.

### 3.4 Two-Tiered Cognitive Routing (`commands.py` & `brain/`)
1. **Tier 1 — Local Fast-Path (`< 5 ms`):** Deterministic intents (timers, alarms, clock/date, mute, security mode, telemetry HUD toggle, common music controls) are intercepted in Python without calling any LLM.
2. **Tier 2 — Multi-Provider Brain (`brain/`):** Complex queries are sent as **pre-transcribed text** with modular Markdown prompts (`brain/prompts/*.md` + `skills/*.md`) so only relevant skill instructions and tool schemas are sent per turn.
   - **Supported Providers:** `gemini` (default, `google-genai`), `openai` (ChatGPT API), `claude` (Anthropic `/v1/messages`), and `local` (any OpenAI-compatible server such as Ollama, LM Studio, `llama.cpp`, or vLLM — either on `127.0.0.1` or on a Slave PC over LAN).
   - **Sentence Streaming (`on_sentence`):** All providers stream output sentence-by-sentence directly into the TTS queue so A-X-L starts speaking before full generation completes.
   - **Dynamic Escalation & Local Single-Model Default:** Cloud providers escalate coding, math/exam reasoning, or explicit escalation phrases (*"usa hydrogen"*, *"ragiona bene"*) from `fast_model` to `smart_model`. Local mode defaults to a single model to avoid RAM/VRAM swap, with an optional `smart_model` for high-VRAM hardware.
   - **Offline-Only Mode (`AXL_OFFLINE_ONLY`):** Optional strict air-gapped flag disabling internet-only tools (`web_search`, `get_weather`, `get_air_quality`, cloud Spotify) while keeping local tools (clock, timers, alarms, local `tasks.json`/`calendar.json`, telemetry, security, mute, Slave commands, local Sonos UPnP) active.

### 3.5 Hybrid Neural TTS & Canine SFX (`tts_engine.py`)
- **Online Primary (Italian & English):** Microsoft Edge Neural TTS (**Diego**, `it-IT-DiegoNeural` at `+10%` rate) synthesizes **both Italian and English** with real-time sentence-by-sentence streaming to preserve a single consistent voice identity.
- **Lazy Offline Fallback & Auto-Eviction:** Neither Italian **Pocket TTS (`giovanni`)** nor English Piper is loaded into RAM at startup. On an Edge-TTS failure, `PiperTTSEngine` waits `AXL_OFFLINE_LOAD_GRACE_SEC` (default `3.0`s) and retries Edge-TTS once before loading offline weights. While offline models are resident, `_server_heartbeat_loop()` in `main.py` checks TCP reachability (`1.1.1.1:443`) every `20`s; once internet is restored and models sit idle for `AXL_OFFLINE_UNLOAD_SEC` (default `120.0`s) — or after 3 consecutive successful Diego syntheses — weights are unloaded and `gc.collect()` reclaims RAM.
- **In-Line Canine SFX Sequencing:** Canonical tags (`*Bark*`, `*Growl*`, `*Pant*`) are stripped from spoken text and interleaved with 16 kHz PCM samples (`bark.wav`, `growl.wav`, `pant.wav`) cached in RAM with 100 ms silence gaps. Multi-segment replies are synthesized concurrently via `asyncio.gather`.
- **Playback Sync & Echo Inhibition:** The server keeps `SPEAKING` active for the exact physical playback duration and suppresses mic input to prevent acoustic echo loops.

---

## 4. Thin Client & Fault Tolerance (`android_kiosk/`)

The Samsung Galaxy A33 5G runs a pure Kotlin application (Zero NDK/JNI overhead) acting strictly as an I/O peripheral:
- **`MainActivity.kt`:** Immersive sticky fullscreen WebView hosting `/ui` with AMOLED burn-in protection and `window.AXLKiosk` `JavascriptInterface` (reload, IP config, clean exit).
- **`AudioStreamService.kt`:** Persistent Foreground Service streaming bidirectional 16 kHz 16-bit mono PCM via `AudioRecord` / `AudioTrack` and `OkHttp` WebSockets (`/ws/audio`), plus a control link (`/ws/ui?client=kiosk_service`) for native Intents and `ACTION_STOP` hardware mic release.
- **`IntentExecutor.kt`:** Bridges WebSocket `INTENT` frames to native Android actions (Media/Volume, Spotify URI launch, `AlarmClock` timers/alarms, `CalendarContract` events).
- **`KioskTelemetry.kt`:** Streams battery level, charging state, temperature (°C), RAM usage, Wi-Fi RSSI, and audio output route.
- **Graceful Offline & Multi-Master Failover:** If the Master disconnects, the UI drops cleanly into a monochrome offline overlay instead of showing `ERR_CONNECTION_REFUSED`. The client keeps the last $N$ volatile conversation turns in memory and hands them over during handshake if another workstation takes over as Master.

---

## 5. Network Topology & Travel Mode

- **Home LAN:** All nodes communicate over local Wi-Fi using static IPs or mDNS (`ws://<master-ip>:8000`).
- **Hotel / Public Wi-Fi Bottleneck:** Public networks enforce **L2 Client Isolation (AP Isolation)** and captive portals, blocking direct peer-to-peer WebSockets.
- **Travel Mode Solution:** Create a private portable LAN using a personal smartphone's **Wi-Fi Hotspot** (separate from the Kiosk device). The hotspot acts as a DHCP gateway (`192.168.43.0/24`): both the laptop (Master + Local Slave in Standalone Mode) and the Android Kiosk connect to it with zero AP-isolation, sub-millisecond local latency, and cellular passthrough for Gemini API calls.
