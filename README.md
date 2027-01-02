# N.O.V.A. MK-VII — Sci-Fi Desktop AI Assistant

A **TRON / Iron Man-styled Windows desktop AI assistant** combining a **3-column holographic command deck**, **non-intrusive floating corner HUD overlays**, **Spotlight quick command bar (`Alt+Space`)**, **persistent digital timers/Pomodoro/stopwatch**, **custom `"Nova"` wake word with offline voice lock**, **British neural offline voice (Piper TTS)**, **Whisper `small.en` STT**, **voice confirmations**, **164 PC control & companion tools**, and **hybrid Gemini API + local Ollama (`qwen2.5:7b`) failover**.

> **Zero secrets included:** On first launch, a clean Setup Wizard asks each user to paste their **own** free [Gemini API key](https://aistudio.google.com/apikey) (or choose 100% offline **Ollama**). All keys, notes, voiceprints, screen-time DBs, plugins, routines, and logs stay strictly in `%LOCALAPPDATA%\Jarvis\`.

## What's New in v1.4.0
- **Snip-and-Ask Region Vision (`Ctrl+Shift+S`)**: Drag a box around anything on screen for instant full-sharpness analysis.
- **Window Layout Workspaces**: `"save layout coding"`, `"load layout coding"`, `"list layouts"`.
- **Smart Habit & Context Engine**: On-device recurring app-by-hour suggestions (`"suggest habit"`).
- **Local File & Media Converter**: Image conversion (`PNG`/`JPG`/`WEBP`/`BMP`/`ICO`), PDF merge/split, plus optional FFmpeg audio extraction and Discord video compression.
- **Live News & Markets**: Zero-key RSS headlines (`"tech news"`, `"world news"`, `"gaming news"`), CoinGecko crypto prices (`"bitcoin price"`), and Yahoo Finance stocks (`"stock NVDA"`).
- **Quick Voice Expense & Habit Logger**: `"log 250 for lunch"`, `"expense summary"`, `"mark workout done"`, `"habit summary"`.
- **Richer System Tray Quick-Menu**: Quick toggles for Spotlight Bar, Snip-and-Ask, Shield Mode, Ambient Soundscapes, Pomodoro, and Diagnostics.
- **Full [`CHANGELOG.md`](CHANGELOG.md)** and security files (`SECURITY.md`, `CODEOWNERS`, `dependabot.yml`).

## What's Included From v1.3.0
- **Spotlight Quick Command Bar (`Alt+Space`)**: Floating translucent command palette over any app — type a command, hit Enter, done.
- **NVIDIA GPU Telemetry in Resource Pill**: Live GPU load, temperature (`G51°`), and VRAM via cached `nvidia-smi`.
- **Mini "Now Playing" Overlay Pill**: Compact bottom-left track badge showing active song title & artist (auto-hides when paused).
- **"Teach Me" Voice Routine Recorder**: `"start teaching routine study"` → `"add step ..."` → `"finish teaching"`.
- **Text Snippet Vault / Expander**: Save reusable templates and paste them anywhere via `"paste snippet <name>"`.
- **Live Translator Mode**: `"translate <phrase> to <language>"` (copies translation automatically).
- **Voice Git & GitHub Assistant**: `"git status"`, `"summarize my changes"`, `"check github"`.
- **Encrypted Backup & Restore**: Stdlib PBKDF2-HMAC-SHA256 + SHA-256 CTR + HMAC-SHA256 password-protected `.nbak` backup archives.
- **3-Second System Diagnostics**: Checks mic, wake model, Piper voice, Gemini/Ollama, GPU, and disk (`"run diagnostics"` / **`HUB → SYSTEM → DIAGNOSTICS`**).
- **Offline Ambient Focus Soundscapes**: Pure NumPy synthesized `arc_hum`, `rain`, `brown_noise`, and `deep_space` (`"play rain"`, `"stop ambience"`).
- **Gaming / Focus Shield Mode**: One-command HUD + distraction-silencing toggle with clean state restore (`"gaming shield"`, `"focus shield"`, `"shield off"`).
- **Evening Recap & Headless CI Smoke Tests**: `"evening recap"` + automated `tests/test_smoke.py` running on every GitHub PR.

## What's Included From v1.2.0
- **Faster Adaptive Screen Recognition**: Switched from `ImageGrab` + `1920px LANCZOS q=92` to native Win32 `BitBlt` capture + `BILINEAR` adaptive JPEG (`1024px q=76`, auto-bumping to `1440px q=82` for small text/errors/items) + warm TLS Gemini session pooling + 2.5s frame cache + active window title context + direct local Ollama fallback (~4–6x smaller upload, significantly faster replies).
- **One-Click "Install Update & Restart"**: Launches downloaded installer safely behind voice confirmation (`"install update"` / **`HUB → SYSTEM → INSTALL UPDATE`**).
- **Offline Windows OCR Screen Memory**: Local Windows `OcrEngine` text indexing in SQLite (`"ocr screen"` / `"find where I saw <error>"`), still skipping private browsing & password vaults.
- **Wake-on-LAN & Home Assistant Smart Home**: UDP magic packets (`"wake up gaming pc"`) + optional Home Assistant REST API (`"turn on desk lamp"`, `"list lights"`).
- **Repo Polish**: MIT [`LICENSE`](LICENSE), [`CONTRIBUTING.md`](CONTRIBUTING.md), and [`examples/hello_plugin.py`](examples/hello_plugin.py).

## What's Included From v1.1.0
- **True Non-Intrusive Floating Corner Overlays**: Replaced the full-screen window with independent tiny pill windows using native Win32 flags (`WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT`) — zero Alt-Tab entries, never steals focus, 100% click-through outside `■ STOP`.
- **Auto-Fading Subtitle Pill**: Compact bottom-center click-through transcript pill when N.O.V.A. hears you or responds.
- **Persistent Digital Timers, Pomodoro Focus Mode & Stopwatch**:
  - When setting a timer, N.O.V.A. asks aloud *"Show as a small digital overlay?"* (`Yes`/`No` by voice or click).
  - Active timers, `25/5` focus cycles, and stopwatch persist across restarts and restore their draggable digital overlay automatically.
- **Offline Speaker Verification (Voice Lock)**: Pure NumPy spectral voiceprint (`"enroll my voice"`, `"enable voice lock"`) keeps videos/friends from triggering `"Nova"`.
- **Clipboard History & AI Actions**: Zero-CPU rolling clipboard history, quick paste (`"paste copy 2"`), and AI actions (`summarize`, `fix grammar`, `translate`, `explain`, `bullets`).
- **Undo Last Action (`"undo that"`)**: LIFO rollback for volume, mute, brightness, file create/move/rename, and Downloads batch sorting.
- **Game/App Auto-Triggers**: Automatically runs commands when chosen processes launch or close.
- **Live Toast Notification Reader**: Opt-in Windows notification reader with mute/snooze (`"mute notifications for 2 hours"`).
- **Smart Downloads Organizer & Temp Cleanup**: Sorts Downloads into clean categories (100% undoable) and previews/cleans old `%TEMP%` files with voice confirmation.
- **Two-Way Email & Calendar**: Local + Gmail Drafts, voice-confirmed Gmail SMTP sending, and local calendar events exported as `.ics`.
- **Browser Tab Control**: `"reopen closed tab"`, `"list tabs"`, `"find github tab"`, and `"summarize this page"`.
- **Now Playing & Audio Auto-Ducking**: Windows SMTC track detection + optional background volume ducking while N.O.V.A. speaks.
- **PIN-Protected Local Wi-Fi Phone Remote**: Opt-in local LAN web UI with quick controls and live CPU/RAM/timer status.
- **Meeting Recorder + Auto-Summary**: Offline Whisper recording & transcription indexed into your Second Brain with bullet summary.
- **Private Local Screen-Time & Window Memory**: 100% local SQLite app usage tracking (`"screen time today"`) + opt-in privacy-filtered window title search.
- **Drop-In Plugin System**: Place custom `.py` files in `%LOCALAPPDATA%\Jarvis\plugins\` to add new tools without editing core code.
- **Upgraded Command Center HUB**: Dedicated tabs for Routines, Automations, Timers & Focus, Triggers, Clipboard, Notes & Memory, Shortcuts, and System/Plugins.
- **GitHub Auto-Updater**: Checks `ganeshprajwaln/NOVA-AI-Assistant` Releases for updates.

## Core Capabilities
- **3-Column Sci-Fi Command Deck**: Glowing Arc Reactor / TRON core with 56-bar audio waveform halo, live `CPU`/`MEM`/`DSK`/`VOL`/`PWR` telemetry, **`LIVE`** barge-in mode, **`HUB`**, **`OVERLAY`**, **`MINI ORB`**, and **`■ STOP`**.
- **Voice & Wake Word**: Offline Vosk `"Nova"` wake word, hold-to-talk **`Right Alt`**, **`Ctrl+Space`** hotkey, Piper neural voice (`en_GB-alan-medium`) + SAPI5 fallback, `faster-whisper` (`small.en`) STT.
- **Hybrid AI Brain**: Google Gemini (`gemini-3.5-flash-lite`) with automatic local **Ollama (`qwen2.5:7b`)** failover.
- **Vision & UI Automation**: `inspect_screen`, `click_ui_element` (UIA + Gemini Vision fallback), `open_windows_setting`, self-correcting `run_ui_task`, Discord channel/voice navigator, opt-in `watch_screen`.
- **Personal Second Brain**: Local SQLite FTS5 search index over your notes, memories, meeting notes, and indexed project folders.

## Run From Source
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m jarvis
```
Or launch console-free with `run_nova.bat` / `launch_nova.pyw`.

## Build Standalone Windows Installer
```powershell
.\.venv\Scripts\python.exe make_icon.py
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean nova.spec
# Then compile installer\nova_setup.iss with Inno Setup 6
```
Produces a clean, key-free `installer\output\NOVA_Setup_v1.4.exe`.

## License & Contributing
Released under the [MIT License](LICENSE). See [CONTRIBUTING.md](CONTRIBUTING.md) and [`examples/hello_plugin.py`](examples/hello_plugin.py) to add your own tools.
