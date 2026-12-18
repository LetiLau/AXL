Sviluppare su Fedora/Windows in una nuova repository Git e fare `git pull` sul ThinkPad Debian 12 a sviluppo ultimato è esattamente il workflow corretto. Entrambi i sistemi condividono l'architettura `x86_64` (con supporto AVX2): ciò che testi sul tuo PC principale girerà in modo identico sul ThinkPad, permettendoti anche di lavorare direttamente sul server tramite l'estensione **Remote - SSH** di VSCode.

Il microfono del Galaxy A33 diventa una periferica di rete: cattura chunk PCM grezzi e li spara via WebSocket al ThinkPad con latenza sub-10ms su LAN.

---

### Architettura di Riferimento (Master su Debian 12)

Per massimizzare stabilità e velocità di sviluppo senza sacrificare le performance su i5-4300U, il Master abbandona il C++ custom (niente più `MFCCExtractor` o gestione manuale dell'arena TFLite) a favore di un **Core Python Asincrono (`asyncio` + `FastAPI`)** che orchestra librerie con **backend C++ precompilato (`onnxruntime`)**:

* **Audio Transport:** Raw PCM 16kHz, 16-bit, Mono (32 KB/s di banda, irrilevante su Wi-Fi).
* **VAD (Voice Activity Detection):** `silero-vad` (ONNX) — filtra il silenzio prima di attivare qualsiasi pipeline pesante.
* **Wake-Word:** `openWakeWord` (ONNX) — rileva l'attivazione senza dover estrarre MFCC a mano.


* **Speaker Verification (Diffidenza):** `sherpa-onnx` (modello `wespeaker` o `3dspeaker` in ONNX) — estrae l'embedding vocale (vettore 256-dim) e calcola la *Cosine Similarity* in <15ms su CPU.
* **Cognitive & STT/TTS:** `google-genai` (SDK Python ufficiale per Gemini 2.0 Flash con input audio nativo) + `piper-tts` (binario C++/ONNX locale per generare la voce di A-X-L a latenza zero senza costi API).

---

### Struttura della Nuova Repository (`axl-system`)

```text
axl-system/
├── master_server/                # Gira su ThinkPad Debian 12
│   ├── models/                   # File .onnx (Silero, openWakeWord, SpeakerID, Piper)
│   ├── src/ 
│   │   ├── main.py               # Entrypoint FastAPI + WebSocket Server
│   │   ├── audio_pipeline.py     # RingBuffer -> VAD -> WakeWord -> SpeakerID
│   │   ├── brain_gemini.py       # Client Gemini API + System Prompt (Lore A-X-L)
│   │   ├── network_router.py     # Dispatcher comandi verso Slave PC e Android
│   │   └── tts_engine.py         # Wrapper Piper TTS (genera stream PCM di risposta)
│   ├── web_ui/                   # Il Visore (HTML/CSS/JS con pixel-shifting)
│   └── requirements.txt
├── android_kiosk/                # App Kotlin minimale per Galaxy A33 (NO NDK/JNI)
│   └── app/src/main/java/com/axl/kiosk/
│       ├── MainActivity.kt       # WebView Fullscreen + KeepScreenOn
│       ├── AudioStreamService.kt # Foreground Service: AudioRecord <-> WebSocket
│       └── IntentExecutor.kt     # Controller nativo: AlarmClock, Calendar, App launcher
└── slave_node/                   # Gira su PC Fedora / Windows
    ├── slave_daemon.py           # FastAPI + psutil + esecuzione script
    └── requirements.txt

```

---

### Roadmap Operativa (In Ordine Cronologico)

Usa questa scaletta passo-passo nella nuova chat per costruire il sistema modulo per modulo, testando ogni singolo blocco prima di passare al successivo.

#### FASE 1: Infrastruttura Base e Ingestione Audio (PC / ThinkPad)

1. [x] **Setup Repo e Ambiente Virtuale:** Creazione della struttura directory, `requirements.txt` (`fastapi`, `uvicorn`, `websockets`, `numpy`, `onnxruntime`, `openwakeword`, `sherpa-onnx`, `google-genai`) e script di download automatico dei modelli `.onnx`.
2. [x] **Server WebSocket Audio & RingBuffer:** Scrittura di `main.py` con endpoint WebSocket `/ws/audio` che riceve frame binari da 640 byte (20ms di audio a 16kHz 16-bit mono) e li inserisce in un buffer circolare `numpy` thread-safe.
3. [x] **Client di Test Locale (Simulatore Android):** Scrittura di un piccolo script Python (`test_mic_client.py` usando `sounddevice` o `pyaudio`) per catturare l'audio dal microfono del tuo PC Fedora/Windows e inviarlo al server WebSocket. *(Questo ti permette di sviluppare e testare tutto il Master sul tuo PC senza toccare il telefono).*

#### FASE 2: Pipeline Percettiva Locale (VAD + Wake-Word + Diffidenza)

4. [x] **Filtro Silero VAD:** Integrazione in `audio_pipeline.py` di Silero VAD. Il sistema scarta i frame di silenzio/rumore bianco risparmiando CPU.
5. [x] **Motore Wake-Word:** Aggancio di `openWakeWord` in cascata al VAD. Quando rileva la keyword, cambia lo stato della macchina a stati finiti (FSM) da `IDLE` a `LISTENING_COMMAND` e invia un evento JSON alla Web UI (es. `{"state": "WAKE"}`).
6. [x] **Speaker Verification (Sistema di Diffidenza):**
   * Creazione dello script `enroll_voice.py` per registrare 5 secondi della tua voce e salvare il tuo tensore di riferimento (`owner_embedding.npy`).
   * Integrazione di `sherpa-onnx` nella pipeline: mentre parli dopo la wake-word, calcola la *Cosine Similarity* tra l'audio in ingresso e `owner_embedding.npy`. Sotto la soglia (es. `< 0.65`), marca il flag `is_stranger = True`.



#### FASE 3: Cervello Cognitivo (Gemini + TTS Locale)

7. [x] **End-of-Speech & Bufferizzazione Comando:** Logica che accumula l'audio parlato dopo la wake-word finché Silero VAD non rileva 800ms di silenzio continuo (fine frase).
8. [x] **Integrazione Gemini Multimodal:** Invio del buffer audio grezzo (convertito in WAV in-memory) + contesto (`is_stranger`, telemetria Slave) a Gemini tramite SDK (`google-genai`). Implementazione di *Automatic Function Calling* con modulo `commands.py` modulare, gestione diffidenza biometrica e prompt di personalità A-X-L.
9. [x] **Sintesi Vocale Locale (Piper TTS):** Configurazione di Piper in `tts_engine.py` per convertire la risposta testuale di Gemini in uno stream PCM e rispedirlo indietro sullo stesso WebSocket `/ws/audio` verso il client. Supporto bilingue (italiano ed inglese), text normalization e protezione dal loop acustico (echo feedback).

#### FASE 4: Il Visore Web e i Nodi Esecutivi (Slave)

10. [x] **Web UI (Il Visore):** Creazione dell'interfaccia HTML/JS servita da FastAPI su `/ui` e collegata via WebSocket a `/ws/ui`. Implementazione delle animazioni di stato (Idle, Listening, Thinking, Speaking, Stranger Alert) e del timer CSS/JS per il pixel-shifting anti burn-in.
    * **Modernizzazione Bottoni & Card Style:** Restyling moderno e arrotondato (`border-radius: 10px`) dei bottoni della barra superiore con supporto intelligente sia per cursore mouse che touch, mantenendo i colori e i font di A-X-L.
    * **Ispezione e Blocco Unidirezionale Modalità di Sicurezza (`MODE`):** Il pulsante `MODE` apre sempre il popup a tendina per mostrare lo stato di tutte e 3 le opzioni (`FRIENDLY`, `RESTRICT`, `PARANOID`). In modalità `FRIENDLY` le opzioni sono attive e utilizzabili per impostare e bloccare `RESTRICT` o `PARANOID`; una volta attivata una modalità protetta, tutte e 3 le opzioni diventano grigie/disabilitate (`🔒`) impedendo lo sblocco manuale da schermo touch, con avviso che solo l'Owner tramite verifica vocale può sbloccare il sistema.
    * **Verifica e Switch Modalità di Sicurezza Vocale:** Sincronizzazione completa del comando vocale `set_security_mode` tra Gemini Brain, `commands.py`, `StreamManager` (`speaker_verifier.py`) e Web UI WebSocket: pronunciare "passa in modalità paranoica" o "metti restrict" aggiorna dinamicamente la logica di diffidenza biometrica e la UI in tempo reale.
    * **Pulsante MUTE Tattico & Vincolo Sblocco Esclusivo da Schermo:** Aggiunto pulsante MUTE moderno direttamente sopra la scritta `SPEAKER ID` nel footer HUD. Supporta il comando vocale ("vai in muto", "silenzio", "disattiva microfono") che arresta l'ingestione dei pacchetti audio a livello WebSocket. **Regola di sicurezza:** la modalità muto può essere disattivata solo ed esclusivamente premendo il pulsante fisico/touch sul display, rendendo impossibile lo sblocco accidentale o non autorizzato a voce.
    * **Centratura Geometrica Assoluta dell'Orologio:** Utilizzo di posizionamento assoluto (`left: 50%; transform: translateX(-50%)`) per garantire che l'orario rimanga perfettamente e matematicamente al centro della barra superiore, a prescindere dalle larghezze asimmetriche del brand A-X-L a sinistra e dei pulsanti a destra.
    * **Riquadro Telemetria Moderno (Griglia 2x2 Glassmorphic):** Nuovo design a card arrotondate (`border-radius: 16px-20px`) per CPU, RAM, GPU e ventole, con scomparsa totale alla chiusura, riposizionamento fluido del visore al centro e aggiornamento continuo dei valori (tramite nodo slave, `psutil` locale o fallback dinamico).
    * **Doppia Telemetria Hardware Indipendente (Master Server vs Slave Node):**
      - Aggiunto pulsante tattico `SERVER TELEM` in alto a sinistra accanto al logo *A-X-L* e ribattezzato il pulsante in alto a destra in `SLAVE TELEM`.
      - **Mutua Esclusività**: È possibile visualizzare una sola telemetria alla volta sullo stesso pannello HUD sinistro; l'attivazione di una chiude automaticamente l'altra, mentre un secondo click sulla telemetria attiva chiude il pannello.
      - **Comandi Vocali Bivalenti**: Implementati i comandi vocali dedicati per entrambe le macchine (*"mostra telemetria server"*, *"telemetria master"*, *"mostra telemetria slave"*, *"telemetria pc"*, *"chiudi telemetria"*) con estrazione diretta delle metriche locali (`psutil`) per il Master Server e polling HTTP verso il demone remoto per il nodo Slave.
      - **Rilevamento Multi-GPU Universale (Dedicated + Integrated) & Ispezione PCI Reale (Zero Allucinazioni Hardware)**: Creato motore di ispezione hardware `telemetry_utils.py` integrato sia nel Master Server che nel demone Slave (`slave_daemon.py`). Rileva contemporaneamente e senza limiti GPU dedicate NVIDIA (`nvidia-smi`), GPU integrate Intel (`i915`/`xe`), GPU dedicate e APU AMD Radeon (`amdgpu`/`radeon`) e fallback Windows.
        - **Risoluzione Reale tramite PCI (`_resolve_linux_pci_gpu_name`)**: Eliminata qualsiasi etichetta statica o supposta (es. il falso "Iris Xe"). Il sistema interroga direttamente il controller PCI (`lspci -s <slot>`) estraendo il modello reale certificato dal kernel (`Intel UHD Graphics`, `NVIDIA GeForce RTX 3050 Ti Laptop GPU`), con fallback rigoroso a `"N/A"` nel caso in cui le specifiche non siano accertabili.
      - **Protezione Layout GPU Desktop PC & Tablet (Nessuna Compressione Visiva)**: Su browser PC e tablet, la card `GRAPHICS (GPU)` mantiene inalterato il suo layout verticale ampio e leggibile (`flex-direction: column`, font `0.78rem`, nomi completi non troncati, badge `DEDICATED`/`INTEGRATED` e riga VRAM/FREQ per esteso) all'interno della griglia 2x2. La visualizzazione compatta orizzontale affiancata (`dual-gpu`) è circoscritta ai soli smartphone in visualizzazione landscape (`max-height: 520px`) per lasciare spazio al futuro player musicale.
      - **Mini-Sparklines Live Telemetria Master Server (`#server-mini-telem`)**:
        - Micro-indicatori ultra-sottili posizionati sotto la linea divisoria della barra superiore (header), allineati a destra sotto ai controlli.
        - Visualizzazione continua e minimale di `CPU` (con unico valore numerico della temperatura, es. `52°C`), `GPU` e `MEM` tramite micro-slider colorati (ciano normale, ambra sopra il 70%, rosso allerta pulsante sopra l'85% o con temp >= 82°C per monitorare a colpo d'occhio lo sforzo del server).
        - **Logica di Visibilità Intelligente**: Sempre visibili a schermo per avere sott'occhio il server; si nascondono automaticamente solo quando l'utente apre il pannello di telemetria completo per il Server (poiché le metriche sono già visibili in dettaglio nel riquadro grande) e ricompaiono subito quando la telemetria viene chiusa o commutata su Slave o Kiosk.
        - Alimentati da un heartbeat WebSocket dedicato (`SERVER_TELEMETRY` a 2.5s) attivo unicamente in presenza di client UI connessi.
      - **Rimozione Tasto Schermo Intero su Android Kiosk (`#fullscreen-btn`)**:
        - Nascosto totalmente il pulsante `#fullscreen-btn` sui client Android Kiosk (`.client-kiosk` / Galaxy A33), poiché l'applicazione Kotlin opera già in modalità immersiva a schermo intero nativa a livello di sistema operativo.
      - **Riquadro Telemetria Dinamico Kiosk (Zero Valori Negativi, Zero Etichette Sbagliate)**:
        - Riconfigurazione contestuale completa delle 4 card quando si visualizza il nodo Kiosk (Galaxy A33):
          - **Card 1**: `PROCESSOR (CPU)` con architettura SoC *Exynos 1280*, 8 Core, temperatura dispositivo e carico % reattivo (eliminata l'anomalia per cui la % della batteria veniva duplicata come carico CPU).
          - **Card 2**: `MEMORY (RAM)` con memoria usata, totale (`6.0 GB`) e libera.
          - **Card 3**: `BATTERY SYSTEM` (in sostituzione di GPU) con *Li-Ion 5000 mAh*, stato dinamico (`⚡ AC CHARGING` o `🔋 DISCHARGING`), barra di carica e termica °C.
          - **Card 4**: `WI-FI LINK` (in sostituzione di COOLING FAN) con intensità del segnale Wi-Fi RSSI in `dBm` (es. `-65 dBm`), stato link (`ONLINE`/`ACTIVE`) e qualità (`EXCELLENT`/`GOOD`/`WEAK`), eliminando ventole inesistenti e i valori negativi scambiati per RPM.
        - Ripristino immediato e trasparente delle etichette standard (`CPU CORE LOAD`, `MEMORY USAGE`, `GRAPHICS (GPU)`, `COOLING FAN` con RPM) quando si passa a monitorare Server o Slave.
    * **Ripristino & Ottimizzazione Attenuazione Colori AMOLED (`hud-subdued`):**
      - Risolto il blocco causato dallo streaming continuo dell'audio del microfono (`MIC_LEVEL` a 20-30Hz) e dai frame di telemetria passiva (`TELEMETRY_UPDATE`), che azzeravano in loop continuo il timer di inattività impedendo allo schermo di attenuarsi.
      - Disaccoppiati i messaggi di telemetria e mic passivi: il timer di inattività (impostato a 45 secondi in stato `IDLE`) si attiva all'avvio e viene resettato unicamente da azioni intenzionali (wake-word vocale, cambio stato, trascrizione del parlato, risposta vocale di A-X-L, click sui pulsanti, tocco touch o movimento del mouse).
      - Transizione fluida CSS (`filter: brightness(0.55); opacity: 0.35;` con transizione a 1.2s) che riduce luminosità e contrasto a riposo per massima durata del pannello Super AMOLED del Galaxy A33 ed azzeramento del rischio burn-in.
      - Risveglio istantaneo a piena luminosità appena l'utente parla o interagisce con il visore.
    * **Menu Rapido Impostazioni Cyberpunk (Gear Dropdown) & Tasto STOP Sincronizzato:**
      - **Ingranaggio Cyberpunk & Menu a Tendina (`#settings-popup`):** Sostituito il semplice tasto reload con un'icona ingranaggio animata in stile HUD ciano, che apre un menu a scomparsa glassmorphic coerente con lo stile di `MODE: FRIENDLY`. Opzioni con icone vettoriali SVG cyberpunk dedicate (eliminati tutti gli emoji generici di sistema): Ricarica Visore (doppia freccia circolare), Configura IP Master (chiave inglese tattica), Riconnetti WebSocket (data-link di rete per handshake a caldo immediato), Lingua UI (reticolo sferico) e Arresta Kiosk & Mic (power stand-by rosso allerta). Micro-animazioni interattive hover per ciascun pulsante.
      - **Rimozione Schermo Intero dal Menu Settings:** Rimosso il duplicato dal popup poiché esiste già il pulsante dedicato `#fullscreen-btn` nella barra superiore.
      - **Predisposizione Switch Lingua UI (`#setting-opt-lang`):** Predisposto pulsante per commutare la lingua dell'interfaccia (default ENG con placeholder informativo in vista delle localizzazioni future).
      - **Pulsante Arresta Kiosk & Mic con Blocco Dinamico PC/Android (`#setting-opt-kill-kiosk`):** Aggiunta opzione per arrestare completamente l'app Kotlin Kiosk e rilasciare il microfono in background (`exitKiosk()`). La Web UI riconosce automaticamente se si trova su browser desktop/localhost (in tal caso il tasto è disabilitato e oscurato con cursore vietato) oppure all'interno del Kiosk Android (tasto attivo, evidenziato in rosso allerta `opt-kill-kiosk` per chiudere l'app ed evitare consumi anomali del mic).
      - **Identificazione Dinamica Dispositivo e Naming Tattico (`// KIOSK` vs `// NODE-n`):**
        - La Web UI e il Master Server cooperano per identificare la natura del client connesso al WebSocket `/ws/ui`.
        - Se la connessione proviene dall'app Kotlin Android, la dicitura sotto ad *A-X-L* passa automaticamente a `TACTICAL AI // KIOSK`.
        - Se la connessione proviene da browser web desktop o mobile, il Master Server assegna progressivamente uno slot dinamico (`NODE-01`, `NODE-02`, ecc.) in base all'ordine di collegamento, riciclando i numeri di nodo non appena le schede o finestre vengono chiuse.
        - **Stile Cromatico Muted Uniforme:** Uniformato il colore di `KIOSK` e `NODE-n` al grigio tattico (`var(--text-muted)`) di `TACTICAL AI //`.
      - **Riposizionamento Stato WebSocket Minimalista (Sotto al Brand A-X-L):**
        - Rimosso il riquadro pulsante `WS: ONLINE/OFFLINE` dalla tray superiore destra dei comandi per evitare confusione con i bottoni interattivi.
        - Spostato direttamente sotto alla scritta `TACTICAL AI // NODE-01` in alto a sinistra sotto forma di linea di stato essenziale, con punto luminoso e testo ciano brillante (`WS: ONLINE`), rosso allerta (`WS: OFFLINE`) o ambra (`WS: CONNECTING`), privo di cornici o bottoni ingombranti.
      - **Sincronizzazione Reale Tasto STOP & Durata Riproduzione:** Corretto il ciclo di vita dello stato `SPEAKING`. In precedenza la trasmissione WiFi terminava in 0.3s e riportava il visore in `IDLE`, facendo sparire il tasto STOP mentre l'altoparlante del client continuava a parlare per 10 secondi. Ora `speak_text()` mantiene `is_speaking = True` e il tasto rosso STOP pulsante per l'intera durata effettiva dell'audio.
      - **Silenziamento Istantaneo (Vocal & Cognitive Abort da Qualsiasi Stato):** La pressione di STOP sul visore è attiva e disponibile in qualsiasi momento in cui A-X-L è occupato (`SPEAKING`, `THINKING` / elaborazione cognitiva Gemini, o `LISTENING`). Invia l'abort immediato al Master Server che cancella il task di query Gemini (`_active_brain_task`), il task di comando (`_active_command_task`), azzera la pipeline audio e invia `"STOP"` al client audio (`AudioTrack.flush()` su Android e `sd.stop()` su PC). La grafica del visore torna istantaneamente a riposo in Standby (`STANDBY // PASSIVE SURVEILLANCE`, `ACOUSTIC ARRAY: ACTIVE (16kHz PCM)`), ripristinando il fumetto su IDLE e il tasto `[ 💬 ASK ME... ]`, preservando a schermo sia la trascrizione dell'utente che la risposta testuale di A-X-L così da poter completare la lettura in silenzio senza vederle resettate.
      - **Risoluzione Troncamento Messaggi Lunghi:** Eliminata l'alterazione forzata della punteggiatura (sostituzione dei punti con virgole) che causava l'esaurimento del buffer prosodico neurale di Edge-TTS e Piper, e inibito l'audio microfonico per tutta la durata del parlato per evitare che A-X-L si auto-ascoltasse e interrompesse le proprie risposte lunghe.
11. [x] **Nodo Slave (Fedora/Windows):** Scrittura di `slave_daemon.py` per esporre telemetria (`psutil`: CPU, RAM, temperature, GPU dedicate/integrate, ventole) e ricevere dal Master i webhook per eseguire script o comandi di sistema. Visualizzazione split-layout HUD in tempo reale sul visore.

#### FASE 5: App Android "Thin Kiosk" (Galaxy A33) [COMPLETATA AL 100%]

12. [x] **Progetto Android Puro Kotlin (Zero NDK):** Creazione della nuova app leggera senza CMake né C++.

13. [x] **Servizio Audio Bidirezionale (`AudioStreamService.kt`):** Implementazione di un *Foreground Service* con `OkHttp WebSocket`:
* Thread 1: Legge da `AudioRecord` e invia byte binari PCM 16kHz al ThinkPad.
* Thread 2: Riceve byte binari dal ThinkPad e li scrive direttamente su `AudioTrack` per far parlare A-X-L dal telefono.

14. [x] **WebView Kiosk, Javascript Bridge & Architettura Periferica Pura (`MainActivity.kt`):**
      - **Ruolo Deliberato dell'A33 (Thin Kiosk)**: Il Galaxy A33 è rigorosamente una **periferica hardware di I/O** (display visore immersivo + microfono + altoparlante). Tutta la logica di business, l'intelligenza e la gestione di calendario, compiti e promemoria risiedono e vengono gestiti **fuori dall'A33** (sul Master Server ThinkPad e via API Cloud), per evitare qualsiasi dipendenza dallo smartphone.
      - **Interfaccia Bridge Javascript (`window.AXLKiosk`):** Esposizione dei comandi nativi Kiosk: `reload()`, `showIpConfig()`, `exitKiosk()` e `getKioskTelemetry()`.
      - **Media Session Hardware (`IntentExecutor.kt`):** Mantenuti i controlli volume hardware (`AudioManager`) per la futura riproduzione musicale.

15. [x] **Telemetria Hardware Kiosk (Galaxy A33) & Tasto Dedicato Visore:**
    * Monitoraggio metriche fisiche del dispositivo Android tramite API native (`BatteryManager`, `ActivityManager` in `KioskTelemetry.kt`):
      - Livello batteria (%), stato di ricarica (AC/Batteria), temperatura batteria (°C, essenziale per prevenire surriscaldamenti sul kiosk fisso).
      - RAM usata/disponibile e potenza segnale Wi-Fi RSSI (dBm).
    * **Pulsante KIOSK TELEM su Schermo (Esclusivo Android Kiosk):** Aggiunto pulsante `KIOSK TELEM` nella tray superiore tra `SLAVE TELEM` e `SECURITY MODE`. Il pulsante appare unicamente quando il visore è aperto all'interno dell'app Kiosk Android, rimanendo invisibile su normali browser PC.
    * **Pannello HUD Kiosk Dedicato:** Mappatura automatica sui 4 riquadri glassmorphic (Info Dispositivo, RAM, Stato Batteria/Carica e Segnale Wi-Fi RSSI).
    * **Comandi Vocali Bivalenti:** Integrazione in `commands.py` e `brain_gemini.py` dei comandi vocali (*"mostra telemetria kiosk"*, *"telemetria telefono"*, *"stato batteria"*, ecc.).

16. [x] **Riprogettazione Ergonomica Completa HUD Visore (Wireframe & Mobile/Kiosk Optimization):**
    * **Header a 3 Colonne CSS Grid Anticolloisione (`auto 1fr auto`):** Risolto definitivamente il problema delle sovrapposizioni su display ridotti (smartphone Samsung Galaxy A33 sia orizzontale che verticale, e finestre browser PC ristrette). L'orologio HUD è vincolato nella colonna centrale autonoma con `justify-self: center`, eliminando le collisioni tra il brand a sinistra e la barra comandi a destra.
    * **Menu a Tendina Telemetria Unificato (`[TELEM: OFF ▾]`):** Raggruppati i vecchi pulsanti separati (`SERVER TELEM`, `SLAVE TELEM`, `KIOSK TELEM`) in un unico selettore a comparsa glassmorphic compatto posizionato a sinistra vicino al logo *A-X-L*. Include: Master Server, Slave PC, Android Kiosk (abilitato dinamicamente solo su Kiosk nativo) e Chiudi Telemetria.
    * **Ritorno a Singola Telemetria & Predisposizione Player Musicale Cyberpunk / One UI:**
      - **Singola Telemetria a Sinistra:** Rimossa la modalità split a due pannelli simultanei per mantenere il visore pulito e leggibile. La telemetria attiva (Server, Slave o Kiosk) appare nel pannello singolo a sinistra dell'avatar canino.
      - **Predisposizione Architetturale Music Player:** Predisposto il layout CSS Flexbox (`order`) per l'integrazione futura del player musicale (ispirato a Samsung One UI in salsa cyberpunk): a musica attiva, il Player Musicale si posiziona a sinistra (`order: 1`), l'Avatar al centro (`order: 2`) e il monitor di Telemetria scivola a destra (`order: 3`).
    * **Miglioramento Leggibilità Telemetria & Layout Differenziato (Kiosk 2x2 vs Server/Slave 3-Row Dual-GPU):**
      - **Ripristino Setup Sincrono 2 Righe x 2 Colonne per Android Kiosk (`telem-target-kiosk`):** Su Galaxy A33 / Kiosk, avendo unicamente la metrica singola dello stato batteria nella card GPU e il segnale Wi-Fi nella card FAN, è stato ripristinato il setup a 2 righe e 2 colonne perfette (Row 1: Batteria CPU e RAM; Row 2: Li-Ion Battery Health a sinistra e Wi-Fi RSSI a destra), eliminando la riga estesa per la GPU e la striscia fan sottostante.
      - **Visualizzazione Integrata Dual-GPU per Slave/Server ("Messe Assieme"):**
        - Risolto il problema per cui una delle due schede grafiche occupava troppo spazio tagliando fuori l'altra: implementato formattatore conciso dei nomi hardware (`formatGpuName`: es. `RTX 3060`, `Iris Xe`), badge sintetici (`dGPU`, `iGPU`) e riga compatta VRAM/LOAD simmetrica.
        - Le due GPU sono affiancate con precisione pixel-perfect al 50%/50% (`1fr 1fr` con `min-width: 0 !important; overflow: hidden !important;`), rendendole perfettamente visibili insieme senza alcuna sovrapposizione o troncamento sia su PC che su smartphone/kiosk.
        - Per Server e Slave su smartphone/mobile landscape rimane il layout snello a 3 righe (`cpu ram`, `gpu gpu`, `fan fan` sottile a ~24px).
      - **Altezza e Larghezza Contenute:** L'intero pannello telemetrico occupa solo 360px in larghezza e circa ~147-158px in altezza, lasciando oltre 440px orizzontali per l'avatar e il futuro player musicale, con zero scrolling e perfetto contrasto AMOLED.
      - **PC Desktop e Tablet:** Rimane la griglia standard 2x2 a card ampie con rilevamento automatico tablet (iPad, tablet Android con display >= 600px).
      - **Formattazione Banner di Stato (Sotto Avatar Cane):** Su smartphone/kiosk la dicitura `"STANDBY // PASSIVE SURVEILLANCE"` va a capo in modo armonioso con `"PASSIVE SURVEILLANCE"` sotto `"STANDBY //"` a font ridotto (`0.68rem`), e la capsula arrotondata `"ACOUSTIC ARRAY: ACTIVE (16kHz PCM)"` è stata rimpicciolita (`0.52rem`) eliminando ogni sovrapposizione con i pulsanti e la striscia biometrica sottostante.
    * **Layout Footer Adattivo e Intelligente (Desktop PC vs Kiosk/Mobile):**
      - **Modalità PC Desktop (come da wireframe notewise -4):** I pulsanti tattici `[ 🎙️ MIC: ATTIVO ]` e `[ 💬 ASK ME... / ⏹️ STOP ]` sono posizionati in alto a tutta larghezza (uno a sinistra e uno a destra), direttamente sopra la striscia biometrica (`SPEAKER ID: OWNER | CONFIDENCE: 0.985 | SECURITY: ADMIN / AUTH`), con i sottotitoli di dialogo a tutta larghezza in basso.
      - **Modalità Mobile & Android Kiosk (come da wireframe sketch 5):** Disposizione compatta a due colonne: Riga 1 con la striscia biometrica a tutta larghezza, Riga 2 con i sottotitoli a sinistra e i due tasti impilati verticalmente a destra.
    * **Ridimensionamento Dinamico del Testo Subtitles ("Nota Kiosk"):** Implementato algoritmo CSS/JS con classi `reply-sm`, `reply-xs`, `reply-xxs` che scala proporzionalmente la dimensione del font della risposta di A-X-L in base alla lunghezza del testo (oltre 100, 200 e 320 caratteri), evitando strabordamenti e troncamenti visivi sul display del Kiosk.

    * **Gestione Fallback N/A e Disconnessione/Sospensione Nodi (Niente Più Numeri Finti):**
      - **Rimozione Dati Falsi/Simulati:** Eliminato definitivamente il generatore di numeri finti casuali (`generateFallbackTelemetry()`) sia su errore HTTP che su timeout. La UI mostra unicamente dati hardware reali oppure `N/A`.
      - **Zero Mascheramento Slave da parte del Master:** Risolto il bug in `main.py` (`_telemetry_poll_loop` e `REQUEST_TELEMETRY`) che, alla caduta o sospensione dello slave daemon, inviava le metriche del Master Server camuffate da metriche dello Slave. Ora il Master notifica esplicitamente `offline: True`, `error: "OFFLINE"` e `data: None`.
      - **Stato Offline Istantaneo su Disconnessione WebSocket:** Quando il WebSocket passa a `WS: OFFLINE` (caduta di rete o spegnimento del Master), il pannello di telemetria attiva e le mini sparkline superiori (`#server-mini-telem`) scattano immediatamente in modalità offline: barre a 0% con classe oscurata `.muted`, valori `N/A` su CPU, RAM, GPU/Batteria, Ventole/Wi-Fi e badge rosso `.badge-telem-offline` (`NODE: [TARGET] // OFFLINE`).
      - **Auto-Ripristino Live:** Alla riapertura del demone o al risveglio della macchina da sospensione, l'arrivo dei pacchetti di telemetria reali ripristina all'istante le barre animate e il badge verde `LIVE`.
      - **Connessione Istantanea & Heartbeat Real-Time 1Hz per i Mini-Slider del Server:**
        - I cursori compatti in alto (CPU, GPU, MEM + temp CPU) ora si collegano istantaneamente all'avvio dell'app tramite richiesta immediata `REQUEST_SERVER_TELEMETRY` all'apertura del WebSocket e all'evento `INIT`, senza dover più attivare e disattivare la telemetria del master dal riquadro.
        - Frequenza aumentata a 1.0s (1 Hz effettivo in tempo reale sia lato client che backend) e processo in background permanente durante il ciclo di vita del server.
        - **Fix Sovrapposizione Header & Allineamento a Destra:** Eliminato il margine negativo (`margin-top: -6px`), rimosso il padding destro superfluo (`padding: 0`) allineando perfettamente il bordo destro dei mini slider ai pulsanti sovrastanti dell'header (`fullscreen` / `settings`), con offset pulito di 5px verso il basso.
        - **Allarmi Termici e di Carico Disaccoppiati (Scritta CPU, Slider e Temperatura Indipendenti):**
          - Se la temperatura della CPU supera la soglia critica (>= 80°C): diventano rossi il **numero** (`miniCpuTemp`) e la **scritta CPU** (`miniCpuLabel`), mentre lo slider del carico rimane del colore legato unicamente all'uso effettivo della CPU.
          - Se l'uso della CPU è alto (>= 85%): diventano rossi lo **slider** (`miniCpuFill`) e la **scritta CPU** (`miniCpuLabel`), mentre la temperatura rimane del colore standard senza allarmi termici spuri.
          - Se entrambi i parametri sono alti (CPU molto carica e molto calda): tutti e tre gli elementi (scritta CPU, numero temperatura e slider carico) diventano rossi all'unisono.
        - **Scalatura Avatar Cane e Separazione Verticale su Mobile / Kiosk:**
          - Risolta la collisione visiva tra la capsula di stato `#visor-sub-label` (`"ACOUSTIC ARRAY: ACTIVE (16kHz PCM)"`) e la striscia biometrica (`CONFIDENCE` slider e testo sottostanti).
          - Ricalibrato `.visor-core-box` su schermi compatti e landscape mobile da 180px/155px a 140px (125px con telemetria attiva) con vincolo dinamico `calc(100vh - 215px)` che sconta l'ingombro reale del banner e del footer, compattando `.visor-status-box` e `.state-sub` per garantire oltre 25px di margine pulito di separazione senza toccare il layout desktop PC.
        - **Ancoraggio Assoluto Zero-Footprint Mini Telemetria (`#server-mini-telem`):**
          - Spostato `#server-mini-telem` all'interno dell'header con posizionamento assoluto (`position: absolute; right: 0; top: calc(100% + 4px); width: max-content`).
          - I mini slider occupano unicamente il proprio spazio compatto in alto a destra senza più estendersi invisibilmente per l'intera larghezza dello schermo (`width: 100%`) nel flusso flex principale.
          - Eliminata la spinta verso il basso: il pannello di telemetria completo (Slave, Kiosk, Master) guadagna ~18px verticali sul lato sinistro, posizionandosi armoniosamente sotto la barra dell'header e lasciando ampio spazio libero sopra la striscia biometrica (`CONFIDENCE`), azzerando ogni collisione.
        - **Stato Grigio/Rosso dei Pulsanti Tattici (`[MIC]` e `[ASK ME]`) su Disconnessione Server:**
          - Quando il Master Server WebSocket è disconnesso (`WS: OFFLINE`), i pulsanti `[MIC]` e `[ASK ME]` passano automaticamente a un tema grigio scuro ardesia con bordi e testi in rosso allerta (`color: #ff6b81`, border e glow rossi), eliminando l'ingannevole look verde/ciano quando il server è spento o non raggiungibile.
          - Le etichette si aggiornano in `MIC: OFFLINE` e `ASK: OFFLINE` con cursore di avviso e disabilitazione delle azioni; toccando o cliccando i pulsanti mentre sono offline viene tentata immediatamente la riconnessione WebSocket verso il server.
          - Al ritorno della connessione (`WS: ONLINE`), i pulsanti tornano all'istante al loro stile standard (ciano brillante per il microfono e verde cyber / amber / red in base alla modalità di sicurezza per ASK ME).

17. [x] **Console Terminale Server (Minecraft-Style REPL & Admin Slash Commands):** Implementata console server interattiva in background (`console_manager.py`) nel terminale del Master. Chi digita nel terminale opera con privilegi root/Admin bypassando i guardrail vocali. Supporta comandi slash bilingui: `/speak` (vocal test su client con language detection automatica o flag `--en`/`--it`), `/ask` (query diretta a Gemini Brain), `/tasks` (aggiunta/elenco compiti filtrati di default per oggi salvati su `data/tasks.json`), `/calendar` (creazione/elenco eventi filtrati di default per oggi su `data/calendar.json`), `/mode`, `/mute`, `/telem`, `/audio`, `/status`, `/stop`, `/help`. Documentazione salvata in `terminal_commands.md`.
18. [x] **Gestione Client Audio Concorrenti & Takeover Dinamico (`/ws/audio`):** Implementata gestione graziosa del passaggio tra sorgenti audio. Se si collega un nuovo client audio (es. Galaxy A33 o PC), il Master disconnette in modo pulito il vecchio stream (`code=1000`) e accoglie il nuovo senza errori né riavvii. Separazione architetturale tra Visori UI (multipli schermi simultanei su `/ws/ui` come tablet o browser) e Streaming Microfono/Cassa (singolo stream attivo su `/ws/audio`).

---

#### PROSSIMO STEP OPERATIVO: Revisione Strutturale Gestione Audio (Master Audio Engine Overhaul)
- [x] **Riorganizzazione Architetturale del Flusso Audio:**
  Utilizzo di faster-whisper per speach-to-text locale

---

#### FASE 6: Animazioni Espressive Web UI (Video Neon / Avatar Reattivo) [IN SOSPESO / STANDBY]
*(In attesa di definire e reperire gli asset video/grafici per le varie animazioni prima dello sviluppo)*

15. [ ] **Avatar Dinamico A-X-L nel Visore (Video / Animazioni Contestuali):**
    * [x] **Video Avatar Neon A-X-L nello Stage Centrale:** Integrato il video `neon_axl_robo_dog.mp4` al posto del cerchio procedurale Canvas, con crop responsive quadrato 1:1 hardware (`object-fit: cover`), 
    * [ ] cornice con bracket tattici e glow neon reattivo agli stati FSM (`IDLE`, `LISTENING`, `THINKING`, `SPEAKING`, `ALERT`).
    * [ ] **Switch Dinamico Animazioni basato su Stato, Azione e Sottotitoli:**
      - Analisi semantica in tempo reale della risposta generata, dell'azione o dei sottotitoli (`TRANSCRIPT` / function call eseguita o in corso):
        - `idle` / `sleep`: animazione cane che dorme / respiro calmo
        - `listening`: animazione cane vigile con orecchie ritte
        - `stranger` / `alert`: animazione cane aggressivo / snarl ringhio verso estranei
        - `music` / `balletto`: cane con console DJ o balletto / movimento a ritmo quando suona musica o in festeggiamenti
        - `speaking`: muso che dialoga sincronizzato con la voce Piper TTS
      - [x] **Fumetto Tattico Contestuale sopra Avatar Cane (`#axl-speech-bubble`):**
        - Architettura fumetto pronta, posizionato a destra della testa del cane (`left: 80%`, `width: max-content`) per evitare ogni sovrapposizione visiva sul modello 3D video, con coda/puntatore orientato a sinistra verso la testa/muso del cane. Layout responsive ottimizzato per PC Desktop, Tablet e Mobile Kiosk (Galaxy A33 Landscape & Portrait senza wrapping verticale). Predisposta per riposizionamento dinamico al variare delle animazioni future.
        - **Regola Dinamica Layout Kiosk (Musica + Telemetria):**
          - Se sono attivi **contemporaneamente** sia il Player Musicale che il Pannello Telemetrico (`body.music-active.telemetry-active`), lo stage centrale è stretto tra i due pannelli laterali, quindi il fumetto si sposta automaticamente **sopra la testa del cane** (`top: -18px; left: 50%`) con la coda orientata verso il basso.
          - Se è attivo **uno solo dei due** (solo musica OPPURE solo telemetria) oppure **nessuno**, lo spazio a destra dell'avatar è libero: il fumetto si posiziona automaticamente a **destra del cane nella sua posizione classica** con coda orientata a sinistra.
        - **Sincronizzazione Bidirezionale Player Musicale (Kiosk <-> Web Browser):**
          - Implementati eventi WebSocket `TOGGLE_MUSIC_PLAYER` e `MUSIC_PLAYER_MODE`: la chiusura o la riapertura del widget musicale da qualsiasi client (browser desktop o Kiosk Android) sincronizza istantaneamente lo stato di visibilità su tutti i nodi collegati, esattamente come accade per la telemetria.
        - **Stile Cyberpunk Glassmorphic A-X-L:** Sfondo scuro semitrasparente blur, bordo neon, tipografia Share Tech Mono, micro-animazione pop all'apparizione e al cambio stato.
        - **Quote Divertenti Contestuali in Inglese:**
          - `IDLE`: *"Waiting for ya..."*, *"100% good tactical boy."*, *"Scanning room for snacks... err, threats."*, *"Say 'Hey Jarvis' to wake me up!"*, *"Cyber-tail wagging at 60 FPS."* (rotazione automatica ogni 14s e al click/tap sul fumetto).
          - `MUTE`: *"I've headphones, can't hear you!"*, *"Sensors muted! La la la..."*, *"Microphone blocked! Safe mode on."*
          - `LISTENING`: *"Ears up! I'm all ears..."*, *"Acoustic array locked on."*, *"Go ahead, speak up!"*
          - `THINKING`: *"Consulting Gemini neural net..."*, *"Crunching bytes, hang on!"*, *"Quantum gears turning..."*
          - `ALERT`: *"INTRUDER DETECTED! Grrr..."*, *"Stranger danger! Step back!"*, *"Targeting reticles locked!"*
          - `OFFLINE`: Passaggio automatico al tema rosso/grigio tattico: *"LOST LINK // Server is offline..."*, *"OFFLINE: Master ThinkPad is gone!"*, *"No signal... taking a nap."* (rotazione calma e rilassata ogni 60s per evitare flicker durante i retry di riconnessione WebSocket ogni 2s; cambio quote istantaneo al click/tap o al ripristino connessione).
          - `SPEAKING`: Nascosto con dissolvenza fluida durante l'output vocale TTS (evitando sovrapposizioni con i sottotitoli in basso).   

---

#### FASE 7: Gestione Audio Avanzata, Riproduzione Musicale & Integrazioni Cloud (Post-Kiosk)
16. [ ] **Notifica cliccabile**: cliccare sulla notifica nel kiosk che AXL è attivo riapre AXL

16. [ ] **Notifica cliccabile**: cliccare sulla notifica nel kiosk che AXL è attivo riapre AXL

16. [ ] **Routing Audio e Riproduzione Musicale Dinamica (Slave vs Galaxy A33):**
    * Selezione del target di riproduzione vocale e musicale ("suona su PC" vs "suona sul visore A33"):
      - Routing su Slave (Fedora/Windows): controllo riproduzione multimediale locale (player di sistema, Spotify desktop, daemon multimediale).
      - Routing su Galaxy A33: comandi riproduzione su smartphone (se abilitato per l'output musicale) o casse Bluetooth esterne.
    * Gestione periferiche di output audio:
      - Collegamento e gestione casse esterne Bluetooth o via jack AUX / auricolari (configurazione audio sink, prevenzione loopback acustico tra casse e microfono A33).
    * Integrazione Spotify & Smart Apps:
      - Supporto comandi vocali A-X-L per avvio playlist/brani Spotify (via Spotify Connect, Web API, o local daemon).
    * **Espansione Multi-Sorgente Music Player (Analisi Fattibilità Futura):**
      - **Musica Locale (Master ThinkPad &/o Galaxy A33 Kiosk) — Fattibilità ALTA (100%):** Riproduzione diretta di MP3/FLAC/OGG locali via `mpv`/`ffplay` su Master o streaming su Kiosk; zero dipendenze cloud/API, zero rate limit, funziona anche offline con estrazione metadati/copertine ID3.
      - **YouTube Music — Fattibilità MEDIA-ALTA (Non Ufficiale):** Nessuna API REST pubblica ufficiale Google, ma integrabile tramite `ytmusicapi` (ricerca, playlist, libreria) + `yt-dlp` / `mpv` oppure bridge MPRIS sul PC.
      - **Qobuz — Fattibilità MEDIA (Bridge Locale / Non Ufficiale):** Accesso API ufficiali chiuso a terze parti piccole; controllabile localmente su Sonos/UPnP (già supportato dal router LAN) oppure su PC Linux tramite MPRIS D-Bus (`playerctl`) / wrapper non ufficiali.
      - **Apple Music — Fattibilità BASSA / LIMITATA:** MusicKit richiede Apple Developer Program a pagamento ($99/anno) e non offre un controllo remoto universale cross-device su Linux/speaker come Spotify Connect (gestibile solo localmente via MediaSession su Android o AppleScript/MPRIS su desktop).
      - **Indicatore Sorgente UI (`#music-source-pill`):** Icona sorgente dedicata nel Music Player (attualmente Spotify) predisposta per cambiare dinamicamente icona in base al provider attivo (`source`).
16. [ ] **Gestione A33**: volume, sveglie?, timer e relative ui se necessarie

-------------------
17. [x] **Musica su altoparlanti Wi-Fi (Sonos), Bluetooth & Spotify Connect (`spotify_controller.py`):**
    * **Integrazione Spotify Connect (Spotify Web API) su Master Server:**
      - Modulo dedicato `master_server/src/spotify_controller.py` con OAuth2 completo, credenziali private lette da `master_server/.env` (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SPOTIFY_REDIRECT_URI=http://127.0.0.1:8000/spotify/callback`) e `refresh_token` salvato in `master_server/data/spotify_token.json` (ignorato da `.gitignore`).
      - Endpoint FastAPI integrati `/spotify/login`, `/spotify/callback` e `/spotify/status` per collegamento una tantum dal browser del PC Master, più comando admin da console `/spotify <status|devices|now|play|transfer|pause|resume|next|prev|vol>`.
      - **Scoperta Locale Sonos su Wi-Fi (UPnP/SSDP puro Python senza dipendenze extra):** rileva automaticamente gli speaker Sonos presenti sulla LAN (`roomName`, coppie stereo e coordinatori di gruppo tramite `ZoneGroupTopology`), permettendo di associare correttamente comandi come *"...su Sonos"* anche quando su Spotify i dispositivi compaiono con il nome stanza (es. `"Salotto"` / `"Sala"`), con fallback UPnP locale per play/pausa/skip/volume.
      - **Comandi Vocali & Fuzzy Matching Dispositivi:** `play_music(query, target)`, `media_control(action, target, volume, repeat_mode)`, `list_music_devices()` e `get_now_playing()` supportano avvio brani/artisti/album/playlist su speaker specifici (*"metti i Queen su Sonos"*, *"metti jazz in salotto"*), spostamento riproduzione (*"sposta la musica su Sonos"*), `loop`/`repeat` (`track` per brano singolo, `context` per playlist/album, `off`, `toggle`), `restart` dall'inizio e regolazione volume/next/prev/pause (anche predisposti per i futuri pulsanti UI).
    * **Allineamento Intent Android Kiosk & Rilevamento Uscite Bluetooth:**
      - Risolto il disallineamento tra `main.py` e `AudioStreamService.kt`: il servizio in background del Kiosk si identifica su `/ws/ui?client=kiosk_service` senza occupare slot `NODE-XX` del Visore e riceve correttamente tutti gli `INTENT` tramite `dispatch_kiosk_intent`.
      - Aggiornato `IntentExecutor.kt` per supportare URI diretti (`spotify:track:...`, `spotify:playlist:...`) e `auto_play` locale sul Galaxy A33 / cassa Bluetooth collegata quando Spotify sul telefono va risvegliato.
      - Esteso `KioskTelemetry.kt` per segnalare automaticamente al Master le uscite audio Bluetooth/cablaggio connesse al Galaxy A33 tramite `AudioManager.getDevices`.
    * *(Prossimo step UI sul branch)*: Widget grafico del player musicale stile One UI 9 + A-X-L nel pannello `#music-player-panel` del Visore.
17. [ ] **Musica**: altoparlanti wifi. usa spotify e si connette ad altoparlanti presenti sulla sua stessa rete wifi o disponibili col bluetooth (oppure gestisce la musica su altri dispositivi. semrpe grazie a spotify)

### Tramite Wi-Fi con **Spotify Connect (Spotify Web API)** — *Soluzione ideale*
Spotify integra nativamente il protocollo **Spotify Connect**, accessibile via software (ad esempio tramite la libreria Python `spotipy` sul Master Server):

* **Come funziona**: 
  * Il Master può interrogare l'API di Spotify per ottenere l'elenco di tutti i dispositivi attivi e visibili sulla rete Wi-Fi (altoparlanti smart come Sonos, Bose, Amazon Echo, Smart TV, PC, tablet o altri smartphone).
  * Ricevendo un comando come *"metti del jazz in salotto"* o *"passa la musica al computer"*, il server recupera l'ID del dispositivo desiderato (`device_id`) e trasferisce la riproduzione lì, avviando tracce, playlist o regolando il volume da remoto.
* **Vantaggi**: Non richiede cavi né accoppiamenti Bluetooth; la musica viene trasmessa via Wi-Fi direttamente dai server di Spotify all'altoparlante con massima qualità e senza impegnare la banda audio di AXL.
* **Requisito**: L'API di Spotify richiede un account **Spotify Premium** per poter controllare e deviare la riproduzione tra dispositivi.

### Tramite **Bluetooth**
* **Come funziona**: 
  * L'altoparlante Bluetooth viene accoppiato a livello di sistema operativo al dispositivo desiderato (sul PC Master Linux tramite `bluetoothctl`/BlueZ oppure direttamente sullo smartphone Samsung A33).
  * Una volta connesso, l'altoparlante funge da normale uscita audio (sink audio A2DP). Qualsiasi flusso riprodotto da Spotify (o la stessa voce di AXL) uscirà automaticamente dalla cassa Bluetooth.
* **Vantaggi**: Funziona con qualsiasi cassa portatile standard, anche offline o senza supporto a Spotify Connect.

### Sintesi
* Per **altoparlanti Wi-Fi e gestione multi-dispositivo**: si sfrutta **Spotify Connect** sul Master Server (tramite API Web di Spotify), che permette di comandare la riproduzione ovunque nella casa.
* Per **casse Bluetooth**: basta il pairing Bluetooth sul Master o sull'A33, usandole come periferica di output audio.

----------

18. [ ] **Integrazione Cloud APIs Nativi su Master Server (Completamente Esterni all'A33):**
    * **Google Calendar API Ufficiale (Cloud)**:
      - Modulo di autenticazione OAuth 2.0 (`credentials.json` / `token.json`) sul Master Server ThinkPad.
      - Lettura e scrittura in tempo reale degli eventi direttamente dai server Google Cloud, indipendente dal telefono.
    * **Microsoft To Do API / Samsung Reminders Sync**:
      - Integrazione Microsoft Graph API per la sincronizzazione diretta dei promemoria dell'ecosistema Samsung / Microsoft To Do con A-X-L.
19. [ ] **Comando Vocale Biometric Enrollment & Calibrazione Dual-Mode (Online & Offline):**
  sistemare precisione e aggiungere persone via comando
    * **Architettura Duale (Online Conversazionale vs Offline CLI):**
      - **Modalità Online (In-System Live Voice Enrollment - Opzione A):**
        - Attivabile a voce direttamente dal Kiosk Android o PC mic (*"A-X-L aggiorna la mia voce"*, *"ricalibra la mia voce"*, *"registra un nuovo amico: Luca"*, *"aggiungi amico Marco"*).
        - Gestita dal tool Gemini Function Calling `enroll_voice_profile` unito a Guardrail deterministico sincrono di sicurezza su intent (`detect_enrollment_intent`).
        - Procedura guidata a 3 take da 3.0s di pura voce isolata da Silero VAD, con prompt vocali Piper TTS intercalati da feedback canino chill (`*pant*`).
        - Calcolo centroide CAM++ neurale (`sherpa-onnx`), salvataggio profilo `models/profiles/<nome>.npy` + WAV di audit, e **ricaricamento a caldo in memoria RAM (`verifier.load_profiles()`) senza alcun riavvio del server**.
      - **Modalità Offline (CLI Standalone Tool `tools/enroll_voice.py`):**
        - Tool Python autonomo da eseguire via terminale quando il server non è attivo, senza connessione a internet né chiamate API Gemini.
        - Identico motore matematico (Silero VAD + CAM++ ONNX) per garantire una corrispondenza biometrica al 100% tra profili generati offline e online.
    * **Biometric Privilege Enforcement sull'Enrollment:**
      - **Protezione Assoluta del Profilo Owner:** Per aggiornare, ricalibrare o modificare la voce dell'Owner, il parlante DEVE essere riconosciuto come `owner` in TUTTE le modalità di sicurezza (`friendly`, `restrict`, `paranoid`). A estranei e ospiti è vietata la sovrascrittura del profilo principale.
      - **Registrazione Nuovi Amici:** Nelle modalità protette (`restrict` e `paranoid`), solo l'Owner può abilitare l'enrollment di un nuovo amico. Richieste da parte di sconosciuti vengono respinte con ringhio (`*growl*`).
    * **Integrazione con Tasto STOP:** Se premuto durante l'enrollment, il tasto rosso STOP interrompe all'istante l'acquisizione audio e ripristina la macchina a stati finiti su `IDLE`.
    * **Evoluzione Futura (Opzione C - Modal HUD Touchscreen):** Predisposta interfaccia visiva con barra di caricamento Take (0-100%) da integrare nel Visore una volta riorganizzato il layout responsive dei bottoni sul Kiosk.

#### Setup & Installazione Intelligente (Pre-Deploy ThinkPad / Python 3.13)

- [ ] **Script di Setup Automatico (`install_deps.py` / `setup.py`):** legge `.env` / file di configurazione, installa il core leggero (gestendo `openwakeword --no-deps` per compatibilità Python 3.13) e installa le dipendenze opzionali (`requirements-local-stt.txt` e in futuro `requirements-local-tts.txt` per `pocket-tts`/`torch`) **solo** se selezionate.
- [ ] **File di Configurazione / Profili Portabili:** file di configurazione dedicato con le proprie scelte personali (es. profilo ThinkPad leggero vs profilo Vivobook potente) per spostare rapidamente il progetto tra sistemi diversi senza riconfigurare ogni volta.
- [ ] *(Evoluzione futura successiva)* **Configuratore UI per il Master Server:** interfaccia grafica opzionale dedicata alle sole impostazioni del Master Server, lasciando libera scelta all'utente tra configurazione tramite UI o modifica manuale dei file da terminale/IDE.

#### FASE 8: Deploy su ThinkPad Debian 12

19. [ ] **Provisioning e Systemd:** `git clone` della repo sul ThinkPad, creazione del servizio `axl-master.service` su `systemd` per l'avvio automatico al boot, assegnazione di IP statico sul router e test di stress end-to-end.

---

#### NOTE FUTURE & OTTIMIZZAZIONI POST-SVILUPPO
- [x] **Cambio Lingua UI dall'Ingranaggio Cyberpunk (Settings Dropdown):**
  - Implementato selettore lingua (`ITA` / `ENG`) dal menu rapido (`#setting-opt-lang`) con persistenza su `localStorage` e sincronizzazione WebSocket (`SET_UI_LANGUAGE` / `UI_LANGUAGE`) verso il Master Server e gli altri client UI.
  - Traduzione dinamica di menu telemetria, data, menu `MODE` (`Accesso Libero` / `Free Access`, `Owner & Amici` / `Owner & Friends`, `Solo Owner` / `Only Owner`), impostazioni, tasto `MIC` (`ATTIVO`/`ACTIVE`, `MUTO`/`MUTE`), trascrizioni di sistema (`[Pulsante Muto premuto]` / `[Mute button pressed]`, `[Suono/Rumore ambientale]` / `[Ambient sound/noise]`) e risposte predefinite di A-X-L legate alle interazioni UI.
  - Mantenuti rigorosamente in inglese gli elementi tattici HUD (`A-X-L TACTICAL AI`, `WS: ONLINE/OFFLINE`, `TELEM: OFF`, `MODE: ...`, `STANDBY // ...`, barra biometrica `SPEAKER ID` / `CONFIDENCE` / `SECURITY READY`, `ASK ME...`, `HEARD >`) e rimosse le etichette hardcoded `Fedora` / `A33` dalla UI.
- [ ] **Supporto Multi-Slave Dinamico & Sotto-Menu a Tendina dei Nodi Connessi (`[TELEM: OFF ▾]` → `Slave PC ▸`):**
  - Abilitare la gestione simultanea di più nodi Slave collegati al Master Server.
  - Nel menu a tendina della telemetria, cliccando sulla voce `Slave PC` dovrà comparire a destra un sotto-menu a tendina (flyout) che elenca dinamicamente solo gli Slave attualmente disponibili e connessi, permettendo di scegliere quale monitorare.
  - Questo riduce gli errori e le schermate `N/A` dovute alla selezione di nodi non presenti (poiché si possono cliccare solo gli slave disponibili); se invece uno slave già selezionato si disconnette in seguito, il pannello continuerà a mostrare il fallback `N/A` / `OFFLINE` come ora.
- [ ] **Integrazioni Cloud APIs Native su Master Server (Google Calendar & Microsoft To Do):**
  - Autenticazione OAuth 2.0 (`credentials.json`) per leggere e sincronizzare gli eventi Google Calendar direttamente su cloud dal ThinkPad.
  - Integrazione API Microsoft Graph / Microsoft To Do (con cui l'app Promemoria nativa di Samsung si sincronizza su Samsung Cloud) per recuperare e aggiornare i promemoria direttamente tramite A-X-L.
- [ ] **Switch Dinamico Animazioni Avatar A-X-L da Sottotitoli e Azioni:**
  - Sistema di selezione automatica del clip video avatar (da `web_ui/dog_animation/`) in base al contenuto dei sottotitoli (`user_text` e `axl_text`), allo stato di sicurezza o all'azione in svolgimento (es. dorme in idle, ringhio su estraneo, balletto/console DJ quando c'è musica).
- [ ] **Ottimizzazione Riconoscimento Vocale (Speaker Verification):** 
  - Migliorare l'acquisizione dell'enrollment (multi-take a distanze diverse e con rumore ambientale) e tarare la soglia di Cosine Similarity per evitare falsi positivi/negativi quando si parla piano o vicino al microfono.
  - Testare modelli alternativi (es. 3D-Speaker o modelli più resilienti) dopo lo sviluppo dell'app Kotlin.
- [ ] switch tra diversi kiosk (tablet/cell) a comando
- [x] **Tre Modalità di Sicurezza e Diffidenza (Security Modes):**
  - `friendly` (attiva di default per sviluppo e test): A-X-L ascolta ed esegue i comandi di chiunque, eliminando rifiuti accidentali e risparmiando chiamate/quote API.
  - `restrict`: A-X-L ascolta ed esegue ordini solo per l'Owner e gli amici registrati nei profili (`models/profiles/*.npy`), respingendo gli estranei.
  - `paranoid`: A-X-L obbedisce solo ed esclusivamente all'Owner registrato; se parla un amico, rifiuta spiegando che è in modalità paranoica.
- [x] **Nuova voce**: Trovare un nuovo modello vocale che pronunci le parole in maniera più sensata. 
- [x] **Pulizia e Ottimizzazione Log Terminale (Master & Brain):**
  - Eliminazione delle stampe duplicate del parlato e della trascrizione: solo il Master stampa authoritative `>>> [USER HEARD] <<<` e `>>> [A-X-L SPEAKS] <<<`.
  - Spostamento di `[BRAIN RAW OUTPUT]` e `[WAKEWORD_PROBE]` a livello `DEBUG` per evitare rumore prima dell'effettivo trigger.
  - Silenziamento chatter interno di terze parti (`google_genai`, `httpx`, `websockets`).
  - Notifica esplicita di avvio del Brain e modello neurale attivo (`[AXL-Brain]: Cognitive Core ready | Active Model: ...` all'avvio e ad ogni inferenza).
- [x] **Fix e Robustezza Comandi Vocali (`muto` e cambio modalità `friendly`/`restrict`/`paranoid`):**
  - **Triplo Livello di Sicurezza (Tool Privilege Enforcement + Intent Guardrails + Prompt Alert):**
    - **Livello 0 (Tool-Level Biometric Enforcement in `commands.py`):** I tool critici invocati via Function Calling (`set_security_mode`, `set_mute_mode`, `execute_slave_command`) sono ora vincolati a `_AUTH_CONTEXT` (aggiornato da `main.py` per ogni turno in base al verifier CAM++). Se un utente non autorizzato o estraneo tenta di passare a `friendly` in modalità `restrict` o `paranoid`, il tool **blocca l'operazione alla radice** restituendo un rifiuto esplicito (`COMANDO RIFIUTATO: Accesso negato per mancanza di privilegi biometrici`) senza modificare l'ambiente né notificare la telemetria/UI.
    - **Livello 1 (Turn-Level Meta Prompt Alert in `brain_gemini.py`):** Se il parlante è non autorizzato in modalità protetta, il prompt del turno ordina esplicitamente a Gemini di respingere con ringhio (`*growl*`) e diffidenza la richiesta, vietando di invocare i tool amministrativi.
    - **Livello 2 (Synchronous Intent Guardrails in `main.py`):** Guardrail di sicurezza deterministico su trascrizione e parlato che blocca qualsiasi allucinazione testuale e applica il cambio solo se i privilegi biometrici sono confermati (`owner` o amici in `restrict`, solo `owner` in `paranoid`).
    - **Disattivazione fisica dell'ascolto:** quando il muto è attivo (`is_muted = True`), l'ingestione dei chunk audio WebSocket viene interrotta alla radice, impedendo a monte il trigger della wake-word finché non si preme il pulsante sul visore.
    - **Bug root cause (tool in thread & bypass AFC):** l'SDK Gemini esegue i tool sincroni in un thread (`asyncio.to_thread`) dove `notify_telemetry` necessitava di `_MAIN_LOOP` threadsafe; inoltre, i tool stessi non controllavano l'identità del parlante, permettendo ad AFC di bypassare i guardrail a valle. Risolto a monte in `commands.py`.
    - Pattern muto ampliati IT/EN ("microfono disattivato", "microphone off", "turn off the mic", "be quiet"...).
    - Nota di esecuzione: i file Python modificati richiedono il riavvio del server (`python src/main.py`) per essere caricati in memoria.
- [x] **Pulsante "ASK ME..." (push-to-ask senza wake-word):**
  - Nuovo bottone nella barra del visore, a destra (MIC resta a sinistra); entrambi ingranditi (`min-height: 48px`, font e icone maggiori) per essere ben visibili/toccabili dal kiosk A33.
  - Colore legato alla modalità di sicurezza: verde in `friendly`, arancione in `restrict`, rosso in `paranoid` (stessi colori del badge MODE). Nelle modalità protette la verifica vocale resta attiva: il bottone salta solo la wake-word.
  - Server: messaggio WebSocket `ASK_START` → `AudioPipeline.force_listen()` avvia subito la raccolta comando; l'end-of-speech scatta solo dopo che inizi a parlare, con timeout di 5s se non dici nulla.
  - Blocco assoluto quando il mic è muto: se la modalità MUTE è attiva, il bottone ASK ME è disabilitato e non cliccabile (con icona 🔇, label "MIC MUTO", stile oscurato a basso contrasto e tooltip esplicativo), per garantire totale coerenza di sicurezza con il muto dei sensori audio. Il messaggio `ASK_START` viene ignorato anche lato backend se il server è in stato mutato. È inoltre disabilitato mentre A-X-L ascolta/pensa/parla. La verifica del parlante resta comunque attiva nelle modalità protette.
- [x] **Memoria Conversazionale Text-Only & Prevenzione Audio Bloat (`brain_gemini.py`):**
  - Risolto il problema di accumulo delle tracce audio WAV binarie nello storico della chat SDK `chats.create`. In precedenza, ogni turno ri-inviava tutti i file audio dei turni precedenti a Gemini, causando errori 429 di quota, picchi di latenza di codifica e confusione semantica su audio vecchi/faint.
  - Conversione automatica della memoria conversazionale in puro testo leggero: `[User Spoke]: "..."` e `TRANSCRIPT: ... REPLY: ...`.
  - Rigenerazione della sessione ad ogni turno con solo lo storico testuale, inviando via rete solo il buffer WAV del turno corrente e liberando istantaneamente la RAM.
  - Finestra scorrevole limitata agli ultimi 8 turni (16 messaggi) per mantenere basso il consumo di token ed evitare allucinazioni su contesti obsoleti.
- [x] **Tuning Soglia Wake-Word, Protezione Anti-Allucinazione Comandi/Timer & Fallback Trascrizione (`main.py` & `brain_gemini.py`):**
  - **Soglia Wake-Word Dinamica su `.env` (`AXL_WAKEWORD_THRESHOLD`):**
    - Spostata la soglia di openWakeWord (`main.py`) da hardcoded `0.35` a variabile d'ambiente con default `0.48`.
    - Risolto il problema delle attivazioni spurie del modello `hey_jarvis` durante il parlato naturale in italiano (fonemi simili in conversazioni casuali, es. *"cosa in Norvegia alle isole di nuovo in Finlandia dove ti va"* che triggheravano con score `0.352` o `0.394`).
  - **Protezione Anti-Allucinazione Comandi Operativi & Guardrail Metaforici:**
    - Introdotta nel System Prompt (`brain_gemini.py`) una regola bidirezionale rigida per i comandi attuativi (`set_timer`, `set_alarm`, ecc.): il modello deve invocare il tool **unicamente** su comando diretto ed esplicito dell'utente (es. *"metti un timer di 5 minuti"*), e **mai** per battute retoriche, metafore umoristiche (*"cinque minuti sul cronometro per un caffè"*) o figure di stile.
    - Simmetricamente, vietato dichiarare nella risposta vocale di aver eseguito un'azione se il function tool non è stato effettivamente chiamato.
  - **Parser Robusto Trascrizione & Fallback Ambientale (`[Suono/Rumore ambientale]`):**
    - Quando la wake-word viene catturata per rumori o parlato non indirizzato ad A-X-L, `transcript` assume il valore predefinito difensivo `"[Suono/Rumore ambientale]"` anziché scambiare header interni del modello (`REPLY:`, alert sintetici di timer scaduti) per parole dell'utente.
    - Sanificazione dei sottotitoli dell'HUD Web UI e dei log del master server, eliminando ripetizioni e leak di prompt.
- [ ] **Switch Dinamico tra Modelli Gemini (Dynamic Model Switching):**
  - Consentire ad A-X-L di muoversi dinamicamente tra i vari modelli Gemini (`gemini-flash-lite`, `gemini-3.5-flash`, `gemini-3.1-pro`...) sia a caldo via Web UI / configurazione, sia tramite comando vocale ("passa a Gemini Pro") o per escalation automatica a seconda della complessità del task richiesto.
- [x] **Integrazione Effetti Sonori Canini Autentici (SFX Pre-Roll in `tts_engine.py`):**
  - **Analisi Acustica e Sintesi Ibrida Open Source:** 
    - Abbaio: Analisi spettrale e temporale dei sample Freesound (`small-dog-bark-02` per attacco brillante e yip a ~1560 Hz + `dog-bark-9` per risonanza toracica da cane adulto a ~590 Hz). Sintetizzato blend armonico a 16kHz 16-bit mono (`bark.wav` a doppia battuta cadenzata a 320ms, unendo il timbro giovane ed energico a quello profondo del cane da guardia).
    - Ringhio/Minaccia: Elaborazione del growl gutturale goblin (`442816__qubodup__goblin-scream.wav`), ricampionato a 16kHz mono, normalizzato a -0.5 dBFS e rifinito con fade-in/fade-out naturale (`growl.wav`, 1.20s), perfetto per il ringhio robotico/alieno di A-X-L contro gli estranei.
    - Respiro Chill / Ansito Lingua Fuori (`pant.wav`): Estratti i primi 2.20 secondi del sample `574183__bloodybill__doc-the-aussie-growls-dog.wav` (Aussie Dog), isolando 2 cicli completi di respirazione/ansito rilassato con la lingua fuori prima dell'inizio del ringhio aggressivo. Convertito da 24-bit 48kHz stereo a 16kHz 16-bit mono con fade naturale, agganciato a `*whirr*`, `*pant*`, `*ansima*`, `*respiro*`.
    - [ ] palette acustica di singolo bark per *bark * e doppio bark per *bark bark *
  - **Zero-Latency In-Memory SFX Pre-Roll:** Pre-caricamento all'avvio in RAM (`self.sfx_cache`) di `bark.wav`, `growl.wav` e `pant.wav` senza I/O su disco.
  - **Parsing Regex, Gestione Tag Composti (*GRRR-WOOF!*) & Sequenziamento In-Line:**
    - Priorità al ringhio minaccioso: tag ibridi o composti come `*GRRR-WOOF!*`, `*GRR-WOOF*`, `grrwoof` mappano rigorosamente a `growl` (`growl.wav`), escludendo `bark` (che è un abbaio amichevole/di allerta e non cattivo).
    - Riproduzione In-Line nel parlato: supporto per tag canini posizionati in mezzo alla frase (es. *"Vuoi sentire un ringhio? Subito, capo. \*GRRR-WOOF!\* Meglio di un dobermann..."*). Il testo viene suddiviso in segmenti sintetizzati concorrentemente con `asyncio.gather`, intercalando il verso e gap di 100ms nell'esatta sequenza temporale della conversazione.
  - **Palette Acustica Rigida nel System Prompt (`brain_gemini.py`):**
    - Vincolo esplicito e tassativo nel Cognitive Core: A-X-L è istruito a generare **solo ed esclusivamente i 3 tag canonici** supportati dall'hardware (`*bark*`, `*growl*`, `*pant*`), con divieto assoluto di allucinare o inventare descrizioni di scena fantasiose (es. `*sbuffo idraulico*`, `*fischio acuto*`, `*luce rossa lampeggiante*`).
    - Filtro difensivo di fallback in `tts_engine.py`: intercetta e sopprime qualsiasi eventuale didascalia spuria residua per preservare la pulizia della sintesi vocale.
  - **Sequenziamento e GAP Naturale:** Inserimento di 100ms di silenzio digitale prima e dopo i campioni canini. Nessun ritardo percepito: il visore Kiosk riceve lo stream PCM via WebSocket e riproduce istantaneamente audio e voce.
- [ ] **Strada 3: Sound Design Ibrido 'A-X-L Cyber-Canine' (Layering Meccatronico Stile Film):**
  - Layering avanzato con SFX meccatronici (sibilo attuatori idraulici/pneumatici, ronzio di condensatori, servomotori di puntamento e clank metallico) sovrapposti o alternati ai versi canini organici, per replicare la fedeltà timbrica e sci-fi del cane robotico da guerra del film cinematografico A.X.L.
- [ ] **Antigravity**: Spiega o correggi il codice che ho scritto. correzione (esercizi degli esami, altri progetti...)
- [ ] **Modalità "Sentinella" (Sentry Mode) e "Sentinella Segreta" (Stealth Sentry):**
  - **Funzionamento Base (Sorveglianza Periodica Locale a Basso Consumo):**
    - Feature on-demand attivabile manualmente (es. quando si esce di casa per la giornata).
    - Il Galaxy A33 scatta uno snapshot fotografico periodico (ogni ~15 secondi) tramite CameraX/WebView e lo invia al Master ThinkPad.
    - Elaborazione ultraleggera locale: confronto tra frame consecutivi (frame differencing dinamico) o rilevamento sagoma umana (YOLOv8-nano / MobileNet ONNX) per evitare falsi allarmi causati dal naturale cambio di luce del sole durante il giorno.
    - Se viene rilevata una presenza: salva lo scatto con timestamp (`captures/guard_YYYYMMDD_HHMMSS.jpg`) e registra l'evento in `guard_events.json`.
    - Canali di avviso: notifica immediata opzionale con foto su bot Telegram privato, oppure resoconto vocale locale al rientro su richiesta ("AXL, novità oggi?").
  - **Modalità Sentinella Standard (Palese / Deterrente):**
    - Il Visore Web/Kiosk mostra chiaramente a schermo lo stato `"SENTINELLA ATTIVA"` (effetto deterrente visivo).
    - Può essere disattivata via voce o tramite apposito toggle su UI.
  - **Modalità "Sentinella Segreta" (Stealth / Infiltrata - Non si fa beccare):**
    - Pensata per monitorare senza far insospettire chi entra nella stanza.
    - **Camuffamento UI:** Sullo schermo del Visore NON compare alcuna scritta o indicatore di sentinella/sorveglianza; la UI mostra semplicemente lo stato di **MIC MUTO** (icona microfono disattivato), simulando che A-X-L sia solo a riposo/disattivato.
    - **Zero Feedback Sonoro:** Nessun beep, abbaio o suono di scatto; silenzio radio totale.
    - **Disattivazione Protetta in Due Passaggi:** Poiché a schermo non c'è traccia della modalità segreta, per disattivarla l'Owner deve prima toccare manualmente il bottone "MIC" per riattivare l'ascolto, e poi pronunciare il comando vocale di disattivazione (confermato dalla verifica biometrica vocale dell'Owner).
- [ ] **Nota Futura — Upgrade TTS Locale Alta Qualità (se `master_server` migrerà su PC con GPU NVIDIA):**
  - Sul vecchio ThinkPad (sola CPU Haswell i5) i modelli neurali grandi sarebbero troppo lenti (diversi secondi a frase); se in futuro il progetto avrà vita longeva su una macchina con GPU dedicata, si potranno sostituire Kokoro/Piper con modelli locali di qualità pari a Diego Neural (con supporto anche a *voice cloning* da pochi secondi di audio):
    - **Chatterbox Multilingual** (Resemble AI) — VRAM minima consigliata: ~4–6 GB (FP16).
    - **Fish Speech / OpenAudio** — VRAM minima consigliata: ~4–6 GB (FP16 / quantizzato).
    - **Coqui XTTS-v2** — VRAM minima consigliata: ~4 GB (FP16, ~2–3 GB in streaming leggero).
    - **F5-TTS** (con checkpoint/fine-tuning italiano) — VRAM minima consigliata: ~4–6 GB.






    Riepilogo pronto da incollare su AntigravityPuoi copiare direttamente questo blocco per far progettare il refactor di tts_engine.py:   Markdown## Obiettivo refactor TTS (AXL - `tts_engine.py`)
    Sostituire/affiancare il TTS locale attuale (Kokoro `im_nicola` + doppia voce ITA/ENG) con un motore **100% locale, 0% VRAM (solo CPU)** che mantenga **la stessa voce maschile** con intonazione naturale sia in Italiano che in Inglese.
    
    ### Vincoli hardware
    - **Vivobook (master a casa):** 16 GB RAM DDR4, GPU RTX 3050 Ti da lasciare libera (0 MB VRAM per il TTS).
    - **ThinkPad (sentinella/fallback):** Intel i5-4300U, 8 GB RAM DDR3.
    - **Requisito privacy:** nessun dato inviato a servizi TTS cloud.
    
    ### Opzioni candidate da valutare / integrare come backend selezionabile
    
    #### Opzione A — Supertonic 3 (Supertone) [Consigliata per semplicità e RAM]
    - **Architettura:** ~99M parametri, runtime **ONNX su CPU** (niente PyTorch pesante, ~400 MB su disco).
    - **Multilingua:** **modello unico** per 31 lingue (inclusi Italiano e Inglese).
    - **Voci:** 5 preset maschili (`M1`–`M5`), stessa identità vocale su ITA e ENG con cambio lingua nativo.
    - **Audio:** 44.1 kHz, molto veloce su CPU, nessuna dipendenza da `espeak-ng`.
    - **Pro:** un solo modello in RAM (ottimo anche per gli 8 GB del ThinkPad), zero configurazione di voice cloning.
    - **Contro:** niente voice cloning, solo preset fissi.
    
    #### Opzione B — Pocket TTS v2.0+ (Kyutai) [Consigliata per timbro personalizzato]
    - **Architettura:** ~100M parametri su CPU (`pip install pocket-tts`, richiede PyTorch CPU 2.5+).
    - **Multilingua:** supporta 6 lingue (inclusi `italian` e `english`), ma carica **pesi separati per lingua** (~600 MB RAM per modello → ~1.2 GB se tenuti entrambi caldi in RAM; gestibile sul Vivobook, da caricare on-demand sul ThinkPad).
    - **Voci:** preset integrati (es. `Giovanni` per ITA) + **voice cloning zero-shot** da file `.wav` locale, con possibilità di pre-calcolare e cachare il `voice_state` (`export-voice`) e riutilizzarlo su entrambi i modelli ITA e ENG.
    - **Pro:** permette di ottenere esattamente il timbro maschile desiderato in locale.
    - **Contro:** leggermente più pesante in RAM per via dei due modelli separati; un sample solo italiano usato sul modello inglese potrebbe introdurre un leggero accento.
    
    ### Richiesta architetturale
    Progettare `tts_engine.py` con un'interfaccia astratta (`TTSBackend`) configurabile da `.env`, supportando:
    1. Selezione del backend (`supertonic3` | `pocket_tts` | `kokoro`).
    2. Cache su disco in `.wav` per le risposte statiche delle regex (latenza zero sul ThinkPad).
    3. Passaggio del parametro `lang` (`it` / `en`) mantenendo coerente la stessa voce.
    Un piccolo consiglio prima di scrivere codice: sia Supertonic 3 che Pocket TTS hanno demo web ufficiali gratuite — fai una prova di 30 secondi con una frase mista italiano/inglese su entrambi, così scegli a orecchio quale dei due ha l'intonazione che ti convince di più prima di farlo integrare ad Antigravity.




Mettere i sample audio e i file `voice_state` nel `.gitignore` è esattamente la mossa giusta: nella repo pubblica non finisce nessun asset proprietario.

Per quanto riguarda le istruzioni nel `README`, conviene fare una piccola distinzione per tenere la repo del tutto pulita:

-   **Istruzioni generiche (via libera al 100%):** documentare come funziona il tuo sistema di voice cloning è perfettamente lecito ed è lo standard di quasi tutti i progetti open-source. Nel README puoi scrivere tranquillamente una guida del tipo: _"Per usare una voce personalizzata con Pocket TTS, registra o procurati un file `.wav` pulito di 10–15 secondi (di tua proprietà o con licenza libera), salvalo in `master_server/models/voices/` e imposta il percorso nel `.env`."_
    
-   **Istruzioni esplicite su Diego (meglio evitarle in pubblico):** evita di scrivere nel README pubblico _"genera un audio da Microsoft Diego con `edge-tts` per clonarlo"_ o di includere uno script che lo faccia in automatico. Anche se su un progetto personale il rischio pratico è quasi zero, pubblicare una guida esplicita per clonare una voce commerciale viola i loro termini di servizio e non ti serve davvero per far funzionare la repo.
    

**Per passare comodamente tra ThinkPad e Vivobook senza perdere il tuo setup:**

1.  **Su GitHub (pubblico):** lasci il codice, il `.env.example` e come default una voce libera (`Supertonic 3` o il preset `Giovanni` di Pocket TTS, più eventuale fallback `edge-tts` attivabile a scelta).
    
2.  **In locale (ignorato da Git):** aggiungi al `.gitignore` una cartella dedicata (es. `master_server/models/custom_voices/`). Il tuo file `.wav` / `voice_state` di Diego te lo copi una volta sola tra ThinkPad e Vivobook (chiavetta, SCP/Tailscale o cartella privata su Drive) e lo punti dal tuo `.env` locale.
    

Così chi clona la repo pubblica ha tutto funzionante out-of-the-box e in regola, e tu quando fai `git pull` tra i due portatili hai comunque la tua configurazione pronta in due secondi.

---

### Upgrade Hardware Futuro — Audio Far-Field Kiosk (~30–60€)

Per portare la cattura vocale del Galaxy A33 al livello di un Amazon Echo / Google Nest (senza saldature):
- [ ] **Speakerphone USB-C da conferenza** (es. *Anker PowerConf S3*, *Jabra Speak*, *Poly Sync* o simili con **array di 4–6 microfoni a 360°**, **chip DSP con beamforming**, **AGC far-field** e **cancellazione dell'eco hardware**).
  - Android lo riconosce plug & play via USB-C a 16–48 kHz (evitare microfoni Bluetooth per l'ascolto continuo perché il profilo HFP/SCO scende a 8 kHz).
  - Bonus: migliora drasticamente anche la qualità e il volume dello speaker di risposta di A-X-L.
- [ ] **Mini Hub USB-C con Power Delivery (PD pass-through)** per collegare lo speakerphone al Galaxy A33 mantenendo il telefono sempre in carica 24/7.

---

### Selettore Manuale Brain Mode (`AUTO` / `SMART` / `FAST`)
- [ ] **Web UI (`index.html` / `app.js`):** aggiungere selettore a 3 modalità (`AUTO`, `SMART`, `FAST`) nel menu ⚙️ (o nell'header) sincronizzato via WebSocket tra tutti i client.
- [x] **Console Admin (`console_manager.py`):** aggiunto comando `/brain` (`/model`) `auto | smart | fast | <model_id>` a runtime, più `/quota`, `/loglevel`, `/clients`, `/uptime` e `/pid`.
- [ ] **Backend (`main.py` / `brain_gemini.py`):** gestire il messaggio WebSocket `SET_BRAIN_MODE` e inviare lo stato corrente `brain_mode` all'apertura della UI.

---

### Modalità "Solo PC" (All-in-One su `localhost`)
- [ ] **Avvio unificato PC (`test_mic_client.py` + `main.py`):** permettere di usare A-X-L interamente sullo stesso PC senza telefono Android Kiosk, catturando il microfono locale con `test_mic_client` e aprendo la Web UI su `localhost:8000` dal browser (gestendo eventuali conflitti audio/eco tra mic e casse dello stesso PC).

---

### STT Cloud Leggero con Groq (`whisper-large-v3-turbo`) & Lingua UI
- [x] **Backend STT configurabile in `stt_engine.py` (`.env`: `AXL_STT_BACKEND=groq | local | gemini | auto`):**
  - Usare **Groq API (`whisper-large-v3-turbo`)** di default sulle macchine con poca RAM/CPU (es. ThinkPad 8 GB), evitando di caricare `faster-whisper` in memoria (0 MB RAM, wake-word `openWakeWord` sempre locale).
  - Prevedere una catena di **fallback** automatica (fallback immediato su Gemini multimodal già attivo se Groq fallisce o manca la chiave; eventuali ulteriori fallback da definire in seguito).
- [ ] **Integrazione con il selettore Lingua UI (`IT` / `EN`):** collegare la lingua scelta nell'interfaccia come lingua di default del server (per guidare il `prompt` iniziale di Whisper/Groq e le risposte di fallback in caso di errore/ambiguità, pur lasciando il riconoscimento bilingue ITA/ENG).

---

### Integrazione Voce A-X-L → Antigravity Agent Bridge
- [ ] **Input vocale per Antigravity:** usare A-X-L (voce/console) come interfaccia per inviare task e istruzioni operative ad Antigravity senza dover digitare o usare il microfono dell'app.
- [ ] **Memoria dedicata & Trigger intenzionale (anti-falsi positivi):**
  - Mantenere una memoria conversazionale separata e dedicata per i task Antigravity (isolata dalla normale chat di A-X-L).
  - Attivare l'instradamento verso Antigravity **solo** quando l'utente esprime un intento d'azione esplicito (es. *"fai questo con Antigravity"*, *"chiedi ad Antigravity di..."*), evitando di attivarlo per domande informative (es. *"cos'è Antigravity?"*).
- [ ] **Compatibilità multi-provider (`/brain` e `/quota`):** registrare Antigravity come provider aggiuntivo in `GeminiBrain` / router così `/brain` e `/quota` possano mostrarne stato, modalità e utilizzo insieme a Gemini.

---

### PRIORITÀ ALTA — FALLBACK GEMINI LIVE API (`EASY_OR_ACTION` / FAST LANE A RPD ILLIMITATI)
- [ ] **AGGIUNGERE `GEMINI 4 LIVE` / `GEMINI 3 FLASH LIVE` COME FALLBACK EXTRA DELLA FAST LANE (`EASY_OR_ACTION`) QUANDO I MODELLI REST (`3.5-FLASH-LITE`, `3-FLASH`, ECC.) VANNO IN 429 O ESAURISCONO LA QUOTA GIORNALIERA:**
  - **MODALITÀ SOLO TESTO (`RESPONSE_MODALITIES=["TEXT"]`):** USARE LA LIVE API VIA WEBSOCKET COME BACKEND COGNITIVO PURO, MANTENENDO INTATTI GROQ STT, BIOMETRIA CAM++, FAST-PATH LOCALE E TTS DI A-X-L (DIEGO/BRYCE + `*BARK*`/`*PANT*`/`*GROWL*`).
  - **SUPPORTO TOOL & RPD ILLIMITATI:** COLLEGARE `REGISTERED_TOOLS` PER ESEGUIRE AZIONI (`EASY_OR_ACTION`: SPOTIFY, CALENDARIO, TIMER, COMANDI SLAVE, ECC.) SFRUTTANDO I LIMITI RPD ILLIMITATI (65K TPM) SENZA TOCCARE I MODELLI SMART/PRO PER RAGIONAMENTI COMPLESSI.


---

### A-X-L Setup & Dependency Manager (App Configurazione + Installer `uv`)
- [ ] **Installer per OS con `uv` + `.python-version`:**
  - Scarica automaticamente `uv` e la versione esatta di Python isolata in `.venv` (senza obbligare l'utente a installare Python a mano o toccare il Python di sistema).
  - Su Linux rileva il package manager (`dnf` / `apt` / `pacman`) per `portaudio`; chiede interattivamente le API key obbligatorie e opzionali per generare `master_server/.env`.
- [ ] **Setup & Config Manager unificato (Motore unico `setup_core` + Wizard Terminale `rclone`-style + GUI opzionale):**
  - **Un solo motore, 3 interfacce** (nessuna perdita di personalizzazione):
    1. **Wizard guidato da terminale (`rclone config`-style / TUI):** pensato per server headless, VM cloud, ThinkPad senza GNOME e sessioni SSH — offre sia **preset rapidi** (es. *ThinkPad Lightweight*, *Full Offline*, *Local LLM*) sia **configurazione personalizzata passo-passo** di ogni modulo e API key.
    2. **Piccola App / Web Config locale (GUI):** espone la stessa identica logica per chi è su desktop.
    3. **CLI manuale / `.env`:** sempre utilizzabile da power user o script automatizzati.
  - Permette di cambiare al volo stack e preferenze riaprendolo in qualsiasi momento, scrivendo in modo trasparente sia `master_server/.env` (API key segrete) sia `master_server/data/brain_config.json` (provider attivo, modelli, URL locale, `offline_only`):
    - **STT:** Groq Cloud (`whisper-large-v3-turbo`) ↔ Locale (`faster-whisper`) ↔ Gemini multimodal
    - **TTS:** Edge-TTS (`Diego`) ↔ Offline locale (`Pocket TTS`, `Piper`, eventuale `Kokoro`)
    - **Brain:** Google Gemini ↔ OpenAI (GPT) ↔ Anthropic Claude ↔ LLM Locale Offline (Ollama / LM Studio / `llama.cpp` / vLLM, rilevando automaticamente i modelli via `GET /v1/models` e supportando anche PC Slave in LAN)
  - **Avviso esplicito `AXL_OFFLINE_ONLY`:** Se l'utente abilita la modalità solo offline dall'app/wizard, mostrare un avviso chiaro su cosa smette di funzionare (`web_search`, meteo, qualità dell'aria, Spotify cloud) rispetto a ciò che continua a funzionare localmente (orologio, timer, sveglie, task/calendario locali in `data/*.json`, telemetria, sicurezza, mute, comandi Slave, Sonos LAN).
  - **Verifica API Key & Tendina Dinamica Modelli (`*_MODEL`) con Cache:**
    - I menu a tendina dei modelli (`GEMINI_MODEL`, `OPENAI_MODEL`, `CLAUDE_MODEL`, ecc.) restano **disabilitati/grigi** finché non è presente una API key valida.
    - **Cache con impronta (`key_hash` in `data/brain_config.json`, mai la key in chiaro):** quando l'utente riapre l'app per cambiare altre opzioni (auto-routing, Spotify, città, lingua, formato orario) senza aver modificato la API key, il tasto **"Verifica"** resta grigio con tooltip *"Già verificata"* e la tendina legge i modelli salvati in cache a **0 chiamate API**; torna cliccabile solo quando la API key viene cambiata.
    - **Doppia modalità trasparente con avviso quota:**
      1. **`Verifica chiave`** (gratis via `GET /models`, 0 quota consumata): valida la key e popola la tendina con la lista generica completa dei modelli del provider per chi vuole scegliere manualmente.
      2. **`Trova modelli validi per il mio piano`** *(con avviso chiaro all'utente)*: informa che il controllo invia **1 micro-richiesta per ogni modello candidato** (`max_output_tokens=1` in parallelo) consumando quota (rilevante soprattutto su Free Tier), quindi filtra nella tendina solo i modelli che rispondono `200 OK` (segnando o nascondendo quelli bloccati dal piano).
  - **Gestione automatica dipendenze & pulizia:** installa pacchetti/modelli necessari via `uv pip install` + `dowload_models.py`, e quando si disattiva un modulo **chiede conferma all'utente se disinstallare dipendenze e cancellare i pesi ONNX/GGUF non più usati** per liberare disco/RAM.

---

### Architettura Multi-Provider & Modelli AI Locali (`master_server/src/brain/`)
- [x] **Motore Brain Modulare (`AXLBrain`) per Cloud + Offline Locale:**
  - Estratto il monolite `brain_gemini.py` nel pacchetto `master_server/src/brain/` (mantenendo `brain_gemini.py` come shim retrocompatibile):
    - **Provider supportati:** `gemini` (`google-genai`), `openai` (GPT API via `httpx`), `claude` (Anthropic `/v1/messages` via `httpx`), e `local` (OpenAI-compatible `http://127.0.0.1:11434/v1` o IP Slave LAN per Ollama, LM Studio, `llama.cpp`, vLLM).
    - **Prompt & Skill Modulari in Markdown (`brain/prompts/*.md` + `skills/*.md`):** caricati in RAM con selezione dinamica per risparmiare token, preservando lo streaming frase-per-frase (`on_sentence`) su tutti i provider.
    - **Tool Schema Bridge (`tool_schema.py`):** conversione automatica di `commands.REGISTERED_TOOLS` in JSON Schema OpenAI e Anthropic, con fallback automatico senza tool se un modello locale piccolo non supporta il function calling.
    - **Configurazione Persistente & Modalità Offline (`data/brain_config.json` + `AXL_OFFLINE_ONLY`):** switch a caldo da `/brain provider`, `/brain local-models`, `/brain local-url`, `/brain offline <on|off>`; `web_search` usa automaticamente DuckDuckGo/Google News RSS senza `GEMINI_API_KEY`.
- [x] **Switch Automatico Multi-Provider basato su Quota *(opt-in)*:**
  - Disattivato di default (`AXL_CROSS_PROVIDER_FALLBACK=false`): se l'utente configura un solo provider (es. solo Gemini), A-X-L usa esclusivamente quello. Se abilitato (`AXL_CROSS_PROVIDER_FALLBACK=true` o `/brain fallback on`), in caso di esaurimento quota/timeout/errore del provider attivo passa automaticamente agli altri provider configurati (nell'ordine opzionale `AXL_FALLBACK_PROVIDERS`).
