# Skydive AI — Masaüstü Kontrol Asistanı (Gemini Live & Yerel Model Sürümü)

**Skydive AI**, bilgisayarınızı **canlı sesinizle veya yazarak** gerçek zamanlı kontrol etmenizi sağlayan, **Google Gemini Multimodal Live API**, **Gemini Vision** ve **Yerel Görsel Yapay Zeka Modelleri (Ollama / LM Studio — Qwen-VL, UI-TARS, Gemma 3)** ile çalışan açık mimarili bir Windows 10/11 masaüstü ajanıdır.

---

## Öne Çıkan Özellikler

- **⚡ Gemini Multimodal Live API (Gerçek Zamanlı Ses + Canlı Ekran Akışı)**
  - Klasik yavaş ekran görüntüsü döngüleri yerine ekranınızdaki değişimleri canlı akış olarak izler ve mikrofonunuzu gerçek zamanlı dinler.
  - Konuşurken sözünüzü bitirmeden aksiyon almaya başlayabilir; fikrinizi değiştirdiğinizde konuşmaya devam ederek veya yazarak anında yönlendirebilirsiniz (*Mid-Action Interrupt & Steer*).
- **🖥 Yerel Görsel Model Desteği (Ollama & LM Studio)**
  - İnternetsiz veya kendi ekran kartınızda çalışmak için **Ollama** (`http://localhost:11434/v1`) ve **LM Studio** (`http://localhost:1234/v1`) ile tam uyumludur.
  - `Qwen2.5-VL` / `Qwen3-VL`, `ByteDance UI-TARS`, `Gemma 3`, `Llama 3.2 Vision` modellerinin hem JSON hem de UI-TARS koordinat çıktıları otomatik çözümlenir.
  - Ayarlar menüsündeki **"🔍 Modelleri Tara"** butonu bilgisayarınızda yüklü yerel modelleri tek tıkla bulur.
- **🎙 Tamamen Çevrimdışı Ses Desteği (Faster-Whisper STT + Yerel TTS)**
  - Yerel model veya Gemini Vision modundayken mikrofonu açtığınızda yerleşik VAD (Ses Etkinliği Algılama) ve **Faster-Whisper** ile konuşmalarınız tamamen çevrimdışı Türkçe metne çevrilir; yanıtlar **Windows SAPI5 (`pyttsx3`)** veya **Piper Neural TTS** ile seslendirilir.
- **🎯 Windows Tıklama-Geçirgen (Click-Through) Ekran Çizim Katmanı**
  - Tam ekran şeffaf `WS_EX_TRANSPARENT | WS_EX_LAYERED` katmanı sayesinde Skydive nereye tıkladığını, nereyi sürüklediğini veya size hangi butonu gösterdiğini ekran üzerinde parlayan halkalar, vurgu kutuları ve oklarla çizer; tıklamalarınızı asla engellemez.
  - **Windows 10/11 Per-Monitor DPI V2** desteği sayesinde `%125`, `%150`, `%200` ölçekli dizüstü ve 4K ekranlarda piksel kayması yaşanmaz.
- **🛡 Güvenlik ve İnsan Devralma (Human-in-the-Loop)**
  - **Fareyi Oynat = Kontrolü Devral:** Skydive çalışırken fiziksel farenizi hareket ettirdiğiniz anda otomatik duraklar (*"🤚 Kontrol Sizde"*); fareyi bıraktığınızda kaldığı yerden yeni ekran durumuna göre devam eder.
  - **Çift `Esc` Acil Durdurma (`Esc × 2`):** Herhangi bir uygulamadayken saniye içinde iki kez `Esc` tuşuna basarak tüm aksiyonları ve sesi anında durdurabilirsiniz.
  - **Kritik İşlem Onayı:** Silme, ödeme, biçimlendirme gibi kritik adımlarda yüzen HUD barı üzerinde **`[✓ Onayla]` / `[✕ İptal Et]`** onayı ister.

---

## Windows 10 / 11 Hızlı Kurulum

1. Bilgisayarınızda **Python 3.10 – 3.13** kurulu olduğundan emin olun ([python.org](https://www.python.org/downloads/)).
2. Proje klasöründeki **`install_windows.bat`** dosyasına çift tıklayın. (Sanal ortamı oluşturur ve `PySide6`, `google-genai`, `faster-whisper`, `mss` dahil tüm paketleri otomatik kurar.)
3. Başlatmak için **`run_skydive.bat`** dosyasına çift tıklayın! (Hata ayıklama konsoluyla açmak isterseniz `run_skydive.bat --debug` komutunu kullanabilirsiniz.)

### Manuel Kurulum (Terminal / PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

## Mod Yapılandırması

### 1. Gemini Live & Gemini Vision Modu
1. [Google AI Studio](https://aistudio.google.com/apikey) üzerinden bir API anahtarı alın.
2. Yüzen Skydive barındaki **⚙ (Ayarlar)** butonuna tıklayıp **Gemini API Anahtarı** alanına yapıştırın (veya `.env` dosyasına `GEMINI_API_KEY=...` olarak ekleyin).
3. Bar üzerinden **`⚡ Gemini Live`** modunu seçip **`🎙 Ses`** butonuna basarak doğrudan konuşmaya başlayın!

### 2. Yerel Model Modu (Ollama veya LM Studio)
1. [Ollama](https://ollama.com/) kurun ve görsel yetenekli bir model indirin:
   ```powershell
   ollama pull qwen2.5vl:7b
   # veya Gemma 3 / UI-TARS:
   ollama pull gemma3:12b
   ```
2. Skydive **⚙ Ayarlar → 🖥 Yerel Model** sekmesine gelip **`🔍 Modelleri Tara`** butonuna tıklayın ve modelinizi seçin.
3. Yüzen bardan **`🖥 Yerel Model`** modunu seçin. İster yazarak, isterseniz **`🎙 Ses`** butonuna basarak (Faster-Whisper çevrimdışı ses tanıma ile) bilgisayarınızı tamamen yerel yapay zekayla yönetin!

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
├── install_windows.bat             # Tek tıkla Windows kurulum betiği
├── run_skydive.bat                 # Konsolsuz (pythonw) temiz masaüstü başlatıcı
└── skydive/
    ├── config.py                   # ~/.skydive/config.json ve .env yapılandırma yöneticisi
    ├── models/actions.py           # 0-1000 / piksel koordinat çözücü, aksiyon ve risk modelleri
    ├── platform/win32_utils.py     # Win32 DPI V2, WS_EX_TRANSPARENT click-through katman API'leri
    ├── vision/screen_capture.py    # Thread-safe mss ekran yakalama ve algısal kare farkı (frame diff)
    ├── control/
    │   ├── input_controller.py     # Yumuşak (cubic ease-out) imleç ve Türkçe Unicode klavye/pano girişi
    │   └── safety_monitor.py       # Fiziksel fare devralma algılayıcı ve global çift Esc kancası
    ├── audio/
    │   ├── audio_io.py             # Tam çift yönlü 16kHz mikrofon / 24kHz hoparlör PCM akışı
    │   └── local_voice.py          # Çevrimdışı VAD + Faster-Whisper STT ve yerel SAPI5/Piper TTS
    ├── providers/
    │   ├── gemini_live.py          # Gemini Multimodal Live API çift yönlü ses + ekran video akışı
    │   ├── gemini_vision.py        # Hızlı Gemini Vision bilgisayar kullanım döngüsü
    │   ├── local_vlm.py            # Ollama / LM Studio yerel VLM istemcisi ve model tarayıcı
    │   └── action_parser.py        # Evrensel JSON, OpenAI tool ve UI-TARS / Qwen-VL DSL ayrıştırıcı
    ├── core/orchestrator.py        # Asenkron olay döngüsü ile PySide6 sinyal orkestratörü
    └── ui/
        ├── hud_window.py           # Yüzen cam efektli Skydive kontrol barı ve sistem tepsisi
        ├── annotation_overlay.py   # Tam ekran şeffaf tıklama-geçirgen çizim/vurgu katmanı
        ├── waveform_widget.py      # Canlı ses genliği ve ajan durumu dalga animasyonu
        └── settings_dialog.py      # 4 sekmeli detaylı ayarlar penceresi
```
