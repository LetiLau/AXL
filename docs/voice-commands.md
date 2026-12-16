# Voice Commands & Cognitive Tools

A-X-L supports bilingual (**Italian** and **English**) voice interaction, combining ultra-fast local intent matching with Gemini Automatic Function Calling (AFC).

---

## 1. Wake-Word Activation

Say **"AXL"** (pronounced **`ÀK-səl`** or **`ÀK-s'l`**, without the *e*).

- **Threshold tuning:** Configured via `AXL_WAKEWORD_THRESHOLD` in `master_server/.env` (default: `0.48`).
  - Raise to `0.50`–`0.55` if conversational words trigger false positives.
  - Lower to `0.30`–`0.35` if you have to speak too loudly to trigger it.
- **Hands-free alternative:** Use the **`ASK ME...`** button on the [Visor UI](visor-ui.md) to trigger listening without saying the wake-word.

---

## 2. Tier 1: Local Fast-Path Commands (`< 5 ms`, Offline)

Deterministic daily utilities are intercepted locally in `master_server/src/commands.py` without querying Gemini:

| Category | Example Voice Commands (IT / EN) | Action |
|---|---|---|
| **Timers** | *"Metti un timer di 5 minuti per la pasta"* / *"Set a 5 minute timer"* | Triggers `set_timer` and dispatches `AlarmClock.ACTION_SET_TIMER` to Android Kiosk. |
| **Alarms** | *"Sveglia alle 07:30"* / *"Set an alarm for 7:30"* | Triggers `set_alarm` and dispatches `AlarmClock.ACTION_SET_ALARM` to Android Kiosk. |
| **Clock & Date** | *"Che ore sono?"*, *"Che giorno è oggi?"*, *"Che giorno sarà venerdì prossimo?"* | Responds immediately using system clock and relative date parser. |
| **Microphone Mute** | *"Vai in muto"*, *"Disattiva microfono"* | Drops incoming PCM packets (`set_mute_mode(True)`). **Unmuting requires tapping the physical UI button.** |
| **Security Mode** | *"Passa in modalità paranoica"*, *"Metti restrict"*, *"Modalità amichevole"* | Updates `AXL_SECURITY_MODE` live (subject to Owner biometric verification) and syncs the Visor UI. |
| **Telemetry HUD** | *"Mostra telemetria server"*, *"Mostra telemetria slave"*, *"Chiudi telemetria"* | Opens or closes the requested telemetry panel on the Visor UI. |
| **Music Quick Controls** | *"Metti in pausa"*, *"Prossima canzone"*, *"Alza il volume"*, *"Metti in loop"* | Executes immediate playback actions via Spotify Connect / Sonos UPnP. |

---

## 3. Tier 2: Gemini Cognitive Tools (AFC)

Complex requests, multi-step intents, and general knowledge queries are handled by `brain_gemini.py` using registered Python tools in `master_server/src/commands.py`:

### 3.1 Music & Multi-Room Audio (`spotify_controller.py`)
- **`play_music(query, target, kind, volume)`:** Searches Spotify (`track`, `artist`, `album`, `playlist`) and plays or transfers playback to any named Wi-Fi speaker (e.g., Sonos rooms *"Salotto"* / *"Sala"* discovered via local SSDP/UPnP + fuzzy matching), PC, or Android Kiosk/Bluetooth output.
- **`media_control(action, target, volume, repeat_mode)`:** Supports `play`, `pause`, `next`, `previous`, `restart`, `loop`/`repeat` (`track`, `context`, `off`), `volume_up`/`down`/`set_volume`, and `transfer`.
- **`list_music_devices()` & `get_now_playing()`:** Lists active Spotify Connect & Sonos LAN speakers and reports the currently playing track (with Sonos UPnP fallback).
- **Selective Auto-Ducking:** Automatically lowers room speaker volume (`AXL_DUCK_VOLUME`) while A-X-L speaks, without affecting phones or headphones.

### 3.2 Weather, Air Quality & Web Search
- **`get_weather(city, days)`:** Live & multi-day forecasts via **Open-Meteo** (ECMWF/ICON models, zero API keys). Falls back to `AXL_DEFAULT_CITY` when no city is spoken.
- **`get_air_quality(city, days)`:** European AQI and pollutant breakdown via Open-Meteo.
- **`web_search(query)`:** Real-time grounded web lookup via Google Search for news, sports scores, and live events.

### 3.3 Tasks & Calendar
- **`add_task(text)`, `list_tasks()`, `complete_task(task_id)`:** Persistent local task list stored in `master_server/data/tasks.json`.
- **`create_calendar_event(title, date_time, description)` & `get_calendar_events(today_only)`:** Persists events in `master_server/data/calendar.json` and dispatches `CalendarContract.Events` Intents to the Android Kiosk for Google/Samsung Calendar sync.

### 3.4 Workstation Automation & Telemetry
- **`execute_slave_command(command, target)`:** Dispatches authenticated payloads to `slave_node` (`lock_screen`, `sleep`, `mute`, app launching).
- **`get_server_telemetry()`, `get_slave_telemetry(target)`, `toggle_telemetry_hud(show, target)`:** Queries or displays live hardware metrics.

### 3.5 Biometric Voice Enrollment
- **`enroll_voice_profile(profile_name)`:** Starts interactive 3-take voice enrollment for recalibrating `owner` or adding friends. See [Security & Voice Enrollment](biometrics.md).

---

## 4. Dynamic Model Escalation

When `GEMINI_AUTO_ROUTING=true`:
- Standard queries run on `GEMINI_MODEL` (default `gemini-3.5-flash-lite`).
- Coding, math/exam reasoning, detailed explanations, or explicit phrases (*"usa hydrogen"*, *"ragiona bene"*) automatically escalate to `GEMINI_PRO_MODEL` (default `gemini-4-hydrogen`).

---

## 5. Behavioral Guardrails & Canine SFX

- **Tool Invocation Integrity:** Gemini is instructed to call action tools (`set_timer`, `set_alarm`, etc.) **only** on explicit commands—never on jokes or metaphors—and is forbidden from claiming an action succeeded unless the tool actually executed.
- **Ambient Noise Fallback:** If the wake-word triggers on background noise without a clear utterance, `TRANSCRIPT:` defaults cleanly to `"[Suono/Rumore ambientale]"` without leaking internal prompt tags to the HUD.
- **Canine SFX Palette:** Vocal replies use strictly 3 canonical non-verbal tags (`*Bark*`, `*Growl*`, `*Pant*`), which `tts_engine.py` converts into 16 kHz PCM samples (`bark.wav`, `growl.wav`, `pant.wav`) rather than reading stage directions aloud. Compound menacing tags (e.g., `*GRRR-WOOF!*`) map strictly to `growl.wav`.
