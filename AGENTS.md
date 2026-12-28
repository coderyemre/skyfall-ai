# AGENTS.md — Skyfall AI v1.2.0 (Windows Desktop Control Agent)

Bu proje, bilgisayarınızı gerçek zamanlı ses ve görüntü ile kontrol eden **Skyfall AI** masaüstü asistanıdır (Windows 10/11 öncelikli, çapraz platform uyumlu).

## Mimari Özet (v1.2.0)

- **Giriş Noktası:** `main.py` — Per-Monitor DPI V2 (`enable_windows_dpi_awareness()`), `--debug` yoksa konsol otomatik simge durumuna küçültme (`SW_MINIMIZE`), `SetCurrentProcessExplicitAppUserModelID("SkyfallAI.DesktopAgent")` ve `assets/skyfall.ico` uygulama ikonu.
- **Yapılandırma:** `skyfall/config.py` (`SkyfallConfig`) — `~/.skyfall/config.json` ve `.env` üzerinden okur/yazar. `ui_language` (`tr` | `en`), `gemini-4-live`, `gemini-3.5-flash-lite`, `live_max_performance_mode`, `request_saver_mode`, `request_saver_rpm_limit`, `echo_protection_enabled` ve tüm yerli/yerel ayarları barındırır.
- **Merkezi Orkestratör:** `skyfall/core/orchestrator.py` (`SkyfallOrchestrator`) — Ayrı `asyncio` olay döngüsü; `GEMINI_LIVE`, `GEMINI_LIVE_CHAT`, `GEMINI_VISION`, `TURKISH_HYBRID`, `LOCAL_VLM` ve `TurkishFastRouter` hızlı yolunu yönetir.
- **AI Sağlayıcıları (`skyfall/providers/`):**
  - `gemini_live.py` (`GeminiLiveProvider`): Hızlı native araç çağrısı, `observer_only` (`💬 Live Sohbet`), Maksimum Performans (`1600p/JPEG 84`, `MEDIA_RESOLUTION_HIGH`, `proactive_video=True`, `SessionResumption`), thread-safe `call_soon_threadsafe` kuyruğu ve konuşurken video kısma.
  - `gemini_vision.py` & `rate_limiter.py`: `execute_action_batch` çoklu adım planlama, kayan pencereli RPM dengeleyici ve `429` kurtarma.
  - `turkish_hybrid.py`, `local_vlm.py`, `model_catalog.py`, `action_parser.py`: Yerli/Türkçe hibrit planlayıcı + yerel VLM, `<think>` temizleme, Türkçe JSON anahtar normalizasyonu, Qwen3-VL `computer_use`, UI-TARS DSL.
- **Kontrol & Win32 (`skyfall/platform/`, `skyfall/control/`):**
  - `win32_utils.py`: `SendInput` donanım `ScanCode` klavye, `MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK` fare hareketi, `win32_focus_window_below`, `WDA_EXCLUDEFROMCAPTURE`, `set_win32_click_through`, `get_active_window_title`.
  - `input_controller.py`, `safety_monitor.py`, `turkish_commands.py`.
- **Ses (`skyfall/audio/`):**
  - `audio_io.py`: `O(1)` `deque` jitter ön-tampon (~140 ms), 3 ms fade-in/out ve adaptif yankı korumalı (`filter_mic_pcm`) tam çift yönlü akış.
  - `local_voice.py`: Türkçe `initial_prompt`, halüsinasyon filtresi, Edge Neural TTS, Piper indirici ve SAPI5.
- **Arayüz (`skyfall/ui/`):**
  - `i18n.py`: Canlı **Türkçe / İngilizce** arayüz çeviri sözlüğü (`tr()`).
  - `hud_window.py`, `settings_dialog.py`, `annotation_overlay.py`, `waveform_widget.py`, `theme.py`.

## Geliştirme Komutları (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

.\update_windows.bat
.\.venv\Scripts\python.exe main.py --debug
.\.venv\Scripts\python.exe -m pytest -v
```
