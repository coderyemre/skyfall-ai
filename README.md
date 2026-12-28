<p align="center">
  <img src="assets/skyfall.png" width="112" alt="Skyfall AI Logo" />
</p>

<h1 align="center">Skyfall AI</h1>

<p align="center">
  <strong>Real-time Voice & Vision Desktop Control Agent for Windows 10/11</strong><br />
  Powered by <b>Gemini 4 Live</b>, <b>Gemini 3.5 Flash-Lite Vision</b>, <b>Turkish Hybrid (LLM + VLM)</b>, and <b>Local Models (Ollama / LM Studio / vLLM / SSB EVREN)</b>
</p>

<p align="center">
  🇬🇧 <b>English</b> &nbsp;|&nbsp; 🇹🇷 <a href="README.tr.md">Türkçe</a>
</p>

---

> [!WARNING]
> **Work in Progress / Early Beta:** Skyfall AI is **not yet finished** and is under active development. Features may be **incomplete**, and you may encounter **bugs, rough edges, or unexpected behavior** (especially across different Windows setups, displays, audio devices, games, and model providers). Use with caution and keep an eye on the agent's actions. Bug reports, feedback, and pull requests are welcome!

## Overview

**Skyfall AI** is an open-source, glassmorphic floating desktop assistant that sees your screen in real time, listens to your voice, talks back naturally, and controls your mouse & keyboard with human-in-the-loop safety.

Whether you want hands-free desktop automation, a **non-intrusive live screen companion**, **RPM-safe multi-step planning**, **game-compatible hardware input**, or **100% local offline models**, Skyfall AI brings all five modes together in a single lightweight bar.

---

## Key Features

- **⚡ Gemini 4 Live (Full-Duplex Voice + Live Screen Control)**
  - Streams microphone audio (16 kHz PCM) and live screen changes over WebSockets with instant *barge-in* interruption.
  - **🔥 Max Performance Mode:** High-resolution (`1600p` / JPEG 84) responsive streaming, `MEDIA_RESOLUTION_HIGH`, `ProactivityConfig(proactive_video=True)`, automatic `SessionResumption`, and audio-priority throttling while speaking.
- **💬 Live Chat (Observer-Only Mode)**
  - Uses Gemini 4 Live **without any mouse/keyboard tools** so it strictly watches your screen and talks, explains, reviews code, or guides you verbally — zero accidental clicks.
- **👁 Gemini Vision (`gemini-3.5-flash-lite`) + 🚀 Request Saver Mode**
  - Designed for strict API quotas (e.g., 15 RPM): plans end-to-end content/data in the very first call (`execute_action_batch`) and chains 2–8 predictable actions per request.
  - Built-in sliding-window RPM rate limiter with automatic `429` cooldown recovery.
- **🇹🇷 Domestic / Turkish Hybrid & Local VLMs**
  - Supports **Ollama**, **LM Studio**, **vLLM**, **llama.cpp**, and **SSB EVREN**.
  - Verified model catalog (`BİLGE-9B`, `Turkish-Gemma-9b-T1`, `Kumru-2B`, `Trendyol-LLM-8B-T1`, `Qwen3-VL`, `Qwen2.5-VL`, `UI-TARS`, `Gemma 3`), one-click Ollama model pulling, `<think>` stripping, and Turkish JSON key normalization.
  - Zero-latency **Turkish Fast Command Router** for instant desktop shortcuts.
- **🎮 Game-Ready Hardware Input (`SendInput` + `ScanCode`)**
  - Uses Win32 `SendInput` with hardware keyboard **ScanCodes** (`MapVirtualKeyW`), realistic **85 ms press-and-hold** timings (plus optional `hold_seconds` for movement keys), and `MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK` cursor sync so single-player games register input reliably.
  - Automatically restores foreground focus from the HUD bar back to the game/app underneath before sending keyboard commands.
- **🛡 Self-Click Immunity, Overlay & Safety**
  - **Invisible to AI capture (`WDA_EXCLUDEFROMCAPTURE`):** You always see the Skyfall bar, while screenshots sent to the model show only the apps behind it.
  - **Transient Click-Through:** During automated clicks, `WS_EX_TRANSPARENT` briefly turns on so clicks pass straight through the Skyfall bar to tabs/menus underneath.
  - **Human Takeover:** Moving your physical mouse immediately pauses Skyfall; releasing it auto-resumes after 2.5 s.
  - **Double `Esc` Kill-Switch (`Esc × 2`):** Instant global emergency stop.
  - **Critical Action Guardrail:** Inline `[✓ Approve]` / `[✕ Cancel]` confirmation banner for delete/payment/destructive actions.
- **🔊 Smooth Jitter-Buffered Audio & Echo Protection**
  - O(1) `deque` audio buffer with ~140 ms jitter pre-buffer and subtle 3 ms fade-in/out to prevent clicks and dropouts.
  - Adaptive **Echo Protection** prevents speaker-to-mic self-interruption when not wearing headphones.
  - **Turkish & Offline Voice:** `Faster-Whisper` STT with hallucination filter, **Edge Neural TTS**, **Piper ONNX TTS** (auto-downloader), and Windows SAPI5 (`pyttsx3`).
- **🌍 Bilingual Interface (`TR` / `EN`)**
  - Switch the HUD, tray menu, dialogs, and AI response language live between **🇹🇷 Türkçe** and **🇬🇧 English** from **⚙ Settings**.

---

## Quick Start (Windows 10 / 11)

1. Install **Python 3.10 – 3.13** (Python 3.12 recommended) with **"Add python.exe to PATH"** checked.
2. Double-click **`install_windows.bat`** (creates `.venv`, installs dependencies, generates `.env`, and creates a logo-bearing **`Skyfall AI`** shortcut).
3. Launch using **`Skyfall AI.lnk`** (starts with the console minimized) or **`run_skyfall.bat`**.
   - Debug console mode: `run_skyfall.bat --debug`
   - Dry-run (no real mouse/keyboard input): `.venv\Scripts\python.exe main.py --dry-run`

### Manual Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

---

## Shortcuts

| Shortcut / Action | Description |
| :--- | :--- |
| **`Ctrl + Shift + Space`** | Show / hide the floating Skyfall bar anywhere |
| **`Esc` + `Esc` (< 0.8 s)** | **Emergency Stop** — immediately halts all input & audio |
| **Move Physical Mouse** | Instant **Human Takeover**; auto-resumes 2.5 s after stopping |
| **Type / Speak While Acting** | Live mid-task steering without restarting the task |

---

## Project Structure

```text
skyfall-ai/
├── main.py                         # DPI V2, console auto-minimize, AppUserModelID, launcher
├── install_windows.bat             # One-click Windows installer + shortcut generator
├── run_skyfall.bat                 # Launcher script
├── update_windows.bat              # GitHub fast updater
├── assets/                         # Multi-resolution Skyfall logo (skyfall.ico / skyfall.png)
├── skyfall/
│   ├── config.py                   # Persistent config (~/.skyfall/config.json & .env)
│   ├── core/orchestrator.py        # Asyncio ↔ PySide6 signal orchestrator
│   ├── platform/win32_utils.py     # Win32 SendInput ScanCode, capture exclusion, click-through
│   ├── control/                    # InputController, SafetyMonitor, TurkishFastRouter
│   ├── audio/                      # Jitter-buffered echo-gated RealtimeAudioIO & OfflineVoiceEngine
│   ├── providers/                  # Gemini Live/Chat, Vision, Request Saver, Turkish Hybrid, Local VLM
│   ├── vision/screen_capture.py    # Thread-safe mss capture with perceptual frame diffing
│   └── ui/                         # HUD, i18n (TR/EN), SettingsDialog, AnnotationOverlay, Theme
└── tests/                          # Unit & integration test suites
```

---

## License

Released under the [MIT License](LICENSE).

> **Note:** Use responsibly. Skyfall AI is intended for personal productivity, accessibility, and single-player / offline workflows. Do not use it to bypass anti-cheat systems or CAPTCHAs.
