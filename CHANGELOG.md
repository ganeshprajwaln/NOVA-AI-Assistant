# Changelog

All notable changes to **N.O.V.A. MK-VII** are documented in this file.

## [1.4.0] - 2027-01-02
### Added
- **Snip-and-Ask Region Vision (`Ctrl+Shift+S`)**: Drag-to-crop full-sharpness region analysis (`jarvis/ui/region_snipper.py` + `vision.inspect_image_bytes`).
- **Window Layout Workspaces**: Save, list, restore, and delete multi-window layouts (`jarvis/tools/window_layouts.py`).
- **Local Habit & Context Engine**: On-device recurring app-by-hour suggestions (`jarvis/tools/habits_engine.py`).
- **Local File & Media Converter**: Image conversion (`PNG`/`JPG`/`WEBP`/`BMP`/`ICO`), PDF merge/split, plus optional FFmpeg audio extraction and Discord video compression (`jarvis/tools/media_converter.py`).
- **Live News & Markets**: Zero-key RSS headlines (tech/world/science/gaming), CoinGecko crypto prices, and Yahoo Finance stock quotes (`jarvis/tools/news_markets.py`).
- **Quick Voice Expense & Habit Logger**: Persistent local journal with weekly totals (`jarvis/tools/journal.py`).
- **Richer System Tray Quick-Menu**: Direct toggles for Command Bar, Snip-and-Ask, Gaming/Focus Shield, Ambient Soundscape picker, Pomodoro, and Diagnostics.
- **Security Hardening**: `SECURITY.md`, `.github/CODEOWNERS`, and `.github/dependabot.yml`.

## [1.3.0] - 2027-01-01
### Added
- Spotlight Quick Command Bar (`Alt+Space`), live NVIDIA GPU stats/temp in overlay pill, mini Now Playing overlay pill, Teach Me voice routine recorder, text snippet vault, live translator, voice Git/GitHub assistant, PBKDF2-HMAC-SHA256 encrypted `.nbak` backups, 3-second diagnostics, offline NumPy ambient soundscapes, Gaming/Focus Shield Mode, evening recap, and automated headless CI smoke tests (`147` tools).

## [1.2.0] - 2027-01-01
### Added
- Adaptive fast BitBlt + warm-TLS screen recognition, circular-import fix in `registry.py`, one-click Install Update & Restart, offline Windows OCR screen memory, Wake-on-LAN & Home Assistant smart home control, MIT `LICENSE`, `CONTRIBUTING.md`, and example plugin (`126` tools).

## [1.1.0] - 2027-01-01
### Added
- Non-intrusive Win32 floating corner HUD pills (removed full-screen window), auto-fading subtitle pill, persistent digital timers/Pomodoro/stopwatch with voice overlay prompt, offline NumPy Voice Lock, clipboard AI history, LIFO Undo, app auto-triggers, opt-in toast notification reader, undoable Downloads organizer & temp cleanup, two-way Gmail/Calendar, browser tab control, Now Playing & auto-ducking, Wi-Fi phone remote, offline Whisper meeting recorder, local screen-time & window memory, drop-in plugins, 8-tab HUB, GitHub auto-updater, and CI workflow (`119` tools).

## [1.0.0] - 2027-01-01
### Added
- Initial public release of N.O.V.A. MK-VII (`74` tools) with 3-column TRON UI, Piper neural TTS, Vosk `"Nova"` wake word, Whisper `small.en` STT, Gemini/Ollama hybrid brain, and clean key-free Setup Wizard.
