# Setup & Installation Guide

This guide covers setting up the **Master Server**, **Slave Node**, **Android Kiosk**, and optional **Headless ThinkPad** optimizations.

> [!TIP]
> **Planned — Unified A-X-L Setup & Dependency Manager (`rclone`-style Terminal Wizard + Optional GUI + `uv` Installer):**
> A unified configuration manager (backed by `uv` and a pinned `.python-version`) is planned so you can install A-X-L without manually installing Python **and reopen it at any time** to switch backends (`Groq + Gemini + Edge-TTS` ↔ `faster-whisper + Piper/Kokoro` ↔ local LLM):
> - **Guided Terminal Wizard (`rclone config`-style TUI):** Built for headless servers, ThinkPads without GNOME, and SSH sessions — offers quick presets as well as step-by-step custom module selection without losing any granularity.
> - **Optional Local GUI / Web Config:** Shares the exact same configuration engine for desktop users.
> - **Smart Dependency & Model Cleanup:** Automatically installs needed packages/weights and **prompts before removing unused dependencies or ONNX/GGUF files** to save disk and RAM.
> - **Manual CLI / `.env` Always Supported:** Full manual control via the commands below remains available at all times.

---

## 1. System Prerequisites

- **Python:** 3.11+ (3.12 / 3.13 supported — see `openwakeword` note below)
- **Audio System Library (`portaudio`):** Required for real-time audio I/O (`sounddevice`).

```bash
# Fedora / RHEL-based
sudo dnf install -y portaudio

# Debian / Ubuntu
sudo apt update && sudo apt install -y libportaudio2 portaudio19-dev
```

*(On Windows, `sounddevice` bundles PortAudio wheels automatically; ensure Microsoft Visual C++ Redistributable is installed if needed.)*

---

## 2. Master Server Setup (`master_server/`)

### 2.1 Virtual Environment & Dependencies
```bash
cd master_server
python3 -m venv .venv

# Linux / macOS
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
```

> [!NOTE]
> **Python 3.12 / 3.13 Compatibility:** If `openwakeword` fails to resolve `tflite-runtime` on Python 3.12+, install it with `--no-deps` (A-X-L uses `onnxruntime` instead of TFLite):
> ```bash
> pip install --no-deps openwakeword>=0.6.0
> ```

**Optional Local STT:** By default, A-X-L uses Groq Cloud Whisper (`AXL_STT_BACKEND=groq`) with zero local Whisper RAM. If you want offline `faster-whisper` (`AXL_STT_BACKEND=local` or `auto`), also run:
```bash
pip install -r requirements-local-stt.txt
```

### 2.2 Download Models
Large ONNX weights are excluded from Git (only `axl.onnx` is tracked in `master_server/models/`). Download the required runtime models using:

```bash
# Inside master_server/ with .venv activated
python dowload_models.py
```
*(Note the exact script filename: `dowload_models.py`.)*

This fetches:
- `silero_vad.onnx` — Silero VAD v5
- `speaker_id.onnx` — CAM++ WeSpeaker (`wespeaker_en_voxceleb_CAM++_LM.onnx`)
- `en_US-bryce-medium.onnx` (+ `.json`) — Piper English offline fallback TTS (Bryce)
- `openWakeWord` standard checkpoints (`hey_jarvis`)
- `faster-whisper` `base` model (only if `AXL_STT_BACKEND` is `local` or `auto`)

---

## API Keys & Brain Providers Quick Guide

If you use the **OS installer / setup app**, it will prompt you for these keys and write both `master_server/.env` (API key secrets) and `master_server/data/brain_config.json` (active provider, model choices, local endpoint, and `offline_only`). For a **custom/manual installation**, paste your API keys into `master_server/.env`.

### 1. Cognitive Brain Provider (Choose One or More)
A-X-L supports **four** interchangeable brain providers via `AXL_BRAIN_PROVIDER` (or `/brain provider <name>` at runtime):

- **Google Gemini (`gemini`, default):**
  1. Open [Google AI Studio — API Keys](https://aistudio.google.com/apikey) and create a key.
  2. Set `GEMINI_API_KEY=your_key_here` in `master_server/.env`.
- **OpenAI / ChatGPT (`openai`):**
  1. Create an API key on the [OpenAI Platform](https://platform.openai.com/api-keys).
  2. Set `OPENAI_API_KEY=sk-...` in `master_server/.env` (optional: `OPENAI_MODEL`, `OPENAI_SMART_MODEL`).
- **Anthropic Claude (`claude`):**
  1. Create an API key on the [Anthropic Console](https://console.anthropic.com/).
  2. Set `ANTHROPIC_API_KEY=sk-ant-...` in `master_server/.env` (optional: `CLAUDE_MODEL`, `CLAUDE_SMART_MODEL`).
- **Local Offline AI Models (`local` — Ollama, LM Studio, `llama.cpp`, vLLM):**
  - **No API key required.** Runs on your local RAM/VRAM (or on a Slave PC's GPU over LAN).
  - Set `LOCAL_LLM_BASE_URL=http://127.0.0.1:11434/v1` (or `http://<SLAVE_IP>:11434/v1`) and `LOCAL_LLM_MODEL=qwen2.5:7b-instruct` (or `llama3.1:8b`, `gemma3:12b`).
  - Defaults to single-model mode to prevent RAM/VRAM swapping (`LOCAL_SMART_MODEL` is optional for high-VRAM machines).

### 2. Groq API Key — **Recommended (Optional)**
Used by the default `AXL_STT_BACKEND=groq` (`whisper-large-v3-turbo`) for fast, accurate STT with **0 MB local Whisper RAM**.
1. Sign in to [GroqCloud Console](https://console.groq.com/keys) and generate a free API key under **API Keys**.
2. Set `GROQ_API_KEY=gsk_...` in `master_server/.env` (see Section 4 below for offline/Gemini STT alternatives).

### 3. Spotify Web API — **Optional**
Required only if you want voice/HUD control over Spotify Connect and Sonos speakers (requires Spotify Premium).
1. Create a free app on the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) with **Web API** checked.
2. Add `http://127.0.0.1:8000/spotify/callback` as Redirect URI and copy `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` (see Section 5 for the one-time login step).

### 4. Planned / Upcoming Cloud Integrations *(Not Required Yet)*
- **Google Calendar & Google Tasks API (Optional — Planned):** Will allow direct cloud read/write from the Master Server via a Google Cloud OAuth project (`credentials.json` from [Google Cloud Console](https://console.cloud.google.com/apis/library) with *Google Calendar API* and *Google Tasks API* enabled). Currently, calendar events sync automatically through the Android Kiosk (`CalendarContract`).
- **Google Drive API (Optional — Planned):** For cloud storage/backup via the same Google Cloud Console project (*Google Drive API* enabled).
- **YouTube Music (Future — Planned):** Potential future music backend as an alternative or companion to Spotify.

---

## 3. Environment Variables (`master_server/.env`)

Copy the template file and fill in your keys:
```bash
cp master_server/.env.example master_server/.env
```

`master_server/.env` is gitignored and must **never** be committed.

### 3.1 Multi-Provider Brain & Cognitive Routing
Non-secret preferences (active provider, selected models, local URL, `offline_only`) are persisted in `master_server/data/brain_config.json`, while API keys stay in `master_server/.env`.

| Variable | Default | Description |
|---|---|---|
| `AXL_BRAIN_PROVIDER` | `gemini` | Active brain provider: `gemini`, `openai`, `claude`, or `local`. |
| `AXL_CROSS_PROVIDER_FALLBACK` | `false` | Opt-in multi-AI fallback: if `true` and the active provider fails/exhausts quota, falls back to other configured providers. |
| `AXL_FALLBACK_PROVIDERS` | *(empty)* | Optional comma-separated fallback order (e.g. `claude,openai,local`). |
| `GEMINI_API_KEY` | — | Google AI Studio API key (required when using `gemini`). |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Primary Gemini fast conversational model. |
| `GEMINI_THINKING_LEVEL` | *(unset)* | Optional thinking level (`minimal`, `low`, `medium`, `high`). |
| `GEMINI_PRO_MODEL` | `gemini-4-hydrogen` | Gemini deep reasoning / coding escalation model. |
| `GEMINI_PRO_THINKING_LEVEL` | `medium` | Thinking level for escalated Gemini queries. |
| `GEMINI_AUTO_ROUTING` | `true` | Enables automatic local complexity escalation. |
| `OPENAI_API_KEY` | — | OpenAI API key (required when using `openai`). |
| `OPENAI_MODEL` / `OPENAI_SMART_MODEL` | `gpt-4o-mini` / `gpt-4o` | Fast / Smart OpenAI models. |
| `ANTHROPIC_API_KEY` | — | Anthropic API key (required when using `claude`). |
| `CLAUDE_MODEL` / `CLAUDE_SMART_MODEL` | `claude-haiku-4-5` / `claude-sonnet-4-5` | Fast / Smart Claude models. |
| `LOCAL_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | OpenAI-compatible local server URL (Master localhost or Slave LAN IP). |
| `LOCAL_LLM_MODEL` | `qwen2.5:7b-instruct` | Primary local offline model ID. |
| `LOCAL_SMART_MODEL` | *(empty)* | Optional second local smart model (leave empty to avoid RAM/VRAM swap). |
| `AXL_OFFLINE_ONLY` | `false` | Strict air-gapped flag (disables online tools; see warning below). |
| `AXL_DEFAULT_CITY` | *(empty)* | Fallback city for weather queries when none is spoken. |

> [!WARNING]
> **What `AXL_OFFLINE_ONLY=true` disables:** When strict offline-only mode is enabled, A-X-L disables `web_search`, `get_weather`, `get_air_quality`, and cloud Spotify playback. Local features (clock, timers, alarms, local `data/tasks.json` & `data/calendar.json`, hardware telemetry, security modes, mute, Slave PC commands, and local Sonos UPnP) continue working normally.

### 3.2 Security, UI & Detection Thresholds
| Variable | Default | Description |
|---|---|---|
| `AXL_SECURITY_MODE` | `friendly` | Startup tier: `friendly`, `restrict`, or `paranoid`. |
| `AXL_UI_LANGUAGE` | `it` | Web UI language (`it` or `en`). |
| `AXL_TIME_FORMAT` | `24h` | Clock display format (`24h` or `12h`). |
| `AXL_SPEAKER_THRESHOLD` | `0.48` | CAM++ Cosine Similarity threshold (calibrated via `tools/calibrate_speaker.py`). |
| `AXL_WAKEWORD_THRESHOLD` | `0.48` | openWakeWord activation threshold (`0.30`–`0.55`). |

### 3.3 Speech-to-Text (STT) & Language
| Variable | Default | Description |
|---|---|---|
| `AXL_STT_BACKEND` | `groq` | `groq`, `local`, `gemini`, or `auto`. |
| `GROQ_API_KEY` | — | Required when `AXL_STT_BACKEND=groq` (or `auto`). |
| `GROQ_STT_MODEL` | `whisper-large-v3-turbo` | Groq Whisper model ID. |
| `AXL_STT_MODEL` | `base` | `faster-whisper` model (`tiny`, `base`, `small`). |
| `AXL_STT_DEVICE` | `cpu` | Inference device for `faster-whisper`. |
| `AXL_STT_COMPUTE_TYPE` | `int8` | Quantization type (`int8` recommended for CPU). |
| `AXL_DEFAULT_LANGUAGE` | `it` | Unified default language (`it` or `en`). |
| `AXL_STT_LANGUAGE` | *(unset)* | Override to `auto` for bilingual IT/EN detection. |
| `AXL_STT_CPU_THREADS` | `4` | CPU thread count for local STT. |

### 3.4 Spotify Connect, Sonos & Auto-Ducking
| Variable | Default | Description |
|---|---|---|
| `SPOTIFY_CLIENT_ID` | — | Spotify Developer app Client ID. |
| `SPOTIFY_CLIENT_SECRET` | — | Spotify Developer app Client Secret. |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8000/spotify/callback` | OAuth callback URL. |
| `SPOTIFY_MARKET` | `IT` | ISO market code for Spotify search results. |
| `SPOTIFY_DEVICE_ALIASES` | *(empty)* | Comma-separated aliases (e.g., `sonos=Salotto,camera=Bedroom`). |
| `SPOTIFY_DEFAULT_DEVICE` | *(empty)* | Default playback target when none is spoken. |
| `SONOS_SPOTIFY_SN` | *(empty)* | Pin Sonos UPnP Spotify account slot (`1`, `2`, ...). |
| `SONOS_SPOTIFY_TOKEN` | *(empty)* | Optional Sonos Spotify token override. |
| `AXL_DUCK_ENABLED` | `true` | Auto-lowers room speaker volume while A-X-L speaks. |
| `AXL_DUCK_VOLUME` | `18` | Target ducking volume percentage. |
| `AXL_DUCK_DEVICES` | `sonos,salotto,pc,...` | Comma-separated device keywords eligible for ducking (excludes phones/headphones). |
| `AXL_MUSIC_ALBUM_THEME` | `true` | Extracts album-art colors for the Visor music widget gradient. |

### 3.5 Rotating File Logging
| Variable | Default | Description |
|---|---|---|
| `AXL_LOG_DIR` | *(empty)* | Defaults to `master_server/logs/`. |
| `AXL_LOG_MAX_SESSIONS` | `3` | Max server sessions retained on disk. |
| `AXL_LOG_SESSION_BACKUP_DAYS` | `1` | Past days kept per multi-day session. |
| `AXL_LOG_ROTATE_DAYS` | `1` | Daily log rotation interval. |

---

## 4. Groq Cloud STT Setup (`AXL_STT_BACKEND=groq`)

By default, A-X-L uses **Groq Cloud Whisper** (`whisper-large-v3-turbo`) because it requires **0 MB of local Whisper RAM** and delivers fast, accurate Italian and English transcription on a free developer tier.

1. Sign in or create an account on the [GroqCloud Console](https://console.groq.com/keys).
2. Open **API Keys** and generate a new key.
3. Paste the key into `master_server/.env`:
   ```env
   AXL_STT_BACKEND=groq
   GROQ_API_KEY=gsk_your_groq_api_key_here
   GROQ_STT_MODEL=whisper-large-v3-turbo
   ```

**Alternatives (if you do not have a Groq key yet):**
- **`AXL_STT_BACKEND=local`**: Runs `faster-whisper` on CPU (requires `pip install -r requirements-local-stt.txt` and `python dowload_models.py`).
- **`AXL_STT_BACKEND=gemini`**: Bypasses standalone STT and sends normalized audio directly to Gemini.
- **`AXL_STT_BACKEND=auto`**: Tries Groq (if `GROQ_API_KEY` is set) → local `faster-whisper` → Gemini multimodal.

---

## 5. One-Time Spotify Connect Linking (Optional)

1. Create a free app on the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) with **Web API** enabled.
2. Add `http://127.0.0.1:8000/spotify/callback` as a **Redirect URI** (loopback `127.0.0.1` only needs to be opened once on the Master PC).
3. Add `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` to `master_server/.env`.
4. Start the Master Server and visit `http://127.0.0.1:8000/spotify/login` in a browser on the Master PC.
5. The refresh token is saved locally to `master_server/data/spotify_token.json` (gitignored) and auto-refreshes afterwards.
6. If multiple Spotify accounts are linked to a Sonos speaker, use `/spotify sonos-accounts` in the Admin Console to find the slot index for `SONOS_SPOTIFY_SN`.

---

## 6. Voice Enrollment & Calibration

Before using `restrict` or `paranoid` modes, enroll your voice profile (`owner`) and calibrate the threshold:
```bash
cd master_server
source .venv/bin/activate
python tools/enroll_voice.py --name owner --lang both
python tools/calibrate_speaker.py
```
Update `AXL_SPEAKER_THRESHOLD` in `master_server/.env` with the calibrated value. See [Security & Voice Enrollment](biometrics.md) for full details.

---

## 7. Running & Testing

### Start the Master Server
```bash
cd master_server
source .venv/bin/activate
python src/main.py
```
- **Visor Web UI:** Open `http://127.0.0.1:8000/ui` (or `http://<master-lan-ip>:8000/ui`).
- **PC Audio Test Client (without Android):**
  ```bash
  python tools/test_mic_client.py
  ```

### Start a Workstation Slave Node (`slave_node/`)
On each workstation you want A-X-L to monitor or control:
```bash
cd slave_node
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python slave_daemon.py
```
The daemon listens on port `8001` and exposes `/telemetry` and `/execute`. (If running on a different host, set `AXL_SLAVE_URL=http://<slave-ip>:8001` in `master_server/.env`.)

---

## 8. Android Kiosk Setup (`android_kiosk/`)

- **IDE:** Android Studio (Kotlin DSL / `build.gradle.kts`)
- **Application ID:** `com.axl.kiosk`
- **Minimum SDK:** API 26 (Android 8.0 Oreo)
- **Target / Compile SDK:** API 34+
- Open `android_kiosk/` in Android Studio, sync Gradle, and deploy to the Kiosk device (e.g., Samsung Galaxy A33 5G).
- Once launched, open the **Gear Menu** in the top-right of the Visor HUD to configure the Master Server IP address.

---

## 9. Optional Rust Native Audio Core (`axl_audio_core`)

`master_server/axl_audio_core` is an optional PyO3 Rust extension that accelerates `AudioRingBuffer` (`ring_buffer.py`) and DSP/WAV helpers (`audio_utils.py`). If not compiled, Python falls back automatically to pure-Python implementations.

See [`master_server/axl_audio_core/README.md`](../master_server/axl_audio_core/README.md) for `maturin develop --release` build instructions and verification.

---

## 10. Headless ThinkPad Optimization (Debian 12 / `systemd`)

When running the Master Server on a dedicated Linux laptop (e.g., ThinkPad with 8 GB RAM), disabling GNOME (`gdm3`) frees ~1.5–3.0 GB of RAM (dropping idle usage to ~150–280 MB).

### Persistent Boot Target
```bash
# Boot into headless CLI (multi-user.target)
sudo systemctl set-default multi-user.target

# Restore graphical boot (GNOME)
sudo systemctl set-default graphical.target

# Check current default
systemctl get-default
```

### Runtime Switch (No Reboot)
```bash
# Stop GNOME and reclaim RAM immediately
sudo systemctl isolate multi-user.target
# (or: sudo systemctl stop gdm3)

# Start GNOME on-demand
sudo systemctl isolate graphical.target
# (or: sudo systemctl start gdm3)
```

### Verification & `.bashrc` Aliases
Check RAM with `free -h` and verify no orphaned GNOME processes remain with `ps aux | grep -E 'gnome|tracker|gdm'`. You can add quick shortcuts to `~/.bashrc`:
```bash
alias gui-start='sudo systemctl isolate graphical.target'
alias gui-stop='sudo systemctl isolate multi-user.target'
alias gui-status='systemctl status gdm3 --lines=0 && free -h'
```
