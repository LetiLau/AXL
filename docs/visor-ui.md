# Cybernetic Visor Web UI (`master_server/web_ui/`)

The Cybernetic Visor is served by FastAPI at `http://<master-ip>:8000/ui` and synchronized in real time over WebSocket `/ws/ui`. It powers both desktop browsers (`// NODE-n`) and the Galaxy A33 Android Kiosk (`// KIOSK`).

---

## 1. HUD States & AMOLED Protection

### Tactical States
- **`IDLE`:** Passive surveillance standby.
- **`LISTENING`:** Wake-word or `ASK ME...` triggered; capturing user speech.
- **`THINKING`:** Cognitive inference (Fast-Path or Gemini).
- **`SPEAKING`:** Vocal playback active with audio visualizer; mic input inhibited.
- **`ALERT`:** Biometric breach / stranger warning in `restrict` or `paranoid` mode.

### AMOLED Burn-In & Power Saving
Designed for the Galaxy A33 Super AMOLED display:
- Periodically shifts UI coordinates to prevent pixel burn-in.
- Enters subdued power-saving dimming after **45 seconds** of idle inactivity (passive telemetry updates do not reset the idle timer).
- Wakes instantaneously on wake-word detection, voice activity, touch, or mouse movement.

---

## 2. Top Header Bar

The header uses an explicit **3-column anti-collision CSS Grid** (`auto 1fr auto`):
- **Left:** *A-X-L* brand badge + **Unified Telemetry Dropdown (`[TELEM: OFF ▾]`)** to switch between:
  - `Master Server` (Local ThinkPad)
  - `Slave PC` (Remote Workstation)
  - `Android Kiosk` (enabled only inside the native Android Kiosk app)
  - `Close Telemetry`
- **Center:** Tactical clock physically pinned to the center column (`justify-self: center`) so side controls never overlap on narrow screens.
- **Right:**
  - **One-Way Security Mode Selector (`MODE: FRIENDLY / RESTRICT / PARANOID ▾`):** In `FRIENDLY`, all 3 tiers are selectable. In `RESTRICT` or `PARANOID`, the menu opens with options locked (`🔒`) to prevent unauthorized manual downgrades—only the verified Owner voice (or Admin Console) can downgrade.
  - **Cyberpunk Gear Menu (`#settings-btn`):** Quick actions for page reload, Master IP configuration (Kiosk), instant WebSocket reconnect, UI language toggle (`IT`/`EN`),`show/unshow live transcript` , and clean Kiosk exit (`exitKiosk()`).
- **Live Master Mini-Sparklines (`#server-mini-telem`):** Compact `CPU`, `MEM`, `GPU` bars + CPU temperature (`XX°C`) positioned under the right header divider. Color-coded (cyan normal, amber ≥70%, pulsing red ≥85% or ≥82°C). **Clicking it opens the full Server telemetry card**; it auto-hides when the full Server card is already open.

---

## 3. Stage Panels: Music Player & Telemetry

### 3.1 Music Player Widget (One UI-Inspired)
Positioned on the left of the central avatar (`order: 1` Music, `order: 2` Avatar, `order: 3` Telemetry):
- **Dynamic Album-Art Gradient:** Extracts colors from the active track cover when `AXL_MUSIC_ALBUM_THEME=true` in `.env`.
- **Marquee & Time Toggle:** Smooth scrolling for long titles/artists/albums; **tap the duration to toggle total vs. remaining time**.
- **Double-Tap Heart:** Double-tapping track metadata saves the current song to Spotify Liked Songs (`PUT /v1/me/library`).
- **Disallowed State Awareness:** Previous, Next, Seek Bar, Loop, and Shuffle controls automatically reflect Spotify playback restrictions (grayed out/disabled when disallowed by the current context/tier).

### 3.2 Hardware Telemetry Cards
- **Android Kiosk (2×2 Grid):**
  1. `PROCESSOR (CPU)` — SoC load & thermal
  2. `MEMORY (RAM)` — Used / total GB & percentage
  3. `BATTERY SYSTEM` — Level %, AC/Battery charging state
  4. `WI-FI LINK` — Signal RSSI (dBm) with quality badge
- **Server / Slave Multi-GPU Layout:**
  - Automatically detects dedicated (NVIDIA via `nvidia-smi`, AMD Radeon, Intel Arc) and integrated GPUs (Intel UHD/Iris Xe, AMD APU) with hardware-certified PCI naming (`lspci -s <slot>`).
  - **Mobile Landscape:** Compact 3-row layout with 50%/50% side-by-side GPU cards (`dGPU` / `iGPU`) and zero scrolling.
  - **Desktop (`body.client-desktop`):** Spacious 2×2 stacked cards with full device names, `DEDICATED`/`INTEGRATED` badges, and VRAM bars.
  - **Strict Honesty:** Unreachable nodes display `OFFLINE` badges; unavailable sensors show `N/A` (never simulated numbers).

---

## 4. Adaptive Footer, Subtitles & Action Buttons

- **Desktop PC Layout:** `MIC` (left) and `ASK ME...` / `STOP` (right) sit above the full-width Biometric Status Bar (`SPEAKER ID | CONFIDENCE | SECURITY`), with Dialogue Subtitles spanning full width below.
- **Mobile / Kiosk Layout:** Full-width Biometric Status Bar on Row 1; Dialogue Subtitles on the left paired with a stacked vertical button column on the right on Row 2.
- **Dynamic Subtitle Auto-Scaler:** Automatically scales response font size (`reply-sm`, `reply-xs`, `reply-xxs`) at `>100`, `>200`, and `>320` characters to prevent overflow on small screens.
- **Tactical `MIC: ATTIVO / MUTO` Button:** Cyan when active, pulsing red when muted. Voice commands can mute the mic, but **unmuting is strictly restricted to physically tapping this UI button**.
- **`ASK ME...` Push-to-Ask Button:** Color-coded by active security tier (green `friendly`, orange `restrict`, red `paranoid`). Triggers listening immediately without the wake-word (`ASK_START`). Disabled when muted or busy.
- **Pulsating Red `STOP` Button:** Replaces `ASK ME...` while A-X-L is speaking. Tapping it immediately aborts server audio streaming, flushes server buffers, and sends `"STOP"` to flush hardware playback (`AudioTrack.flush()` on Android, `sd.stop()` on PC).
- **Toast Notifications:** Non-intrusive HUD notifications for system events, connection changes, and command confirmations.
