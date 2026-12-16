# Third-Party Notices & Credits

A-X-L builds upon open-source libraries, pre-trained edge AI models, and community audio assets. All third-party trademarks, models, and libraries belong to their respective owners.

---

## 1. Audio SFX Assets (`master_server/assets/sfx/`)

| Local Asset | Source / Attribution | Notes |
|---|---|---|
| `growl.wav` | Derived from `442816__qubodup__goblin-scream.wav` by **qubodup** ([Freesound](https://freesound.org/s/442816/)) | Processed and resampled to 16 kHz 16-bit mono PCM. |
| `pant.wav` | Derived from `574183__bloodybill__doc-the-aussie-growls-dog.wav` by **bloodybill** ([Freesound](https://freesound.org/s/574183/)) | Extracted 2.20 s panting sequence, resampled to 16 kHz mono PCM. |
| `bark.wav` | Hybrid canine acoustic blend (16 kHz mono PCM) | Synthesized/blended double-bark profile for A-X-L vocal cues. |

*(If you are the author of any asset and want attribution wording adjusted or an asset replaced, please open an issue.)*

---

## 2. Edge AI & ONNX Models

With the exception of the custom-trained `axl.onnx` wake-word model, pre-trained model weights are **not redistributed** in this repository; users download them directly from upstream sources via `master_server/dowload_models.py`.

| Model | Upstream Project | License |
|---|---|---|
| **Silero VAD v5** (`silero_vad.onnx`) | [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT |
| **openWakeWord** (`hey_jarvis` / feature extractors) | [dscripka/openWakeWord](https://github.com/dscripka/openWakeWord) | Apache-2.0 |
| **WeSpeaker CAM++** (`wespeaker_en_voxceleb_CAM++_LM.onnx`) | [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0 |
| **Piper Voice (`en_US-bryce-medium`)** | [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) | MIT / Upstream voice terms |
| **Pocket TTS (`giovanni`)** | `pocket-tts` | Upstream package license |
| **faster-whisper** *(optional local STT)* | [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT |

---

## 3. Core Open-Source Dependencies

Installed externally via `pip`, Gradle, or Cargo (not vendored in this repository):

- **Python Backend:** `FastAPI` (MIT), `Uvicorn` (BSD-3-Clause), `Pydantic` (MIT), `ONNX Runtime` (MIT), `sherpa-onnx` (Apache-2.0), `google-genai` (Apache-2.0), `psutil` (BSD-3-Clause), `sounddevice` (MIT), `soundfile` (BSD-3-Clause), `Pillow` (HPND), `cryptography` (Apache-2.0 / BSD), `piper-tts` (MIT).
- **Optional Online TTS:** `edge-tts` (**LGPL-3.0**) — optional client interfacing with Microsoft Edge Read Aloud, subject to Microsoft's service terms. A-X-L includes 100% local offline TTS fallbacks (`pocket-tts` and `piper-tts`).
- **Android Kiosk:** AndroidX & Kotlin Standard Library (Apache-2.0), `OkHttp` (Apache-2.0).
- **Optional Rust Audio Core:** `PyO3` (Apache-2.0 / MIT), `rust-numpy` (BSD-2-Clause).

---

## 4. External Services & Trademarks

- Weather and Air Quality data are provided by **[Open-Meteo](https://open-meteo.com/)**.
- Cloud reasoning, STT, and music control optionally integrate with **Google Gemini API**, **Groq Cloud**, **Spotify Web API**, and local **Sonos** devices.
- *A.X.L.* (Global Road Entertainment), *Tony Stark* (Marvel/Disney), *Spotify*, *Sonos*, *Samsung Galaxy*, and *Microsoft* are trademarks of their respective owners. This project is an independent, non-commercial personal tribute and is not affiliated with or endorsed by any of these entities.
