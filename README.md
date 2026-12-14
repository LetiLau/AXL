# --- Work in progress ---

## General Info
**A-X-L** is the acronym for **A**daptive e**X**ecution **L**ogistic. A sort of tribute to A.X.L. movie from Global Road Entertainment. 
It's a hybrid AI personal assistant.
It has the personality of a loyal, high-tech robotic dog, combined with the sarcastic efficiency of *Tony Stark*'s systems.

As a proud Italian student I decided to make A-X-L bilingual so it speaks both 🇮🇹Italian and 🇬🇧English.


#### Meaning of the acronym
- *Adaptive:* Chooses whether to process locally (privacy/latency) or in the cloud (Gemini Pro/Flash).
- *eXecution:* Executes practical commands (OS automation, local scripts).
- *Logistics:* Manages the ecosystem, PC resources, and local home automation.

And also
- *Distrust:* Reacts to strangers via local voice recognition (Speaker Verification).

#### Overview
See the links below to read specific part of `README.md`.

[Architectural and Coding Info](#Architectural-and-Coding-Info)

[setUp and progress Diary](#How-to-setUp-and-progress-Diary)

[Terminal Admin Commands](terminal_commands.md)

## Architectural and Coding Info
The project is vibe-coded : ) and designed to run in an old pc with Debian 12 LTS.

*Note: It will work anyway in a Windows PC --> see below*

I'll use an old Lenovo ThinkPad:
- Intel i5 4300U .. 
- integrated GPU ..
- 8 GB DDR3 RAM

The project is designed to use an old android smartphone as kiosk. I'll use a *Samsung Galaxy A33 5G*. Anyway the kiosk can be also moved to other devices.


### Architecture: Decoupled Master-Slave
The system is built on a distributed, event-driven microservices architecture:
- **Master Server (Brain):** Runs on the ThinkPad (or any Linux/Windows machine). Built with asynchronous Python (`FastAPI`, `asyncio`), it orchestrates native C++ SIMD inference engines via **ONNX Runtime** for real-time edge processing (Silero VAD, openWakeWord, and Sherpa-ONNX for Speaker Verification). High-level reasoning is offloaded to the **Gemini API**, while local TTS feedback is handled by **Piper**.
- **Slave Nodes (Execution Daemons):** Lightweight Python daemons running on client machines (Fedora workstation, Windows rigs) using `FastAPI` and `psutil`. They passively expose local OS telemetry, execute system automation scripts, and listen for execution payloads dispatched by the Master.
- **Single-Machine Co-location (Standalone Mode):** For portable use without dedicated server hardware, both the Master and the Slave can run on the exact same laptop. They communicate over the local loopback interface (`127.0.0.1`) via TCP/HTTP. The Master treats the local host as just another network node, keeping the codebase completely decoupled and 100% agnostic to deployment topology.



### Thin Client & Fault Tolerance (Galaxy A33 Kiosk)
The Galaxy A33 runs a pure Kotlin application without NDK/JNI overhead, acting solely as an I/O peripheral:
- **Audio Pipeline:** Streams bidirectional raw 16kHz 16-bit mono PCM audio over a dedicated WebSocket (`/ws/audio`).
- **Visor UI:** Houses a lightweight HTML5/CSS/JS frontend inside a full-screen WebView (featuring OLED pixel-shifting protection to prevent burn-in and dynamic client identification: displaying `// KIOSK` on Android and `// NODE-n` on browser terminals).
- **Graceful Offline Fallback:** If the Master is powered off, the UI detects the broken socket and drops into a local offline state (monochrome grayscale overlay + "Close" button) without crashing or displaying `ERR_CONNECTION_REFUSED` errors.
- **Multi-Master Failover:** The A33 maintains the volatile conversational context client-side (last $N$ interactions). If the ThinkPad shuts down and the primary workstation takes over as the new Master, the A33 reconnects and hands over the session history during the initial handshake, preserving context transparently.



### Network Topology & "Travel Mode"
A-X-L operates strictly over local network sockets (Raw PCM streaming and JSON control frames via WebSockets and REST APIs):
- **Home Setup:** All nodes connect to the local home Wi-Fi LAN with static IP mapping or local mDNS resolution.
- **The "Hotel Wi-Fi" Bottleneck:** Public/hotel networks enforce **L2 Client Isolation (AP Isolation)**, preventing connected devices from discovering or talking to each other directly, alongside captive portals that break headless background traffic.
- **Travel Mode Solution:** When traveling without the ThinkPad server, the system forms a zero-configuration portable private LAN using the **personal smartphone's Wi-Fi Hotspot** (not the slave smartphone android_kiosk)
  - The hotspot acts as a full hardware router/DHCP gateway (typically on `192.168.43.0/24`).
  - Both the laptop (running Master + Local Slave in Standalone Mode) and the Galaxy A33 connect to this private AP.
  - Zero router port-forwarding, zero AP-isolation issues, sub-millisecond local latency, and seamless cellular passthrough for Gemini API calls.


## How to _setUp_ and *progress Diary*
#### ToDo
The `ToDo.md` file present inside the reposotory is the list of phases I went through. I decided to leave it as a specific description of the files I created.
Sorry it's in Italian I needed it that way.
 
#### Python virtual environment to not mess with dependencies
.venv in master_server to install master requirements (command to activate .venv --> `source .venv/bin/activate`)

#### Models used
In the repository there is the directory `/master_server/models` which contains only a `.gitkeep` file. This because I din't want to push inside the GitHub all the models I used in the code.

The user can easly download them by running `dowload_models.py` in the specific virtual environment (.venv) he must create inside `master_server`.

List of the models for `master_server`
- Silero VAD v5 (`silero_vad.onnx`): Gatekeeper and energy profiling
- openWakeWord (`axl.onnx`): Custom-trained _Keyword Spotting_ (KWS) model tracked directly in the repo
- CAM++ Speaker Verification (`wespeaker_en_voxceleb_CAM++_LM.onnx`): _Speaker Verification_ (Distrust)
- Piper TTS (`it_IT-riccardo-x_low.onnx` and `en_GB-alan-low.onnx`): Local neural Acoustic & Waveform Synthesis

> [!TIP]
> **Wake-word Sensitivity Tuning:**
> In `master_server/src/main.py`, the default activation threshold is set to `wakeword_threshold=0.35`:
> - If you notice false triggers from background chatter or words that sound similar, increase the threshold to `0.45` – `0.55`.
> - If you have to enunciate too loudly or forcefully to trigger it, keep it at `0.35` or lower it to `0.30`.

#### OS system libraries
I made the entire project in Fedora Linux.
I used the library `portaudio` specific for Fedora and correlated Linux distro to manage audio input and output in real time.
If you are in my same situation install it to test the code by yourself.
If you already have it no problem the command will update to last version or tell you it's ok.
``` bash
#Fedora and correlated distribution
sudo dnf install -y portaudio
```

#### Testing
The `master_server/tools` directory contains the file `test_mic_client.py`. I have used it to test the system before I made the Kotlin app to record the audio.

#### Android Kiosk App Setup (`android_kiosk`)
The Android companion application is built as a pure Kotlin Thin-Client Kiosk:
- **Project Template:** Empty Views Activity (Android Studio)
- **Application Name:** `AXL Kiosk`
- **Package Name:** `com.axl.kiosk`
- **Language:** Kotlin with Kotlin DSL (`build.gradle.kts`)
- **Minimum SDK:** `API 26` (Android 8.0 Oreo) — provides maximum stability and ensures compatibility with approximately **99.1%** of active Android devices worldwide.
- **Target / Compile SDK:** Modern Android SDK (API 34+)
- **Architecture:** Pure Kotlin (Zero NDK/JNI overhead). Employs `AudioRecord` (16kHz 16-bit Mono PCM) and `AudioTrack` paired with `OkHttp` WebSockets for ultra-low latency bidirectional audio transport with the Master Server.
- **Key Modules:**
  - `MainActivity.kt`: Immersive sticky fullscreen kiosk WebView hosting the Master HUD (`/ui`) with OLED burn-in protection. Integrates pure HTML/JS HUD quick controls via JavascriptInterface (`window.AXLKiosk` for reload, IP config dialog, and clean exit), eliminating native floating buttons.
  - `AudioStreamService.kt`: Persistent Foreground Service orchestrating raw PCM capture, Piper TTS audio playback, and a dedicated `?client=kiosk_service` control WebSocket link (`/ws/ui`) for reliable native Intent delivery. Supports `ACTION_STOP` intent broadcast to cleanly release microphone hardware locks on app exit.
  - `IntentExecutor.kt`: Native Android Intent bridge (Media/Volume control, Spotify URI/search auto-play launch, alarms, calendar events, smart appliance app dispatch).
  - `KioskTelemetry.kt`: Hardware health monitor streaming battery level, battery charging state, battery temperature (°C), RAM usage, Wi-Fi RSSI, and connected Bluetooth/wired audio output routes directly into A-X-L's telemetry.

#### Technical Mechanism
##### WakeWord and command detection
`Note: The wakeWord is` _AXL_ `pronunced as `**"ÀK-səl"**` or `**"ÀK-s'l"**` without the 'e'.`
The flow operates via a state accumulator with time hysteresis:
1. **Idle Condition (`IDLE`):** Silero VAD discards frames. The `openWakeWord` engine **does not perform any inferences**, preserving CPU cycles on the i5-4300U.
2. **VAD Activation (`SPEECH_START`):**
   - The speech start time offset is recorded in the `RingBuffer` (with ~300ms of audio pre-roll to avoid clipping the consonant attack).
   - The audio flows to `openWakeWord`.
3. **Activate the wake word:**
   - The network recognizes _"AXL"_ while the user is still speaking the sentence.
   - The system enters the `COLLECTING_COMMAND` state.
4. **Speech Ending (`SPEECH_END` with Hangover):**
   - As soon as Silero detects continuous silence for a tolerance window (e.g., **600–700 ms**, to avoid truncations on physiological pauses between words), the utterance is formally closed.
   - The server extracts the entire PCM block (from the beginning of the sentence to the end of the silence) from the `RingBuffer`: the audio array contains both the voice for Speaker Verification and the complete payload ready for Gemini.

##### Speaker Verification
Using the `wespeaker_en_voxceleb_CAM++_LM.onnx` model downloaded as `models/speaker_id.onnx`. 
The model extracts L2-normalized embedding vectors on which we apply Cosine Similarity: 
$$\text{Similarity}(\mathbf{u}, \mathbf{v}) = \frac{\mathbf{u} \cdot \mathbf{v}}{\Vert{}\mathbf{u}\Vert{}_2 \Vert{}\mathbf{v}\Vert{}_2}$$
- $\ge 0.65$: Owner confirmed.
- $< 0.65$: Stranger detected / Alert.

##### Security & Distrust Modes
A-X-L operates under 3 security tiers configured via `AXL_SECURITY_MODE` in `.env`:
- `friendly` (active by default for development and testing): Listens to and executes commands for everyone without biometric rejection. Eliminates accidental false-negatives and saves API quotas during development.
- `restrict`: Accepts and executes commands for the enrolled owner and recognized friends (`models/profiles/*.npy`), rejecting total strangers.
- `paranoid`: Obeys strictly and exclusively the enrolled owner. If a recognized friend speaks, A-X-L explains that paranoid mode is active and refuses commands. Total strangers are rejected with aggressive distrust.

#### Voice Profile Enrollment: Dual-Mode (Online & Offline)
A-X-L features a **Dual-Mode Biometric Enrollment Architecture**, allowing you to record and calibrate voice profiles either live in production via voice commands or offline via terminal CLI tools.

The directory `master_server/models/profiles/` contains the `.npy` embedding centroids and debug audio files for the owner and enrolled friends. All voice feature extraction (Silero VAD + CAM++ ONNX via `sherpa-onnx`) is **100% on-device, private and offline**: neural embeddings never touch the cloud.

##### 1. Online Conversational Enrollment (In-System Live Voice Command)
When the Master Server is running and connected to the Android Kiosk (or `test_mic_client.py`), you can manage profiles entirely hands-free:
- **Updating the Owner Profile:**
  - Command: *"A-X-L, aggiorna la mia voce"*, *"modifica la mia voce"*, or *"ricalibra la mia voce"*.
  - **Biometric Security Privilege:** Overwriting or recalibrating the primary `owner.npy` profile is **strictly guarded**. The speaker MUST be recognized as the `owner` across all security modes (`friendly`, `restrict`, `paranoid`). Unauthorized strangers and guests are immediately blocked from tampering with the owner's identity.
- **Enrolling New Friends:**
  - Command: *"A-X-L, registra un nuovo amico: Luca"*, *"aggiungi amico Marco"*, or *"registra la voce di Sara"*.
  - In `restrict` and `paranoid` modes, only the authenticated Owner can authorize adding new friends.
- **Interactive Multi-Take Procedure:**
  - A-X-L guides the user through 3 vocal takes (~3 seconds of pure human speech per take, isolated in real time by Silero VAD).
  - Neural CAM++ embeddings are extracted, unit-normalized, and merged into a cosine centroid (`models/profiles/<name>.npy`).
  - **Hot Reload in RAM:** `SpeakerVerifier.load_profiles()` is invoked dynamically in memory, making the new voice profile immediately active **with zero downtime and without restarting the server**.
  - **Interactive STOP Button:** Tapping the pulsing red STOP button on the Visor HUD at any moment cancels the enrollment session instantly and safely resets the state to `IDLE`.

##### 2. Offline Standalone CLI Enrollment (`tools/enroll_voice.py`)
For initial setup, headless server provisioning, or when the Master Server is not running:
``` bash
# In master_server with .venv activated:
python tools/enroll_voice.py --name owner --lang both
```
- Parameters:
  - `-n`, `--name`: Profile name (`owner`, `luca`, `marco`...)
  - `-l`, `--lang`: Prompt language set (`it`, `en`, or `both`)
  - `-d`, `--device`: Optional hardware audio input index
- Runs completely offline without internet or Gemini API access, utilizing your local PC microphone via `sounddevice`.

Then running 
``` bash
python tools/calibrate_speaker.py
```
the user is able to test their voice and determine the optimal threshold (e.g. `0.48`).

Instead of hardcoding this value in Python files, the threshold is configured dynamically via the environment variable `AXL_SPEAKER_THRESHOLD` in `master_server/.env` (default: `0.48`):
```bash
# In master_server/.env
AXL_SPEAKER_THRESHOLD=0.48
```
This is loaded automatically on startup by both `speaker_verifier.py` and `main.py`.

#### Environment Variables & API Keys (`.env`)
To protect private credentials and API keys, the file `master_server/.env` is strictly untracked by Git via `.gitignore`.
A template file `master_server/.env.example` is available in the repository.

To configure your environment:
1. Create `master_server/.env` (or copy from `.env.example`).
2. Add your Google AI Studio API key and system settings:
```env
# Gemini API Configuration
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_PRO_MODEL=gemini-4-hydrogen
GEMINI_PRO_THINKING_LEVEL=high
GEMINI_AUTO_ROUTING=true

# Optional default city for 'che tempo fa' weather queries when no city is specified
AXL_DEFAULT_CITY=

# Security Mode: 'friendly', 'restrict', or 'paranoid'
AXL_SECURITY_MODE=friendly

# Biometric Speaker Verification Threshold (calibrated via tools/calibrate_speaker.py)
# Controls sensitivity dynamically without modifying Python code (default: 0.48)
AXL_SPEAKER_THRESHOLD=0.48

# OpenWakeWord Wake-Word Detection Threshold
# Calibrated to minimize false positives during conversational Italian speech (default: 0.48)
AXL_WAKEWORD_THRESHOLD=0.48

# Spotify Connect Web API (Requires Spotify Premium + free app on developer.spotify.com)
SPOTIFY_CLIENT_ID=your_spotify_client_id_here
SPOTIFY_CLIENT_SECRET=your_spotify_client_secret_here
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8000/spotify/callback
SPOTIFY_MARKET=IT
# Optional comma-separated speaker aliases (e.g. sonos=Salotto)
SPOTIFY_DEVICE_ALIASES=
```

3. **One-Time Spotify Connect Linking (Optional, for Wi-Fi / Sonos / Multi-Device Music):**
   - Create a free app on the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) (check **Web API**).
   - Add `http://127.0.0.1:8000/spotify/callback` as a **Redirect URI** (loopback `127.0.0.1` only needs to be opened once on the Master PC; it is independent of your LAN/hotspot IP).
   - Put `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` in `master_server/.env`, start the Master Server (`python src/main.py`), and visit `http://127.0.0.1:8000/spotify/login` once in a browser on the Master PC.
   - The refresh token is saved locally in `master_server/data/spotify_token.json` (excluded from Git via `.gitignore`) and auto-refreshes afterwards.

#### Phase 3: Cognitive Brain, Local STT & Dynamic Tools (`stt_engine.py`, `brain_gemini.py` & `commands.py`)
In Phase 3, A-X-L adopts a **Two-Tiered Hybrid Intent & STT Architecture** to maximize responsiveness and minimize cloud API latency:
- **Tier 1: On-Device Speech-to-Text (`stt_engine.py`) & Local Fast-Path Router:**
  - Utterances captured by VAD are transcribed directly on-device using **`faster-whisper`** (CTranslate2 INT8 AVX2). On CPU, inference completes in ~400–500 ms with high accuracy for conversational Italian and English technical terms.
  - **STT Language Configuration (`AXL_STT_LANGUAGE`):**
    - Default (`it`) forces the Italian decoder for lowest latency and works well for Italian speech mixed with common English keywords (`timer`, `Spotify`, `stop`).
    - Setting `AXL_STT_LANGUAGE=auto` enables automatic bilingual detection strictly constrained to **`it` or `en`** (via `detect_language` probability filtering), preventing short commands like *"stop"*, *"apri"*, or *"timer"* from being misclassified as Spanish, French, or Latin while allowing natural full-sentence English queries.
    - Note: if a specific language (`it` or `en`) is forced, Whisper skips language detection and assumes that language's phonetics (so non-native sentences need clearer articulation). On stronger CPUs, `AXL_STT_MODEL=small` + `AXL_STT_LANGUAGE=auto` is recommended for seamless bilingual speech.
  - **Local Fast-Path Intent Routing:** Deterministic operational queries are intercepted instantly in Python (< 5 ms) without querying Gemini:
    - `Timer`: e.g. *"metti un timer di 5 minuti per la pasta"* -> triggers `set_timer` and dispatches `AlarmClock.ACTION_SET_TIMER` Intent to Galaxy A33 kiosk.
    - `Alarms`: e.g. *"sveglia alle 07:30"* -> triggers `set_alarm` and dispatches `AlarmClock.ACTION_SET_ALARM` Intent to Galaxy A33 kiosk.
    - `Exact Clock & Date`: e.g. *"che ore sono?"*, *"che giorno è oggi?"* -> immediate local response from system clock.
    - `Mute & Security Mode`: e.g. *"vai in muto"*, *"passa in modalità paranoica"* -> local execution with biometric privilege validation.
    - `Telemetry HUD`: e.g. *"mostra telemetria server"*, *"chiudi telemetria"* -> direct HUD toggle.
  - Operates completely offline with sub-second turnaround time for core daily utilities.
- **Tier 2: Cognitive Cloud LLM (`brain_gemini.py`):**
  - Complex conversational queries, questions, and ambiguous intents bypass the fast-path and are forwarded to **Gemini Flash-Lite** as pure text queries.
  - **Zero Audio Latency & Quota Protection:** Sending pre-transcribed text rather than raw binary audio WAVs eliminates cloud audio tokenization delays, reduces bandwidth, and completely avoids 429 quota exhaustion.
  - **Automatic Function Calling (AFC):** Registered tools in `master_server/src/commands.py`:
    - `play_music(query, target)`: Searches Spotify (`track`, `artist`, `album`, `playlist`) and starts or transfers playback via **Spotify Connect** (`spotify_controller.py`) onto any named Wi-Fi speaker (e.g. Sonos rooms `"Salotto"` / `"Sala"`, resolved automatically via **local SSDP/UPnP Sonos LAN discovery** + fuzzy matching), PC, or Android Kiosk/Bluetooth output.
    - `media_control(action, target, volume, repeat_mode)`, `list_music_devices()`, `get_now_playing()`: Playback controls (`play`, `pause`, `next`, `previous`, `restart`, `loop`/`repeat` for track or playlist/album, `volume_up`/`down`/`set_volume`, `transfer`), live speaker/Bluetooth discovery, and now-playing queries with direct Sonos LAN UPnP fallback.
    - `get_weather(city, days)`: Live local & multi-day forecasts via **Open-Meteo** (European ECMWF/ICON models, zero API keys), falling back to `AXL_DEFAULT_CITY` when no city is specified.
    - `web_search(query)`: Grounded real-time web lookup via Google Search for latest news, sports scores, events, and live information.
    - `add_task(text)`, `list_tasks()`, `complete_task(task_id)`: Local persistent JSON tasks and reminders.
    - `create_calendar_event(title, date_time)`: In-memory/persistent calendar with Android CalendarContract Intent dispatch.
    - `execute_slave_command(command, target)`: Remote system automation on slave nodes.
- **Strict Tool Invocation Integrity & Metaphor Guardrails:** Operational commands (`set_timer`, `set_alarm`, etc.) are protected by strict cognitive rules: Gemini is explicitly instructed to invoke practical action tools **only** when the user has formulated a direct, explicit command (e.g. *"metti un timer di 5 minuti"*), and **never** for rhetorical jokes, metaphors, or conversational pauses. Conversely, the model is strictly forbidden from claiming in its vocal reply that an action was executed if the corresponding function tool was not genuinely called.
- **Robust Transcription Parsing & Ambient Noise Fallback:** In scenarios where the wake-word is triggered by background ambient noise or casual speech without a direct command to A-X-L, `brain_gemini.py` provides resilient parsing: `TRANSCRIPT:` defaults cleanly to `"[Suono/Rumore ambientale]"` if no distinct user utterance is present, guarding against internal prompt leaks (such as `REPLY:` or alert tags) and keeping the Visore HUD subtitles and console logs clean and accurate.
- **Wake-Word Sensitivity & False-Positive Filtering (`main.py`):** The OpenWakeWord inference threshold is loaded dynamically via `AXL_WAKEWORD_THRESHOLD` (default: `0.48`). This filters out accidental triggers caused by acoustic similarities in conversational Italian speech (e.g. phrases like *"viaggia"*, *"ti va"*, *"isole"*), ensuring clean activation only when the user intentionally speaks to A-X-L.
- **Biometric Distrust Integration:** The speaker identity evaluated by CAM++ (`is_stranger` flag) is injected into the cognitive prompt:
  - If **Owner**: A-X-L behaves with loyal efficiency and executes commands.
  - If **Stranger**: A-X-L enters distrust mode, barking or sarcastically refusing to execute sensitive commands or access personal data.
- **Dynamic Model Escalation & Switching:** Everyday commands and quick queries run on `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), while `GeminiBrain.select_model_for_query()` automatically escalates coding, math/exam reasoning, detailed explanations, or explicit *"usa hydrogen / ragiona bene"* prompts to `GEMINI_PRO_MODEL` (default `gemini-4-hydrogen` with `GEMINI_PRO_THINKING_LEVEL=high`). Supports manual switching via `GeminiBrain.set_model()`.
- **Clean Terminal Telemetry & Model Awareness:** Terminal output is streamlined to eliminate dialogue duplication. The Master server centrally prints single authoritative dialogue events (`>>> [USER HEARD] <<<` and `>>> [A-X-L SPEAKS] <<<`), while the Cognitive Brain explicitly logs model readiness and invocation (`[AXL-Brain]: Cognitive Core ready | Active Model: ...`). Pre-trigger wake-word probes and third-party SDK chatter are silenced from the standard terminal stream.
- **Hybrid Neural TTS Engine & Authentic Canine SFX (`tts_engine.py`):** 
  - Studio-grade speech synthesis combining Microsoft Edge Neural TTS (**Diego** for Italian with tuned `+10%` pacing and tight conversational cadence) with Piper ONNX (**Bryce** for English with Tony Stark/Jarvis persona). Includes on-device local fallback (**Pocket TTS `giovanni`** for Italian, **Piper `en_US-bryce-medium.onnx`** for English), text normalization, and acoustic echo feedback prevention.
  - **On-Demand Offline TTS Fallback & Automatic RAM Cleanup (`tts_engine.py` + `main.py`):**
    - **Full Lazy Loading (Zero Idle Footprint):** Neither Italian **Pocket TTS (`giovanni`)** nor English **Piper ONNX (`en_US-bryce-medium.onnx`)** is loaded into RAM at startup (`_load_local_voices()` only registers the `.onnx` path; weights load on demand via `_ensure_pocket_loaded()` and `_ensure_piper_loaded()`).
    - **Load Grace Period (`AXL_OFFLINE_LOAD_GRACE_SEC`, default `3.0`s):** On a first Edge-TTS failure when no offline model is loaded yet, `PiperTTSEngine` waits `min(AXL_OFFLINE_LOAD_GRACE_SEC, 5.0)` seconds and retries Edge-TTS once before loading Pocket TTS or Piper into RAM, avoiding unnecessary memory spikes on transient network hiccups.
    - **Automatic Online RAM Eviction (`AXL_OFFLINE_UNLOAD_SEC`, default `120.0`s):** Only while offline TTS models are resident in RAM (`has_loaded_offline_models()`), `_server_heartbeat_loop()` in `main.py` runs a lightweight TCP reachability probe (`_check_internet_reachable()` to `1.1.1.1:443`, `1.5`s timeout) every `20` seconds and calls `maybe_cleanup_offline_models(internet_ok)`. Once Internet is stably restored and the models have been idle for `AXL_OFFLINE_UNLOAD_SEC` seconds (or after 3 consecutive successful Diego syntheses via `_maybe_unload_pocket()`), both Pocket TTS and Piper EN are unloaded and `gc.collect()` reclaims the RAM.
  - **Authentic Canine SFX In-Line Sequencing & Compound Tag Parsing:** Rather than phonetically pronouncing sound tags or stage directions (e.g. `*Bark*`, `*Growl*`, `*GRRR-WOOF!*`, `*whirr*`, `*pant*`, `*Luce rossa lampeggiante*`), `PiperTTSEngine` parses incoming replies, strips non-verbal stage directions, and automatically interleaves authentic 16kHz PCM audio samples (`bark.wav`, `growl.wav`, `pant.wav`) directly from RAM (`self.sfx_cache`) with 100ms natural acoustic silence gaps. Compound menacing tags (such as `*GRRR-WOOF!*` or `*GRR-WOOF*`) strictly trigger `growl.wav` rather than the friendly `bark.wav`. Multi-part sentences containing sounds in the middle are synthesized concurrently with `asyncio.gather` and assembled in seamless temporal sequence.
  - **Canine Acoustic Profiles (Bark, Growl, Pant) & Strict System Prompt Palette:** Features an open-source hybrid acoustic blend combining the energetic high-frequency yip attack of a young puppy with the chest resonance and growl body of an adult guard dog synchronized at a 320ms double-bark cadence (`bark.wav`). For distrust and threat warnings, it features an aggressive guttural cybernetic growl (`growl.wav`, derived from `442816__qubodup__goblin-scream.wav`). For chill moments and relaxed posture, it incorporates a rhythmic dog panting/breathing sequence (`pant.wav`, 2.20s, extracted from `574183__bloodybill__doc-the-aussie-growls-dog.wav`), seamlessly replacing mechanical stage directions like `*whirr*` and `*pant*`. The Cognitive Brain system prompt strictly limits acoustic cues to these 3 canonical tags, prohibiting LLM hallucinations of unsupported sounds (`*sbuffo idraulico*`, `*fischio acuto*`), with defensive regex safeguards in `tts_engine.py`.


#### Phase 4: Cybernetic Visor & Slave Node Architecture
Phase 4 introduces visual feedback and workstation orchestration:
- **Cybernetic Visor Web UI (`master_server/web_ui/`):**
  - Served directly from FastAPI on `/ui` with real-time state synchronization via WebSocket `/ws/ui`.
  - Tactical HUD states: `IDLE` (passive surveillance), `LISTENING` (wake-word triggered), `THINKING` (neural cognitive inference), `SPEAKING` (vocal streaming audio visualizer), and `ALERT` (biometric breach / stranger warning).
  - **AMOLED Pixel-Shifting & Power-Saving Dimming:** Built-in burn-in protection specifically designed for the Samsung Galaxy A33 Super AMOLED display, periodically shifting UI coordinates and automatically entering subdued power-saving mode (softly lowering brightness and opacity) after 45 seconds of idle inactivity. Background audio telemetry and passive streams are filtered so they do not inadvertently prevent screen dimming, and the display wakes up instantaneously upon wake-word detection, voice interaction, touchscreen tap, or mouse movement.
  - Live subtitles display showing transcribed user queries, A-X-L vocal responses, and speaker biometric verification scores.
  - **Modern Card UI & Interactive Controls:**
    - **3-Column Anti-Collision Header Grid:** Re-engineered the top HUD header using an explicit 3-column CSS Grid (`auto 1fr auto`). The tactical clock is permanently physically pinned to the central column (`justify-self: center`), guaranteeing that brand labels on the left and status action buttons on the right can never collide or overlap on compact screens (Samsung Galaxy A33 kiosk and narrow desktop browser windows).
    - **Unified Telemetry Dropdown (`[TELEM: OFF ▾]`):** Replaced multiple cluttered telemetry buttons (`SERVER TELEM`, `SLAVE TELEM`, `KIOSK TELEM`) with a single compact, glassmorphic dropdown badge next to the *A-X-L* brand. Features a live status dot, smooth open/close animations, and direct target selection:
      - `Master Server (Local ThinkPad)`
      - `Slave PC (Remote Workstation)`
      - `Android Kiosk (Galaxy A33)` (dynamically enabled only within the native Android Kiosk app, grayed out on desktop browsers)
      - `Chiudi Telemetria`
    - **Single Telemetry Monitor & Cyberpunk / One UI Music Player Predisposition:**
      - **Single Left-Panel Monitor:** Streamlined the telemetry experience by focusing on a single, highly readable monitor on the left of the central avatar, eliminating dual-monitor visual clutter on small displays.
      - **Music Player Stage Layout & Interactive Controls:** Integrated Samsung One UI-inspired Spotify Connect / Sonos LAN music player widget (`order: 1` left, Avatar `order: 2` center, Telemetry `order: 3` right) with dynamic album-art gradient theming (`AXL_MUSIC_ALBUM_THEME`), smooth marquee scrolling for long titles/artists/albums, clickable total/remaining time toggle, and Instagram-style double-tap heart gesture on the track metadata (`PUT /v1/me/library`) to save the playing song directly to Spotify Liked Songs.
    - **Status Banner Text Formatting (Dog Avatar Subtitle):** On mobile kiosk screens, `"STANDBY // PASSIVE SURVEILLANCE"` cleanly breaks onto two lines with `"PASSIVE SURVEILLANCE"` wrapped underneath at a compact `0.68rem` font, while the `"ACOUSTIC ARRAY"` capsule is scaled down (`0.52rem`) to completely prevent overlap with bottom action buttons.
    - **Adaptive Intelligent Footer Architecture (Desktop PC vs Kiosk/Mobile):**
      - **Desktop PC Mode (matches wireframe notewise -4):** Action controls `[ 🎙️ MIC: ATTIVO/MUTO ]` and `[ 💬 ASK ME... / ⏹️ STOP ]` are positioned at the top of the footer (one pinned left, one pinned right) directly above the full-width Biometric Status Bar (`SPEAKER ID: OWNER | CONFIDENCE: 0.985 | SECURITY: ADMIN / AUTH`), with the Dialogue Subtitles panel stretching across the entire width underneath.
      - **Mobile & Android Kiosk Mode (matches wireframe sketch 5):** Compact 2-row layout with the full-width Biometric Status Bar on Row 1, and on Row 2 Dialogue Subtitles on the left paired with a stacked vertical action column on the right.
    - **Glanceable Anti-Collision Telemetry & Multi-Tier Layouts (Kiosk 2x2 vs Server/Slave Integrated Dual-GPU):**
      - **Android Kiosk (Galaxy A33):** Symmetrical 2 rows x 2 columns grid (`cpu ram` / `gpu fan`) matching the native 4-metric nature of the device: Card 1 = `PROCESSOR (CPU)` (Exynos 1280 SoC, 8 Cores, device thermal, responsive load); Card 2 = `MEMORY (RAM)` (RAM used/total, % and free GB); Card 3 = `BATTERY SYSTEM` (Li-Ion 5000 mAh, AC/Battery status, level %); Card 4 = `WI-FI LINK` (Signal RSSI in dBm e.g. -65 dBm with Excellent/Good/Weak quality badge, removing cooling fan labels and negative RPMs). Fullscreen button is hidden as the app runs in hardware-level immersive fullscreen.
      - **Integrated Dual-GPU on Mobile Landscape:** Side-by-side 50%/50% rendering (`1fr 1fr` with `min-width: 0 !important; overflow: hidden !important;`) inside the GPU row of the slender 3-row layout (`cpu ram`, `gpu gpu`, `fan fan` banner at ~24px). Hardware name normalization (`formatGpuName`: e.g. `RTX 3050 Ti`, `Intel UHD`), streamlined badges (`dGPU`, `iGPU`), and balanced symmetrical rows for load % and VRAM, ensuring neither GPU overflows, dominates, or clips the other on small displays. Total panel height ~147-158px with zero scrolling.
      - **Desktop PC & Tablet Protection (No Micro-Columns):** Desktop PC (`body.client-desktop`) preserves its spacious, readable vertical stacked layout (`flex-direction: column`, font size `0.78rem`, full device names, full badges `DEDICATED`/`INTEGRATED`, full VRAM rows) inside the 2x2 card grid, protected from micro-column shrinkage.
      - **Hardware-Certified PCI Resolution (Zero Speculative Labeling):** Real-hardware resolution via `_resolve_linux_pci_gpu_name` (`lspci -s <slot>`) in both `telemetry_utils.py` and `slave_daemon.py`. Completely eliminates guesswork and hardcoded fallbacks (such as "Iris Xe" on UHD systems); detects real hardware (`Intel UHD Graphics`, `NVIDIA GeForce RTX 3050 Ti Laptop GPU`) with `"N/A"` as strict fallback when unverified.
      - **Live Master Server Mini-Sparklines (`#server-mini-telem`):** Tiny, live-updating progress bars placed directly under the header divider line on the right, providing an unobtrusive glance at the Master Server (`CPU`, `MEM`, `GPU`) with CPU temperature as the sole numeric readout (`XX°C`). Color-coded for load awareness (cyan normal, amber warning at 70%, pulsing red alert at 85% or temp >= 82°C). Intelligently hides when the full Server telemetry HUD is opened, and reappears when closed or when viewing Slave/Kiosk metrics. Powered by a background WebSocket heartbeat (`SERVER_TELEMETRY` every 2.5s) active only when UI clients are connected.
    - **Dynamic Subtitle Auto-Scaler ("Nota Kiosk"):** Real-time text-fitting engine that scales response font sizes (`reply-sm`, `reply-xs`, `reply-xxs`) based on text length (scaling dynamically at >100, >200, and >320 characters), preventing subtitle overflow and guaranteeing flawless readability on mobile kiosk screens.
    - **One-Way Security Mode Selector & Inspection (`MODE: FRIENDLY / RESTRICT / PARANOID ▾`):** Security selector dropdown showing all 3 security tiers. In `FRIENDLY`, options are active and selectable to lock into `RESTRICT` or `PARANOID`. In protected modes, the popup opens to display the 3 options in grayed-out/locked state (`🔒`), preventing unauthorized manual downgrades while explaining that only the verified Owner voice can unlock the system.
    - **A-X-L Cyberpunk Gear Menu (`#settings-btn`):** High-tech animated gear icon opening a dropdown menu with custom cyberpunk SVG icons for rapid reload, Master IP configuration, instant WebSocket reconnect, UI language switcher, and clean Kiosk exit (`exitKiosk()`).
    - **Real-Time Playback Synchronization & Tactical STOP Button:** When A-X-L speaks, the ASK ME button transforms dynamically into an interactive pulsating red `STOP` button. The server keeps `SPEAKING` state active for the *exact, complete duration of the physical audio playback* (paced streaming with lead buffer). Pressing STOP immediately halts network streaming, purges server audio buffers, and transmits `"STOP"` to the client peripheral (triggering hardware `AudioTrack.flush()` on Android Kiosk and `sd.stop()` on PC), silencing A-X-L instantaneously. Acoustic feedback loops (microphone hearing A-X-L's own speaker) are fully inhibited during vocal playback, ensuring long replies are never cut short.
    - **Universal Multi-GPU Support:** Detects any combination of dedicated (NVIDIA RTX/GTX via `nvidia-smi`, AMD Radeon, Intel Arc) and integrated GPUs (Intel UHD/Iris Xe, AMD Radeon APU) across desktops and hybrid dual-GPU laptops, displaying individual card loads, thermals, frequencies, and VRAM.
    - **Tactical MUTE Button & Voice Protocol:** Dedicated rounded action button above `SPEAKER ID` with dynamic cyan glow (`MIC: ATTIVO`) and pulsing red alert state (`MIC: MUTO`). Supports voice command muting ("AXL muto", "disattiva microfono") which drops incoming WebSocket PCM packets at the network layer. **Strict Security Constraint:** Unmuting can ONLY be performed by physically tapping the UI button, preventing malicious voice overrides.
    - **"ASK ME..." Push-to-Ask Button:** Large action button opposite the MIC button that starts listening without saying the wake-word (`ASK_START` WebSocket message → `AudioPipeline.force_listen()`). Its colour follows the security mode (green in `friendly`, orange in `restrict`, red in `paranoid`); speaker verification still applies in protected modes. Strictly disabled and unclickable while microphone mute is active (ensuring total audio sensor silence until explicitly unmuted via the MUTE button); it is also disabled while A-X-L is listening/thinking/speaking. MIC and ASK ME are sized for easy visibility/tapping on the kiosk.
    - **Live Security Mode Voice Synchronization:** Real-time bi-directional sync: commands like "passa in modalità paranoica" or "metti restrict" update `speaker_verifier.py`, `os.environ`, and instantly broadcast WebSocket events to update the UI badge without reload.
    - **Modernized Hardware Telemetry Panel:** Redesigned in a 2x2 glassmorphic card grid with rounded corners (`border-radius: 16px-20px`), dedicated monitor cards for CPU core load, RAM memory, dedicated & integrated GPUs, and cooling fans with rounded progress bars, preserving A-X-L's cyberpunk palette.
    - **Dynamic Split-Stage Layout & Live/Offline Telemetry:** Responsive stage geometry that prevents visor-to-subtitle overlap across all aspect ratios, cleanly hides/shows the telemetry panel on toggle, and streams live hardware telemetry (with strict `N/A` fallback, zero simulated numbers, and instant `OFFLINE` badge states whenever a node daemon or WebSocket disconnects/suspends).
- **Workstation Slave Daemon (`slave_node/slave_daemon.py`):**
  - Standalone lightweight daemon running on Fedora or Windows workstations on port `8001`.
  - Exposes real-time hardware telemetry (`psutil`: CPU load, RAM usage, storage, thermal sensors, battery status).
  - Handles authenticated automation webhooks (`/execute`) for commands like `lock_screen`, `sleep`, `mute`, and application launching triggered by A-X-L.
- **Server Admin Console (`master_server/src/console_manager.py`):**
  - Interactive Minecraft-style terminal REPL running alongside the Master Server for power users and debugging (`/help`, `/status`, `/ask`, `/speak`, `/mode`, `/mute`, `/unmute`, `/telem`, `/spotify`, `/tasks`, `/calendar`, `/audio`, `/memory`, `/clear_memory`).
  - Displays the Master Server `PID` and OS at startup, inside `/status`, and via `/pid` (which prints the cross-platform `PID`, OS/Python version, and the exact external terminate command such as `kill <PID>` on Linux/macOS or `taskkill /PID <PID> /F` on Windows).
  - Runtime power-user inspection and control: `/brain [auto|smart|fast|<model>]` (live model/routing switch without editing `.env`), `/quota` (local per-model RPM/RPD/token tracking & active `429` cooldowns), `/loglevel [debug|info|warning|error]`, `/clients` (audio link, connected UI WebSockets with peer IP, and Slave PC health), and `/uptime` (server uptime, PID, and process RAM/CPU usage).
