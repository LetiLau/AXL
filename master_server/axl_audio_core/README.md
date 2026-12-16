# `axl_audio_core` (PyO3 Native Extension)

Modulo Rust opzionale ad alte prestazioni per `master_server`: accelera `AudioRingBuffer` (`ring_buffer.py`) e le utility DSP/WAV (`audio_utils.py`). Se non compilato, Python effettua automaticamente il fallback all'implementazione pura Python.

## Compilazione e installazione nel `.venv`

```bash
source master_server/.venv/bin/activate
pip install maturin
cd master_server/axl_audio_core
maturin develop --release
```

Per verificare che `master_server` stia usando il backend Rust:

```bash
python -c "import sys; sys.path.insert(0, 'master_server/src'); import ring_buffer, audio_utils; print('ring_buffer:', ring_buffer.USING_RUST_CORE, 'audio_utils:', audio_utils.USING_RUST_CORE)"
```
