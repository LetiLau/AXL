# Security, Biometric Verification & Voice Enrollment

A-X-L uses **100% on-device biometric Speaker Verification** ("Distrust") so neural voiceprints never leave your local network.

---

## 1. How Speaker Verification Works

1. Audio captured between `SPEECH_START` and `SPEECH_END` is passed to `master_server/models/speaker_id.onnx` (**CAM++ WeSpeaker** via `sherpa-onnx`).
2. The model extracts an L2-normalized embedding vector $\mathbf{u}$ and compares it against enrolled profile centroids $\mathbf{v}$ stored in `master_server/models/profiles/*.npy` using **Cosine Similarity**:
   $$\text{Similarity}(\mathbf{u}, \mathbf{v}) = \frac{\mathbf{u} \cdot \mathbf{v}}{\Vert\mathbf{u}\Vert_2 \Vert\mathbf{v}\Vert_2}$$
3. Results are evaluated against `AXL_SPEAKER_THRESHOLD` (default `0.48`):
   - **Above threshold (`owner`):** Full access and loyal execution.
   - **Above threshold (enrolled friend):** Permitted in `friendly` and `restrict`; blocked in `paranoid`.
   - **Below threshold (`stranger`):** Rejected in `restrict` and `paranoid` with distrust/alert behavior.

---

## 2. Security Tiers (`AXL_SECURITY_MODE`)

Configured in `master_server/.env` and changeable at runtime via voice, Visor UI, or Admin Console (`/mode`):

| Mode | Behavior |
|---|---|
| **`friendly`** *(default)* | Executes commands for everyone without biometric rejection. Ideal for development and testing. |
| **`restrict`** | Executes commands for `owner` and enrolled friends (`models/profiles/*.npy`); rejects unknown strangers. |
| **`paranoid`** | Obeys **strictly and exclusively `owner`**. Enrolled friends are politely refused; strangers trigger aggressive distrust (`ALERT` state + `*Growl*`). |

### Hardened Anti-Spoofing Rules
- **One-Way UI Lock:** In `restrict` or `paranoid`, the Visor UI security dropdown displays modes as locked (`🔒`) and refuses manual downgrades. Only the verified `owner` voice (or physical Admin Console) can downgrade back to `friendly`.
- **Physical-Only Unmute:** Microphone muting can be triggered by voice (*"AXL muto"*), but **unmuting is only possible by physically tapping `MIC: MUTO` on the Visor UI** (or `/unmute` in the Admin Console).

---

## 3. Dual-Mode Voice Enrollment

### 3.1 Online Conversational Enrollment (Hands-Free)
When the Master Server is running with an active audio client:
- **Update Owner Profile:** *"A-X-L, aggiorna la mia voce"*, *"modifica la mia voce"*, or *"ricalibra la mia voce"*.
  - Strictly guarded: the current speaker **must** already verify as `owner` across **all** modes (including `friendly`).
- **Enroll a New Friend:** *"A-X-L, registra un nuovo amico: Luca"*, *"aggiungi amico Marco"*, or *"registra la voce di Sara"*.
  - In `restrict` and `paranoid`, only the authenticated `owner` can authorize adding friends.
- **Procedure:**
  1. A-X-L guides the speaker through **3 vocal takes** (~3 seconds of Silero VAD-isolated speech each).
  2. CAM++ embeddings are normalized, averaged into `master_server/models/profiles/<name>.npy`, and **hot-reloaded in RAM** (`SpeakerVerifier.load_profiles()`) with zero downtime.
  3. Tapping the red **`STOP`** button on the Visor HUD cancels enrollment immediately and resets state to `IDLE`.

### 3.2 Offline CLI Enrollment (`tools/enroll_voice.py`)
For initial setup or headless provisioning before starting the Master Server:
```bash
cd master_server
source .venv/bin/activate
python tools/enroll_voice.py --name owner --lang both
```
**CLI Options:**
- `-n`, `--name`: Profile name (`owner`, `luca`, `marco`, ...)
- `-l`, `--lang`: Prompt language (`it`, `en`, or `both`)
- `-d`, `--device`: Optional local microphone input device index

---

## 4. Threshold Calibration (`tools/calibrate_speaker.py`)

Run the calibration utility to measure live Cosine Similarity scores for your voice and microphone setup:
```bash
cd master_server
source .venv/bin/activate
python tools/calibrate_speaker.py
```
Set the recommended threshold in `master_server/.env`:
```env
AXL_SPEAKER_THRESHOLD=0.48
```
Both `speaker_verifier.py` and `main.py` load this value automatically on startup.
