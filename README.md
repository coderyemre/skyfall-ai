# Skydive AI v1.1.0 — Masaüstü Kontrol Asistanı (Gemini Live, Yerli/Türkçe Hibrit & Yerel Modeller)

**Skydive AI**, bilgisayarınızı **canlı sesinizle veya yazarak** gerçek zamanlı kontrol etmenizi sağlayan; **Google Gemini Multimodal Live API**, **Yerli ve Türkçe Modeller (TÜBİTAK BİLGEM BİLGE-9B, YTÜ COSMOS, VNGRS Kumru-2B, Trendyol LLM, WiroAI, Turkcell, SSB EVREN)** ve **Yerel Görsel Yapay Zeka Modelleri (Ollama / LM Studio / vLLM — Qwen3-VL, Qwen2.5-VL, UI-TARS, Gemma 3)** ile çalışan Windows 10/11 masaüstü ajanıdır.

---

## v1.1.0 Yenilikleri — Yerli, Yerel ve Türkçe Model Ekosistemi

- **🇹🇷 Yerli Hibrit Kip (`turkish_hybrid`):** Çoğu yerli ve Türkçe model metin/akıl yürütme odaklıdır. Hibrit kipte güçlü bir **Yerli/Türkçe Planlayıcı LLM** (ör. `BİLGE-9B`, `Turkish-Gemma-9b-T1`, `Kumru-2B`, `Trendyol-LLM-8B-T1` veya **SSB EVREN** API'si) görevi Türkçe planlar; ekranda tıklama gerektiğinde yerel görsel modele (`Qwen3-VL`, `Qwen2.5-VL`, `UI-TARS`) koordinat buldurarak masaüstünü hassasça yönetir.
- **🏛 Doğrulanmış Yerli & Yerel Model Kataloğu + Tek Tıkla Ollama İndirme:** Ayarlar → **🇹🇷 Yerli & Türkçe** sekmesinden VRAM gereksinimlerini görüp modelleri tek tıkla planlayıcıya atayabilir, indirme komutunu kopyalayabilir veya **`⬇ Ollama ile İndir`** ile ilerleme çubuğu eşliğinde doğrudan bilgisayarınıza kurabilirsiniz.
- **🇹🇷 SSB EVREN Milli AI API Desteği:** `https://evren-llmapi.ssyz.org.tr/v1` ön ayarı ve güvenli API anahtarı alanları ile e-Devlet/EVREN çıkarım anahtarınızı doğrudan bağlayabilirsiniz (`vLLM`, `LM Studio`, `Ollama`, `llama.cpp` ön ayarlarıyla birlikte).
- **⚡ Sıfır Gecikmeli Türkçe Hızlı Komut Yönlendirici (<5ms):** *"yeni sekme aç"*, *"dosya gezginini aç"*, *"ayarları aç"*, *"kopyala"*, *"yapıştır"*, *"aşağı kaydır"*, *"ekranı kilitle"* gibi tekil komutlar modele gitmeden anında çalışır (`İ`/`I` Türkçe büyük-küçük harf uyumlu; çok adımlı cümleleri modele bırakır).
- **🧠 `<think>` / `<düşünce>` & Türkçe JSON Ayrıştırıcı:** Düşünme bloklu modellerin (`Turkish-Gemma-9b-T1`, `Trendyol-LLM-8B-T1`, `Qwen3-VL`) çıktıları güvenle temizlenir; Türkçe JSON anahtarları/eylem adları ve `Qwen3-VL` `computer_use` araç çağrıları otomatik çözümlenir. Görüntüsüz bir model `Yerel Model` kipinde seçilirse HTTP 400/422 sonrası otomatik metin/klavye kipine geçer.
- **🎙 Gelişmiş Türkçe Ses (STT & TTS):**
  - **STT:** Türkçe optimize `ogulcanakca/faster-whisper-small-tr`, `altintasutku/whisper-large-v3-turkish-ct2-int8` ön ayarları, Türkçe komut ipucu (*initial prompt*) ve sessizlik halüsinasyon filtresi.
  - **TTS:** Doğal **`Edge Neural Türkçe`** (`Emel`/`Ahmet` — kesilebilir Windows MCI oynatma ve çevrimdışı otomatik geri dönüş), tek tıkla **`Türkçe Piper ONNX`** indirici (`Cem High` / `DFKI Medium`) ve **Windows SAPI5 (`pyttsx3`)**.
- **🔄 Tek Tıkla Windows Güncelleyici (`update_windows.bat`):** GitHub üzerinden yeni sürümleri otomatik çeker ve paketleri günceller.

---

## Öne Çıkan Özellikler

- **⚡ Gemini Multimodal Live API:** Mikrofonunuzu ve ekran değişimlerini canlı akış olarak izler; konuşurken aksiyon almaya başlayabilir ve araya girip (*barge-in*) yönlendirebilirsiniz.
- **🎯 Windows Tıklama-Geçirgen (Click-Through) Çizim Katmanı:** `WS_EX_TRANSPARENT | WS_EX_LAYERED` ve Per-Monitor DPI V2 ile tıklamalarınızı engellemeden halkalar, oklar ve vurgu kutuları çizer.
- **🛡 Güvenlik ve İnsan Devralma (Human-in-the-Loop):** Fiziksel farenizi oynattığınızda kontrol anında size geçer; **`Esc × 2`** her şeyi anında durdurur; kritik işlemlerde HUD üzerinde **`[✓ Onayla] / [✕ İptal Et]`** ister.

---

## Windows 10 / 11 Kurulum & Güncelleme

### Yeni Kurulum
1. GitHub'dan indirin veya klonlayın:
   ```powershell
   git clone https://github.com/coderyemre/skydive-ai.git
   cd skydive-ai
   ```
2. **`install_windows.bat`** dosyasına çift tıklayın (sanal ortamı ve `PySide6`, `google-genai`, `edge-tts`, `faster-whisper` dahil tüm paketleri kurar).
3. **`run_skydive.bat`** dosyasına çift tıklayarak başlatın (`run_skydive.bat --debug` ile ayrıntılı günlük, `--silent` ile konsolsuz açılış).

### Mevcut Kurulumu Güncelleme (v1.0.0 → v1.1.0)
- GitHub üzerinden klonladıysanız **`update_windows.bat`** dosyasına çift tıklamanız yeterlidir (`git pull --ff-only origin main` + bağımlılık güncellemesi yapar).
- ZIP ile kullanıyorsanız GitHub **Releases** sayfasındaki `skydive-windows-v1.1.0.zip` arşivini klasörün üzerine çıkartıp `install_windows.bat` çalıştırabilirsiniz.

---

## Yerli / Yerel Modeller Rehberi

| Model / Platform | Tür | Min. VRAM | Önerilen Kullanım |
| :--- | :--- | :--- | :--- |
| **TÜBİTAK BİLGEM — BİLGE-9B Talimat** | Yerli LLM (GGUF) | ~6.0 GB | Yerli Hibrit Planlayıcı |
| **YTÜ COSMOS — Turkish-Gemma-9b-T1** | Yerli Akıl Yürütme | ~5.8 GB | Yerli Hibrit Planlayıcı |
| **VNGRS — Kumru-2B** | Yerli Hafif LLM | ~1.5 GB | Düşük donanım Türkçe asistan |
| **Trendyol-LLM-8B-T1 / Asure-12B** | Yerli LLM | ~5.2–7.5 GB | Yerli Hibrit Planlayıcı |
| **Trendyol-Vision-Flash** | Yerli VLM (vLLM/LM Studio) | ~6.0 GB | Görsel analiz |
| **SSB EVREN (`evren-llmapi.ssyz.org.tr/v1`)** | Milli AI API (Türkiye) | Bulut (TR) | Planlayıcı / API |
| **Qwen3-VL 8B / 4B & Qwen2.5-VL 7B** | Yerel VLM (Ollama) | ~3.2–6.0 GB | Ekran okuma & tıklama (VLM) |
| **UI-TARS 7B** | Yerel GUI VLM | ~5.5 GB | Masaüstü öğe konumlandırma |

---

## Kısayollar ve Kontroller

| Kısayol / Hareket | İşlev |
| :--- | :--- |
| **`Ctrl + Shift + Space`** | Skydive yüzen kontrol barını her yerden göster / gizle |
| **`Esc` + `Esc` (< 0.8 sn)** | **Acil Durdur (Kill-Switch)** — Tüm fare/klavye ve ses işlemlerini anında keser |
| **Fiziksel Fare Hareketi** | Kontrolü anında size devreder; fareyi bıraktıktan 2.5 sn sonra devam eder |
| **Çalışırken Yazmak / Konuşmak** | Devam eden görevi durdurmadan anlık olarak yönlendirir (*Steer*) |

---

## Proje Mimarisi

```text
skydive/
├── main.py                         # Windows Per-Monitor V2 DPI başlatıcı ve giriş noktası
├── install_windows.bat             # Tek tıkla Windows kurulum betiği (ASCII/CRLF)
├── update_windows.bat              # Tek tıkla GitHub güncelleyici (ASCII/CRLF)
├── run_skydive.bat                 # Başlatıcı (--debug / --silent)
└── skydive/
    ├── config.py                   # ~/.skydive/config.json ve .env yapılandırma yöneticisi
    ├── models/actions.py           # 0-1000 / piksel koordinat çözücü, aksiyon ve risk modelleri
    ├── platform/win32_utils.py     # Win32 DPI V2, click-through overlay ve aktif pencere başlığı
    ├── vision/screen_capture.py    # Thread-safe mss ekran yakalama ve frame-diff
    ├── control/
    │   ├── input_controller.py     # Yumuşak imleç ve Türkçe Unicode klavye/pano girişi
    │   ├── safety_monitor.py       # Fare devralma algılayıcı ve global çift Esc kancası
    │   └── turkish_commands.py     # Sıfır gecikmeli Türkçe hızlı komut yönlendiricisi
    ├── audio/
    │   ├── audio_io.py             # Tam çift yönlü 16kHz / 24kHz PCM akışı
    │   └── local_voice.py          # Faster-Whisper TR + halüsinasyon filtresi, Edge/Piper/SAPI5 TTS
    ├── providers/
    │   ├── model_catalog.py        # Doğrulanmış Yerli, Türkçe, VLM ve Türkçe ses kataloğu
    │   ├── gemini_live.py          # Gemini Multimodal Live API çift yönlü akış
    │   ├── gemini_vision.py        # Hızlı Gemini Vision bilgisayar kullanım döngüsü
    │   ├── local_vlm.py            # Yerel VLM + Ollama akışlı indirme + metin fallback
    │   ├── turkish_hybrid.py       # Yerli/Türkçe Planlayıcı LLM + Yerel VLM konumlandırıcı
    │   └── action_parser.py        # <think> temizleyici, Türkçe JSON, Qwen3-VL computer_use & DSL
    ├── core/orchestrator.py        # Asenkron olay döngüsü ve PySide6 sinyal orkestratörü
    └── ui/
        ├── hud_window.py           # Yüzen cam efektli Skydive HUD barı ve sistem tepsisi
        ├── annotation_overlay.py   # Tıklama-geçirgen şeffaf çizim/vurgu katmanı
        ├── waveform_widget.py      # Canlı ses genliği ve ajan durumu dalga animasyonu
        └── settings_dialog.py      # 5 sekmeli ayarlar, model kataloğu ve indiriciler
```
