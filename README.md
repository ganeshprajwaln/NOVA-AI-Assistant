# N.O.V.A. MK-VII — Sci-Fi Desktop AI Assistant

A **TRON / Iron Man-styled Windows desktop AI assistant** combining a **3-column holographic command deck**, **minimal click-through overlay**, **custom `"Nova"` wake word**, **British neural offline voice (Piper TTS)**, **Whisper `small.en` STT**, **voice confirmations**, **74 PC control tools**, and **hybrid Gemini API + local Ollama (`qwen2.5:7b`) failover**.

> **Zero secrets included:** On first launch, a clean Setup Wizard asks each user to paste their **own** free [Gemini API key](https://aistudio.google.com/apikey) (or choose 100% offline **Ollama**). All keys, notes, memories, routines, and logs stay strictly in `%LOCALAPPDATA%\Jarvis\`.

## Key Features
- **3-Column Sci-Fi Command Deck**: Centerpiece glowing Arc Reactor / TRON core with 56-bar audio waveform halo, live `CPU`/`MEM`/`DSK`/`VOL`/`PWR` telemetry, quick protocol buttons, neural transcript log, **`LIVE`** barge-in mode, **`HUB`** Command Center, **`OVERLAY`**, **`MINI ORB`**, and **`■ STOP`**.
- **Minimal Click-Through Overlay**: Top-left `N.O.V.A.` pill, top-right device resource monitor with glowing mini-bars, and an active top-center `■ STOP` pill—leaves the center of your screen completely clear.
- **Voice & Wake Word**:
  - Offline custom wake word (**`"Nova"`** / **`"Hey Nova"`**) via Vosk grammar mode with confidence & energy gating.
  - Hold-to-talk **`Right Alt`** (instant send on release), global hotkey **`Ctrl+Space`**, and **`LIVE`** full-duplex mode with mid-sentence barge-in.
  - Offline neural voice (**Piper TTS**, British male `en_GB-alan-medium`) + Windows SAPI5 fallback + futuristic harmonic chimes.
  - Offline **`faster-whisper` (`small.en`)** with pre-roll buffer and auto-gain.
- **Hybrid AI Brain**:
  - **Cloud**: Google Gemini (`gemini-3.5-flash-lite` default, HTTP keep-alive, auto 404 model fallback).
  - **Offline Failover**: Local **Ollama (`qwen2.5:7b`)** automatically takes over if offline or rate-limited.
- **74 PC Control & Automation Tools**:
  - Apps & files (Start Menu index, OneDrive-aware Windows known folders, zip/unzip/move/copy/delete).
  - System controls (Core Audio master & per-app mixer, media keys, brightness, screenshots, verified Recycle Bin emptying, lock/sleep/shutdown/restart with **spoken Yes/No confirmation**).
  - Vision & UI automation (`inspect_screen`, `click_ui_element` with UI Automation + Gemini Vision fallback, `open_windows_setting`, self-correcting `run_ui_task`, Discord channel/voice navigator, opt-in `watch_screen`).
  - Productivity & Jarvis extras (`timers`, `reminders`, `notes`, `routines`, scheduled `automations`, `deep-link shortcuts`, `weather`, `morning briefing`, `math`, `Wikipedia quick answer`, `PDF/doc Q&A`, optional read-only `Gmail` & `Calendar .ics`).
  - **Personal Second Brain**: Local SQLite FTS5 search index over your notes, memories, and indexed project folders.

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
Produces a clean, key-free `installer\output\NOVA_Setup_v1.0.exe`.
