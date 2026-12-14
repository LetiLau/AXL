/**
 * A-X-L CYBERNETIC VISOR // HUD CLIENT ENGINE
 * Handles:
 * 1. WebSocket link to Master Server (/ws/ui)
 * 2. 60FPS Canvas Visor Animation (Idle, Listening, Thinking, Speaking, Alert)
 * 3. Biometric telemetry & Live Subtitles
 * 4. Real-Time & Fallback Hardware Telemetry HUD Panel
 * 5. One-Way Security Mode Lock (Friendly -> Restrict / Paranoid)
 * 6. OLED Pixel-Shifting anti-burn-in protection (Samsung Galaxy A33)
 */

(function () {
    "use strict";

    // --- DOM Elements ---
    const body = document.body;
    const visorVideo = document.getElementById("visor-video");
    const canvas = document.getElementById("visor-canvas");
    const ctx = canvas ? canvas.getContext("2d") : null;
    const clockTime = document.getElementById("clock-time");
    const clockDate = document.getElementById("clock-date");
    const brandNodeTag = document.getElementById("brand-node-tag");
    const secModeBadge = document.getElementById("sec-mode-badge");
    const secModeLabel = document.getElementById("sec-mode-label");
    const modeSelectorPopup = document.getElementById("mode-selector-popup");
    const connStatus = document.getElementById("connection-status");
    const connStatusText = document.getElementById("connection-status-text");
    const connBadge = connStatus; // alias for backwards compatibility
    
    // Unified Telemetry Selector Elements
    const telemBtn = document.getElementById("telem-btn");
    const telemBtnLabel = document.getElementById("telem-btn-label");
    const telemPopup = document.getElementById("telem-popup");
    const telemPopupHeader = document.getElementById("telem-popup-header");
    const telemOptServer = document.getElementById("telem-opt-server");
    const telemOptServerLabel = document.getElementById("telem-opt-server-label");
    const telemOptSlave = document.getElementById("telem-opt-slave");
    const telemOptSlaveLabel = document.getElementById("telem-opt-slave-label");
    const telemOptKiosk = document.getElementById("telem-opt-kiosk");
    const telemOptKioskLabel = document.getElementById("telem-opt-kiosk-label");
    const telemOptClose = document.getElementById("telem-opt-close");
    const telemOptCloseLabel = document.getElementById("telem-opt-close-label");

    // Legacy button aliases for backwards compatibility
    const serverTelemBtn = telemOptServer;
    const slaveTelemBtn = telemOptSlave;
    const kioskTelemBtn = telemOptKiosk;
    const telemetryBtn = telemBtn;

    // Primary Telemetry HUD Panel (Left)
    const telemetryPanel = document.getElementById("telemetry-panel");
    const telemCloseBtn = document.getElementById("telem-close-btn");
    const telemTitle = document.getElementById("telem-title");
    const telemNodeBadge = document.getElementById("telem-node-badge");
    const telemCpuUsage = document.getElementById("telem-cpu-usage");
    const telemCpuTemp = document.getElementById("telem-cpu-temp");
    const telemCpuFreq = document.getElementById("telem-cpu-freq");
    const telemCpuCores = document.getElementById("telem-cpu-cores");
    const telemCpuBar = document.getElementById("telem-cpu-bar");
    const telemRamUsed = document.getElementById("telem-ram-used");
    const telemRamTotal = document.getElementById("telem-ram-total");
    const telemRamFree = document.getElementById("telem-ram-free");
    const telemRamPct = document.getElementById("telem-ram-pct");
    const telemRamBar = document.getElementById("telem-ram-bar");
    const telemGpuList = document.getElementById("telem-gpu-list");
    const telemGpuGlobalTemp = document.getElementById("telem-gpu-global-temp");
    const telemFanRpm = document.getElementById("telem-fan-rpm");
    const telemFanUnit = document.getElementById("telem-fan-unit");
    const telemFanStatus = document.getElementById("telem-fan-status");
    const telemFanLabel = document.getElementById("telem-fan-label");
    const telemFanSubval = document.getElementById("telem-fan-subval");
    const telemFanCardTitle = document.getElementById("telem-fan-card-title");
    const telemCpuCardTitle = document.getElementById("telem-cpu-card-title");
    const telemCpuSub1Lbl = document.getElementById("telem-cpu-sub1-lbl");
    const telemCpuSub2Lbl = document.getElementById("telem-cpu-sub2-lbl");
    const telemRamCardTitle = document.getElementById("telem-ram-card-title");
    const telemGpuCardTitle = document.getElementById("telem-gpu-card-title");

    // Master Server Mini Sparklines Elements (Sub-Header Sliders)
    const serverMiniTelem = document.getElementById("server-mini-telem");
    const miniCpuLabel = document.getElementById("mini-cpu-label");
    const miniCpuFill = document.getElementById("mini-cpu-fill");
    const miniCpuTemp = document.getElementById("mini-cpu-temp");
    const miniGpuFill = document.getElementById("mini-gpu-fill");
    const miniMemFill = document.getElementById("mini-mem-fill");

    const stateLabel = document.getElementById("visor-state-label");
    const stateSub = document.getElementById("visor-sub-label");
    const speechBubble = document.getElementById("axl-speech-bubble");
    const bubbleText = document.getElementById("axl-bubble-text");
    const bioIdentity = document.getElementById("bio-identity");
    const bioScoreBar = document.getElementById("bio-score-bar");
    const bioScoreText = document.getElementById("bio-score-text");
    const bioAuthStatus = document.getElementById("bio-auth-status");
    const userTranscript = document.getElementById("user-transcript");
    const axlReply = document.getElementById("axl-reply");
    const fullscreenBtn = document.getElementById("fullscreen-btn");
    const settingsBtn = document.getElementById("settings-btn");
    const settingsPopup = document.getElementById("settings-popup");
    const settingsPopupHeader = document.getElementById("settings-popup-header");
    const settingOptReload = document.getElementById("setting-opt-reload");
    const settingOptReloadLabel = document.getElementById("setting-opt-reload-label");
    const settingOptIp = document.getElementById("setting-opt-ip");
    const settingOptIpLabel = document.getElementById("setting-opt-ip-label");
    const settingOptReconnect = document.getElementById("setting-opt-reconnect");
    const settingOptReconnectLabel = document.getElementById("setting-opt-reconnect-label");
    const settingOptSubtitles = document.getElementById("setting-opt-subtitles");
    const settingOptSubtitlesLabel = document.getElementById("setting-opt-subtitles-label");
    const settingOptCustomize = document.getElementById("setting-opt-customize");
    const settingOptCustomizeLabel = document.getElementById("setting-opt-customize-label");
    const customizeSubmenu = document.getElementById("customize-submenu");
    const customizeSubmenuHeader = document.getElementById("customize-submenu-header");
    const customizeOptLang = document.getElementById("customize-opt-lang");
    const customizeOptLangLabel = document.getElementById("customize-opt-lang-label");
    const customizeOptTime = document.getElementById("customize-opt-time");
    const customizeOptTimeLabel = document.getElementById("customize-opt-time-label");
    const settingOptKillKiosk = document.getElementById("setting-opt-kill-kiosk");
    const settingOptKillKioskLabel = document.getElementById("setting-opt-kill-kiosk-label");
    const muteBtn = document.getElementById("mute-btn");
    const muteBtnIcon = document.getElementById("mute-btn-icon");
    const muteBtnLabel = document.getElementById("mute-btn-label");
    const askBtn = document.getElementById("ask-btn");
    const askBtnIcon = document.getElementById("ask-btn-icon");
    const askBtnLabel = document.getElementById("ask-btn-label");

    // --- State Variables ---
    let currentState = "IDLE";
    let securityMode = "friendly";
    let isMuted = false;
    let isServerConnected = false;
    let connectionState = "offline";
    let isTelemetryActive = false;
    let telemetryTarget = "slave";

    // --- UI Bilingual State (ITA / ENG) ---
    let hasSavedLocalLang = false;
    let uiLang = (() => {
        try {
            const saved = localStorage.getItem("axl_ui_lang");
            if (saved === "it" || saved === "en") {
                hasSavedLocalLang = true;
                return saved;
            }
        } catch (_) {}
        return "it";
    })();
    let timeFormat = (() => {
        try {
            const saved = localStorage.getItem("axl_time_format");
            if (saved === "12h" || saved === "24h") return saved;
        } catch (_) {}
        return "24h";
    })();
    let lastUserPresetKey = null;
    let lastAxlPreset = { key: "startup", params: {} };

    const UI_STRINGS = {
        it: {
            telemBtnTitle: "Apri selettore telemetria hardware",
            telemHeader: "TELEMETRIA HARDWARE:",
            telemServer: "🖥️ Master Server",
            telemSlave: "💻 Slave PC",
            telemKiosk: "📱 Android Kiosk",
            telemClose: "✕ Chiudi Telemetria",
            telemCloseTitle: "Chiudi Telemetria",
            telemKioskTitleActive: "Visualizza telemetria hardware del dispositivo Android Kiosk",
            telemKioskTitleDisabled: "Disponibile solo all'interno dell'app Android Kiosk (disattivato da browser PC)",
            miniTelemTitle: "Master Server: Stato Live (Clicca per aprire la telemetria completa)",
            wsOnlineTitle: "Stato: Connesso al Master Server via WebSocket",
            wsConnectingTitle: "Stato: Connessione in corso al Master Server...",
            wsOfflineTitle: "Stato: Offline. Clicca per riconnettere subito",
            modeHeaderUnlocked: "IMPOSTA SICUREZZA (BLOCCO VOCALE):",
            modeHeaderLocked: "STATO SICUREZZA (BLOCCO ATTIVO):",
            modeFriendly: "FRIENDLY (Accesso Libero)",
            modeRestrict: "RESTRICT (Owner & Amici)",
            modeParanoid: "PARANOID (Solo Owner)",
            modeLockMsg: (m) => `🔒 Sicurezza bloccata su ${m}. Solo l'Owner a voce può sbloccare.`,
            modeBadgeTitleUnlocked: "Clicca per visualizzare o bloccare la sicurezza su Restrict o Paranoid",
            modeBadgeTitleLocked: (m) => `Sicurezza ${m} bloccata. Clicca per visualizzare lo stato. Sblocco possibile solo dall'Owner a voce.`,
            modeOptTitleCurrentFriendly: "Modalità corrente: FRIENDLY (Accesso Libero)",
            modeOptTitleSet: (m) => `Clicca per impostare e bloccare su ${m}`,
            modeOptTitleActiveLocked: (m) => `Modalità ATTIVA: ${m} (Bloccata da sicurezza biometrica)`,
            modeOptTitleLockedOther: "Opzione bloccata: modifica consentita solo all'Owner a voce",
            settingsBtnTitle: "A-X-L Strumenti & Controlli Rapidi",
            settingsHeader: "A-X-L // STRUMENTI & CONTROLLI:",
            settingReload: "Ricarica Pagina",
            settingIp: "Configura / Info IP Master",
            settingIpPrompt: "Configura Host / Indirizzo IP del Master Server:",
            settingReconnect: "Riconnetti WebSocket",
            settingSubtitlesOn: "Trascrizione: ON",
            settingSubtitlesOff: "Trascrizione: OFF",
            settingCustomize: "Personalizza",
            settingCustomizeTitle: "Apri opzioni lingua e formato orario",
            customizeHeader: "PERSONALIZZA UI:",
            settingLang: "Lingua: ITA",
            settingLangTitle: "Clicca per passare a Inglese (ENG)",
            customizeTime24: "Orario: 24H",
            customizeTime12: "Orario: AM/PM",
            customizeTimeTitle: "Clicca per alternare formato 24H / AM-PM",
            settingKillKiosk: "Arresta Kiosk & Mic",
            killKioskTitleActive: "Arresta l'app Kiosk e rilascia subito il microfono in background",
            killKioskTitleDisabled: "Disponibile solo all'interno dell'app Android Kiosk (per arrestare microfono e processo)",
            fullscreenTitle: "Schermo Intero",
            micActive: "MIC: ATTIVO",
            micMuted: "MIC: MUTO",
            micUnlockHint: "(CLICCA PER SBLOCCARE)",
            micTitleOffline: "Master Server disconnesso (WS Offline): clicca per riconnettere.",
            micTitleMuted: "Microfono disattivato. Clicca per riattivare l'ascolto vocale.",
            micTitleActive: "Disattiva ascolto microfono (Può essere riattivato solo cliccando qui)",
            askTitleOffline: "Master Server disconnesso (WS Offline): clicca per riconnettere.",
            askTitleStop: "Interrompi e ritorna in Standby",
            askTitleMuted: "Microfono disattivato: sblocca prima il pulsante MUTE per abilitare le richieste vocali.",
            askTitleFriendly: "Fai una domanda senza dire la wake-word",
            askTitleProtected: "Fai una domanda senza wake-word (verifica vocale ancora attiva)",
            musicReopenTitle: "Apri Music Player A-X-L",
            musicCloseTitle: "Ferma musica e chiudi player",
            musicNoTrack: "Nessun brano",
            musicUnknownTrack: "Brano sconosciuto",
            musicSourceSonos: "Sorgente attiva: Sonos LAN (Spotify)",
            musicSourceSpotify: "Sorgente attiva: Spotify Connect",
            musicSourceOffline: "Sorgente disconnessa",
            musicDeviceTitle: "Dispositivo Spotify Connect attivo",
            musicDisconnected: "Disconnesso",
            musicTrackOffline: "N/A — Disconnesso",
            musicArtistOffline: "Master offline • Riconnessione...",
            musicVolSupported: "Volume dispositivo",
            musicVolUnsupported: "Volume remoto bloccato da questo dispositivo (es. smartphone/cuffie)",
            musicTimeToggleTitle: "Clicca per alternare durata totale / tempo rimanente",
            musicShuffleTitle: "Riproduzione casuale (Shuffle)",
            musicPrevTitle: "Precedente (o riavvia se > 3s)",
            musicPlayTitle: "Play / Pausa",
            musicNextTitle: "Brano successivo",
            musicLoopTitle: "Modalità Loop (Off / Playlist / Brano)",
            userPresets: {
                mute_btn_on: "[Pulsante Muto premuto]",
                mute_btn_off: "[Pulsante Muto rilasciato]",
                ambient_noise: "[Suono/Rumore ambientale]"
            },
            axlPresets: {
                startup: () => "Pronto all'azione, capo. In ascolto sui sensori.",
                mute_on: ({ dogTag }) => `${dogTag ? dogTag + " " : ""}Ricevuto, vado in muto. Ricordati che puoi riattivarmi solo premendo il pulsante sul visore.`,
                mute_off: ({ dogTag }) => `${dogTag ? dogTag + " " : ""}Microfono riattivato. Sono di nuovo in ascolto.`,
                mute_status: () => "Modalità muto attiva. Sensori audio disattivati (sblocco consentito solo tramite il pulsante MIC).",
                ws_reconnecting: () => "Tentativo di riconnessione WebSocket in corso...",
                sec_locked_info: ({ mode }) => `Sicurezza bloccata su ${mode}. Solo l'Owner con verifica vocale può sbloccare il sistema.`,
                sec_locked_denied: ({ mode }) => `Azione rifiutata: sicurezza bloccata su ${mode}. Solo l'Owner tramite comando vocale può sbloccare.`,
                sec_mode_activated: ({ mode }) => `Modalità ${mode} attivata e bloccata. Verifica biometrica vocale attiva.`
            }
        },
        en: {
            telemBtnTitle: "Open hardware telemetry selector",
            telemHeader: "HARDWARE TELEMETRY:",
            telemServer: "🖥️ Master Server",
            telemSlave: "💻 Slave PC",
            telemKiosk: "📱 Android Kiosk",
            telemClose: "✕ Close Telemetry",
            telemCloseTitle: "Close Telemetry",
            telemKioskTitleActive: "View Android Kiosk device hardware telemetry",
            telemKioskTitleDisabled: "Available only inside the Android Kiosk app (disabled on PC browser)",
            miniTelemTitle: "Master Server: Live Status (Click to open full telemetry)",
            wsOnlineTitle: "Status: Connected to Master Server via WebSocket",
            wsConnectingTitle: "Status: Connecting to Master Server...",
            wsOfflineTitle: "Status: Offline. Click to reconnect immediately",
            modeHeaderUnlocked: "SET SECURITY (VOICE LOCK):",
            modeHeaderLocked: "SECURITY STATUS (LOCK ACTIVE):",
            modeFriendly: "FRIENDLY (Free Access)",
            modeRestrict: "RESTRICT (Owner & Friends)",
            modeParanoid: "PARANOID (Only Owner)",
            modeLockMsg: (m) => `🔒 Security locked on ${m}. Only the Owner can unlock by voice.`,
            modeBadgeTitleUnlocked: "Click to inspect or lock security to Restrict or Paranoid",
            modeBadgeTitleLocked: (m) => `Security locked on ${m}. Click to inspect status. Unlock allowed by Owner via voice only.`,
            modeOptTitleCurrentFriendly: "Current mode: FRIENDLY (Free Access)",
            modeOptTitleSet: (m) => `Click to set and lock to ${m}`,
            modeOptTitleActiveLocked: (m) => `ACTIVE mode: ${m} (Locked by biometric security)`,
            modeOptTitleLockedOther: "Option locked: changes allowed only by Owner via voice",
            settingsBtnTitle: "A-X-L Quick Tools & Controls",
            settingsHeader: "A-X-L // TOOLS & CONTROLS:",
            settingReload: "Reload UI",
            settingIp: "Configure / Master IP Info",
            settingIpPrompt: "Configure Master Server Host / IP Address:",
            settingReconnect: "Reconnect WebSocket",
            settingSubtitlesOn: "Transcription: ON",
            settingSubtitlesOff: "Transcription: OFF",
            settingCustomize: "Customize",
            settingCustomizeTitle: "Open language and time format options",
            customizeHeader: "CUSTOMIZE UI:",
            settingLang: "Language: ENG",
            settingLangTitle: "Click to switch to Italian (ITA)",
            customizeTime24: "Time: 24H",
            customizeTime12: "Time: AM/PM",
            customizeTimeTitle: "Click to toggle 24H / AM-PM format",
            settingKillKiosk: "Stop Kiosk & Mic",
            killKioskTitleActive: "Stop the Kiosk app and immediately release the background microphone",
            killKioskTitleDisabled: "Available only inside the Android Kiosk app (to stop microphone and process)",
            fullscreenTitle: "Fullscreen",
            micActive: "MIC: ACTIVE",
            micMuted: "MIC: MUTE",
            micUnlockHint: "(CLICK TO UNLOCK)",
            micTitleOffline: "Master Server disconnected (WS Offline): click to reconnect.",
            micTitleMuted: "Microphone muted. Click to re-enable voice listening.",
            micTitleActive: "Mute microphone listening (Can only be unmuted by clicking here)",
            askTitleOffline: "Master Server disconnected (WS Offline): click to reconnect.",
            askTitleStop: "Abort and return to Standby",
            askTitleMuted: "Microphone muted: unlock the MUTE button first to enable voice requests.",
            askTitleFriendly: "Ask a question without saying the wake-word",
            askTitleProtected: "Ask a question without wake-word (voice verification still active)",
            musicReopenTitle: "Open A-X-L Music Player",
            musicCloseTitle: "Pause music and close player",
            musicNoTrack: "No track",
            musicUnknownTrack: "Unknown track",
            musicSourceSonos: "Active source: Sonos LAN (Spotify)",
            musicSourceSpotify: "Active source: Spotify Connect",
            musicSourceOffline: "Source disconnected",
            musicDeviceTitle: "Active Spotify Connect device",
            musicDisconnected: "Disconnected",
            musicTrackOffline: "N/A — Disconnected",
            musicArtistOffline: "Master offline • Reconnecting...",
            musicVolSupported: "Device volume",
            musicVolUnsupported: "Remote volume locked by this device (e.g. smartphone/headphones)",
            musicTimeToggleTitle: "Click to toggle total duration / remaining time",
            musicShuffleTitle: "Shuffle playback",
            musicPrevTitle: "Previous (or restart if > 3s)",
            musicPlayTitle: "Play / Pause",
            musicNextTitle: "Next track",
            musicLoopTitle: "Loop mode (Off / Playlist / Track)",
            userPresets: {
                mute_btn_on: "[Mute button pressed]",
                mute_btn_off: "[Mute button released]",
                ambient_noise: "[Ambient sound/noise]"
            },
            axlPresets: {
                startup: () => "Ready for action, boss. Listening on sensors.",
                mute_on: ({ dogTag }) => `${dogTag ? dogTag + " " : ""}Understood, going on mute. Remember you can only unmute me by pressing the button on the visor.`,
                mute_off: ({ dogTag }) => `${dogTag ? dogTag + " " : ""}Microphone reactivated. I am listening again.`,
                mute_status: () => "Mute mode active. Audio sensors disabled (unlock allowed only via the MIC button).",
                ws_reconnecting: () => "Attempting WebSocket reconnection...",
                sec_locked_info: ({ mode }) => `Security locked on ${mode}. Only the Owner can unlock the system via voice verification.`,
                sec_locked_denied: ({ mode }) => `Action denied: security locked on ${mode}. Only the Owner can unlock via voice command.`,
                sec_mode_activated: ({ mode }) => `${mode} mode activated and locked. Biometric voice verification active.`
            }
        }
    };

    function t(key) {
        const pack = UI_STRINGS[uiLang] || UI_STRINGS.it;
        return pack[key] !== undefined ? pack[key] : UI_STRINGS.it[key];
    }

    function setUserPresetTranscript(presetKey) {
        lastUserPresetKey = presetKey;
        const pack = UI_STRINGS[uiLang] || UI_STRINGS.it;
        const text = (pack.userPresets && pack.userPresets[presetKey]) || "";
        if (userTranscript && text) {
            userTranscript.textContent = `"${text}"`;
        }
    }

    function setAxlPresetReply(presetKey, params = {}) {
        lastAxlPreset = { key: presetKey, params };
        const pack = UI_STRINGS[uiLang] || UI_STRINGS.it;
        const fn = pack.axlPresets && pack.axlPresets[presetKey];
        if (typeof fn === "function" && axlReply) {
            fitAxlReplyText(fn(params));
        }
    }
    let currentBubbleQuote = "";
    let currentBubbleCategory = "";
    let lastBubbleChangeTime = 0;
    let bubbleRotateInterval = null;
    const BUBBLE_IDLE_ROTATE_MS = 15000;    // 15 seconds during normal online idle
    const BUBBLE_OFFLINE_ROTATE_MS = 30000; // 1 minute when master server is offline (calm rotation)
    let telemetrySimInterval = null;
    let lastRealTelemetryTime = 0;
    let serverMiniTelemInterval = null;
    let ws = null;
    let wsReconnectTimeout = null;
    let animFrameId = null;
    let animTime = 0;
    let idleInactivityTimer = null;
    let targetMicLevel = 0.0;
    let currentMicLevel = 0.0;

    // Ensure telemetry panel is strictly hidden at startup
    if (telemetryPanel) {
        telemetryPanel.hidden = true;
        telemetryPanel.style.display = "none";
    }

    // Dynamic text scaler for A-X-L replies (prevents subtitle overflow on Galaxy A33 / mobile kiosk)
    function fitAxlReplyText(text) {
        if (!axlReply) return;
        const clean = (text || "").trim();
        axlReply.textContent = clean;
        axlReply.classList.remove("reply-sm", "reply-xs", "reply-xxs");
        const len = clean.length;
        if (len > 220) {
            axlReply.classList.add("reply-xxs");
        } else if (len > 130) {
            axlReply.classList.add("reply-xs");
        } else if (len > 70) {
            axlReply.classList.add("reply-sm");
        }
    }

    // Canvas resolution setup
    function resizeCanvas() {
        if (!canvas) return;
        const rect = canvas.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        const dpr = window.devicePixelRatio || 1;
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    window.addEventListener("resize", resizeCanvas);
    resizeCanvas();

    // ==========================================================================
    // 1. OLED PIXEL-SHIFTING & SUBDUED AMOLED POWER-SAVING (BURN-IN PROTECTION)
    // ==========================================================================
    const PIXEL_SHIFT_INTERVAL_MS = 60000;
    const SUBDUED_INACTIVITY_MS = 45000; // 45 seconds of idle inactivity before dimming

    function triggerPixelShift() {
        const shiftX = (Math.floor(Math.random() * 17) - 8);
        const shiftY = (Math.floor(Math.random() * 17) - 8);
        document.documentElement.style.setProperty("--hud-shift-x", `${shiftX}px`);
        document.documentElement.style.setProperty("--hud-shift-y", `${shiftY}px`);
    }
    setInterval(triggerPixelShift, PIXEL_SHIFT_INTERVAL_MS);

    function wakeScreen() {
        if (body.classList.contains("hud-subdued")) {
            body.classList.remove("hud-subdued");
            updateSpeechBubble();
        }
    }

    function dimScreen() {
        if (currentState === "IDLE") {
            body.classList.add("hud-subdued");
            updateSpeechBubble();
        }
    }

    function resetInactivityTimer() {
        wakeScreen();
        if (idleInactivityTimer) {
            clearTimeout(idleInactivityTimer);
            idleInactivityTimer = null;
        }
        if (currentState === "IDLE") {
            idleInactivityTimer = setTimeout(() => {
                dimScreen();
            }, SUBDUED_INACTIVITY_MS);
        }
    }

    let lastUserActivityTime = 0;
    function onThrottledUserActivity() {
        const now = Date.now();
        // Throttle high-frequency cursor movements to once per 500ms
        if (now - lastUserActivityTime > 500) {
            lastUserActivityTime = now;
            resetInactivityTimer();
        }
    }

    // Capture phase listeners ensure user interaction wakes screen even if UI buttons stop propagation
    window.addEventListener("pointerdown", resetInactivityTimer, { passive: true, capture: true });
    window.addEventListener("keydown", resetInactivityTimer, { passive: true, capture: true });
    window.addEventListener("pointermove", onThrottledUserActivity, { passive: true, capture: true });
    window.addEventListener("touchstart", resetInactivityTimer, { passive: true, capture: true });

    // ==========================================================================
    // 2. TACTICAL CLOCK & DATE
    // ==========================================================================
    function updateClock() {
        const now = new Date();
        const rawHours = now.getHours();
        const mm = String(now.getMinutes()).padStart(2, "0");
        const ss = String(now.getSeconds()).padStart(2, "0");
        if (clockTime) {
            if (timeFormat === "12h") {
                const ampm = rawHours >= 12 ? "PM" : "AM";
                const h12 = rawHours % 12 || 12;
                clockTime.textContent = `${h12}:${mm}:${ss} ${ampm}`;
            } else {
                const hh = String(rawHours).padStart(2, "0");
                clockTime.textContent = `${hh}:${mm}:${ss}`;
            }
        }

        const options = { weekday: "short", day: "2-digit", month: "short", year: "numeric" };
        const locale = (uiLang === "en") ? "en-GB" : "it-IT";
        if (clockDate) clockDate.textContent = now.toLocaleDateString(locale, options).replace(/,/g, "").toUpperCase();
    }
    setInterval(updateClock, 500);
    updateClock();

    // ==========================================================================
    // 3. FULLSCREEN & RELOAD CONTROLLERS + CLIENT ENVIRONMENT DETECTION
    // ==========================================================================
    function detectClientEnvironment() {
        const ua = navigator.userAgent || "";
        const isTouch = ('ontouchstart' in window) || (navigator.maxTouchPoints > 0);
        const isMobileUa = /Android|iPhone|iPad|iPod|Mobile/i.test(ua);
        const isAndroidWv = /;\s*wv\s*\)/i.test(ua) || (ua.includes("Version/4.0") && isMobileUa);
        const isKiosk = Boolean(
            (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") ||
            ua.includes("AXL-Kiosk") ||
            (new URLSearchParams(window.location.search).get("client") === "kiosk")
        );
        const isTablet = !isKiosk && (
            (/iPad|Tablet|PlayBook/i.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) ||
            (isTouch && Math.min(window.innerWidth, window.innerHeight) >= 600 && Math.max(window.innerWidth, window.innerHeight) >= 900)
        );
        const isMobilePhone = !isTablet && !isKiosk && (isMobileUa || (isTouch && (window.innerWidth <= 899 || window.innerHeight <= 520)));

        let clientType = "desktop";
        if (isKiosk || isAndroidWv) {
            clientType = "kiosk";
        } else if (isTablet) {
            clientType = "tablet";
        } else if (isMobilePhone) {
            clientType = "mobile";
        } else {
            clientType = "desktop";
        }

        body.classList.remove("client-desktop", "client-mobile", "client-kiosk", "client-tablet");
        body.classList.add(`client-${clientType}`);
        if (clientType === "tablet") body.classList.add("client-desktop");
        document.documentElement.classList.remove("client-desktop", "client-mobile", "client-kiosk", "client-tablet");
        document.documentElement.classList.add(`client-${clientType}`);
        if (clientType === "tablet") document.documentElement.classList.add("client-desktop");

        console.log(`[HUD] Client environment detected: ${clientType.toUpperCase()} (UA: ${ua})`);
        return {
            clientType,
            isKiosk: clientType === "kiosk",
            isTablet: clientType === "tablet",
            isMobile: clientType === "mobile" || clientType === "kiosk",
            isDesktop: clientType === "desktop" || clientType === "tablet",
            isTouch
        };
    }
    const clientEnv = detectClientEnvironment();
    window.axlClient = clientEnv;

    let assignedNodeTag = null;

    function updateBrandNodeTag(assignedTag) {
        if (assignedTag) {
            assignedNodeTag = assignedTag;
        }
        if (!brandNodeTag) return;
        if (assignedNodeTag) {
            brandNodeTag.textContent = assignedNodeTag;
            return;
        }
        const isKiosk = Boolean(
            (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") ||
            (window.axlClient && window.axlClient.isKiosk) ||
            (navigator.userAgent && navigator.userAgent.includes("AXL-Kiosk"))
        );
        brandNodeTag.textContent = isKiosk ? "KIOSK" : "NODE-..";
    }

    function updateKioskKillButton() {
        if (!settingOptKillKiosk) return;
        const isAndroidKiosk = Boolean(
            (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") ||
            (window.axlClient && window.axlClient.isKiosk) ||
            (navigator.userAgent && navigator.userAgent.includes("AXL-Kiosk"))
        );
        if (isAndroidKiosk) {
            settingOptKillKiosk.disabled = false;
            settingOptKillKiosk.classList.remove("disabled-muted");
            settingOptKillKiosk.title = t("killKioskTitleActive");
        } else {
            settingOptKillKiosk.disabled = true;
            settingOptKillKiosk.classList.add("disabled-muted");
            settingOptKillKiosk.title = t("killKioskTitleDisabled");
        }
    }

    function updateKioskUI() {
        const isKiosk = Boolean(
            (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") ||
            (window.axlClient && window.axlClient.isKiosk) ||
            (navigator.userAgent && navigator.userAgent.includes("AXL-Kiosk"))
        );

        if (telemOptKiosk) {
            if (isKiosk) {
                telemOptKiosk.disabled = false;
                telemOptKiosk.classList.remove("disabled-muted");
                telemOptKiosk.title = t("telemKioskTitleActive");
            } else {
                telemOptKiosk.disabled = true;
                telemOptKiosk.classList.add("disabled-muted");
                telemOptKiosk.title = t("telemKioskTitleDisabled");
            }
        }

        updateKioskKillButton();
        updateBrandNodeTag();

        if (fullscreenBtn) {
            fullscreenBtn.style.display = isKiosk ? "none" : "";
        }
    }
    updateKioskUI();

    if (fullscreenBtn) {
        fullscreenBtn.addEventListener("click", () => {
            if (!document.fullscreenElement) {
                document.documentElement.requestFullscreen().catch(() => {});
            } else {
                document.exitFullscreen().catch(() => {});
            }
        });
    }

    function closeCustomizeSubmenu() {
        if (customizeSubmenu) {
            customizeSubmenu.classList.remove("open");
            customizeSubmenu.hidden = true;
        }
        if (settingOptCustomize) {
            settingOptCustomize.classList.remove("open");
            settingOptCustomize.setAttribute("aria-expanded", "false");
        }
    }

    function toggleCustomizeSubmenu() {
        if (!customizeSubmenu) return;
        const isOpen = customizeSubmenu.classList.contains("open");
        if (isOpen) {
            closeCustomizeSubmenu();
        } else {
            customizeSubmenu.hidden = false;
            customizeSubmenu.classList.add("open");
            if (settingOptCustomize) {
                settingOptCustomize.classList.add("open");
                settingOptCustomize.setAttribute("aria-expanded", "true");
            }
        }
    }

    function closeSettingsPopup() {
        closeCustomizeSubmenu();
        if (settingsPopup) {
            settingsPopup.classList.remove("open");
            settingsPopup.hidden = true;
        }
        if (settingsBtn) {
            settingsBtn.classList.remove("open");
        }
    }

    function toggleSettingsPopup() {
        if (!settingsPopup) return;
        const isOpen = settingsPopup.classList.contains("open");
        if (isOpen) {
            closeSettingsPopup();
        } else {
            closeModePopup();
            closeTelemPopup();
            updateKioskUI();
            settingsPopup.hidden = false;
            settingsPopup.classList.add("open");
            if (settingsBtn) settingsBtn.classList.add("open");
        }
    }

    if (settingsBtn) {
        settingsBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            toggleSettingsPopup();
        });
    }

    if (settingOptReload) {
        settingOptReload.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeSettingsPopup();
            if (window.AXLKiosk && typeof window.AXLKiosk.reload === "function") {
                window.AXLKiosk.reload();
            } else {
                window.location.reload(true);
            }
        });
    }

    if (settingOptIp) {
        settingOptIp.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeSettingsPopup();
            if (window.AXLKiosk && typeof window.AXLKiosk.showIpConfig === "function") {
                window.AXLKiosk.showIpConfig();
            } else {
                const currentHost = window.location.host;
                const newHost = prompt(t("settingIpPrompt"), currentHost);
                if (newHost && newHost.trim() && newHost.trim() !== currentHost) {
                    window.location.href = `${window.location.protocol}//${newHost.trim()}/ui`;
                }
            }
        });
    }

    if (settingOptReconnect) {
        settingOptReconnect.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeSettingsPopup();
            connectWebSocket();
            if (axlReply && currentState !== "SPEAKING") {
                setAxlPresetReply("ws_reconnecting");
            }
        });
    }

    let subtitlesHidden = (() => {
        try {
            return localStorage.getItem("axl_hide_subtitles") === "1";
        } catch (_) {
            return false;
        }
    })();

    function applySubtitlesVisibility(hidden) {
        subtitlesHidden = Boolean(hidden);
        body.classList.toggle("subtitles-hidden", subtitlesHidden);
        if (settingOptSubtitlesLabel) {
            settingOptSubtitlesLabel.textContent = subtitlesHidden
                ? t("settingSubtitlesOff")
                : t("settingSubtitlesOn");
        }
        if (settingOptSubtitles) {
            settingOptSubtitles.classList.toggle("active", subtitlesHidden);
        }
        if (body.classList.contains("music-active")) {
            requestAnimationFrame(() => {
                setMusicMarqueeText(musicTrackTitle, currentMusicData.track || t("musicUnknownTrack"));
                setMusicMarqueeText(musicTrackArtist, currentMusicData.artists || "Spotify Connect");
                setMusicMarqueeText(musicTrackAlbum, currentMusicData.album || "");
            });
        }
    }

    if (settingOptSubtitles) {
        settingOptSubtitles.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            const nextHidden = !subtitlesHidden;
            try {
                localStorage.setItem("axl_hide_subtitles", nextHidden ? "1" : "0");
            } catch (_) {}
            applySubtitlesVisibility(nextHidden);
            closeSettingsPopup();
        });
    }

    function updateSecurityBadgeTitle() {
        if (!secModeBadge) return;
        if (securityMode === "friendly") {
            secModeBadge.title = t("modeBadgeTitleUnlocked");
        } else {
            secModeBadge.title = t("modeBadgeTitleLocked")(securityMode.toUpperCase());
        }
    }

    function applyUiLanguage(nextLang, { persist = false, notifyServer = false } = {}) {
        const normalized = (String(nextLang || "").toLowerCase().trim() === "en") ? "en" : "it";
        uiLang = normalized;
        document.documentElement.lang = uiLang;

        if (persist) {
            hasSavedLocalLang = true;
            try {
                localStorage.setItem("axl_ui_lang", uiLang);
            } catch (_) {}
        }

        // 1. Telemetry dropdown
        if (telemBtn) telemBtn.title = t("telemBtnTitle");
        if (telemPopupHeader) telemPopupHeader.textContent = t("telemHeader");
        if (telemOptServerLabel) telemOptServerLabel.textContent = t("telemServer");
        if (telemOptSlaveLabel) telemOptSlaveLabel.textContent = t("telemSlave");
        if (telemOptKioskLabel) telemOptKioskLabel.textContent = t("telemKiosk");
        if (telemOptCloseLabel) telemOptCloseLabel.textContent = t("telemClose");
        if (telemCloseBtn) telemCloseBtn.title = t("telemCloseTitle");
        if (serverMiniTelem) serverMiniTelem.title = t("miniTelemTitle");

        // 2. Settings dropdown & Fullscreen
        if (settingsBtn) settingsBtn.title = t("settingsBtnTitle");
        if (settingsPopupHeader) settingsPopupHeader.textContent = t("settingsHeader");
        if (settingOptReloadLabel) settingOptReloadLabel.textContent = t("settingReload");
        if (settingOptIpLabel) settingOptIpLabel.textContent = t("settingIp");
        if (settingOptReconnectLabel) settingOptReconnectLabel.textContent = t("settingReconnect");
        if (settingOptSubtitlesLabel) {
            settingOptSubtitlesLabel.textContent = subtitlesHidden ? t("settingSubtitlesOff") : t("settingSubtitlesOn");
        }
        if (settingOptCustomizeLabel) settingOptCustomizeLabel.textContent = t("settingCustomize");
        if (settingOptCustomize) settingOptCustomize.title = t("settingCustomizeTitle");
        if (customizeSubmenuHeader) customizeSubmenuHeader.textContent = t("customizeHeader");
        if (customizeOptLangLabel) customizeOptLangLabel.textContent = t("settingLang");
        if (customizeOptLang) customizeOptLang.title = t("settingLangTitle");
        if (customizeOptTimeLabel) {
            customizeOptTimeLabel.textContent = (timeFormat === "12h") ? t("customizeTime12") : t("customizeTime24");
        }
        if (customizeOptTime) customizeOptTime.title = t("customizeTimeTitle");
        if (settingOptKillKioskLabel) settingOptKillKioskLabel.textContent = t("settingKillKiosk");
        if (fullscreenBtn) fullscreenBtn.title = t("fullscreenTitle");

        // 3. Date, Kiosk tooltips, Security Mode, Mute/Ask buttons, Connection tooltip
        updateClock();
        updateKioskUI();
        syncModePopupUI();
        updateSecurityBadgeTitle();
        updateMuteUI(isMuted, { preservePresetReply: true });
        updateAskButton();

        if (connStatus) {
            if (connectionState === "online") connStatus.title = t("wsOnlineTitle");
            else if (connectionState === "connecting") connStatus.title = t("wsConnectingTitle");
            else connStatus.title = t("wsOfflineTitle");
        }

        // 4. Music player tooltips & empty/disconnected texts
        if (musicReopenBadge) musicReopenBadge.title = t("musicReopenTitle");
        if (musicCloseBtn) musicCloseBtn.title = t("musicCloseTitle");
        if (musicDevicePill) musicDevicePill.title = t("musicDeviceTitle");
        if (musicTimeTot) musicTimeTot.title = t("musicTimeToggleTitle");
        if (musicBtnShuffle) musicBtnShuffle.title = t("musicShuffleTitle");
        if (musicBtnPrev) musicBtnPrev.title = t("musicPrevTitle");
        if (musicBtnPlay) musicBtnPlay.title = t("musicPlayTitle");
        if (musicBtnNext) musicBtnNext.title = t("musicNextTitle");
        if (musicBtnLoop) musicBtnLoop.title = t("musicLoopTitle");
        if (!currentMusicData.track && musicTrackTitle) {
            musicTrackTitle.textContent = t("musicNoTrack");
        }

        // 5. Re-render active UI preset transcript/reply if currently displayed
        if (lastUserPresetKey) {
            setUserPresetTranscript(lastUserPresetKey);
        }
        if (lastAxlPreset && currentState !== "SPEAKING") {
            setAxlPresetReply(lastAxlPreset.key, lastAxlPreset.params);
        }

        if (notifyServer && ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "SET_UI_LANGUAGE", lang: uiLang }));
        }
    }

    function applyTimeFormat(nextFormat, { persist = false, notifyServer = false } = {}) {
        const normalized = (String(nextFormat || "").toLowerCase().trim() === "12h") ? "12h" : "24h";
        timeFormat = normalized;
        if (persist) {
            try {
                localStorage.setItem("axl_time_format", timeFormat);
            } catch (_) {}
        }
        if (customizeOptTimeLabel) {
            customizeOptTimeLabel.textContent = (timeFormat === "12h") ? t("customizeTime12") : t("customizeTime24");
        }
        if (customizeOptTime) customizeOptTime.title = t("customizeTimeTitle");
        updateClock();

        if (notifyServer && ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "SET_TIME_FORMAT", format: timeFormat }));
        }
    }

    if (settingOptCustomize) {
        settingOptCustomize.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            toggleCustomizeSubmenu();
        });
    }

    if (customizeOptLang) {
        customizeOptLang.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            const nextLang = (uiLang === "it") ? "en" : "it";
            applyUiLanguage(nextLang, { persist: true, notifyServer: true });
        });
    }

    if (customizeOptTime) {
        customizeOptTime.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            const nextFmt = (timeFormat === "24h") ? "12h" : "24h";
            applyTimeFormat(nextFmt, { persist: true, notifyServer: true });
        });
    }

    if (settingOptKillKiosk) {
        settingOptKillKiosk.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (settingOptKillKiosk.disabled) return;
            closeSettingsPopup();
            if (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") {
                window.AXLKiosk.exitKiosk();
            }
        });
    }

    document.addEventListener("click", (e) => {
        if (settingsPopup && settingsPopup.classList.contains("open")) {
            if (!settingsPopup.contains(e.target) && e.target !== settingsBtn) {
                closeSettingsPopup();
            }
        }
    });

    // ==========================================================================
    // 4. WEBSOCKET HUD CLIENT
    // ==========================================================================
    function requestServerMiniTelemetry() {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "REQUEST_SERVER_TELEMETRY" }));
        }
    }

    function startServerMiniTelemLoop() {
        if (serverMiniTelemInterval) clearInterval(serverMiniTelemInterval);
        requestServerMiniTelemetry();
        serverMiniTelemInterval = setInterval(() => {
            requestServerMiniTelemetry();
        }, 1000);
    }

    function stopServerMiniTelemLoop() {
        if (serverMiniTelemInterval) {
            clearInterval(serverMiniTelemInterval);
            serverMiniTelemInterval = null;
        }
    }

    function connectWebSocket() {
        if (wsReconnectTimeout) clearTimeout(wsReconnectTimeout);

        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const host = window.location.host || "127.0.0.1:8000";
        const isKioskClient = Boolean(
            (window.AXLKiosk && typeof window.AXLKiosk.exitKiosk === "function") ||
            (window.axlClient && window.axlClient.isKiosk) ||
            (navigator.userAgent && navigator.userAgent.includes("AXL-Kiosk"))
        );
        const wsUrl = `${protocol}//${host}/ws/ui?client=${isKioskClient ? "kiosk" : "browser"}`;

        updateConnectionStatus("connecting");

        try {
            ws = new WebSocket(wsUrl);
        } catch (e) {
            scheduleReconnect();
            return;
        }

        ws.onopen = () => {
            wsDisconnectCount = 0;
            updateConnectionStatus("online");
            updateKioskUI();
            requestServerMiniTelemetry();
            startServerMiniTelemLoop();
            if (isTelemetryActive) {
                ws.send(JSON.stringify({ type: "REQUEST_TELEMETRY", target: telemetryTarget }));
            }
            ws.send(JSON.stringify({ type: "MUSIC_COMMAND", action: "refresh" }));
        };

        ws.onmessage = (event) => {
            try {
                const msg = JSON.parse(event.data);
                handleServerMessage(msg);
            } catch (err) {
                console.error("[WS] Invalid JSON payload:", event.data);
            }
        };

        ws.onclose = () => {
            wsDisconnectCount += 1;
            assignedNodeTag = null;
            updateBrandNodeTag();
            stopServerMiniTelemLoop();
            updateConnectionStatus("offline");
            scheduleReconnect();
        };

        ws.onerror = () => {
            stopServerMiniTelemLoop();
            try { ws.close(); } catch (_) {}
        };
    }

    function updateConnectionStatus(state) {
        if (!connStatus) return;
        connectionState = state;
        isServerConnected = (state === "online");
        body.classList.toggle("server-offline", !isServerConnected);
        if (muteBtn) muteBtn.classList.toggle("server-offline", !isServerConnected);
        if (askBtn) askBtn.classList.toggle("server-offline", !isServerConnected);

        if (state === "online") {
            connStatus.className = "brand-conn-line conn-online";
            if (connStatusText) connStatusText.textContent = "WS: ONLINE";
            connStatus.title = t("wsOnlineTitle");
        } else if (state === "connecting") {
            connStatus.className = "brand-conn-line conn-connecting";
            if (connStatusText) connStatusText.textContent = "WS: CONNECTING";
            connStatus.title = t("wsConnectingTitle");
        } else {
            stopServerMiniTelemLoop();
            connStatus.className = "brand-conn-line conn-offline";
            if (connStatusText) connStatusText.textContent = "WS: OFFLINE";
            connStatus.title = t("wsOfflineTitle");
            renderServerMiniTelemetryOffline();
            if (isTelemetryActive) {
                renderOfflineTelemetry(telemetryTarget);
            }
            handleMusicDisconnect();
        }

        updateMuteUI(isMuted, { preservePresetReply: true });
    }

    function scheduleReconnect() {
        if (wsReconnectTimeout) clearTimeout(wsReconnectTimeout);
        wsReconnectTimeout = setTimeout(connectWebSocket, 2000);
    }

    if (connStatus) {
        connStatus.addEventListener("click", () => {
            if (!ws || ws.readyState !== WebSocket.OPEN) {
                connectWebSocket();
            }
        });
    }

    // ==========================================================================
    // 5. SERVER MESSAGE DISPATCHER
    // ==========================================================================
    function handleServerMessage(msg) {
        // Notice: High-frequency background messages (MIC_LEVEL, TELEMETRY_UPDATE)
        // MUST NOT reset the inactivity timer, otherwise the screen would never dim!

        switch (msg.type) {
            case "INIT":
                if (msg.node_tag) updateBrandNodeTag(msg.node_tag);
                if (msg.node_tag === "KIOSK" || msg.is_kiosk) {
                    body.classList.remove("client-desktop", "client-mobile");
                    body.classList.add("client-kiosk");
                    document.documentElement.classList.remove("client-desktop", "client-mobile");
                    document.documentElement.classList.add("client-kiosk");
                } else if (msg.node_tag && msg.node_tag.startsWith("NODE-")) {
                    if (!/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "") && (window.innerWidth > 899 && window.innerHeight > 520)) {
                        body.classList.remove("client-kiosk", "client-mobile");
                        body.classList.add("client-desktop");
                        document.documentElement.classList.remove("client-kiosk", "client-mobile");
                        document.documentElement.classList.add("client-desktop");
                    }
                }
                if (msg.ui_language) {
                    applyUiLanguage(msg.ui_language, { persist: true, notifyServer: false });
                }
                if (msg.time_format) {
                    applyTimeFormat(msg.time_format, { persist: true, notifyServer: false });
                }
                if (msg.security_mode) updateSecurityMode(msg.security_mode);
                if (msg.state) setVisorState(msg.state);
                if (msg.is_muted !== undefined) updateMuteUI(msg.is_muted);
                if (msg.telemetry_active !== undefined) {
                    setTelemetryMode(msg.telemetry_active, msg.telemetry_target || "slave", false);
                }
                if (!TEMP_FORCE_SHOW_MUSIC_PREVIEW && msg.music_player_visible !== undefined) {
                    setMusicPlayerVisible(msg.music_player_visible, false);
                }
                requestServerMiniTelemetry();
                resetInactivityTimer();
                break;

            case "STATE_CHANGE":
                // Handled inside setVisorState (wakes if active, or re-arms timer if IDLE)
                setVisorState(msg.state, msg.label, msg.sub);
                break;

            case "TELEMETRY_MODE":
                resetInactivityTimer();
                setTelemetryMode(msg.enabled, msg.target || "slave", false);
                if (msg.offline || msg.error || !msg.data) {
                    renderOfflineTelemetry(msg.target || "slave");
                } else if (msg.data) {
                    updateTelemetryData(msg.data, msg.target || "slave");
                }
                break;

            case "MUSIC_PLAYER_MODE":
                resetInactivityTimer();
                setMusicPlayerVisible(msg.visible, false);
                break;

            case "SERVER_TELEMETRY":
                if (msg.offline || msg.error || !msg.data) {
                    renderServerMiniTelemetryOffline();
                    if (isTelemetryActive && (telemetryTarget === "server" || telemetryTarget === "master")) {
                        renderOfflineTelemetry("server");
                    }
                } else if (msg.data) {
                    updateServerMiniTelemetry(msg.data);
                    if (isTelemetryActive && (telemetryTarget === "server" || telemetryTarget === "master")) {
                        updateTelemetryData(msg.data, "server");
                    }
                }
                break;

            case "TELEMETRY_UPDATE":
                // Passive background telemetry - do NOT reset inactivity timer!
                if (msg.offline || msg.error || !msg.data) {
                    const tgt = (msg.target || telemetryTarget || "slave").toLowerCase().trim();
                    if (tgt === "server" || tgt === "master") {
                        renderServerMiniTelemetryOffline();
                    }
                    renderOfflineTelemetry(tgt);
                } else if (msg.data) {
                    const tgt = (msg.target || telemetryTarget || "").toLowerCase().trim();
                    if (tgt === "server" || tgt === "master") {
                        updateServerMiniTelemetry(msg.data);
                    }
                    updateTelemetryData(msg.data, msg.target || telemetryTarget);
                }
                break;

            case "AUTH_EVENT":
                resetInactivityTimer();
                updateBiometrics(msg);
                break;

            case "UI_LANGUAGE":
                if (msg.lang) applyUiLanguage(msg.lang, { persist: true, notifyServer: false });
                break;

            case "TIME_FORMAT":
                if (msg.format) applyTimeFormat(msg.format, { persist: true, notifyServer: false });
                break;

            case "TRANSCRIPT":
                resetInactivityTimer();
                if (msg.preset_key === "mute_on") {
                    setUserPresetTranscript("mute_btn_on");
                    setAxlPresetReply("mute_on", { dogTag: msg.dog_tag || "" });
                } else if (msg.preset_key === "mute_off") {
                    setUserPresetTranscript("mute_btn_off");
                    setAxlPresetReply("mute_off", { dogTag: msg.dog_tag || "" });
                } else if (msg.preset_key === "ambient_noise") {
                    setUserPresetTranscript("ambient_noise");
                } else {
                    if (msg.user_text && userTranscript) {
                        lastUserPresetKey = null;
                        userTranscript.textContent = `"${msg.user_text}"`;
                    }
                    if (msg.axl_text && axlReply) {
                        lastAxlPreset = null;
                        fitAxlReplyText(msg.axl_text);
                    }
                }
                break;

            case "SECURITY_MODE":
                resetInactivityTimer();
                updateSecurityMode(msg.mode);
                break;

            case "MUTE_STATE":
                resetInactivityTimer();
                updateMuteUI(msg.muted);
                break;

            case "MUSIC_UPDATE":
                // Background Spotify sync: do NOT reset inactivity timer unless track started playing freshly
                if (msg.data) {
                    updateMusicPlayerUI(msg.data);
                }
                break;

            case "MUSIC_LIKE_RESULT":
                if (msg.ok) {
                    console.info("[SPOTIFY LIKE]", msg.message || "Saved to Liked Songs");
                } else {
                    console.warn("[SPOTIFY LIKE]", msg.message || "Could not save track");
                }
                break;

            case "MUSIC_STATE":
                resetInactivityTimer();
                if (msg.action === "pause" || msg.action === "stop") {
                    updateMusicPlayerUI({ playing: false });
                } else if (msg.action === "loop" && msg.repeat_state) {
                    updateMusicPlayerUI({ repeat_state: msg.repeat_state });
                }
                break;

            case "ANIMATION":
            case "VIDEO_ANIMATION":
                resetInactivityTimer();
                if (msg.video) switchAvatarVideo(msg.video);
                break;

            case "MIC_LEVEL":
                // High-frequency audio streaming frames (10-30Hz) - do NOT reset inactivity timer!
                if (typeof msg.level === "number") {
                    targetMicLevel = Math.max(0, Math.min(1, msg.level));
                }
                break;

            default:
                break;
        }
    }

    function escapeHtml(str) {
        if (!str) return "";
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    // ==========================================================================
    // 6. TELEMETRY ENGINE (Live Hardware Data + Clean Offline / N/A Fallback)
    // ==========================================================================

    // Helper to retrieve elements for the Primary Hardware Telemetry Panel
    function getPanelElements() {
        return {
            panel: telemetryPanel,
            title: telemTitle,
            badge: telemNodeBadge,
            cpuCardTitle: telemCpuCardTitle,
            cpuSub1Lbl: telemCpuSub1Lbl,
            cpuSub2Lbl: telemCpuSub2Lbl,
            cpuUsage: telemCpuUsage,
            cpuTemp: telemCpuTemp,
            cpuFreq: telemCpuFreq,
            cpuCores: telemCpuCores,
            cpuBar: telemCpuBar,
            ramCardTitle: telemRamCardTitle,
            ramUsed: telemRamUsed,
            ramTotal: telemRamTotal,
            ramPct: telemRamPct,
            ramFree: telemRamFree,
            ramBar: telemRamBar,
            gpuCardTitle: telemGpuCardTitle,
            gpuList: telemGpuList,
            gpuTemp: telemGpuGlobalTemp,
            fanRpm: telemFanRpm,
            fanUnit: telemFanUnit,
            fanStatus: telemFanStatus,
            fanLabel: telemFanLabel,
            fanSubval: telemFanSubval,
            fanCardTitle: telemFanCardTitle
        };
    }

    // Offline / fallback renderer for the Top Master Server Mini Sparklines
    function renderServerMiniTelemetryOffline() {
        updateMiniTelemVisibility();
        if (miniCpuFill) {
            miniCpuFill.style.width = "0%";
            miniCpuFill.className = "mini-fill muted";
        }
        if (miniCpuTemp) {
            miniCpuTemp.textContent = "N/A";
            miniCpuTemp.style.color = "var(--text-muted)";
            miniCpuTemp.classList.remove("crit");
        }
        if (miniCpuLabel) {
            miniCpuLabel.classList.remove("crit");
        }
        if (miniGpuFill) {
            miniGpuFill.style.width = "0%";
            miniGpuFill.className = "mini-fill muted";
        }
        if (miniMemFill) {
            miniMemFill.style.width = "0%";
            miniMemFill.className = "mini-fill muted";
        }
    }

    // Offline / fallback renderer for the Primary Hardware Telemetry Panel
    function renderOfflineTelemetry(nodeName) {
        const els = getPanelElements();
        const tgt = (nodeName || telemetryTarget || "slave").toLowerCase().trim();
        const isKioskNode = (tgt === "kiosk");
        const isServerNode = (tgt === "server" || tgt === "master");

        if (els.panel) {
            els.panel.dataset.target = isKioskNode ? "kiosk" : tgt;
        }
        body.classList.toggle("telem-target-kiosk", isKioskNode);

        if (els.badge) {
            els.badge.className = "badge badge-telem-offline";
            if (isKioskNode) {
                els.badge.textContent = "NODE: KIOSK // OFFLINE";
            } else if (isServerNode) {
                els.badge.textContent = "NODE: MASTER // OFFLINE";
            } else if (tgt === "slave" || tgt === "fedora") {
                els.badge.textContent = "NODE: SLAVE // OFFLINE";
            } else {
                els.badge.textContent = `NODE: [${tgt.toUpperCase()}] // OFFLINE`;
            }
        }

        if (isKioskNode) {
            if (els.title) els.title.textContent = "KIOSK TELEMETRY";
            // 1. Processor (CPU)
            if (els.cpuCardTitle) els.cpuCardTitle.textContent = "PROCESSOR (CPU)";
            if (els.cpuUsage) els.cpuUsage.textContent = "N/A";
            if (els.cpuTemp) {
                els.cpuTemp.textContent = "N/A";
                els.cpuTemp.className = "telem-temp-badge";
            }
            if (els.cpuSub1Lbl) els.cpuSub1Lbl.textContent = "SOC:";
            if (els.cpuFreq) els.cpuFreq.textContent = "N/A";
            if (els.cpuSub2Lbl) els.cpuSub2Lbl.textContent = "STATUS:";
            if (els.cpuCores) els.cpuCores.textContent = "OFFLINE";
            if (els.cpuBar) {
                els.cpuBar.style.width = "0%";
                els.cpuBar.className = "telem-meter-fill muted";
            }

            // 2. Memory (RAM)
            if (els.ramCardTitle) els.ramCardTitle.textContent = "MEMORY (RAM)";
            if (els.ramUsed) els.ramUsed.textContent = "N/A";
            if (els.ramTotal) els.ramTotal.textContent = "/ N/A";
            if (els.ramPct) els.ramPct.textContent = "N/A";
            if (els.ramFree) els.ramFree.textContent = "N/A";
            if (els.ramBar) {
                els.ramBar.style.width = "0%";
                els.ramBar.className = "telem-meter-fill muted";
            }

            // 3. Battery System
            if (els.gpuCardTitle) els.gpuCardTitle.textContent = "BATTERY SYSTEM";
            if (els.gpuTemp) {
                els.gpuTemp.textContent = "N/A";
                els.gpuTemp.className = "telem-temp-badge";
            }
            if (els.gpuList) {
                els.gpuList.classList.remove("dual-gpu");
                els.gpuList.innerHTML = `
                    <div class="telem-gpu-item">
                        <div class="telem-gpu-top">
                            <span class="telem-gpu-name">Li-Ion Battery</span>
                            <span class="telem-gpu-badge offline">OFFLINE // N/A</span>
                        </div>
                        <div class="telem-meter-track">
                            <div class="telem-meter-fill muted" style="width: 0%;"></div>
                        </div>
                        <div class="telem-gpu-vram">STATUS: DISCONNECTED // OFFLINE</div>
                    </div>`;
            }

            // 4. Wi-Fi Link
            if (els.fanCardTitle) els.fanCardTitle.textContent = "WI-FI LINK";
            if (els.fanRpm) els.fanRpm.textContent = "N/A";
            if (els.fanUnit) els.fanUnit.textContent = "dBm";
            if (els.fanLabel) els.fanLabel.textContent = "SIGNAL RSSI";
            if (els.fanSubval) els.fanSubval.textContent = "OFFLINE";
            if (els.fanStatus) {
                els.fanStatus.textContent = "OFFLINE";
                els.fanStatus.className = "telem-temp-badge offline";
            }
            return;
        }

        // Standard PC / Server Node metrics
        if (els.title) {
            els.title.textContent = isServerNode ? "SERVER TELEMETRY" : "SLAVE TELEMETRY";
        }

        // 1. CPU
        if (els.cpuCardTitle) els.cpuCardTitle.textContent = "CPU CORE LOAD";
        if (els.cpuSub1Lbl) els.cpuSub1Lbl.textContent = "CLOCK:";
        if (els.cpuSub2Lbl) els.cpuSub2Lbl.textContent = "STATUS:";
        if (els.cpuUsage) els.cpuUsage.textContent = "N/A";
        if (els.cpuTemp) {
            els.cpuTemp.textContent = "N/A";
            els.cpuTemp.className = "telem-temp-badge";
        }
        if (els.cpuFreq) els.cpuFreq.textContent = "-- MHz";
        if (els.cpuCores) els.cpuCores.textContent = "OFFLINE";
        if (els.cpuBar) {
            els.cpuBar.style.width = "0%";
            els.cpuBar.className = "telem-meter-fill muted";
        }

        // 2. RAM
        if (els.ramCardTitle) els.ramCardTitle.textContent = "MEMORY USAGE";
        if (els.ramUsed) els.ramUsed.textContent = "N/A";
        if (els.ramTotal) els.ramTotal.textContent = "/ N/A";
        if (els.ramPct) els.ramPct.textContent = "N/A";
        if (els.ramFree) els.ramFree.textContent = "N/A";
        if (els.ramBar) {
            els.ramBar.style.width = "0%";
            els.ramBar.className = "telem-meter-fill muted";
        }

        // 3. GPU(s)
        if (els.gpuCardTitle) els.gpuCardTitle.textContent = "GRAPHICS (GPU)";
        if (els.gpuTemp) els.gpuTemp.textContent = "N/A";
        if (els.gpuList) {
            els.gpuList.classList.remove("dual-gpu");
            els.gpuList.innerHTML = `
                <div class="telem-gpu-item">
                    <div class="telem-gpu-top">
                        <span class="telem-gpu-name">Graphics Device</span>
                        <span class="telem-gpu-badge offline">OFFLINE // N/A</span>
                    </div>
                    <div class="telem-meter-track">
                        <div class="telem-meter-fill muted" style="width: 0%;"></div>
                    </div>
                    <div class="telem-gpu-vram">STATUS: NO TELEMETRY FEED</div>
                </div>`;
        }

        // 4. Fans
        if (els.fanCardTitle) els.fanCardTitle.textContent = "COOLING FAN";
        if (els.fanUnit) els.fanUnit.textContent = "RPM";
        if (els.fanLabel) els.fanLabel.textContent = "SENSOR:";
        if (els.fanRpm) els.fanRpm.textContent = "N/A";
        if (els.fanSubval) els.fanSubval.textContent = "OFFLINE";
        if (els.fanStatus) {
            els.fanStatus.textContent = "OFFLINE";
            els.fanStatus.className = "telem-temp-badge offline";
        }
    }

    // Toggle visibility of the Top Master Server Mini Sparklines (hidden ONLY when full server telem is open)
    function updateMiniTelemVisibility() {
        if (!serverMiniTelem) return;
        const isFullServerActive = isTelemetryActive && (telemetryTarget === "server" || telemetryTarget === "master");
        serverMiniTelem.style.display = isFullServerActive ? "none" : "flex";
    }

    // Live update of the Top Master Server Mini Sparklines (CPU, MEM, GPU sliders + CPU Temp)
    function updateServerMiniTelemetry(data) {
        if (!data) return;
        updateMiniTelemVisibility();

        const cpu = data.cpu || {};
        const mem = data.memory || {};
        const gpus = data.gpus || [];

        // 1. CPU Load & Temperature
        const cpuUsage = Math.min(100, Math.max(0, Math.round(cpu.usage_percent || 0)));
        let cpuTemp = cpu.temperature_c;
        if (cpuTemp === undefined || cpuTemp === null) {
            const rawTemps = data.temperatures || {};
            for (const k of ["coretemp", "k10temp", "cpu_thermal", "zenpower", "acpitz"]) {
                if (rawTemps[k] && rawTemps[k].length > 0 && rawTemps[k][0].current) {
                    cpuTemp = Math.round(rawTemps[k][0].current);
                    break;
                }
            }
        }
        const resolvedTemp = (cpuTemp !== null && cpuTemp !== undefined) ? Math.round(cpuTemp) : null;

        const usageIsCrit = cpuUsage >= 85;
        const usageIsWarn = !usageIsCrit && (cpuUsage >= 70);
        const tempIsCrit = (resolvedTemp !== null && resolvedTemp >= 80);
        const cpuLabelIsCrit = usageIsCrit || tempIsCrit;

        if (miniCpuFill) {
            miniCpuFill.style.width = `${cpuUsage}%`;
            // Slider turns red ONLY if CPU usage is high
            miniCpuFill.className = "mini-fill" + (usageIsCrit ? " crit" : (usageIsWarn ? " warn" : ""));
        }
        if (miniCpuTemp) {
            miniCpuTemp.textContent = resolvedTemp !== null ? `${resolvedTemp}°C` : "--°C";
            // Temperature number turns red ONLY if temperature is high
            if (tempIsCrit) {
                miniCpuTemp.classList.add("crit");
                miniCpuTemp.style.color = "var(--red-alert)";
            } else {
                miniCpuTemp.classList.remove("crit");
                miniCpuTemp.style.color = "";
            }
        }
        if (miniCpuLabel) {
            // CPU label turns red if EITHER usage is high OR temperature is high (or both)
            miniCpuLabel.classList.toggle("crit", cpuLabelIsCrit);
        }

        // 2. GPU Load (Slider only, no numbers)
        let gpuPct = 0;
        if (gpus.length > 0) {
            gpuPct = Math.round(Math.max(...gpus.map(g => g.usage_percent || 0)));
        } else {
            gpuPct = Math.round(cpuUsage * 0.45);
        }
        gpuPct = Math.min(100, Math.max(0, gpuPct));

        if (miniGpuFill) {
            miniGpuFill.style.width = `${gpuPct}%`;
            miniGpuFill.className = "mini-fill" + (gpuPct >= 85 ? " crit" : (gpuPct >= 70 ? " warn" : ""));
        }

        // 3. Memory Load (Slider only, no numbers)
        const memPct = Math.min(100, Math.max(0, Math.round(mem.percent || 0)));
        if (miniMemFill) {
            miniMemFill.style.width = `${memPct}%`;
            miniMemFill.className = "mini-fill" + (memPct >= 85 ? " crit" : (memPct >= 70 ? " warn" : ""));
        }
    }

    function formatGpuName(rawName, type) {
        if (!rawName || rawName === "N/A") return "N/A";
        let n = String(rawName).trim();
        n = n.replace(/^NVIDIA\s+GeForce\s+/i, "")
             .replace(/^NVIDIA\s+/i, "")
             .replace(/^AMD\s+Radeon\(TM\)\s+/i, "AMD ")
             .replace(/^AMD\s+Radeon\s+/i, "AMD ")
             .replace(/\s+Laptop\s+GPU$/i, "")
             .replace(/\s+with\s+Max-Q\s+Design$/i, " Max-Q")
             .replace(/\s+Graphics$/i, "")
             .trim();
        return n || (type === "dedicated" ? "dGPU" : "iGPU");
    }

    function applyTempBadgeClass(el, tempC) {
        if (!el) return;
        if (tempC === null || tempC === undefined || Number.isNaN(tempC)) {
            el.className = "telem-temp-badge";
            return;
        }
        if (tempC >= 80) {
            el.className = "telem-temp-badge crit";
        } else if (tempC >= 70) {
            el.className = "telem-temp-badge warn";
        } else {
            el.className = "telem-temp-badge";
        }
    }

    function renderNodeTelemetry(isSec, data, nodeName) {
        if (!data || data.offline) {
            renderOfflineTelemetry(nodeName);
            return;
        }
        const els = getPanelElements(isSec);
        const tgt = (nodeName || "slave").toLowerCase().trim();
        const isKioskNode = (tgt === "kiosk") || (data.battery_pct !== undefined);
        if (els.panel) {
            els.panel.dataset.target = isKioskNode ? "kiosk" : tgt;
        }
        body.classList.toggle("telem-target-kiosk", isKioskNode);

        if (isKioskNode) {
            // Render Android Kiosk metrics
            if (els.title) els.title.textContent = "KIOSK TELEMETRY";
            if (els.badge) {
                els.badge.className = "badge badge-telem-online";
                els.badge.textContent = "NODE: KIOSK // LIVE";
            }
            const battTemp = data.battery_temp || 30.0;
            const battPct = (data.battery_pct !== undefined && data.battery_pct >= 0) ? data.battery_pct : 88;

            // 1. Card 1: PROCESSOR (CPU / SoC)
            if (els.cpuCardTitle) els.cpuCardTitle.textContent = "PROCESSOR (CPU)";
            const kioskCpu = (data.cpu_pct !== undefined) ? Math.round(data.cpu_pct) : Math.max(12, Math.min(65, Math.round(18 + (data.ram_used_pct ? data.ram_used_pct * 0.15 : 5))));
            if (els.cpuUsage) els.cpuUsage.textContent = `${kioskCpu}%`;
            if (els.cpuTemp) {
                els.cpuTemp.textContent = `${battTemp.toFixed(1)}°C`;
                els.cpuTemp.className = "telem-temp-badge";
            }
            if (els.cpuSub1Lbl) els.cpuSub1Lbl.textContent = "SOC:";
            if (els.cpuFreq) els.cpuFreq.textContent = data.soc_name || "ARM SoC";
            if (els.cpuSub2Lbl) els.cpuSub2Lbl.textContent = "CORES:";
            if (els.cpuCores) els.cpuCores.textContent = `${data.cpu_cores || 8} Cores`;
            if (els.cpuBar) {
                els.cpuBar.style.width = `${kioskCpu}%`;
                els.cpuBar.className = kioskCpu >= 85 ? "telem-meter-fill crit" : (kioskCpu >= 70 ? "telem-meter-fill warn" : "telem-meter-fill");
            }

            // 2. Card 2: MEMORY (RAM)
            if (els.ramCardTitle) els.ramCardTitle.textContent = "MEMORY (RAM)";
            const ramUsedPct = Math.round(data.ram_used_pct || 48);
            const ramFreeGb = data.ram_free_mb ? (data.ram_free_mb / 1024).toFixed(1) : "2.6";
            const ramTotalGb = 6.0;
            const ramUsedGb = (ramTotalGb - parseFloat(ramFreeGb)).toFixed(1);
            if (els.ramUsed) els.ramUsed.textContent = ramUsedGb;
            if (els.ramTotal) els.ramTotal.textContent = `/ ${ramTotalGb.toFixed(1)} GB`;
            if (els.ramPct) els.ramPct.textContent = `${ramUsedPct}%`;
            if (els.ramFree) els.ramFree.textContent = `${ramFreeGb} GB`;
            if (els.ramBar) {
                els.ramBar.style.width = `${ramUsedPct}%`;
                els.ramBar.className = ramUsedPct >= 85 ? "telem-meter-fill crit" : (ramUsedPct >= 70 ? "telem-meter-fill warn" : "telem-meter-fill");
            }

            // 3. Card 3: BATTERY SYSTEM (replaces GPU)
            if (els.gpuCardTitle) els.gpuCardTitle.textContent = "BATTERY SYSTEM";
            if (els.gpuList) {
                const chargeLabel = data.is_charging ? "⚡ AC CHARGING" : "🔋 DISCHARGING";
                const battColorClass = battPct <= 20 ? "crit" : (battPct <= 35 ? "warn" : "");
                els.gpuList.classList.remove("dual-gpu");
                els.gpuList.innerHTML = `
                    <div class="telem-gpu-item">
                        <div class="telem-gpu-top">
                            <span class="telem-gpu-name">Li-Ion Battery</span>
                            <span class="telem-gpu-badge">${chargeLabel} // ${battPct}%</span>
                        </div>
                        <div class="telem-meter-track">
                            <div class="telem-meter-fill ${battColorClass}" style="width: ${battPct}%;"></div>
                        </div>
                        <div class="telem-gpu-vram">STATUS: ${data.is_charging ? "CHARGING // FAST" : "ON BATTERY // NORMAL"}</div>
                    </div>`;
                if (els.gpuTemp) {
                    els.gpuTemp.textContent = `${battTemp.toFixed(1)}°C`;
                    els.gpuTemp.className = "telem-temp-badge";
                }
            }

            // 4. Card 4: WI-FI LINK (replaces COOLING FAN)
            const rssi = (data.wifi_rssi_dbm !== undefined) ? data.wifi_rssi_dbm : -58;
            if (els.fanCardTitle) els.fanCardTitle.textContent = "WI-FI LINK";
            if (els.fanRpm) els.fanRpm.textContent = `${rssi}`;
            if (els.fanUnit) els.fanUnit.textContent = "dBm";
            if (els.fanLabel) els.fanLabel.textContent = "SIGNAL RSSI";
            if (els.fanSubval) els.fanSubval.textContent = rssi >= -65 ? "EXCELLENT" : (rssi >= -80 ? "GOOD" : "WEAK");
            if (els.fanStatus) {
                els.fanStatus.textContent = rssi >= -65 ? "ONLINE" : (rssi >= -80 ? "ACTIVE" : "FAIR");
                els.fanStatus.className = "telem-temp-badge";
            }
            return;
        }

        // Standard PC / Server Node metrics
        const isServerNode = (tgt === "server" || tgt === "master");
        if (els.title) {
            els.title.textContent = isServerNode ? "SERVER TELEMETRY" : "SLAVE TELEMETRY";
        }
        if (els.badge) {
            els.badge.className = "badge badge-telem-online";
            if (isServerNode) {
                els.badge.textContent = "NODE: MASTER // LIVE";
            } else if (tgt === "slave" || tgt === "fedora") {
                els.badge.textContent = "NODE: SLAVE // LIVE";
            } else {
                els.badge.textContent = `NODE: [${tgt.toUpperCase()}] // LIVE`;
            }
        }

        // Restore standard PC / Server Node card titles and labels
        if (els.cpuCardTitle) els.cpuCardTitle.textContent = "CPU CORE LOAD";
        if (els.cpuSub1Lbl) els.cpuSub1Lbl.textContent = "CLOCK:";
        if (els.cpuSub2Lbl) els.cpuSub2Lbl.textContent = "CORES:";
        if (els.ramCardTitle) els.ramCardTitle.textContent = "MEMORY USAGE";
        if (els.gpuCardTitle) els.gpuCardTitle.textContent = "GRAPHICS (GPU)";
        if (els.fanCardTitle) els.fanCardTitle.textContent = "COOLING FAN";
        if (els.fanUnit) els.fanUnit.textContent = "RPM";
        if (els.fanLabel) els.fanLabel.textContent = "SENSOR:";

        // 1. CPU
        const cpu = data.cpu || {};
        const cpuUsage = Math.round(cpu.usage_percent || 0);
        if (els.cpuUsage) els.cpuUsage.textContent = `${cpuUsage}%`;
        if (els.cpuBar) {
            els.cpuBar.style.width = `${Math.min(100, Math.max(0, cpuUsage))}%`;
            if (cpuUsage >= 85) els.cpuBar.className = "telem-meter-fill crit";
            else if (cpuUsage >= 70) els.cpuBar.className = "telem-meter-fill warn";
            else els.cpuBar.className = "telem-meter-fill";
        }

        let resolvedCpuTemp = cpu.temperature_c;
        if (resolvedCpuTemp === undefined || resolvedCpuTemp === null) {
            const rawTemps = data.temperatures || {};
            for (const k of ["coretemp", "k10temp", "cpu_thermal", "zenpower", "acpitz"]) {
                if (rawTemps[k] && rawTemps[k].length > 0 && rawTemps[k][0].current) {
                    resolvedCpuTemp = Math.round(rawTemps[k][0].current);
                    break;
                }
            }
        }
        if (els.cpuTemp) {
            els.cpuTemp.textContent = (resolvedCpuTemp !== null && resolvedCpuTemp !== undefined)
                ? `${Math.round(resolvedCpuTemp)}°C` : "44°C";
            applyTempBadgeClass(els.cpuTemp, resolvedCpuTemp);
        }
        if (els.cpuFreq) {
            els.cpuFreq.textContent = cpu.freq_mhz ? `${Math.round(cpu.freq_mhz)} MHz` : "-- MHz";
        }
        if (els.cpuCores) {
            els.cpuCores.textContent = `${cpu.core_count || 4} Cores`;
        }

        // 2. RAM
        const mem = data.memory || {};
        const ramUsed = (mem.used_gb || 0).toFixed(1);
        const ramTot = (mem.total_gb || 0).toFixed(1);
        const ramPct = Math.round(mem.percent || 0);
        const ramFree = (mem.available_gb || 0).toFixed(1);

        if (els.ramUsed) els.ramUsed.textContent = ramUsed;
        if (els.ramTotal) els.ramTotal.textContent = `/ ${ramTot} GB`;
        if (els.ramPct) els.ramPct.textContent = `${ramPct}%`;
        if (els.ramFree) els.ramFree.textContent = `${ramFree} GB`;
        if (els.ramBar) {
            els.ramBar.style.width = `${Math.min(100, Math.max(0, ramPct))}%`;
            if (ramPct >= 85) els.ramBar.className = "telem-meter-fill crit";
            else if (ramPct >= 70) els.ramBar.className = "telem-meter-fill warn";
            else els.ramBar.className = "telem-meter-fill";
        }

        // 3. GPU(s)
        const gpus = data.gpus || [];
        if (els.gpuList) {
            if (gpus.length === 0) {
                const fallbackLoad = Math.max(8, Math.round(cpuUsage * 0.45));
                els.gpuList.innerHTML = `
                    <div class="telem-gpu-item">
                        <div class="telem-gpu-top">
                            <span class="telem-gpu-name">Integrated Graphics</span>
                            <span class="telem-gpu-badge">INTEGRATED // ${fallbackLoad}%</span>
                        </div>
                        <div class="telem-meter-track">
                            <div class="telem-meter-fill" style="width: ${fallbackLoad}%;"></div>
                        </div>
                    </div>`;
                if (els.gpuTemp) {
                    els.gpuTemp.textContent = (resolvedCpuTemp !== null && resolvedCpuTemp !== undefined)
                        ? `${Math.round(resolvedCpuTemp)}°C` : "44°C";
                    applyTempBadgeClass(els.gpuTemp, resolvedCpuTemp);
                }
            } else {
                let html = "";
                let maxTemp = null;
                const isDesktopClient = document.documentElement.classList.contains("client-desktop") || 
                                        body.classList.contains("client-desktop") || 
                                        (!clientEnv.isMobile && window.innerWidth > 899 && window.innerHeight > 520);
                const isDualGpu = gpus.length >= 2;
                const useCompactDualLayout = !isDesktopClient && isDualGpu;

                gpus.forEach((gpu) => {
                    const isDed = gpu.type === "dedicated";
                    const gUsage = Math.round(gpu.usage_percent || 0);
                    const tempStr = (gpu.temperature_c !== null && gpu.temperature_c !== undefined)
                        ? `${Math.round(gpu.temperature_c)}°C`
                        : (gpu.freq_mhz ? `${Math.round(gpu.freq_mhz)} MHz` : `${gUsage}%`);

                    if (gpu.temperature_c !== null && gpu.temperature_c !== undefined) {
                        if (maxTemp === null || gpu.temperature_c > maxTemp) maxTemp = gpu.temperature_c;
                    }

                    if (useCompactDualLayout) {
                        // Mobile Landscape / compact dual-GPU micro-layout (2 side-by-side columns)
                        const shortName = formatGpuName(gpu.name, gpu.type);
                        const typeTag = isDed ? "dGPU" : "iGPU";
                        let vramInfo = "";
                        if (gpu.memory_used_mb && gpu.memory_total_mb) {
                            const uGb = (gpu.memory_used_mb / 1024).toFixed(1);
                            const tGb = (gpu.memory_total_mb / 1024).toFixed(1);
                            vramInfo = `<span class="telem-gpu-vram-compact">${uGb}/${tGb} GB</span>`;
                        } else if (!isDed) {
                            vramInfo = gpu.freq_mhz ? `<span class="telem-gpu-vram-compact">${Math.round(gpu.freq_mhz)} MHz</span>` : "";
                        }

                        html += `
                        <div class="telem-gpu-item">
                            <div class="telem-gpu-top">
                                <span class="telem-gpu-name" title="${escapeHtml(gpu.name || 'N/A')}">${escapeHtml(shortName)}</span>
                                <span class="telem-gpu-badge">${typeTag} // ${tempStr}</span>
                            </div>
                            <div class="telem-meter-track">
                                <div class="telem-meter-fill" style="width: ${Math.min(100, Math.max(0, gUsage))}%;"></div>
                            </div>
                            <div class="telem-gpu-sub-row">
                                <span class="sub-lbl">LOAD: ${gUsage}%</span>
                                ${vramInfo}
                            </div>
                        </div>`;
                    } else {
                        // Desktop PC / Tablet / Single GPU: Full-size, readable stacked layout
                        const fullName = gpu.name || 'N/A';
                        const typeTag = isDed ? "DEDICATED" : "INTEGRATED";
                        let vramInfo = "";
                        if (gpu.memory_used_mb && gpu.memory_total_mb) {
                            const uGb = (gpu.memory_used_mb / 1024).toFixed(1);
                            const tGb = (gpu.memory_total_mb / 1024).toFixed(1);
                            vramInfo = `<div class="telem-gpu-vram">VRAM: ${uGb} / ${tGb} GB</div>`;
                        } else if (gpu.freq_mhz) {
                            vramInfo = `<div class="telem-gpu-vram">FREQ: ${Math.round(gpu.freq_mhz)} MHz</div>`;
                        }

                        html += `
                        <div class="telem-gpu-item">
                            <div class="telem-gpu-top">
                                <span class="telem-gpu-name" title="${escapeHtml(fullName)}">${escapeHtml(fullName)}</span>
                                <span class="telem-gpu-badge">${typeTag} // ${tempStr}</span>
                            </div>
                            <div class="telem-meter-track">
                                <div class="telem-meter-fill" style="width: ${Math.min(100, Math.max(0, gUsage))}%;"></div>
                            </div>
                            ${vramInfo}
                        </div>`;
                    }
                });
                els.gpuList.classList.toggle("dual-gpu", useCompactDualLayout);
                els.gpuList.innerHTML = html;
                if (els.gpuTemp) {
                    els.gpuTemp.textContent = maxTemp !== null ? `${Math.round(maxTemp)}°C` : "45°C";
                    applyTempBadgeClass(els.gpuTemp, maxTemp);
                }
            }
        }

        // 4. Fans
        if (els.fanCardTitle) els.fanCardTitle.textContent = "COOLING FAN";
        if (els.fanUnit) els.fanUnit.textContent = "RPM";
        if (els.fanLabel) els.fanLabel.textContent = "SENSOR:";
        const fans = data.fans || [];
        if (fans.length > 0) {
            const f = fans[0];
            if (els.fanRpm) els.fanRpm.textContent = f.rpm;
            if (els.fanSubval) els.fanSubval.textContent = (f.label || "CPU FAN").toUpperCase();
            if (els.fanStatus) {
                els.fanStatus.textContent = f.rpm > 0 ? "ACTIVE" : "IDLE";
                els.fanStatus.className = "telem-temp-badge";
            }
        } else {
            const estRpm = Math.round(1450 + cpuUsage * 8);
            if (els.fanRpm) els.fanRpm.textContent = estRpm;
            if (els.fanSubval) els.fanSubval.textContent = "SYSTEM COOLING";
            if (els.fanStatus) {
                els.fanStatus.textContent = "AUTO";
                els.fanStatus.className = "telem-temp-badge";
            }
        }
    }

    function startTelemetryLoop() {
        stopTelemetryLoop();
        pollTelemetryCycle();
        telemetrySimInterval = setInterval(() => {
            if (!isTelemetryActive) {
                stopTelemetryLoop();
                return;
            }
            pollTelemetryCycle();
        }, 1500);
    }

    function stopTelemetryLoop() {
        if (telemetrySimInterval) {
            clearInterval(telemetrySimInterval);
            telemetrySimInterval = null;
        }
    }

    function pollTelemetryCycle() {
        if (!isTelemetryActive) return;
        const tgt = (telemetryTarget || "slave").toLowerCase().trim();
        if (tgt === "kiosk") {
            fetchKioskTelemetry(false);
        } else {
            if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: "REQUEST_TELEMETRY", target: tgt }));
            } else {
                renderOfflineTelemetry(tgt);
            }
            if (Date.now() - lastRealTelemetryTime > 4000) {
                renderOfflineTelemetry(tgt);
            }
        }
    }

    function fetchKioskTelemetry(isSec = false) {
        if (window.AXLKiosk && typeof window.AXLKiosk.getKioskTelemetry === "function") {
            try {
                const raw = window.AXLKiosk.getKioskTelemetry();
                if (raw) {
                    const data = typeof raw === "string" ? JSON.parse(raw) : raw;
                    lastRealTelemetryTime = Date.now();
                    renderNodeTelemetry(false, data, "kiosk");
                    return;
                }
            } catch (err) {
                console.warn("[KIOSK] Telemetry bridge error:", err);
            }
        }
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
                type: "REQUEST_TELEMETRY",
                target: "kiosk"
            }));
        } else {
            renderOfflineTelemetry("kiosk");
        }
        if (Date.now() - lastRealTelemetryTime > 4000) {
            renderOfflineTelemetry("kiosk");
        }
    }

    function setTelemetryMode(enabled, target, notifyServer = true) {
        isTelemetryActive = !!enabled;
        if (target) {
            telemetryTarget = target.toLowerCase().trim();
        }

        body.classList.toggle("telemetry-active", isTelemetryActive);
        if (body.classList.contains("music-active")) {
            requestAnimationFrame(() => {
                setMusicMarqueeText(musicTrackTitle, currentMusicData.track || "Brano sconosciuto");
                setMusicMarqueeText(musicTrackArtist, currentMusicData.artists || "Spotify Connect");
                setMusicMarqueeText(musicTrackAlbum, currentMusicData.album || "");
            });
        }
        body.classList.remove("telem-target-kiosk", "telem-target-slave", "telem-target-server");
        if (isTelemetryActive) {
            body.classList.add(`telem-target-${telemetryTarget}`);
        }

        if (telemetryPanel) {
            telemetryPanel.hidden = !isTelemetryActive;
            telemetryPanel.style.display = isTelemetryActive ? "flex" : "none";
            if (isTelemetryActive) {
                telemetryPanel.dataset.target = telemetryTarget;
            } else {
                delete telemetryPanel.dataset.target;
            }
        }

        // Update dropdown button label and state
        if (telemBtn) {
            telemBtn.classList.toggle("active", isTelemetryActive);
            if (!isTelemetryActive) {
                if (telemBtnLabel) telemBtnLabel.textContent = "TELEM: OFF";
            } else {
                let tgtLabel = telemetryTarget.toUpperCase();
                if (telemetryTarget === "server" || telemetryTarget === "master") tgtLabel = "SERVER";
                else if (telemetryTarget === "slave") tgtLabel = "SLAVE";
                else if (telemetryTarget === "kiosk") tgtLabel = "KIOSK";
                if (telemBtnLabel) telemBtnLabel.textContent = `TELEM: ${tgtLabel}`;
            }
        }

        // Update dropdown active highlight
        [telemOptServer, telemOptSlave, telemOptKiosk].forEach(btn => {
            if (btn) btn.classList.remove("active");
        });

        if (isTelemetryActive) {
            lastRealTelemetryTime = Date.now();
            if (telemetryTarget === "server" || telemetryTarget === "master") {
                if (telemOptServer) telemOptServer.classList.add("active");
            } else if (telemetryTarget === "kiosk") {
                if (telemOptKiosk) telemOptKiosk.classList.add("active");
            } else {
                if (telemOptSlave) telemOptSlave.classList.add("active");
            }
            startTelemetryLoop();
        } else {
            stopTelemetryLoop();
        }

        updateMiniTelemVisibility();

        if (notifyServer && ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
                type: "TOGGLE_TELEMETRY",
                enabled: isTelemetryActive,
                target: telemetryTarget
            }));
        }

        // Smoothly resize visor canvas as layout transitions
        setTimeout(resizeCanvas, 30);
        setTimeout(resizeCanvas, 200);
        setTimeout(resizeCanvas, 400);
    }

    function updateTelemetryData(data, target) {
        const tgt = (target || telemetryTarget || "slave").toLowerCase().trim();
        if (!data || data.offline) {
            renderOfflineTelemetry(tgt);
            return;
        }
        lastRealTelemetryTime = Date.now();
        renderNodeTelemetry(false, data, tgt);
    }

    // Unified Telemetry Dropdown Controller
    function closeTelemPopup() {
        if (telemPopup) {
            telemPopup.classList.remove("open");
            telemPopup.hidden = true;
        }
        if (telemBtn) telemBtn.classList.remove("open");
    }

    function toggleTelemPopup() {
        if (!telemPopup) return;
        const isOpen = telemPopup.classList.contains("open");
        if (isOpen) {
            closeTelemPopup();
        } else {
            closeSettingsPopup();
            closeModePopup();
            updateKioskUI();
            telemPopup.hidden = false;
            telemPopup.classList.add("open");
            if (telemBtn) telemBtn.classList.add("open");
        }
    }

    if (telemBtn) {
        telemBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            toggleTelemPopup();
        });
    }

    if (telemOptServer) {
        telemOptServer.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeTelemPopup();
            setTelemetryMode(true, "server", true);
        });
    }

    if (telemOptSlave) {
        telemOptSlave.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeTelemPopup();
            setTelemetryMode(true, "slave", true);
        });
    }

    if (telemOptKiosk) {
        telemOptKiosk.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (telemOptKiosk.disabled) return;
            closeTelemPopup();
            setTelemetryMode(true, "kiosk", true);
        });
    }

    if (telemOptClose) {
        telemOptClose.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeTelemPopup();
            setTelemetryMode(false, telemetryTarget, true);
        });
    }

    if (telemCloseBtn) {
        telemCloseBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            setTelemetryMode(false, telemetryTarget, true);
        });
    }

    if (serverMiniTelem) {
        const openMasterTelemetryFromMini = (e) => {
            e.preventDefault();
            e.stopPropagation();
            closeTelemPopup();
            closeSettingsPopup();
            closeModePopup();
            setTelemetryMode(true, "server", true);
        };
        serverMiniTelem.addEventListener("click", openMasterTelemetryFromMini);
        serverMiniTelem.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
                openMasterTelemetryFromMini(e);
            }
        });
    }

    document.addEventListener("click", (e) => {
        if (telemPopup && telemPopup.classList.contains("open")) {
            if (!telemPopup.contains(e.target) && (!telemBtn || !telemBtn.contains(e.target))) {
                closeTelemPopup();
            }
        }
    });

    // ==========================================================================
    // 7. ONE-WAY SECURITY MODE CONTROLLER (Clickable ONLY when on FRIENDLY)
    // ==========================================================================
    function closeModePopup() {
        if (modeSelectorPopup) {
            modeSelectorPopup.classList.remove("open");
            modeSelectorPopup.hidden = true;
        }
        if (secModeBadge) {
            secModeBadge.classList.remove("open");
        }
    }

    const HUD_BTN_ICONS = {
        mic: '<svg class="hud-action-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="22"/></svg>',
        micOff: '<svg class="hud-action-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><line x1="2" y1="2" x2="22" y2="22"/><path d="M18.89 13.23A7.12 7.12 0 0 0 19 12v-2"/><path d="M5 10v2a7 7 0 0 0 12 5"/><path d="M15 9.34V5a3 3 0 0 0-5.68-1.33"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12"/><line x1="12" y1="19" x2="12" y2="22"/></svg>',
        ask: '<svg class="hud-action-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="13" y2="13"/></svg>',
        askOff: '<svg class="hud-action-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="13" y2="13"/><line x1="2" y1="2" x2="22" y2="22"/></svg>',
        stop: '<svg class="hud-action-svg" viewBox="0 0 24 24" fill="currentColor" stroke="none"><rect x="6" y="6" width="12" height="12" rx="2.5"/></svg>',
    };

    function updateAskButton() {
        if (!askBtn) return;
        askBtn.classList.remove("ask-friendly", "ask-restrict", "ask-paranoid", "ask-stop");

        // When Master Server is disconnected, button turns gray/red and disabled
        if (!isServerConnected) {
            askBtn.disabled = true;
            askBtn.classList.remove("listening", "ask-stop");
            askBtn.classList.add("server-offline");
            if (askBtnIcon) askBtnIcon.innerHTML = HUD_BTN_ICONS.ask;
            if (askBtnLabel) askBtnLabel.textContent = "ASK: OFFLINE";
            askBtn.title = t("askTitleOffline");
            return;
        }

        askBtn.classList.remove("server-offline");

        // When A-X-L is actively engaged (speaking, thinking/elaborating, or listening), transform into red STOP button!
        if (currentState !== "IDLE") {
            askBtn.disabled = false;
            askBtn.classList.remove("disabled-muted", "listening");
            askBtn.classList.add("ask-stop");
            if (askBtnIcon) askBtnIcon.innerHTML = HUD_BTN_ICONS.stop;
            if (askBtnLabel) askBtnLabel.textContent = "STOP";
            askBtn.title = t("askTitleStop");
            return;
        }

        askBtn.classList.add(`ask-${securityMode}`);
        askBtn.classList.remove("listening", "ask-stop");

        // When microphone is muted, ASK is strictly disabled and unclickable
        if (isMuted) {
            askBtn.disabled = true;
            askBtn.classList.add("disabled-muted");
            if (askBtnIcon) askBtnIcon.innerHTML = HUD_BTN_ICONS.askOff;
            if (askBtnLabel) askBtnLabel.textContent = "ASK ME...";
            askBtn.title = t("askTitleMuted");
        } else {
            askBtn.disabled = false;
            askBtn.classList.remove("disabled-muted");
            if (askBtnIcon) askBtnIcon.innerHTML = HUD_BTN_ICONS.ask;
            if (askBtnLabel) askBtnLabel.textContent = "ASK ME...";
            askBtn.title = (securityMode === "friendly"
                ? t("askTitleFriendly")
                : t("askTitleProtected"));
        }
    }

    let activeSimInterval = null;

    if (askBtn) {
        askBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();

            // 1. If clicked while active (SPEAKING, THINKING / ELABORANDO, or LISTENING), immediately abort and return to IDLE Standby!
            if (currentState !== "IDLE") {
                if (activeSimInterval) {
                    clearInterval(activeSimInterval);
                    activeSimInterval = null;
                }
                if (ws && ws.readyState === WebSocket.OPEN) {
                    ws.send(JSON.stringify({ type: "STOP_SPEECH" }));
                }
                setVisorState("IDLE", "STANDBY // PASSIVE SURVEILLANCE", "ACOUSTIC ARRAY: ACTIVE (16kHz PCM)");
                targetMicLevel = 0.0;
                currentMicLevel = 0.0;
                return;
            }

            // 2. If disconnected, clicking attempts immediate WebSocket reconnect
            if (!isServerConnected) {
                connectWebSocket();
                return;
            }

            if (askBtn.disabled || isMuted) return;
            if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: "ASK_START" }));
            } else {
                // UI Preview Simulation Fallback (when testing offline/standalone)
                setVisorState("LISTENING");
                let simTick = 0;
                activeSimInterval = setInterval(() => {
                    targetMicLevel = (simTick % 2 === 0) ? 0.8 : 0.2;
                    simTick++;
                    if (simTick > 7) {
                        clearInterval(activeSimInterval);
                        activeSimInterval = null;
                        targetMicLevel = 0.0;
                        setVisorState("THINKING");
                        setTimeout(() => {
                            if (currentState === "THINKING") {
                                setVisorState("SPEAKING");
                                setTimeout(() => {
                                    if (currentState === "SPEAKING") {
                                        setVisorState("IDLE");
                                    }
                                }, 2000);
                            }
                        }, 1800);
                    }
                }, 350);
            }
        });
    }

    function syncModePopupUI() {
        const modeOptFriendly = document.getElementById("mode-opt-friendly");
        const modeOptRestrict = document.getElementById("mode-opt-restrict");
        const modeOptParanoid = document.getElementById("mode-opt-paranoid");
        const modeLockMsg = document.getElementById("mode-popup-lock-msg");
        const modeHeader = document.getElementById("mode-popup-header");

        const isFriendly = (securityMode === "friendly");

        if (modeHeader) {
            modeHeader.textContent = isFriendly ? t("modeHeaderUnlocked") : t("modeHeaderLocked");
        }

        if (modeLockMsg) {
            modeLockMsg.style.display = isFriendly ? "none" : "block";
            modeLockMsg.textContent = t("modeLockMsg")(securityMode.toUpperCase());
        }

        const btnMap = [
            { btn: modeOptFriendly, mode: "friendly", labelKey: "modeFriendly" },
            { btn: modeOptRestrict, mode: "restrict", labelKey: "modeRestrict" },
            { btn: modeOptParanoid, mode: "paranoid", labelKey: "modeParanoid" }
        ];

        btnMap.forEach(({ btn, mode, labelKey }) => {
            if (!btn) return;
            const textSpan = btn.querySelector(".mode-opt-text");
            if (textSpan) textSpan.textContent = t(labelKey);

            const isCurrent = (securityMode === mode);
            btn.classList.toggle("active-mode", isCurrent);

            if (isFriendly) {
                // In friendly mode, all 3 options are usable and colored
                btn.disabled = false;
                btn.classList.remove("mode-btn-locked", "active-locked");
                if (isCurrent) {
                    btn.title = t("modeOptTitleCurrentFriendly");
                } else {
                    btn.title = t("modeOptTitleSet")(mode.toUpperCase());
                }
            } else {
                // In restrict or paranoid mode, all options are grayed out (disabled/locked)
                btn.disabled = true;
                btn.classList.add("mode-btn-locked");
                btn.classList.toggle("active-locked", isCurrent);
                if (isCurrent) {
                    btn.title = t("modeOptTitleActiveLocked")(mode.toUpperCase());
                } else {
                    btn.title = t("modeOptTitleLockedOther");
                }
            }
        });
    }

    function updateSecurityMode(mode) {
        securityMode = (mode || "friendly").toLowerCase().trim();
        closeModePopup();
        updateAskButton();
        syncModePopupUI();

        if (!secModeBadge) return;

        if (securityMode === "friendly") {
            secModeBadge.className = "badge badge-friendly mode-unlocked";
            if (secModeLabel) secModeLabel.textContent = "MODE: FRIENDLY";
        } else {
            secModeBadge.className = `badge badge-${securityMode} mode-locked`;
            if (secModeLabel) secModeLabel.textContent = `🔒 MODE: ${securityMode.toUpperCase()}`;
        }
        updateSecurityBadgeTitle();
    }

    if (secModeBadge) {
        secModeBadge.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();

            if (modeSelectorPopup) {
                const isOpen = modeSelectorPopup.classList.contains("open");
                if (isOpen) {
                    closeModePopup();
                } else {
                    closeSettingsPopup();
                    closeTelemPopup();
                    syncModePopupUI();
                    modeSelectorPopup.hidden = false;
                    modeSelectorPopup.classList.add("open");
                    secModeBadge.classList.add("open");

                    if (securityMode !== "friendly" && axlReply) {
                        setAxlPresetReply("sec_locked_info", { mode: securityMode.toUpperCase() });
                    }
                }
            }
        });
    }

    document.querySelectorAll(".mode-option-btn[data-mode]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();

            if (securityMode !== "friendly") {
                if (axlReply) {
                    setAxlPresetReply("sec_locked_denied", { mode: securityMode.toUpperCase() });
                }
                return;
            }

            const targetMode = btn.getAttribute("data-mode");
            if (targetMode === "restrict" || targetMode === "paranoid") {
                updateSecurityMode(targetMode);
                if (ws && ws.readyState === WebSocket.OPEN) {
                    ws.send(JSON.stringify({
                        type: "SET_SECURITY_MODE",
                        mode: targetMode
                    }));
                }
                if (axlReply) {
                    setAxlPresetReply("sec_mode_activated", { mode: targetMode.toUpperCase() });
                }
            } else if (targetMode === "friendly") {
                closeModePopup();
            }
        });
    });

    document.addEventListener("click", (e) => {
        if (modeSelectorPopup && modeSelectorPopup.classList.contains("open")) {
            if (!modeSelectorPopup.contains(e.target) && (!secModeBadge || !secModeBadge.contains(e.target))) {
                closeModePopup();
            }
        }
    });

    // ==========================================================================
    // 8. TACTICAL MUTE CONTROLLER (Physical / UI Button Unlock Requirement)
    // ==========================================================================
    function updateMuteUI(muted, { preservePresetReply = false } = {}) {
        isMuted = !!muted;
        updateAskButton();
        if (!muteBtn) return;

        if (!isServerConnected) {
            muteBtn.classList.add("server-offline");
            muteBtn.classList.remove("muted");
            if (muteBtnIcon) muteBtnIcon.innerHTML = isMuted ? HUD_BTN_ICONS.micOff : HUD_BTN_ICONS.mic;
            if (muteBtnLabel) muteBtnLabel.textContent = isMuted ? t("micMuted") : "MIC: OFFLINE";
            muteBtn.title = t("micTitleOffline");
            updateSpeechBubble();
            return;
        }

        muteBtn.classList.remove("server-offline");
        muteBtn.classList.toggle("muted", isMuted);
        if (isMuted) {
            if (muteBtnIcon) muteBtnIcon.innerHTML = HUD_BTN_ICONS.micOff;
            if (muteBtnLabel) muteBtnLabel.innerHTML = `${t("micMuted")} <span class="mute-sub-hint">${t("micUnlockHint")}</span>`;
            muteBtn.title = t("micTitleMuted");
            if (!preservePresetReply && axlReply && currentState !== "SPEAKING" && !(lastAxlPreset && lastAxlPreset.key === "mute_on")) {
                setAxlPresetReply("mute_status");
            }
        } else {
            if (muteBtnIcon) muteBtnIcon.innerHTML = HUD_BTN_ICONS.mic;
            if (muteBtnLabel) muteBtnLabel.textContent = t("micActive");
            muteBtn.title = t("micTitleActive");
        }
        updateSpeechBubble();
    }

    if (muteBtn) {
        muteBtn.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (!isServerConnected) {
                connectWebSocket();
                return;
            }
            const newMuted = !isMuted;
            updateMuteUI(newMuted);
            if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({
                    type: "TOGGLE_MUTE",
                    muted: newMuted,
                    lang: uiLang
                }));
            }
        });
    }

    // ==========================================================================
    // 9. BIOMETRICS & VISOR STATE CONTROLLER
    // ==========================================================================
    function updateBiometrics(data) {
        const id = (data.identity || "UNKNOWN").toUpperCase();
        const score = typeof data.score === "number" ? data.score : 0.0;
        const auth = !!data.authorized;

        if (bioIdentity) {
            bioIdentity.textContent = id;
            bioIdentity.classList.remove("bio-id-admin", "bio-id-owner", "bio-id-stranger");
            if (id === "ADMIN_TERMINAL") {
                bioIdentity.classList.add("bio-id-admin");
            } else if (id === "OWNER") {
                bioIdentity.classList.add("bio-id-owner");
            } else if (!auth) {
                bioIdentity.classList.add("bio-id-stranger");
            }
        }
        if (bioScoreText) bioScoreText.textContent = score.toFixed(3);
        const percent = Math.min(100, Math.max(0, Math.round(score * 100)));
        if (bioScoreBar) bioScoreBar.style.width = `${percent}%`;

        if (bioAuthStatus) {
            bioAuthStatus.className = "bio-value";
            if (id === "ADMIN_TERMINAL") {
                bioAuthStatus.classList.add("auth-owner");
                bioAuthStatus.textContent = "ADMIN / AUTH";
            } else if (id === "OWNER") {
                bioAuthStatus.classList.add("auth-owner");
                bioAuthStatus.textContent = "ADMIN";
            } else if (auth) {
                bioAuthStatus.classList.add("auth-friend");
                bioAuthStatus.textContent = "AUTHORIZED";
            } else {
                bioAuthStatus.classList.add("auth-stranger");
                bioAuthStatus.textContent = "STRANGER";
                if (securityMode !== "friendly" || data.alert || id === "STRANGER_TERMINAL") {
                    setVisorState("ALERT", "SECURITY BREACH", "UNAUTHORIZED SPEAKER ACCESS");
                    setTimeout(() => {
                        if (currentState === "ALERT") setVisorState("IDLE");
                    }, 4000);
                }
            }
        }
    }

    function setVisorState(state, customLabel, customSub) {
        currentState = (state || "IDLE").toUpperCase();

        // Preserve non-state classes like 'telemetry-active'
        body.classList.remove("state-idle", "state-listening", "state-thinking", "state-speaking", "state-alert");
        body.classList.add(`state-${currentState.toLowerCase()}`);

        if (currentState === "IDLE") {
            // When returning to IDLE standby, start/re-arm the subdued dimming timer
            resetInactivityTimer();
        } else {
            // Any active interaction (LISTENING, THINKING, SPEAKING, ALERT) wakes the display immediately
            wakeScreen();
            if (idleInactivityTimer) {
                clearTimeout(idleInactivityTimer);
                idleInactivityTimer = null;
            }
        }

        const defaults = {
            IDLE: {
                label: "STANDBY // PASSIVE SURVEILLANCE",
                sub: "ACOUSTIC ARRAY: ACTIVE (16kHz PCM)"
            },
            LISTENING: {
                label: "ACOUSTIC SENSORS ACTIVE // LISTENING",
                sub: "VOICE STREAM INGESTION IN PROGRESS"
            },
            THINKING: {
                label: "NEURAL CORE // COGNITIVE INFERENCE",
                sub: "MULTIMODAL DISPATCH & FUNCTION CALLING"
            },
            SPEAKING: {
                label: "VOCAL TRANSMISSION // STREAMING PCM",
                sub: "NEURAL TTS ENGINE ACTIVE"
            },
            ALERT: {
                label: "ALERT // UNAUTHORIZED ENTITY DETECTED",
                sub: "BIOMETRIC REJECTION PROTOCOL ACTIVE"
            }
        };

        const config = defaults[currentState] || defaults["IDLE"];
        if (stateLabel) stateLabel.textContent = customLabel || config.label;
        if (stateSub) stateSub.textContent = customSub || config.sub;
        if (currentState !== "LISTENING" && currentState !== "IDLE") {
            targetMicLevel = 0.0;
        }
        updateAskButton();
        updateSpeechBubble();
    }

    // ==========================================================================
    // 9. CYBERNETIC VIDEO AVATAR ENGINE (A-X-L NEON ROBOTIC DOG)
    // ==========================================================================
    function initVideoAvatar() {
        if (!visorVideo) return;
        visorVideo.playsInline = true;
        visorVideo.muted = true;
        visorVideo.loop = true;

        const attemptPlay = () => {
            const p = visorVideo.play();
            if (p !== undefined) {
                p.catch(() => {
                    // Browser policy fallback: play on first user interaction
                    const onFirstUserAction = () => {
                        visorVideo.play().catch(() => {});
                        window.removeEventListener("pointerdown", onFirstUserAction);
                        window.removeEventListener("keydown", onFirstUserAction);
                    };
                    window.addEventListener("pointerdown", onFirstUserAction, { once: true });
                    window.addEventListener("keydown", onFirstUserAction, { once: true });
                });
            }
        };
        attemptPlay();
    }

    function switchAvatarVideo(videoSrc) {
        if (!visorVideo || !videoSrc) return;
        const currentSrc = visorVideo.getAttribute("data-current-src") || "";
        if (currentSrc === videoSrc) return;
        visorVideo.setAttribute("data-current-src", videoSrc);
        const source = visorVideo.querySelector("source");
        if (source) {
            source.src = videoSrc;
        } else {
            visorVideo.src = videoSrc;
        }
        visorVideo.load();
        visorVideo.play().catch(() => {});
    }

    // ==========================================================================
    // 10. CONTEXTUAL SPEECH BUBBLE CONTROLLER (COMIC STATUS BALLOON OVER AVATAR)
    // ==========================================================================
    const BUBBLE_QUOTES = {//All notes here are for when I'll create the actual animation
        //NOTE: Taking a nap only with nap animation
        IDLE: [
            "Waiting for ya...",
            "100% tactical good boy.",
            "Scanning room for snacks... err, threats.",
            "Say 'A-X-L' to wake me up!",
            "Cyber-tail wagging at 60 FPS!",
            "Ready when you are, boss.",
            "All sensors nominal. Waiting...",
            "Taking a nap, but you can wake me up every time!"
        ],
        MUTE: [
            "I've headphones, can't hear you!",
            "Sensors muted! La la la...",
            "Microphone blocked! Safe mode on",
            "Digital earplugs engaged :)",
            "Can't hear ya! Tap MIC to unlock ;)"
        ],
        LISTENING: [
            "Ears up! I'm all ears...",
            "I'm listening, human!",
            "Acoustic array locked on",
            "Go ahead, speak up!",
            "Recording your voice packet..."
        ],
        THINKING: [
            "Consulting Gemini neural net...",
            "Crunching bytes, hang on!",
            "Processing... don't rush the doggo",
            "Quantum gears turning...",
            "Analyzing intent..."
        ],
        ALERT: [
            "INTRUDER DETECTED! Grrr...",
            "Stranger danger! Step back!",
            "Targeting reticles locked!",
            "Who let the stranger in?!",
            "Security threat flagged!"
        ],
        //NOTE: vacation only with sunbath animation
        OFFLINE: [
            "LOST LINK // Server is offline...",
            "No signal... going on vacation.",
            "OFFLINE: OH NO! Master Server is gone!",
            "Disconnected! Where's my Wi-Fi?",
            "404: Master brain not found."
        ],
        
        //When the screen has low lum
        SUBDUED: [
            "Screen Low, conserving AMOLED pixels...",
        ],
        MUSIC: [
            "Vibing to the beat... ♪",
            "Acoustics locked on target!",
            "This track actually slaps.",
            "Cyber-ears calibrated to the rhythm.",
            "Audio stream crisp & synced!"
        ],
        MUSIC_PAUSED: [
            "Music paused. Ears back on guard.",
            "Hit play whenever you're ready!",
            "Standing by on the beat..."
        ]
    };

    function updateSpeechBubble(forcedText, forceNewQuote = false) {
        if (!speechBubble || !bubbleText) return;

        // 1. If speaking, hide the bubble (per ToDo: not for speaking)
        if (currentState === "SPEAKING") {
            speechBubble.classList.add("bubble-speaking");
            currentBubbleCategory = "SPEAKING";
            return;
        }
        speechBubble.classList.remove("bubble-speaking");

        let category = "IDLE";
        let themeClass = "bubble-idle";

        // 2. Check offline state
        if (!isServerConnected) {
            category = "OFFLINE";
            themeClass = "bubble-offline";
        }
        // 3. Check mute state
        else if (isMuted) {
            category = "MUTE";
            themeClass = "bubble-mute";
        }
        // 4. Check alert / stranger state
        else if (currentState === "ALERT") {
            category = "ALERT";
            themeClass = "bubble-alert";
        }
        // 5. Check listening state
        else if (currentState === "LISTENING") {
            category = "LISTENING";
            themeClass = "bubble-listening";
        }
        // 6. Check thinking state
        else if (currentState === "THINKING") {
            category = "THINKING";
            themeClass = "bubble-thinking";
        }
        // 7. Check subdued state
        else if (body.classList.contains("hud-subdued")) {
            category = "SUBDUED";
            themeClass = "bubble-idle";
        }
        // 8. Check active Music Player widget (takes priority over IDLE even when telemetry is open)
        else if (body.classList.contains("music-active")) {
            category = currentMusicData && currentMusicData.playing ? "MUSIC" : "MUSIC_PAUSED";
            themeClass = "bubble-idle";
        }

        // Apply theme classes
        speechBubble.classList.remove(
            "bubble-offline",
            "bubble-mute",
            "bubble-alert",
            "bubble-listening",
            "bubble-thinking",
            "bubble-idle"
        );
        speechBubble.classList.add(themeClass);

        // Decide if a new quote should be picked:
        // - explicit forcedText passed
        // - explicit forceNewQuote (click or periodic rotation timer)
        // - state category changed (e.g. IDLE -> OFFLINE, OFFLINE -> IDLE, etc.)
        // - first boot when currentBubbleQuote is empty
        const categoryChanged = (category !== currentBubbleCategory);
        const shouldChangeQuote = Boolean(forcedText || forceNewQuote || categoryChanged || !currentBubbleQuote);

        currentBubbleCategory = category;

        if (shouldChangeQuote) {
            let textToDisplay = forcedText;
            if (!textToDisplay) {
                const quotes = BUBBLE_QUOTES[category] || BUBBLE_QUOTES.IDLE;
                let nextIndex = Math.floor(Math.random() * quotes.length);
                if (quotes.length > 1 && quotes[nextIndex] === currentBubbleQuote) {
                    nextIndex = (nextIndex + 1) % quotes.length;
                }
                textToDisplay = quotes[nextIndex];
            }

            currentBubbleQuote = textToDisplay;
            lastBubbleChangeTime = Date.now();
            bubbleText.textContent = textToDisplay;

            speechBubble.classList.remove("pop");
            void speechBubble.offsetWidth; // trigger reflow for smooth pop
            speechBubble.classList.add("pop");
        }
    }

    if (speechBubble) {
        speechBubble.addEventListener("click", (e) => {
            e.stopPropagation();
            updateSpeechBubble(null, true);
        });
    }

    function startBubbleRotationLoop() {
        if (bubbleRotateInterval) clearInterval(bubbleRotateInterval);
        bubbleRotateInterval = setInterval(() => {
            const now = Date.now();

            // 1. Master Server Offline: rotate calmly once every minute (60s)
            if (!isServerConnected) {
                if (now - lastBubbleChangeTime >= BUBBLE_OFFLINE_ROTATE_MS) {
                    updateSpeechBubble(null, true);
                }
                return;
            }

            // 2. Normal Online Idle: rotate every 15s (if not muted, not subdued, not speaking)
            if (currentState === "IDLE" && !isMuted && !body.classList.contains("hud-subdued")) {
                if (now - lastBubbleChangeTime >= BUBBLE_IDLE_ROTATE_MS) {
                    updateSpeechBubble(null, true);
                }
            }
        }, 1000);
    }
    const startBubbleIdleLoop = startBubbleRotationLoop;

    // ==========================================================================
    // 10. 60FPS PROCEDURAL VISOR HUD CANVAS RENDERER (Fallback/Overlay)
    // ==========================================================================
    function renderVisor() {
        if (!canvas || !ctx || canvas.style.display === "none") {
            return;
        }

        const dpr = window.devicePixelRatio || 1;
        const width = canvas.width / dpr;
        const height = canvas.height / dpr;
        const cx = width / 2;
        const cy = height / 2;
        const maxRadius = Math.min(cx, cy) * 0.85;

        ctx.clearRect(0, 0, width, height);
        animTime += 0.02;

        let primaryColor = "#00f0ff";
        let secondaryColor = "rgba(0, 240, 255, 0.2)";
        let glowColor = "rgba(0, 240, 255, 0.5)";

        if (currentState === "LISTENING") {
            primaryColor = "#0088ff";
            secondaryColor = "rgba(0, 136, 255, 0.3)";
            glowColor = "rgba(0, 136, 255, 0.7)";
        } else if (currentState === "THINKING") {
            primaryColor = "#b038ff";
            secondaryColor = "rgba(176, 56, 255, 0.25)";
            glowColor = "rgba(176, 56, 255, 0.7)";
        } else if (currentState === "SPEAKING") {
            primaryColor = "#00e5ff";
            secondaryColor = "rgba(0, 229, 255, 0.3)";
            glowColor = "rgba(0, 229, 255, 0.8)";
        } else if (currentState === "ALERT") {
            primaryColor = "#ff003b";
            secondaryColor = "rgba(255, 0, 59, 0.35)";
            glowColor = "rgba(255, 0, 59, 0.9)";
        }

        ctx.save();
        ctx.shadowBlur = 10;
        ctx.shadowColor = glowColor;

        // --- LAYER 1: Outer Segmented Rotating Ring ---
        const outerRotSpeed = currentState === "THINKING" ? animTime * 1.5 : animTime * 0.3;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(outerRotSpeed);
        ctx.strokeStyle = secondaryColor;
        ctx.lineWidth = 2;
        ctx.setLineDash([12, 8, 4, 8]);
        ctx.beginPath();
        ctx.arc(0, 0, maxRadius, 0, Math.PI * 2);
        ctx.stroke();

        for (let i = 0; i < 4; i++) {
            const angle = (i * Math.PI) / 2;
            const tx1 = Math.cos(angle) * (maxRadius - 8);
            const ty1 = Math.sin(angle) * (maxRadius - 8);
            const tx2 = Math.cos(angle) * (maxRadius + 8);
            const ty2 = Math.sin(angle) * (maxRadius + 8);
            ctx.strokeStyle = primaryColor;
            ctx.lineWidth = 3;
            ctx.setLineDash([]);
            ctx.beginPath();
            ctx.moveTo(tx1, ty1);
            ctx.lineTo(tx2, ty2);
            ctx.stroke();
        }
        ctx.restore();

        // --- LAYER 2: Middle Concentric Radar / Wave Ring ---
        const midRadius = maxRadius * 0.72;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(-animTime * 0.5);
        ctx.strokeStyle = primaryColor;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([20, 15]);
        ctx.beginPath();
        ctx.arc(0, 0, midRadius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();

        // --- LAYER 3: Dynamic State Core Waveform / Equalizer ---
        const coreRadius = maxRadius * 0.42;

        if (currentState === "SPEAKING") {
            const numBars = 32;
            for (let i = 0; i < numBars; i++) {
                const angle = (i / numBars) * Math.PI * 2 + animTime * 0.5;
                const barHeight = 8 + Math.abs(Math.sin(animTime * 4 + i * 0.5)) * 36;
                const r1 = coreRadius;
                const r2 = coreRadius + barHeight;

                ctx.strokeStyle = primaryColor;
                ctx.lineWidth = 3;
                ctx.setLineDash([]);
                ctx.beginPath();
                ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
                ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
                ctx.stroke();
            }
        } else if (currentState === "LISTENING") {
            const pulse = (animTime * 2) % 1;
            for (let i = 0; i < 3; i++) {
                const p = (pulse + i * 0.33) % 1;
                ctx.strokeStyle = primaryColor;
                ctx.globalAlpha = 1 - p;
                ctx.lineWidth = 2;
                ctx.setLineDash([]);
                ctx.beginPath();
                ctx.arc(cx, cy, coreRadius + p * 40, 0, Math.PI * 2);
                ctx.stroke();
            }
            ctx.globalAlpha = 1.0;
        } else if (currentState === "THINKING") {
            const numNodes = 6;
            for (let i = 0; i < numNodes; i++) {
                const angle = (i / numNodes) * Math.PI * 2 + animTime * 2.5;
                const nx = cx + Math.cos(angle) * (coreRadius * 0.85);
                const ny = cy + Math.sin(angle) * (coreRadius * 0.85);
                ctx.fillStyle = primaryColor;
                ctx.beginPath();
                ctx.arc(nx, ny, 4, 0, Math.PI * 2);
                ctx.fill();
            }
        }

        // Central Cybernetic Hound Iris / Core Dot
        const corePulse = Math.sin(animTime * 2) * 4;
        ctx.fillStyle = primaryColor;
        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(4, coreRadius * 0.35 + corePulse), 0, Math.PI * 2);
        ctx.fill();

        ctx.restore();
        animFrameId = requestAnimationFrame(renderVisor);
    }

    // ==========================================================================
    // 11. REAL-TIME AUDIO-REACTIVE AURA ENGINE (Subtle Dynamic Microphone VU)
    // ==========================================================================
    function startAudioReactiveLoop() {
        function stepAudioGlow() {
            // Fast attack (~0.35) for instant vocal response, gentle decay (~0.12) to avoid jitter
            const speed = targetMicLevel > currentMicLevel ? 0.35 : 0.12;
            currentMicLevel += (targetMicLevel - currentMicLevel) * speed;
            if (currentMicLevel < 0.001) {
                currentMicLevel = 0.0;
            }

            // Continuous natural decay towards zero
            targetMicLevel *= 0.88;

            document.documentElement.style.setProperty("--mic-level", currentMicLevel.toFixed(3));
            requestAnimationFrame(stepAudioGlow);
        }
        requestAnimationFrame(stepAudioGlow);
    }

    // ==========================================================================
    // 12. ONE UI 9 x A-X-L SPOTIFY CONNECT MUSIC PLAYER ENGINE
    // ==========================================================================
    const musicPanel = document.getElementById("music-player-panel");
    const musicReopenBadge = document.getElementById("music-reopen-badge");
    const musicMiniLabel = document.getElementById("music-mini-label");
    const musicCloseBtn = document.getElementById("music-close-btn");
    const musicStatusPill = document.getElementById("music-status-pill");
    const musicSourcePill = document.getElementById("music-source-pill");
    const musicStatusText = document.getElementById("music-status-text");
    const musicDevicePill = document.getElementById("music-device-pill");
    const musicDeviceName = document.getElementById("music-device-name");
    const musicArtImg = document.getElementById("music-art-img");
    const musicArtFallback = document.getElementById("music-art-fallback");
    const musicTrackTitle = document.getElementById("music-track-title");
    const musicTrackArtist = document.getElementById("music-track-artist");
    const musicTrackAlbum = document.getElementById("music-track-album");
    const musicMetaCol = document.getElementById("music-meta-col");
    const musicLikeHeart = document.getElementById("music-like-heart");
    const musicSeekSlider = document.getElementById("music-seek-slider");
    const musicTimeCur = document.getElementById("music-time-cur");
    const musicTimeTot = document.getElementById("music-time-tot");
    const musicBtnShuffle = document.getElementById("music-btn-shuffle");
    const musicBtnPrev = document.getElementById("music-btn-prev");
    const musicBtnPlay = document.getElementById("music-btn-play");
    const musicIconPath = document.getElementById("music-icon-path");
    const musicBtnNext = document.getElementById("music-btn-next");
    const musicBtnLoop = document.getElementById("music-btn-loop");
    const musicLoopBadge = document.getElementById("music-loop-badge");
    const musicVolSlider = document.getElementById("music-vol-slider");
    const musicVolPct = document.getElementById("music-vol-pct");
    const musicVolIcon = document.getElementById("music-vol-icon");
    const musicVolWave1 = document.getElementById("music-vol-wave-1");
    const musicVolWave2 = document.getElementById("music-vol-wave-2");
    const musicVolMuteX = document.getElementById("music-vol-mute-x");

    // Set to true only for local UI preview when Spotify is unavailable
    const TEMP_FORCE_SHOW_MUSIC_PREVIEW = false;

    let currentMusicData = {
        playing: false,
        track: "",
        track_uri: "",
        artists: "",
        album: "",
        album_art: "",
        device_name: "",
        volume_percent: 50,
        repeat_state: "off",
        progress_ms: 0,
        duration_ms: 0,
        timestamp: Date.now(),
    };
    let wsDisconnectCount = 0;
    let musicMinimized = false;
    let musicPausePendingUntil = 0;
    let musicOptPlayUntil = 0;
    let musicOptPlayVal = null;
    let musicOptVolUntil = 0;
    let musicOptVolVal = null;
    let musicOptShuffleUntil = 0;
    let musicOptShuffleVal = null;
    let musicOptRepeatUntil = 0;
    let musicOptRepeatVal = null;
    let musicOptSeekUntil = 0;
    let musicLocalSyncAt = performance.now();
    let isSeekingMusic = false;
    let isAdjustingMusicVol = false;
    let musicShowRemainingTime = (() => {
        try {
            return localStorage.getItem("axl_music_show_remaining") === "1";
        } catch (_) {
            return false;
        }
    })();

    let lastAppliedMusicThemeKey = "";

    function applyMusicThemeColors(colors) {
        if (!musicPanel) return;
        const hasColors = Boolean(colors && colors.c1 && colors.c2 && colors.c1_rgb && colors.c2_rgb);
        const key = hasColors ? `${colors.c1}|${colors.c2}` : "";
        if (key === lastAppliedMusicThemeKey) return;
        lastAppliedMusicThemeKey = key;

        if (hasColors) {
            musicPanel.style.setProperty("--music-c1", colors.c1);
            musicPanel.style.setProperty("--music-c2", colors.c2);
            musicPanel.style.setProperty("--music-c1-rgb", colors.c1_rgb);
            musicPanel.style.setProperty("--music-c2-rgb", colors.c2_rgb);
        } else {
            musicPanel.style.removeProperty("--music-c1");
            musicPanel.style.removeProperty("--music-c2");
            musicPanel.style.removeProperty("--music-c1-rgb");
            musicPanel.style.removeProperty("--music-c2-rgb");
        }
    }

    function formatMusicMs(ms) {
        const totalSec = Math.max(0, Math.floor((ms || 0) / 1000));
        const mins = Math.floor(totalSec / 60);
        const secs = totalSec % 60;
        return `${mins}:${secs < 10 ? "0" : ""}${secs}`;
    }

    function formatMusicTotalOrRemaining(curMs, durMs) {
        const dur = Math.max(0, Number(durMs) || 0);
        const cur = Math.max(0, Math.min(dur, Number(curMs) || 0));
        if (musicShowRemainingTime) {
            return `-${formatMusicMs(Math.max(0, dur - cur))}`;
        }
        return formatMusicMs(dur);
    }

    function updateMusicVolumeIcon(vol, supported = true) {
        if (!musicVolIcon) return;
        const v = Math.max(0, Math.min(100, Number(vol) || 0));
        const isMutedOrOff = !supported || v <= 0;
        if (musicVolMuteX) musicVolMuteX.toggleAttribute("hidden", !isMutedOrOff);
        if (musicVolWave1) musicVolWave1.toggleAttribute("hidden", isMutedOrOff || v < 35);
        if (musicVolWave2) musicVolWave2.toggleAttribute("hidden", isMutedOrOff || v < 70);
        if (isMutedOrOff) {
            musicVolIcon.style.color = supported ? "rgba(255, 90, 120, 0.88)" : "rgba(200, 224, 240, 0.45)";
        } else if (v >= 70) {
            musicVolIcon.style.color = "var(--music-c1, #00f0ff)";
        } else {
            musicVolIcon.style.color = "rgba(220, 240, 255, 0.88)";
        }
    }

    function setMusicMarqueeText(el, text) {
        if (!el) return;
        const value = text || "";
        const curWidth = el.clientWidth;
        if (el.dataset.marqueeText === value && el.dataset.marqueeWidth === String(curWidth) && curWidth > 0) {
            return;
        }
        el.dataset.marqueeText = value;
        el.dataset.marqueeWidth = String(curWidth);

        let span = el.querySelector(".music-marquee-text");
        if (!span) {
            el.textContent = "";
            span = document.createElement("span");
            span.className = "music-marquee-text";
            el.appendChild(span);
        }
        if (span.textContent !== value) {
            span.textContent = value;
        }
        el.classList.remove("is-scrolling");
        el.style.removeProperty("--marquee-dist");
        el.style.removeProperty("--marquee-dur");
        requestAnimationFrame(() => {
            if (!el.isConnected) return;
            el.dataset.marqueeWidth = String(el.clientWidth);
            const overflow = span.scrollWidth - el.clientWidth;
            if (overflow > 2) {
                const dur = Math.max(9.5, Math.min(24, overflow / 14 + 5.5));
                el.style.setProperty("--marquee-dist", `-${overflow}px`);
                el.style.setProperty("--marquee-dur", `${dur.toFixed(1)}s`);
                el.classList.add("is-scrolling");
            }
        });
    }

    function sendMusicCommand(payload) {
        if (!ws || ws.readyState !== WebSocket.OPEN) return;
        ws.send(JSON.stringify(Object.assign({ type: "MUSIC_COMMAND" }, payload)));
    }

    function renderMusicProgress(progressMs, durationMs) {
        const dur = Math.max(0, Number(durationMs) || 0);
        const cur = Math.max(0, Math.min(dur || 1, Number(progressMs) || 0));
        const pct = dur > 0 ? Math.min(100, Math.max(0, (cur / dur) * 100)) : 0;

        if (musicSeekSlider && !isSeekingMusic) {
            musicSeekSlider.max = dur > 0 ? String(dur) : "1000";
            musicSeekSlider.value = dur > 0 ? String(cur) : "0";
            musicSeekSlider.style.setProperty("--slider-pct", `${pct.toFixed(2)}%`);
        }
        if (musicTimeCur && !isSeekingMusic) musicTimeCur.textContent = formatMusicMs(cur);
        if (musicTimeTot && !isSeekingMusic) musicTimeTot.textContent = formatMusicTotalOrRemaining(cur, dur);
    }

    function getEstimatedMusicProgressMs() {
        const dur = Math.max(0, Number(currentMusicData.duration_ms) || 0);
        const base = Math.max(0, Number(currentMusicData.progress_ms) || 0);
        if (!currentMusicData.playing) return dur > 0 ? Math.min(dur, base) : base;
        const delta = Math.min(4000, Math.max(0, performance.now() - musicLocalSyncAt));
        const est = base + delta;
        return dur > 0 ? Math.min(dur, est) : est;
    }

    function updateMusicPlayerUI(patch) {
        if (!musicPanel || !patch) return;
        const wasTrack = Boolean(currentMusicData.track);
        const prevPlaying = Boolean(currentMusicData.playing);
        const isOptimistic = Boolean(patch._optimistic);
        const effectivePatch = Object.assign({}, patch);
        delete effectivePatch._optimistic;

        const nowMs = Date.now();
        if (effectivePatch.playing === false) {
            musicPausePendingUntil = 0;
        } else if (nowMs < musicPausePendingUntil && effectivePatch.playing === true) {
            // Ignore in-flight playing=true poll briefly after user clicked X to pause & close
            effectivePatch.playing = false;
        }

        if (!isOptimistic) {
            // Prevent in-flight polls from bouncing back UI state right after a click
            if (typeof effectivePatch.playing === "boolean" && nowMs < musicOptPlayUntil) {
                if (effectivePatch.playing === musicOptPlayVal) {
                    musicOptPlayUntil = 0;
                } else {
                    effectivePatch.playing = musicOptPlayVal;
                }
            }
            if (typeof effectivePatch.volume_percent === "number" && nowMs < musicOptVolUntil) {
                if (Math.abs(effectivePatch.volume_percent - musicOptVolVal) <= 1) {
                    musicOptVolUntil = 0;
                } else {
                    effectivePatch.volume_percent = musicOptVolVal;
                }
            }
            if (typeof effectivePatch.shuffle_state === "boolean" && nowMs < musicOptShuffleUntil) {
                if (effectivePatch.shuffle_state === musicOptShuffleVal) {
                    musicOptShuffleUntil = 0;
                } else {
                    effectivePatch.shuffle_state = musicOptShuffleVal;
                }
            }
            if (typeof effectivePatch.repeat_state === "string" && nowMs < musicOptRepeatUntil) {
                if (effectivePatch.repeat_state.toLowerCase() === musicOptRepeatVal) {
                    musicOptRepeatUntil = 0;
                } else {
                    effectivePatch.repeat_state = musicOptRepeatVal;
                }
            }
            if (typeof effectivePatch.progress_ms === "number" && nowMs < musicOptSeekUntil) {
                delete effectivePatch.progress_ms;
            }
        }

        // Freeze estimated playback position when transitioning into pause if no exact progress was provided
        if (prevPlaying && effectivePatch.playing === false && typeof effectivePatch.progress_ms !== "number") {
            effectivePatch.progress_ms = getEstimatedMusicProgressMs();
        }

        if (TEMP_FORCE_SHOW_MUSIC_PREVIEW && !effectivePatch.track) {
            effectivePatch.track = currentMusicData.track || "Preview Track // A-X-L";
            effectivePatch.artists = currentMusicData.artists || "Spotify Connect (Preview)";
            effectivePatch.device_name = currentMusicData.device_name || "A-X-L Speaker";
            if (!effectivePatch.duration_ms) {
                effectivePatch.duration_ms = currentMusicData.duration_ms || 210000;
                effectivePatch.progress_ms = currentMusicData.progress_ms || 95000;
            }
            if (typeof effectivePatch.volume_percent !== "number") {
                effectivePatch.volume_percent = currentMusicData.volume_percent ?? 55;
            }
            effectivePatch.supports_volume = true;
        }

        const hasProgressUpdate = typeof effectivePatch.progress_ms === "number";
        currentMusicData = Object.assign({}, currentMusicData, effectivePatch);
        if (hasProgressUpdate || prevPlaying !== Boolean(currentMusicData.playing)) {
            // Anchor interpolation strictly to local monotonic clock on progress sync or play/pause flip
            musicLocalSyncAt = performance.now();
        }

        const hasTrack = TEMP_FORCE_SHOW_MUSIC_PREVIEW || Boolean(currentMusicData.track);
        // On initial page load / reconnect, keep player minimized if Spotify is paused; auto-open only while playing
        if (TEMP_FORCE_SHOW_MUSIC_PREVIEW) {
            if (!wasTrack && !musicMinimized) musicMinimized = false;
        } else if (currentMusicData.playing) {
            musicMinimized = false;
        } else if (!hasTrack) {
            musicMinimized = false;
        } else if (!wasTrack) {
            musicMinimized = true;
        }

        const wasMusicActive = body.classList.contains("music-active");
        const showCard = hasTrack && !musicMinimized;
        musicPanel.hidden = !showCard;
        body.classList.toggle("music-active", showCard);

        if (musicReopenBadge) {
            musicReopenBadge.hidden = !(hasTrack && musicMinimized);
            if (musicMiniLabel) {
                musicMiniLabel.textContent = currentMusicData.playing ? "PLAYING" : "";
            }
        }

        if (!hasTrack) {
            if (wasMusicActive) updateSpeechBubble();
            return;
        }

        const isPlaying = Boolean(currentMusicData.playing);
        if (wasMusicActive !== showCard || prevPlaying !== isPlaying) {
            updateSpeechBubble();
        }
        if (musicSourcePill) {
            musicSourcePill.classList.remove("is-offline");
            musicSourcePill.title = currentMusicData.source === "sonos_lan"
                ? t("musicSourceSonos")
                : t("musicSourceSpotify");
        }
        if (musicStatusPill) {
            musicStatusPill.classList.remove("offline");
            musicStatusPill.classList.toggle("paused", !isPlaying);
        }
        if (musicStatusText) {
            musicStatusText.textContent = isPlaying ? "LIVE" : "PAUSED";
        }
        if (musicDevicePill) musicDevicePill.classList.remove("offline");
        if (musicDeviceName) {
            musicDeviceName.textContent = currentMusicData.device_name || "Spotify";
        }
        if (musicTrackTitle) setMusicMarqueeText(musicTrackTitle, currentMusicData.track || t("musicUnknownTrack"));
        if (musicTrackArtist) setMusicMarqueeText(musicTrackArtist, currentMusicData.artists || "Spotify Connect");
        if (musicTrackAlbum) setMusicMarqueeText(musicTrackAlbum, currentMusicData.album || "");
        applyMusicThemeColors(currentMusicData.theme_colors || null);

        if (musicArtImg && musicArtFallback) {
            if (currentMusicData.album_art) {
                if (musicArtImg.getAttribute("src") !== currentMusicData.album_art) {
                    musicArtImg.src = currentMusicData.album_art;
                }
                musicArtImg.hidden = false;
                musicArtFallback.hidden = true;
            } else {
                musicArtImg.hidden = true;
                musicArtFallback.hidden = false;
            }
        }

        if (musicIconPath) {
            // Pause two vertical bars (||) while playing; Play triangle (>) while paused
            musicIconPath.setAttribute(
                "d",
                isPlaying
                    ? "M6 5h4v14H6zm8 0h4v14h-4z"
                    : "M8 5v14l11-7z"
            );
        }

        const disallows = (currentMusicData.disallows && typeof currentMusicData.disallows === "object")
            ? currentMusicData.disallows
            : {};
        const shuffleAllowed = !disallows.toggling_shuffle;
        const repeatAllowed = !(disallows.toggling_repeat_context && disallows.toggling_repeat_track);
        const prevAllowed = !disallows.skipping_prev || !disallows.seeking;
        const nextAllowed = !disallows.skipping_next;
        const seekAllowed = !disallows.seeking;

        if (musicBtnShuffle) {
            musicBtnShuffle.disabled = !shuffleAllowed;
            musicBtnShuffle.classList.toggle("ctrl-disabled", !shuffleAllowed);
            musicBtnShuffle.classList.toggle("active", shuffleAllowed && Boolean(currentMusicData.shuffle_state));
            musicBtnShuffle.title = shuffleAllowed
                ? "Riproduzione casuale (Shuffle)"
                : "Riproduzione casuale non disponibile in questa modalità (es. DJ)";
        }

        const rep = (currentMusicData.repeat_state || "off").toLowerCase();
        if (musicBtnLoop) {
            musicBtnLoop.disabled = !repeatAllowed;
            musicBtnLoop.classList.toggle("ctrl-disabled", !repeatAllowed);
            musicBtnLoop.classList.toggle("active", repeatAllowed && (rep === "context" || rep === "track"));
            musicBtnLoop.title = repeatAllowed
                ? "Modalità Loop (Off / Playlist / Brano)"
                : "Loop non disponibile in questa modalità (es. DJ)";
        }
        if (musicLoopBadge) {
            musicLoopBadge.hidden = !repeatAllowed || rep !== "track";
        }
        if (musicBtnPrev) {
            musicBtnPrev.disabled = !prevAllowed;
            musicBtnPrev.classList.toggle("ctrl-disabled", !prevAllowed);
        }
        if (musicBtnNext) {
            musicBtnNext.disabled = !nextAllowed;
            musicBtnNext.classList.toggle("ctrl-disabled", !nextAllowed);
        }
        if (musicSeekSlider) {
            musicSeekSlider.disabled = !seekAllowed;
        }

        const volSupported = TEMP_FORCE_SHOW_MUSIC_PREVIEW || (currentMusicData.supports_volume !== false);
        const volRow = musicVolSlider ? musicVolSlider.closest(".music-volume-row") : null;
        if (volRow) {
            volRow.hidden = !volSupported;
            volRow.classList.toggle("vol-disabled", !volSupported);
            volRow.title = volSupported
                ? t("musicVolSupported")
                : t("musicVolUnsupported");
        }
        if (musicVolSlider) {
            musicVolSlider.disabled = !volSupported;
            if (!volSupported) {
                musicVolSlider.value = "0";
                musicVolSlider.style.setProperty("--slider-pct", "0%");
                if (musicVolPct) musicVolPct.textContent = "N/A";
                updateMusicVolumeIcon(0, false);
            } else if (typeof currentMusicData.volume_percent === "number" && !isAdjustingMusicVol) {
                const v = Math.max(0, Math.min(100, currentMusicData.volume_percent));
                musicVolSlider.value = String(v);
                musicVolSlider.style.setProperty("--slider-pct", `${v}%`);
                if (musicVolPct) musicVolPct.textContent = `${v}%`;
                updateMusicVolumeIcon(v, true);
            }
        }

        renderMusicProgress(currentMusicData.progress_ms, currentMusicData.duration_ms);
    }

    function renderMusicOfflineUI() {
        if (!musicPanel || !currentMusicData.track) return;
        currentMusicData.playing = false;
        if (musicSourcePill) {
            musicSourcePill.classList.add("is-offline");
            musicSourcePill.title = t("musicSourceOffline");
        }
        if (musicStatusPill) {
            musicStatusPill.classList.remove("paused");
            musicStatusPill.classList.add("offline");
        }
        if (musicStatusText) musicStatusText.textContent = "OFFLINE";
        if (musicDevicePill) musicDevicePill.classList.add("offline");
        if (musicDeviceName) musicDeviceName.textContent = t("musicDisconnected");
        if (musicTrackTitle) setMusicMarqueeText(musicTrackTitle, t("musicTrackOffline"));
        if (musicTrackArtist) setMusicMarqueeText(musicTrackArtist, t("musicArtistOffline"));
        if (musicTrackAlbum) setMusicMarqueeText(musicTrackAlbum, "N/A");
        if (musicArtImg) musicArtImg.hidden = true;
        if (musicArtFallback) musicArtFallback.hidden = false;
        if (musicIconPath) musicIconPath.setAttribute("d", "M8 5v14l11-7z");
        if (musicSeekSlider) {
            musicSeekSlider.value = "0";
            musicSeekSlider.style.setProperty("--slider-pct", "0%");
        }
        if (musicTimeCur) musicTimeCur.textContent = "--:--";
        if (musicTimeTot) musicTimeTot.textContent = "--:--";
        if (musicVolSlider) {
            musicVolSlider.value = "0";
            musicVolSlider.style.setProperty("--slider-pct", "0%");
        }
        if (musicVolPct) musicVolPct.textContent = "N/A";
        updateMusicVolumeIcon(0, false);
        applyMusicThemeColors(null);
        updateSpeechBubble();
    }

    function clearMusicPlayerUI() {
        musicMinimized = false;
        applyMusicThemeColors(null);
        updateMusicPlayerUI({
            playing: false,
            track: "",
            track_uri: "",
            artists: "",
            album: "",
            album_art: "",
            device_name: "",
            progress_ms: 0,
            duration_ms: 0,
        });
    }

    function handleMusicDisconnect() {
        if (TEMP_FORCE_SHOW_MUSIC_PREVIEW) return;
        if (!currentMusicData.track) return;
        if (wsDisconnectCount >= 3) {
            // After 2 failed reconnect polling attempts, hide the stale player cleanly
            clearMusicPlayerUI();
        } else {
            renderMusicOfflineUI();
        }
    }

    function setMusicPlayerVisible(visible, notifyServer = true) {
        musicMinimized = !visible;
        const hasTrack = TEMP_FORCE_SHOW_MUSIC_PREVIEW || Boolean(currentMusicData.track);
        const showCard = hasTrack && !musicMinimized;
        if (musicPanel) musicPanel.hidden = !showCard;
        body.classList.toggle("music-active", showCard);
        if (musicReopenBadge) {
            musicReopenBadge.hidden = !(hasTrack && musicMinimized);
            if (musicMiniLabel) {
                musicMiniLabel.textContent = currentMusicData.playing ? "PLAYING" : "";
            }
        }
        updateSpeechBubble();

        if (notifyServer && ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
                type: "TOGGLE_MUSIC_PLAYER",
                visible: !musicMinimized,
                pause: musicMinimized
            }));
        }
    }

    function triggerMusicLikeHeart() {
        if (!musicLikeHeart) return;
        musicLikeHeart.classList.remove("animate");
        void musicLikeHeart.offsetWidth;
        musicLikeHeart.classList.add("animate");
    }

    function initMusicPlayerControls() {
        if (musicCloseBtn) {
            musicCloseBtn.addEventListener("click", () => {
                // Closing via X pauses playback, hides card, and syncs across kiosk & web browser
                musicPausePendingUntil = Date.now() + 4500;
                currentMusicData.playing = false;
                setMusicPlayerVisible(false, true);
            });
        }
        if (musicReopenBadge) {
            musicReopenBadge.addEventListener("click", () => {
                musicPausePendingUntil = 0;
                setMusicPlayerVisible(true, true);
                sendMusicCommand({ action: "refresh" });
            });
        }
        if (musicMetaCol) {
            let lastTapMs = 0;
            let lastLikeTriggerMs = 0;
            const handleDoubleLike = () => {
                const now = Date.now();
                if (now - lastLikeTriggerMs < 450) return;
                if (!currentMusicData.track_uri) return;
                lastLikeTriggerMs = now;
                triggerMusicLikeHeart();
                sendMusicCommand({ action: "like", track_uri: currentMusicData.track_uri });
            };
            musicMetaCol.addEventListener("dblclick", (e) => {
                e.preventDefault();
                handleDoubleLike();
            });
            musicMetaCol.addEventListener("touchend", (e) => {
                const now = Date.now();
                if (now - lastTapMs > 40 && now - lastTapMs <= 340) {
                    lastTapMs = 0;
                    e.preventDefault();
                    handleDoubleLike();
                } else {
                    lastTapMs = now;
                }
            }, { passive: false });
        }

        if (musicBtnPlay) {
            musicBtnPlay.addEventListener("click", () => {
                musicPausePendingUntil = 0;
                const nextPlaying = !Boolean(currentMusicData.playing);
                const optPatch = { playing: nextPlaying, _optimistic: true };
                if (!nextPlaying) {
                    optPatch.progress_ms = getEstimatedMusicProgressMs();
                }
                musicOptPlayVal = nextPlaying;
                musicOptPlayUntil = Date.now() + 1800;
                musicOptSeekUntil = Date.now() + 1800;
                updateMusicPlayerUI(optPatch);
                sendMusicCommand({ action: nextPlaying ? "play" : "pause" });
            });
        }
        if (musicBtnNext) {
            musicBtnNext.addEventListener("click", () => {
                musicPausePendingUntil = 0;
                musicOptSeekUntil = Date.now() + 1800;
                currentMusicData.progress_ms = 0;
                musicLocalSyncAt = performance.now();
                renderMusicProgress(0, currentMusicData.duration_ms);
                sendMusicCommand({ action: "next" });
            });
        }
        if (musicBtnPrev) {
            musicBtnPrev.addEventListener("click", () => {
                // Mirror Spotify app behavior: if > 3.5s into track OR previous track is disallowed (e.g. track 1 of playlist), restart from 0:00; otherwise go to previous track
                const disallows = (currentMusicData.disallows && typeof currentMusicData.disallows === "object")
                    ? currentMusicData.disallows
                    : {};
                const now = performance.now();
                const delta = currentMusicData.playing ? Math.max(0, now - musicLocalSyncAt) : 0;
                const estProgress = (Number(currentMusicData.progress_ms) || 0) + delta;
                musicOptSeekUntil = Date.now() + 1800;
                currentMusicData.progress_ms = 0;
                musicLocalSyncAt = now;
                renderMusicProgress(0, currentMusicData.duration_ms);
                if (disallows.skipping_prev || estProgress > 3500) {
                    sendMusicCommand({ action: "restart" });
                } else {
                    sendMusicCommand({ action: "previous" });
                }
            });
        }
        if (musicBtnShuffle) {
            musicBtnShuffle.addEventListener("click", () => {
                const nextShuffle = !Boolean(currentMusicData.shuffle_state);
                musicOptShuffleVal = nextShuffle;
                musicOptShuffleUntil = Date.now() + 1800;
                updateMusicPlayerUI({ shuffle_state: nextShuffle, _optimistic: true });
                sendMusicCommand({ action: "shuffle" });
            });
        }
        if (musicBtnLoop) {
            musicBtnLoop.addEventListener("click", () => {
                const curRep = (currentMusicData.repeat_state || "off").toLowerCase();
                const nextRep = curRep === "off" ? "context" : (curRep === "context" ? "track" : "off");
                musicOptRepeatVal = nextRep;
                musicOptRepeatUntil = Date.now() + 1800;
                updateMusicPlayerUI({ repeat_state: nextRep, _optimistic: true });
                sendMusicCommand({ action: "loop", repeat_mode: "toggle" });
            });
        }
        if (musicSeekSlider) {
            musicSeekSlider.addEventListener("input", () => {
                isSeekingMusic = true;
                const val = Number(musicSeekSlider.value) || 0;
                const dur = Number(musicSeekSlider.max) || 1;
                musicSeekSlider.style.setProperty("--slider-pct", `${Math.min(100, (val / dur) * 100).toFixed(2)}%`);
                if (musicTimeCur) musicTimeCur.textContent = formatMusicMs(val);
                if (musicTimeTot) musicTimeTot.textContent = formatMusicTotalOrRemaining(val, dur);
            });
            musicSeekSlider.addEventListener("change", () => {
                const targetMs = Math.max(0, Math.floor(Number(musicSeekSlider.value) || 0));
                isSeekingMusic = false;
                musicOptSeekUntil = Date.now() + 1800;
                currentMusicData.progress_ms = targetMs;
                musicLocalSyncAt = performance.now();
                sendMusicCommand({ action: "seek", position_ms: targetMs });
            });
        }
        if (musicTimeTot) {
            const toggleRemaining = () => {
                musicShowRemainingTime = !musicShowRemainingTime;
                try {
                    localStorage.setItem("axl_music_show_remaining", musicShowRemainingTime ? "1" : "0");
                } catch (_) {}
                if (musicTimeTot.textContent !== "--:--") {
                    const dur = Number(currentMusicData.duration_ms) || 0;
                    const cur = isSeekingMusic && musicSeekSlider
                        ? (Number(musicSeekSlider.value) || 0)
                        : getEstimatedMusicProgressMs();
                    musicTimeTot.textContent = formatMusicTotalOrRemaining(cur, dur);
                }
            };
            musicTimeTot.addEventListener("click", toggleRemaining);
            musicTimeTot.addEventListener("keydown", (e) => {
                if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    toggleRemaining();
                }
            });
        }

        if (musicVolSlider) {
            musicVolSlider.addEventListener("input", () => {
                if (musicVolSlider.disabled) return;
                isAdjustingMusicVol = true;
                const v = Math.max(0, Math.min(100, Number(musicVolSlider.value) || 0));
                musicVolSlider.style.setProperty("--slider-pct", `${v}%`);
                if (musicVolPct) musicVolPct.textContent = `${v}%`;
                updateMusicVolumeIcon(v, true);
            });
            musicVolSlider.addEventListener("change", () => {
                if (musicVolSlider.disabled) return;
                const v = Math.max(0, Math.min(100, Math.floor(Number(musicVolSlider.value) || 0)));
                isAdjustingMusicVol = false;
                musicOptVolVal = v;
                musicOptVolUntil = Date.now() + 1800;
                currentMusicData.volume_percent = v;
                updateMusicVolumeIcon(v, true);
                sendMusicCommand({ action: "set_volume", volume: v });
            });
        }

        if (TEMP_FORCE_SHOW_MUSIC_PREVIEW && !currentMusicData.track) {
            updateMusicPlayerUI({
                playing: false,
                track: "Preview Track // A-X-L Cybernetic Anthem",
                artists: "Spotify Connect (Preview)",
                device_name: "A-X-L Speaker",
                volume_percent: 55,
                progress_ms: 95000,
                duration_ms: 210000,
                supports_volume: true,
            });
        }

        window.addEventListener("resize", () => {
            if (!body.classList.contains("music-active")) return;
            setMusicMarqueeText(musicTrackTitle, currentMusicData.track || t("musicUnknownTrack"));
            setMusicMarqueeText(musicTrackArtist, currentMusicData.artists || "Spotify Connect");
            setMusicMarqueeText(musicTrackAlbum, currentMusicData.album || "");
        });

        // Smooth local progress bar interpolation between server polls using monotonic clock
        setInterval(() => {
            if (!currentMusicData.playing || !currentMusicData.track || isSeekingMusic) return;
            const dur = Number(currentMusicData.duration_ms) || 0;
            if (dur <= 0) return;
            renderMusicProgress(getEstimatedMusicProgressMs(), dur);
        }, 250);
    }

    // Clear sticky focus/hover halo after touch taps on Kiosk & mobile WebViews
    document.addEventListener("pointerup", (e) => {
        if (e.pointerType !== "touch" && !body.classList.contains("client-kiosk")) return;
        const btn = e.target && e.target.closest ? e.target.closest("button") : null;
        if (btn) {
            setTimeout(() => btn.blur(), 0);
        }
    }, { passive: true });

    // Start everything
    applySubtitlesVisibility(subtitlesHidden);
    applyUiLanguage(uiLang);
    initMusicPlayerControls();
    connectWebSocket();
    initVideoAvatar();
    renderVisor();
    startAudioReactiveLoop();
    resetInactivityTimer();
    updateAskButton();
    syncModePopupUI();
    updateMiniTelemVisibility();
    updateSpeechBubble();
    startBubbleRotationLoop();

})();
