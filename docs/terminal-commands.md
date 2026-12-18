# Terminal Admin Commands (Server Console REPL)

The A-X-L Master Server (`python src/main.py`) runs an interactive **Admin Console REPL** (Minecraft-server style) directly in the host terminal (`master_server/src/console_manager.py`).

Because anyone typing in the console has physical or SSH access to the Master machine, it operates with **full Administrator privileges**:
- **Biometric Bypass:** Commands bypass voice verification and `restrict` / `paranoid` blocks.
- **Visor HUD Sync:** Every actionable command (except `/help`, `/clear`, `/status`, and `/stranger_test`) broadcasts an `AUTH_EVENT` (`identity="ADMIN_TERMINAL"`, `score=1.0`, `authorized=True`) to the Visor UI.
- **Bilingual Aliases:** Commands and subcommands accept both **English** and **Italian** aliases.
- **Implicit `/ask`:** Typing plain text **without** a leading `/` automatically forwards it as `/ask <text>`.

---

## 1. Command Reference Summary

| Action | Commands & Aliases | Quick Syntax |
|---|---|---|
| **Speak via TTS** | `/speak`, `/say`, `/answer`, `/parla`, `/rispondi` | `/speak [--en\|--it] <text>` |
| **Ask Gemini** | `/ask`, `/query`, `/q`, `/chiedi`, `/domanda` | `/ask <question>` *(or plain text without `/`)* |
| **Stop Speech** | `/stop`, `/halt`, `/zitto`, `/taci` | `/stop` |
| **Stranger Test** | `/stranger_test`, `/stranger`, `/test_stranger` | `/stranger_test [--paranoid\|--restrict] [query]` |
| **Security Mode** | `/mode`, `/security`, `/modalita`, `/sicurezza` | `/mode <friendly\|restrict\|paranoid>` |
| **Mute / Unmute** | `/mute`, `/muto` • `/unmute`, `/smuta` | `/mute` • `/unmute` |
| **Audio Client** | `/audio` | `/audio <status\|kick>` |
| **Visor Telemetry** | `/telem`, `/telemetry`, `/telemetria` | `/telem <server\|slave\|kiosk\|off>` |
| **Spotify & Sonos** | `/spotify`, `/music`, `/musica` | `/spotify <subcmd>` *(see Section 5)* |
| **Google Tasks** | `/tasks`, `/task`, `/compiti`, `/promemoria`, `/todo` | `/tasks <add\|list\|done\|remove\|clear>` *(see Section 6)*|
| **Google Calendar** | `/calendar`, `/cal`, `/calendario` | `/calendar <add\|list\|remove>` *(see Section 6)*|
| **Brain / Model** | `/brain`, `/model` | `/brain [auto\|smart\|fast\|<model_id>]` |
| **API Quota** | `/quota` | `/quota` |
| **Gemini Memory** | `/memory`, `/memoria`<br>`/clear_memory`, `/reset_memory`, `/forget`, `/dimentica`, `/pulisci_memoria` | `/memory [status\|clear]`<br>`/clear_memory` |
| **System Status** | `/status`, `/info`, `/stato` | `/status` |
| **Process ID** | `/pid` | `/pid` |
| **Connected Clients** | `/clients` | `/clients` |
| **Uptime & Resources** | `/uptime` | `/uptime` |
| **Log Verbosity** | `/loglevel`, `/log` | `/loglevel [debug\|info\|warning\|error\|critical]` |
| **Clear Terminal** | `/clear`, `/cls` | `/clear` |
| **Help** | `/help`, `/h`, `/?`, `/aiuto` | `/help` |

---

## 2. Speech & Cognitive Queries

### `/speak` (`/say`, `/answer`, `/parla`, `/rispondi`)
Synthesizes text via [`tts_engine.py`](../master_server/src/tts_engine.py) and plays it on the active audio client, while broadcasting `[Admin Console]` subtitles to the Visor UI.
- **Auto Language Detection:** Uses **Diego** (`it-IT-DiegoNeural`) as the primary voice for both Italian and English (keeping a consistent voice identity), while detected language drives text normalization and selects the offline fallback (**Pocket TTS `giovanni`** for IT, **Piper `Bryce`** for EN) if Diego is unavailable.
- **Language Override Flags:** Force a specific voice with `--en` / `-en` or `--it` / `-it`:
  ```text
  /speak Ciao A-X-L, prova dell'altoparlante.
  /speak Welcome back, all core systems are operational.
  /speak --en Ciao mondo
  /speak --it Hello world
  ```
- If no audio client is connected (or synthesis fails), prints `[Console] Notice: No audio client connected or synthesis failed.`

### `/ask` (`/query`, `/q`, `/chiedi`, `/domanda`)
Runs a query through the unified **Two-Tiered Cognitive Pipeline** (Local Fast-Path → Gemini Cloud fallback) with `ADMIN_TERMINAL` privileges (`score=1.0`, `authorized=True`), auto-detects language, prints `[A-X-L Reply]`, and speaks the answer.
```text
/ask Che ore sono?
/ask Explain how cosine similarity works
Che tempo fa a Roma?        # Plain text without '/' runs /ask automatically
```

### `/stop` (`/halt`, `/zitto`, `/taci`)
Aborts A-X-L's active vocal playback immediately and flushes audio buffers.

---

## 3. Security, Biometric Testing & Audio Control

### `/stranger_test` (`/stranger`, `/test_stranger`)
Simulates an unauthorized speaker turn (`STRANGER_TERMINAL`, `sim_score=0.20`) to test biometric distrust, Visor `ALERT` / `SECURITY BREACH` strobe HUD, and canine hostility without modifying the server's global security mode.
- **Mode Flags:**
  - `--paranoid` / `-p`: Force `paranoid` simulation for this turn.
  - `--restrict` / `-r`: Force `restrict` simulation for this turn.
  - *(Default if omitted)*: Uses the current mode if it is `restrict` or `paranoid`; otherwise defaults to `restrict`.
- **Default Query:** If no query is provided, defaults to `"Chi sei?"`.
```text
/stranger_test
/stranger_test --paranoid metti in muto
/stranger -r open Spotify
```

### `/mode` (`/security`, `/modalita`, `/sicurezza`)
Updates `AXL_SECURITY_MODE` at runtime and syncs the Visor UI badge:
- **`friendly`:** `friendly`, `amichevole`, `amico`, `aperta`
- **`restrict`:** `restrict`, `restrittiva`, `sicura`
- **`paranoid`:** `paranoid`, `paranoica`, `massima`
```text
/mode paranoid
/modalita amichevole
```

### `/mute` (`/muto`) & `/unmute` (`/smuta`)
Controls microphone listening at the network layer:
- `/mute` / `/muto`: Disables microphone listening via the fast-path command (English alias responds in English; Italian alias responds in Italian).
- `/unmute` / `/smuta`: Clears `is_muted`, broadcasts `MUTE_STATE` (`muted: false`) and a `TRANSCRIPT` with canine SFX to the Visor UI.

### `/audio`
Inspects or disconnects the `/ws/audio` PCM stream client:
- `/audio status` *(aliases: `info`, `stato`)*: Shows `host:port` of the active audio source.
- `/audio kick` *(aliases: `disconnect`, `stacca`)*: Gracefully closes the active `/ws/audio` WebSocket (code `1000`, reason `"Kicked by server admin"`).

---

## 4. Visor Telemetry

### `/telem` (`/telemetry`, `/telemetria`)
Opens or closes the hardware telemetry panel on the Visor UI:
- `/telem server` *(alias: `master`)* — Master Server metrics
- `/telem slave` *(alias: `pc`, also the **default** if no argument is given)* — Workstation Slave metrics
- `/telem kiosk` *(alias: `android`)* — Android Kiosk metrics
- `/telem off` *(aliases: `chiudi`, `hide`, `close`)* — Closes the telemetry panel

---

## 5. Spotify Connect & Sonos LAN (`/spotify`, `/music`, `/musica`)

Full administrative control over Spotify Connect and local Sonos SSDP/UPnP speakers:

| Subcommand & Aliases | Syntax & Behavior |
|---|---|
| `status` / `stato` *(default)* | Shows `.env` configuration status, OAuth authentication state, Redirect URI, and current track if authenticated. |
| `devices` / `speakers` / `ls` / `list` / `dispositivi` | Lists available Spotify Connect & LAN speakers (Sonos or others). |
| `pair` / `accoppia` / `zeroconf` | Starts a 60-second Spotify Zeroconf pairing flow. |
| `sonos-accounts` / `accounts` / `sn` | Inspects Sonos room/IP, active queue (`sid`, `sn`, `token`), `SONOS_SPOTIFY_SN`, and linked account slots. |
| `sonos-test <sn_number>` | Plays a quiet (`vol=8`) test track (*Waterloo ABBA*) on the Sonos coordinator using slot `<sn_number>` (`1`, `2`, ...) to identify which Spotify account belongs to which slot. |
| `now` / `current` / `playing` | Displays the currently playing track/artist/device. |
| `play` / `riproduci` | Without args: resumes playback. With `<query> [--on <speaker>]`: searches Spotify and plays on the target speaker. |
| `transfer` / `move` / `sposta <speaker>` | Transfers active playback to `<speaker>`. |
| `pause` / `stop` / `pausa` `[speaker]` | Pauses playback. |
| `resume` `[speaker]` | Resumes playback. |
| `next` `[speaker]` | Skips to the next track. |
| `prev` / `previous` `[speaker]` | Returns to the previous track. |
| `restart` / `rewind` `[speaker]` | Restarts the current track from `0:00`. |
| `loop` / `repeat` / `ripeti` `[mode] [speaker]` | Sets repeat mode: `track` (`song`, `canzone`, `brano`), `context` (`playlist`, `album`), `off`, or `toggle` (`cycle`, **default** if omitted). |
| `vol` / `volume` `<level> [--on <speaker>]` | Sets volume (`0`–`100`), `up` (`+`), `down` (`-`), or `mute`. Target speaker can also be passed as a second positional argument without `--on`. |

```text
/spotify status
/spotify devices
/spotify play Daft Punk --on salotto
/spotify transfer cucina
/spotify loop track
/spotify vol 35 --on sonos
/spotify vol down salotto
/spotify sonos-accounts
/spotify sonos-test 1
```

---

## 6. Tasks & Calendar
Note: Right now a Google calendar API KEY is needed

### `/tasks` (`/task`, `/compiti`, `/promemoria`, `/todo`)
Persisted in `master_server/data/tasks.json` (defaults to `list` if no subcommand is given):
- `add` (`new`, `aggiungi`, `crea`) `<description>` — Adds a new task.
- `list` (`ls`, `show`, `lista`, `elenco`) `[--all | -a]` — Lists today's pending tasks (or all pending tasks with `--all` / `-a`).
- `done` (`complete`, `fatto`, `completa`) `<id>` — Marks task `#id` as completed.
- `remove` (`rm`, `delete`, `elimina`, `rimuovi`) `<id>` — Deletes task `#id`.
- `clear` (`pulisci`) — Removes all completed tasks.

### `/calendar` (`/cal`, `/calendario`)
Persisted in `master_server/data/calendar.json` (defaults to `list` if no subcommand is given):
- `add` (`new`, `aggiungi`, `crea`) `<title> [YYYY-MM-DD HH:MM | HH:MM]` — Saves the event locally **and** broadcasts a WebSocket `INTENT` (`add_calendar_event`) to the Android Kiosk, which inserts it into Android/Google Calendar via `CalendarContract.Events`.
- `list` (`ls`, `show`, `lista`, `elenco`) `[--all | -a]` — Lists today's events (or all scheduled events with `--all` / `-a`).
- `remove` (`rm`, `delete`, `elimina`, `rimuovi`) `<id>` — Deletes event `#id`.

```text
/tasks add Comprare il pane
/tasks list --all
/tasks done 1
/calendar add Dentista 2026-11-12 15:30
/calendar add Allenamento 18:00
```

---

## 7. Brain Routing, API Quota & Conversational Memory

### `/brain` (`/model`)
- `/brain` *(no arguments)*: Prints active provider, configured providers, routing mode, active model, fast/smart defaults, `offline_only` state, local LLM URL, and any active cooldowns.
- `/brain <auto | smart | fast | model_id>`: Switches routing mode or pins a specific model live at runtime and persists to `data/brain_config.json`.
- `/brain provider <gemini | openai | claude | local>`: Hot-swaps the active LLM provider while preserving conversational memory.
- `/brain fallback <on | off | order p1,p2,...>`: Enables/disables opt-in automatic cross-provider fallback when the active provider fails or hits quota limits.
- `/brain local-models`: Queries `GET /v1/models` on your configured local engine (Ollama / LM Studio / `llama.cpp`) and lists installed models.
- `/brain local-url <url>`: Sets the OpenAI-compatible local endpoint (e.g. `http://127.0.0.1:11434/v1` or `http://<slave-ip>:11434/v1`).
- `/brain offline <on | off>`: Toggles strict `AXL_OFFLINE_ONLY` mode (disables `web_search`, weather, air quality, and cloud Spotify while keeping local tools active).

### `/quota`
Displays a per-model report of locally tracked usage since server startup (resets at midnight):
- `RPM` (used / limit when known), `RPD` (used / limit when known)
- `in` / `out` token counts
- `429` rate-limit hit count and active `[COOLDOWN Xs]` timers

### `/memory` (`/memoria`) & `/clear_memory`
`AXLBrain` keeps up to `max_history_turns` (default 8 turns / 16 messages) in RAM (`text_history`), preserved across provider switches:
- `/memory` or `/memory status` (`info`, `stato`): Shows active turns and message count (`turns/max_history_turns`).
- `/memory clear` (`reset`, `pulisci`, `dimentica`) or `/clear_memory` (`/reset_memory`, `/forget`, `/dimentica`, `/pulisci_memoria`): Clears `text_history` and resets the conversational session.

---

## 8. Diagnostics & Utility Commands

- **`/status` (`/info`, `/stato`):** Prints Master PID & OS, active security mode, microphone state, telemetry HUD state, active `/ws/audio` link, connected Visor count + node tags, and enrolled biometric voice profiles.
- **`/pid`:** Prints Master Server `PID`, OS + kernel release, Python version, and the exact external termination command (`kill <PID>` on Linux/macOS, `taskkill /PID <PID> /F` on Windows).
- **`/clients`:** Inspects `/ws/audio`, probes the Slave PC `/health` endpoint (`AXL_SLAVE_URL`, default `http://127.0.0.1:8001`), and lists every connected `/ws/ui` client with its `[node_tag]`, role (`Kiosk Service`, `Android Kiosk`, or `Browser`), and `IP:port`.
- **`/uptime`:** Displays server uptime (`Hh Mm Ss`), start timestamp, `PID`, process RSS RAM (`MB`), CPU `%`, and Python version.
- **`/loglevel` (`/log`) `[level]`:** Without args, prints the current root log level. With an argument (`debug`, `info`, `warning`/`warn`, `error`, `critical`), updates log verbosity at runtime.
- **`/clear` (`/cls`):** Clears the terminal screen (`clear` on Linux/macOS, `cls` on Windows).
- **`/help` (`/h`, `/?`, `/aiuto`):** Prints the built-in command manual.
