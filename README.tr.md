<p align="center">
  <img src="assets/skyfall.png" width="112" alt="Skyfall AI Logo" />
</p>

<h1 align="center">Skyfall AI</h1>

<p align="center">
  <strong>Windows 10/11 için Gerçek Zamanlı Ses ve Görüntü Destekli Masaüstü Kontrol Asistanı</strong><br />
  <b>Gemini 4 Live</b>, <b>Gemini 3.5 Flash-Lite Vision</b>, <b>Yerli Hibrit (LLM + VLM)</b> ve <b>Yerel Modeller (Ollama / LM Studio / vLLM / SSB EVREN)</b>
</p>

<p align="center">
  🇹🇷 <b>Türkçe</b> &nbsp;|&nbsp; 🇬🇧 <a href="README.md">English</a>
</p>

---

> [!WARNING]
> **Geliştirme Aşamasında / Erken Beta:** Skyfall AI **henüz tam olarak bitmemiştir** ve aktif olarak geliştirilmektedir. Bazı özellikler **eksik** olabilir; farklı Windows yapılandırmaları, ekranlar, ses aygıtları, oyunlar ve model sağlayıcılarında **hatalar veya beklenmeyen davranışlar** görülebilir. Kullanırken dikkatli olun ve asistanın hareketlerini takip edin. Hata bildirimleri, geri bildirimler ve katkılar (PR) memnuniyetle karşılanır!

## Genel Bakış

**Skyfall AI**, bilgisayar ekranınızı gerçek zamanlı gören, sesinizi dinleyen, sizinle doğal şekilde konuşan ve güvenlik denetimli olarak fare ve klavyenizi kontrol eden açık kaynaklı bir masaüstü asistanıdır.

İster eller serbest masaüstü otomasyonu, ister **müdahalesiz canlı ekran sohbeti**, ister **15 RPM kota dostu toplu planlama**, ister **oyunlarla uyumlu donanım girişi**, ister **tamamen çevrimdışı yerli/yerel modeller** arayın — 5 modun tamamı tek bir şeffaf kontrol barında birleşir.

---

## Öne Çıkan Özellikler

- **⚡ Gemini 4 Live (Canlı Ses + Ekran Kontrolü)**
  - WebSocket üzerinden tam çift yönlü 16 kHz mikrofon / 24 kHz hoparlör ses ve canlı ekran akışı; konuşurken anında araya girme (*barge-in*).
  - **🔥 Live Maksimum Performans Modu:** Yüksek çözünürlüklü (`1600p` / JPEG 84) akış, `MEDIA_RESOLUTION_HIGH`, `ProactivityConfig(proactive_video=True)`, `SessionResumption` ve konuşma sırasında sese öncelik veren akış dengeleme.
- **💬 Live Sohbet (Müdahalesiz İzle & Konuş)**
  - Gemini 4 Live'ı **hiçbir fare/klavye aracı olmadan** çalıştırır; sadece ekranı izleyip konuşarak tarif eder, kod inceler veya yorum yapar.
- **👁 Gemini Vision (`gemini-3.5-flash-lite`) + 🚀 Request Tasarrufu Modu**
  - Dakikalık istek sınırlarına (ör. 15 RPM) takılmamak için ilk istekte tüm içerik/plan taslağını (`execute_action_batch`) üretir ve tek istekte 2–8 ardışık aksiyonu zincirler.
  - Kayan pencereli RPM dengeleyici ve otomatik `429` soğuma/kurtarma mekanizması içerir.
- **🇹🇷 Yerli Hibrit & Yerel VLM Ekosistemi**
  - **Ollama**, **LM Studio**, **vLLM**, **llama.cpp** ve **SSB EVREN** desteği.
  - Doğrulanmış model kataloğu (`BİLGE-9B`, `Turkish-Gemma-9b-T1`, `Kumru-2B`, `Trendyol-LLM-8B-T1`, `Qwen3-VL`, `Qwen2.5-VL`, `UI-TARS`, `Gemma 3`), tek tıkla Ollama indirme, `<think>` temizleme ve Türkçe JSON anahtar normalizasyonu.
  - Sıfır gecikmeli **Türkçe Hızlı Komut Yönlendiricisi**.
- **🎮 Oyun Uyumlu Donanım Girişi (`SendInput` + `ScanCode`)**
  - Tek oyunculu oyunların ve uygulamaların algılayabilmesi için Win32 `SendInput` donanım tarama kodları (`MapVirtualKeyW`), **85 ms basılı tutma** (`hold_seconds` destekli) ve `MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK` fare eşitlemesi kullanır.
  - Klavye komutları gönderilmeden önce odak Skyfall barındaysa otomatik olarak altındaki oyun/uygulama penceresine geri verilir.
- **🛡 Kendine Tıklamama, Çizim Katmanı & Güvenlik**
  - **Ekran görüntüsünden gizli (`WDA_EXCLUDEFROMCAPTURE`):** Siz barı görürsünüz ancak yapay zekâ arkasındaki uygulamaları engelsiz görür.
  - **Anlık tıklama-geçirgenlik (`WS_EX_TRANSPARENT`):** Ajan tıklama yaparken tıklama barın içinden doğrudan arkadaki pencereye geçer.
  - **İnsan Devralma (Human Takeover):** Farenizi oynattığınız an duraklar; bıraktıktan 2.5 sn sonra devam eder.
  - **Çift `Esc` Acil Durdurma (`Esc × 2`)** ve kritik işlemler için **`[✓ Onayla]` / `[✕ İptal Et]`** onay bandı.
- **🔊 Kesintisiz Ses (Jitter Ön-Tampon + Yankı Koruması)**
  - `O(1)` `deque` tamponu, ~140 ms ön-tampon ve 3 ms fade-in/out ile takılmasız ses çıkışı.
  - Hoparlör kullanırken kendi sesini kesmesini önleyen **Konuşurken Yankı Koruması**.
  - `Faster-Whisper` STT (halüsinasyon filtreli), **Edge Neural Türkçe**, **Piper ONNX** (otomatik indirici) ve Windows SAPI5 (`pyttsx3`).
- **🌍 Türkçe / İngilizce Arayüz Desteği**
  - **⚙ Ayarlar** penceresinin en üstündeki dil seçiciyle arayüzü, sistem tepsisini ve model yanıt dilini anında **🇹🇷 Türkçe** veya **🇬🇧 English** yapabilirsiniz.

---

## Hızlı Kurulum (Windows 10 / 11)

1. **Python 3.10 – 3.13** (Python 3.12 önerilir) kurarken **"Add python.exe to PATH"** seçeneğini işaretleyin.
2. **`install_windows.bat`** dosyasına çift tıklayın (`.venv` oluşturulur, paketler kurulur, `.env` ve logolu **`Skyfall AI.lnk`** kısayolu hazırlanır).
3. **`Skyfall AI.lnk`** (konsol simge durumunda açılır) veya **`run_skyfall.bat`** ile başlatın.
   - Hata ayıklama konsolu: `run_skyfall.bat --debug`
   - Simülasyon modu (fiziksel tıklama yok): `.venv\Scripts\python.exe main.py --dry-run`

### Manuel Kurulum

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

---

## Kısayollar

| Kısayol / Hareket | İşlev |
| :--- | :--- |
| **`Ctrl + Shift + Space`** | Yüzen Skyfall barını her yerden göster / gizle |
| **`Esc` + `Esc` (< 0.8 sn)** | **Acil Durdur** — tüm fare/klavye ve ses işlemlerini anında keser |
| **Fiziksel Fare Hareketi** | Kontrolü anında size devreder; 2.5 sn sonra otomatik devam eder |
| **Çalışırken Yazmak / Konuşmak** | Görevi baştan başlatmadan anlık yönlendirme (*Steer*) |

---

## Lisans

[MIT Lisansı](LICENSE) ile yayınlanmıştır.
