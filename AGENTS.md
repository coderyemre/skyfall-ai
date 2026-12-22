# AGENTS.md — Skydive AI (Windows Desktop Control Agent)

Bu proje, bilgisayarınızı gerçek zamanlı ses ve görüntü ile kontrol eden **Skydive AI** masaüstü asistanıdır (Windows 10/11 öncelikli, çapraz platform uyumlu).

## Mimari Özet

- **Giriş Noktası:** `main.py` — `QApplication` oluşturulmadan önce `skydive/platform/win32_utils.py` içindeki `enable_windows_dpi_awareness()` çağrılarak Windows 10/11 Per-Monitor DPI V2 etkinleştirilir.
- **Yapılandırma:** `skydive/config.py` (`SkydiveConfig`) — Ayarları `~/.skydive/config.json` ve `.env` üzerinden okur/yazar.
- **Merkezi Orkestratör:** `skydive/core/orchestrator.py` (`SkydiveOrchestrator`) — Arka planda ayrı bir `asyncio` olay döngüsü çalıştırır ve PySide6 arayüzüyle thread-safe `Signal` bağlantıları üzerinden haberleşir.
- **AI Sağlayıcıları (`skydive/providers/`):**
  - `gemini_live.py` (`GeminiLiveProvider`): `google-genai` SDK (`client.aio.live.connect`) ile 16 kHz PCM mikrofon girişi, algısal kare farkı (frame-diff) kontrollü JPEG ekran akışı, 24 kHz PCM ses çıkışı, araya girme (*barge-in*) ve gerçek zamanlı araç çağrıları.
  - `gemini_vision.py` (`GeminiVisionProvider`): Hızlı ekran görüntüsü + araç çağrısı döngüsü ve çalışma sırasında canlı yönlendirme (*mid-task steering*).
  - `local_vlm.py` (`LocalVLMProvider`) & `action_parser.py`: Ollama (`http://localhost:11434/v1`) ve LM Studio (`http://localhost:1234/v1`) desteği; JSON, OpenAI `tool_calls` ve UI-TARS / Qwen-VL DSL (`Action: click(start_box=...)`) çıktılarını ve koordinat uzaylarını (`0..1000`, `0..1`, piksel) otomatik ayrıştırır.
- **Çevrimdışı Ses (`skydive/audio/`):**
  - `audio_io.py` (`RealtimeAudioIO`): `sounddevice` ile tam çift yönlü 16 kHz giriş / 24 kHz çıkış akışı.
  - `local_voice.py` (`OfflineVoiceEngine`, `LocalTTSSpeaker`): Enerji tabanlı VAD + `faster-whisper` çevrimdışı Türkçe STT ve Windows SAPI5 (`pyttsx3`) / Piper yerel TTS.
- **Güvenlik ve Kontrol (`skydive/control/`):**
  - `safety_monitor.py` (`SafetyMonitor`): Fiziksel fare hareketini algılayarak kontrolü kullanıcıya devreder (*Human Takeover*) ve fare bırakıldığında otomatik devam eder; global `Esc × 2` (< 800 ms) acil durdurma ve `Ctrl+Shift+Space` HUD kısayolunu dinler.
  - `input_controller.py` (`InputController`): Yumuşak `cubic ease-out` fare hareketi ve pano korumalı Türkçe Unicode metin girişi.
- **Arayüz (`skydive/ui/`):**
  - `hud_window.py` (`SkydiveHUD`): Yüzen cam efektli kontrol barı, onay bandı, canlı akış çekmecesi ve `QSystemTrayIcon`.
  - `annotation_overlay.py` (`AnnotationOverlay`): Windows `WS_EX_LAYERED | WS_EX_TRANSPARENT` tıklama-geçirgen tam ekran çizim katmanı.
  - `settings_dialog.py` (`SettingsDialog`): 4 sekmeli ayarlar penceresi ve yerel model tarayıcı.

## Yerel Geliştirme Komutları (Windows PowerShell)

```powershell
# Sanal ortam oluşturma ve bağımlılık kurulumu
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Uygulamayı çalıştırma (fiziksel tıklama olmadan test için --dry-run eklenebilir)
.\.venv\Scripts\python.exe main.py --debug

# Testleri çalıştırma
.\.venv\Scripts\python.exe -m pytest -v
```
