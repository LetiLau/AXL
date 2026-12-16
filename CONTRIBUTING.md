# Contributing to A-X-L

Thanks for your interest in **A-X-L**! Issues, bug reports, and pull requests are welcome.

---

## 1. How to Contribute

1. **Open an Issue** first for major changes or new features so we can align on the approach.
2. **Fork & Branch** from the active development branch (`git checkout -b fix/short-description` or `feat/short-description`).
3. **Keep PRs Focused:** One logical fix or feature per Pull Request, with a clear description of what changed and how it was tested.

---

## 2. Security & Privacy Rules (Strict)

**Never commit secrets, credentials, or personal biometric data:**
- `master_server/.env` or any API keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `SPOTIFY_*`)
- `master_server/data/spotify_token.json` or any OAuth/Zeroconf credentials
- `master_server/models/profiles/*.npy` (personal voice embeddings) or `.wav` recordings
- Large `.onnx` model checkpoints (only `axl.onnx` is tracked; others are fetched via `dowload_models.py`)

---

## 3. Code & Documentation Style

- **Documentation Language:** Concise technical **English** focused on system architecture (thread safety, latency, memory allocations, non-blocking I/O).
- **Python:** Use **Python 3 type hints** and **Google Style docstrings** (`Args:`, `Returns:`, `Raises:`).
- **Kotlin (`android_kiosk/`):** Use standard **KDoc** (`@param`, `@return`, `@throws`) compatible with Dokka.
- **Docs Sync:** If you add or change a console command, `.env` variable, or voice tool, update the corresponding guide in `docs/`.
