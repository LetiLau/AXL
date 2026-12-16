# --- Work in progress ---
# A-X-L — Adaptive eXecution Logistic

## General Info
**A-X-L** is the acronym for **A**daptive e**X**ecution **L**ogistic. A sort of tribute to A.X.L. movie from Global Road Entertainment. 
It's a hybrid AI personal assistant.
It has the personality of a loyal, high-tech robotic dog, combined with the sarcastic efficiency of *Tony Stark*'s systems.

As a proud Italian student I decided to make A-X-L bilingual so it speaks both 🇮🇹Italian and 🇬🇧English.


#### Meaning of the acronym
- *Adaptive:* Chooses whether to process locally or in the cloud.
- *eXecution:* Executes practical commands (OS automation, local scripts).
- *Logistics:* Manages the ecosystem, PC resources, and local home automation.

And also
- *Distrust:* Reacts to strangers via local voice recognition (Speaker Verification).


#### AI engine general info
A-X-L is now designed to use Gemini API to answer more difficult questions.
Support for others AI (such Claude, GPT and local models) is under development

---

## Key Features

- **Edge Audio Pipeline:** Silero VAD v5 → openWakeWord (`"AXL"` / `ÀK-səl`) → CAM++ Speaker ID → pluggable STT (Groq Cloud Whisper, local `faster-whisper`, or Gemini).
- **Two-Tiered Cognitive Brain:** Sub-5 ms Local Fast-Path + Gemini Automatic Function Calling with dynamic model escalation (`gemini-3.5-flash-lite` → `gemini-4-hydrogen`).
- **Hybrid Neural TTS & Canine SFX:** Microsoft Edge Neural TTS (**Diego** for both IT & EN to preserve a single consistent voice identity) with lazy-loaded, auto-evicted offline fallbacks (**Pocket TTS `giovanni`** for IT, **Piper ONNX `Bryce`** for EN) and in-line canine SFX (`*Bark*`, `*Growl*`, `*Pant*`).
- **Cybernetic Visor Web UI (`/ui`):** Real-time HUD with AMOLED burn-in protection, multi-GPU hardware telemetry, One UI-inspired Spotify/Sonos player, and one-way security controls.
- **Android Kiosk Thin Client (`android_kiosk/`):** Pure Kotlin companion app streaming 16 kHz PCM audio and bridging native Android Intents (`AlarmClock`, `CalendarContract`, Spotify).
- **Workstation Slave Daemon (`slave_node/`):** Lightweight `FastAPI` + `psutil` daemon for remote telemetry and OS automation.

---

## Architecture Overview

```mermaid
flowchart LR
    Kiosk["Android Kiosk / Mic Client"] <-->|"16kHz PCM + JSON"| Master["Master Server (FastAPI + ONNX)"]
    Master <-->|"REST Telemetry & /execute"| Slave["Slave Node (:8001)"]
    Master <-->|"Reasoning & Search"| Gemini["Gemini API"]
    Master <-->|"Web API / SSDP UPnP"| Music["Spotify & Sonos"]
```

- **Master Server (`master_server/`):** Runs on any Linux/Windows PC (reference hardware: Lenovo ThinkPad i5-4300U, 8 GB RAM, Debian 12 LTS).
- **Slave Nodes (`slave_node/`):** Optional daemons on remote workstations (or co-located on `127.0.0.1` in Standalone Mode).
- **Android Kiosk (`android_kiosk/`):** Pure Kotlin thin client (API 26+) with graceful offline fallback and multi-master failover.

---

## Quick Start

### Option A — Guided Setup & Config Manager *(Planned — Recommended)*
A unified setup manager (backed by `uv` + a pinned `.python-version`, so you don't need to install Python manually) that you can **reopen at any time** to switch backends (STT, TTS, Brain) and optionally remove unused packages/models:
- **Terminal Wizard (`rclone config`-style TUI):** Built for headless servers, ThinkPads without GNOME, and SSH sessions — offers both quick presets and step-by-step custom configuration.
- **Optional Local GUI:** Shares the exact same configuration engine for desktop users, prompting interactively for required and optional API keys.

### Option B — Custom / Manual CLI Installation
Use the commands below if you prefer full manual control over `.venv`, dependencies, and `.env`:

```bash
# 1. Install system audio library (Fedora / Debian)
sudo dnf install -y portaudio
# sudo apt install -y libportaudio2 portaudio19-dev

# 2. Set up Master Server environment
cd master_server
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure environment & download ONNX models
cp .env.example .env   # Fill in your API keys (see API Keys Quick Guide below)
python dowload_models.py

# 4. Start Master Server & open the Visor UI
python src/main.py
```

Open **`http://127.0.0.1:8000/ui`** in a browser (or connect the Android Kiosk). To test audio from your PC without Android, run `python tools/test_mic_client.py`.

### API Keys Quick Guide
Whether you use the guided setup or manual `.env` configuration, here are the API keys A-X-L uses (see **[Setup & Configuration — API Keys Guide](docs/setup.md#api-keys-quick-guide)** for step-by-step instructions):

| Service | Status | Purpose | Where to Get It |
|---|---|---|---|
| **LLM Brain** (`GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / Local) | **Required (1 provider)** | Core cognitive brain & reasoning. Supports **Google Gemini** (default), **OpenAI**, **Claude**, or a **100% local LLM** (Ollama / LM Studio / `llama.cpp` / vLLM — no API key needed). | [Google AI Studio](https://aistudio.google.com/apikey) • [OpenAI](https://platform.openai.com/api-keys) • [Anthropic](https://console.anthropic.com/) |
| **Groq API** (`GROQ_API_KEY`) | **Recommended (Optional)** | Fast cloud Whisper STT (`whisper-large-v3-turbo`, 0 local RAM). Can be skipped by switching `AXL_STT_BACKEND` to `local` or `gemini`. | [GroqCloud Console](https://console.groq.com/keys) |
| **Spotify Web API** (`SPOTIFY_CLIENT_ID` / `SECRET`) | **Optional** | Spotify Connect & Sonos multi-room music control (requires Spotify Premium). | [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) |
| **Google Calendar & Tasks API** | **Planned / Optional** | Direct cloud calendar/task sync from Master Server *(currently synced via Android Kiosk `CalendarContract`)*. | [Google Cloud Console](https://console.cloud.google.com/apis/library) |
| **Google Drive API** | **Planned / Optional** | Cloud storage & backup integration. | [Google Cloud Console](https://console.cloud.google.com/apis/library) |
| **YouTube Music** | **Planned / Future** | Potential future music provider alongside/instead of Spotify. | *TBD* |

---

## Documentation

| Guide | Contents |
|---|---|
| **[Architecture](docs/architecture.md)** | Master–Slave topology, audio/cognitive pipeline, Android Kiosk, Travel Mode, tech stack. |
| **[Setup & Configuration](docs/setup.md)** | Full installation, `.env` variables, Spotify OAuth, Slave & Kiosk setup, headless ThinkPad tuning. |
| **[Voice Commands & Tools](docs/voice-commands.md)** | Wake-word, Local Fast-Path, Gemini AFC tools, model escalation, canine SFX. |
| **[Cybernetic Visor UI](docs/visor-ui.md)** | HUD states, AMOLED protection, telemetry cards, music widget, tactical controls. |
| **[Terminal Admin Commands](docs/terminal-commands.md)** | Interactive REPL console commands (`/speak`, `/ask`, `/spotify`, `/brain`, `/quota`, ...). |
| **[Security & Voice Enrollment](docs/biometrics.md)** | `friendly` / `restrict` / `paranoid` modes, online/offline enrollment, threshold calibration. |
| **[Remote & Cloud Deployment](docs/remote-deployment.md)** | Hosting Master on a Cloud VM (Oracle ARM) safely via Tailscale/WireGuard VPN. |
| **[Rust Audio Core](master_server/axl_audio_core/README.md)** | Optional PyO3 native Rust extension for `RingBuffer` and DSP utilities. |
| **[Dev Notes](docs/dev-notes/)** | Personal development logs and phase checklists (`ToDo.md`). |

---

## Disclaimer

This is a personal, non-commercial educational and tribute project built for fun. It is not affiliated with, endorsed by, or connected to Global Road Entertainment (*A.X.L.*), Marvel/Disney (*Tony Stark*), Spotify, Sonos, Samsung, or Microsoft. Third-party integrations such as `edge-tts` are optional and subject to their respective service terms; A-X-L includes 100% local offline TTS fallbacks (Pocket TTS and Piper ONNX).

*(See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for model, library, and SFX attributions, and [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines. A formal `LICENSE` file will be finalized in an upcoming update.)*
