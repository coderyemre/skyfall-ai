# AGENTS.md — Skydive AI v1.1.0 (Windows Desktop Control Agent)

Bu proje, bilgisayarınızı gerçek zamanlı ses ve görüntü ile kontrol eden **Skydive AI** masaüstü asistanıdır (Windows 10/11 öncelikli, çapraz platform uyumlu).

## Mimari Özet (v1.1.0)

- **Giriş Noktası:** `main.py` — `QApplication` oluşturulmadan önce `skydive/platform/win32_utils.py` içindeki `enable_windows_dpi_awareness()` çağrılarak Windows 10/11 Per-Monitor DPI V2 etkinleştirilir. `get_active_window_title()` yerel/hibrit modellere aktif pencere başlığını sağlar.
- **Yapılandırma:** `skydive/config.py` (`SkydiveConfig`) — Ayarları `~/.skydive/config.json` ve `.env` üzerinden okur/yazar. Yeni alanların tamamı v1.0.0 dosyalarıyla geriye dönük uyumludur.
- **Merkezi Orkestratör:** `skydive/core/orchestrator.py` (`SkydiveOrchestrator`) — Ayrı bir `asyncio` olay döngüsü çalıştırır; `GEMINI_LIVE`, `GEMINI_VISION`, `TURKISH_HYBRID`, `LOCAL_VLM` ve `TurkishFastRouter` hızlı yolunu yönetir.
- **AI Sağlayıcıları (`skydive/providers/`):**
  - `model_catalog.py`: Doğrulanmış yerli (TÜBİTAK BİLGEM `BİLGE-9B`, YTÜ COSMOS `Turkish-Gemma-9b-T1` / `Turkish-Llama-8b`, VNGRS `Kumru-2B`, `Trendyol-LLM-8B-T1` / `Asure-12B` / `Vision-Flash`, `WiroAI`, `Turkcell`), Türkçe ince-ayarlı ve yerel VLM (`Qwen3-VL`, `Qwen2.5-VL`, `UI-TARS`, `Gemma 3`), sunucu ön ayarları (Ollama, LM Studio, vLLM, llama.cpp, **SSB EVREN**) ile Türkçe Whisper/Piper/Edge ses listeleri.
  - `turkish_hybrid.py` (`TurkishHybridProvider`): Yerli/Türkçe Planlayıcı LLM + Yerel VLM görsel konumlandırıcı hibrit yürütücü.
  - `local_vlm.py` (`LocalVLMProvider`): Kimlik doğrulamalı `discover_local_models`, akışlı `pull_ollama_model`, aktif pencere başlığı, `/no_think` ve HTTP 400/422 metin-tabanlı otomatik geri dönüş.
  - `action_parser.py`: `<think>` / `<düşünce>` temizleme, Türkçe JSON anahtar ve eylem takma adları, Qwen3-VL `computer_use`, UI-TARS DSL ve `<point>` ayrıştırma.
  - `gemini_live.py` & `gemini_vision.py`: Google Gemini Live & Vision sağlayıcıları.
- **Kontrol ve Güvenlik (`skydive/control/`):**
  - `turkish_commands.py` (`TurkishFastRouter`, `tr_lower`): `İ`/`I` uyumlu sıfır gecikmeli Türkçe hızlı komut yönlendiricisi (karmaşık komutları yapay zekaya bırakır).
  - `safety_monitor.py` & `input_controller.py`: Fiziksel fare devralma, global `Esc × 2`, `Ctrl+Shift+Space`, yumuşak imleç ve Türkçe Unicode metin girişi.
- **Ses (`skydive/audio/`):**
  - `audio_io.py`: Tam çift yönlü 16 kHz / 24 kHz PCM akışı.
  - `local_voice.py`: Türkçe `initial_prompt` + `is_whisper_hallucination_tr` filtreli `OfflineVoiceEngine`, kesilebilir Windows MCI oynatmalı `Edge Neural Türkçe` (`edge-tts`), otomatik `download_piper_turkish_voice` ve SAPI5 (`pyttsx3`).
- **Arayüz (`skydive/ui/`):**
  - `hud_window.py`: Yüzen cam efektli bar (`🇹🇷 Yerli Hibrit` dahil 4 mod).
  - `settings_dialog.py`: 5 sekmeli ayarlar penceresi (Qt `Signal` ile thread-safe tarama, indirme ve ses testi).
  - `annotation_overlay.py`, `waveform_widget.py`, `theme.py`.

## Yerel Geliştirme Komutları (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# GitHub'dan hızlı güncelleme:
.\update_windows.bat

# Uygulamayı çalıştırma / testler:
.\.venv\Scripts\python.exe main.py --debug
.\.venv\Scripts\python.exe -m pytest -v
```
