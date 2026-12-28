"""Curated catalog of Turkish domestic (yerli), Turkish fine-tuned, and local VLM/voice models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional


@dataclass(frozen=True)
class ServerPreset:
    """OpenAI-compatible server endpoint preset."""

    id: str
    label: str
    base_url: str
    default_api_key: str
    requires_api_key: bool = False
    note: str = ""


@dataclass(frozen=True)
class CatalogModel:
    """Verified Turkish/domestic LLM or local VLM entry."""

    id: str
    display_name: str
    developer: str
    category: Literal["yerli", "turkce", "yerel_vlm"]
    model_tag: str
    min_vram_gb: float
    supports_vision: bool = False
    supports_thinking: bool = False
    ollama_pullable: bool = True
    recommended_role: Literal["planner", "vision", "both"] = "planner"
    description: str = ""

    @property
    def pull_command(self) -> str:
        if self.ollama_pullable:
            return f"ollama pull {self.model_tag}"
        return f"vLLM / LM Studio ile yükleyin: {self.model_tag}"


@dataclass(frozen=True)
class WhisperPreset:
    """Curated Faster-Whisper / CTranslate2 speech recognition model preset."""

    id: str
    label: str
    model_name: str
    note: str = ""


@dataclass(frozen=True)
class PiperVoicePreset:
    """Verified Turkish Piper ONNX voice preset."""

    id: str
    label: str
    onnx_url: str
    json_url: str
    filename_stem: str
    note: str = ""


SERVER_PRESETS: tuple[ServerPreset, ...] = (
    ServerPreset(
        id="ollama",
        label="Ollama (Yerel)",
        base_url="http://localhost:11434/v1",
        default_api_key="ollama",
        note="Varsayılan yerel OpenAI-uyumlu Ollama sunucusu.",
    ),
    ServerPreset(
        id="lm_studio",
        label="LM Studio (Yerel)",
        base_url="http://localhost:1234/v1",
        default_api_key="lm-studio",
        note="LM Studio yerel sunucusu (Local Server sekmesinden başlatılır).",
    ),
    ServerPreset(
        id="vllm",
        label="vLLM / SGLang (Yerel)",
        base_url="http://localhost:8000/v1",
        default_api_key="EMPTY",
        note="Yüksek hızlı GPU sunumu (Trendyol-Vision-Flash vb. için önerilir).",
    ),
    ServerPreset(
        id="llamacpp",
        label="llama.cpp Sunucu (Yerel)",
        base_url="http://localhost:8080/v1",
        default_api_key="llamacpp",
        note="llama-server yerel OpenAI-uyumlu uç noktası.",
    ),
    ServerPreset(
        id="evren",
        label="🇹🇷 SSB EVREN Milli AI API (Türkiye)",
        base_url="https://evren-llmapi.ssyz.org.tr/v1",
        default_api_key="",
        requires_api_key=True,
        note="Savunma Sanayii Başkanlığı (evren.ssyz.org.tr) egemen çıkarım API'si.",
    ),
)

CATALOG_MODELS: tuple[CatalogModel, ...] = (
    # --- YERLİ MODELLER (Türkiye kurum / üniversite / şirket) ---
    CatalogModel(
        id="tubitak-bilge-9b",
        display_name="TÜBİTAK BİLGEM — BİLGE-9B Talimat",
        developer="TÜBİTAK BİLGEM",
        category="yerli",
        model_tag="hf.co/DenizDius/Bilge-9B-Talimat-GGUF:Q4_K_M",
        min_vram_gb=6.0,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Türkiye'nin milli açık ağırlıklı BİLGE-9B ailesinin topluluk GGUF talimat sürümü.",
    ),
    CatalogModel(
        id="ytu-turkish-gemma-9b-t1",
        display_name="YTÜ COSMOS — Turkish-Gemma-9b-T1",
        developer="YTÜ COSMOS Lab",
        category="yerli",
        model_tag="hf.co/ytu-ce-cosmos/Turkish-Gemma-9b-T1-GGUF:Q4_K_M",
        min_vram_gb=5.8,
        supports_vision=False,
        supports_thinking=True,
        ollama_pullable=True,
        recommended_role="planner",
        description="Çok adımlı Türkçe akıl yürütme ve planlama için güçlü yerli model.",
    ),
    CatalogModel(
        id="ytu-turkish-llama-8b",
        display_name="YTÜ COSMOS — Turkish-Llama-8b Instruct",
        developer="YTÜ COSMOS Lab",
        category="yerli",
        model_tag="hf.co/ytu-ce-cosmos/Turkish-Llama-8b-Instruct-v0.1-GGUF:Q4_K_M",
        min_vram_gb=5.0,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Hızlı ve dengeli genel amaçlı Türkçe talimat modeli.",
    ),
    CatalogModel(
        id="vngrs-kumru-2b",
        display_name="VNGRS — Kumru-2B",
        developer="VNGRS",
        category="yerli",
        model_tag="alibayram/kumru",
        min_vram_gb=1.5,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Sıfırdan Türkçe yerli tokenizer ile eğitilmiş çok hafif model (düşük donanım dostu).",
    ),
    CatalogModel(
        id="trendyol-llm-8b-t1",
        display_name="Trendyol — Trendyol-LLM-8B-T1",
        developer="Trendyol",
        category="yerli",
        model_tag="hf.co/DevQuasar/Trendyol.Trendyol-LLM-8B-T1-GGUF:Q4_K_M",
        min_vram_gb=5.2,
        supports_vision=False,
        supports_thinking=True,
        ollama_pullable=True,
        recommended_role="planner",
        description="Trendyol'un Apache 2.0 lisanslı yeni nesil Türkçe akıl yürütme/sohbet modeli.",
    ),
    CatalogModel(
        id="trendyol-llm-8b-v2",
        display_name="Trendyol — Trendyol-LLM-8B Chat v2.0",
        developer="Trendyol",
        category="yerli",
        model_tag="hf.co/bartowski/Trendyol-LLM-8b-chat-v2.0-GGUF:Q4_K_M",
        min_vram_gb=5.0,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Düşünme bloğu üretmeden doğrudan ve hızlı Türkçe yanıt verir.",
    ),
    CatalogModel(
        id="trendyol-asure-12b",
        display_name="Trendyol — Asure-12B",
        developer="Trendyol",
        category="yerli",
        model_tag="alibayram/Trendyol-LLM-Asure-12B",
        min_vram_gb=7.5,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Türkçe metin anlama ve yapılandırılmış çıktı görevlerinde güçlü 12B model.",
    ),
    CatalogModel(
        id="trendyol-vision-flash",
        display_name="Trendyol — Trendyol-Vision-Flash (VLM)",
        developer="Trendyol",
        category="yerli",
        model_tag="Trendyol/Trendyol-Vision-Flash",
        min_vram_gb=6.0,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=False,
        recommended_role="vision",
        description="Yerli görsel-dil modeli (vLLM / LM Studio sunucuları üzerinden çalıştırılır).",
    ),
    CatalogModel(
        id="wiroai-turkish-9b",
        display_name="WiroAI — Turkish-LLM-9B",
        developer="WiroAI",
        category="yerli",
        model_tag="hf.co/QuantFactory/wiroai-turkish-llm-9b-GGUF:Q4_K_M",
        min_vram_gb=5.5,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Türkçe içerik, yönerge izleme ve diyalog için eğitilmiş 9B model.",
    ),
    CatalogModel(
        id="turkcell-llm-7b",
        display_name="Turkcell — Turkcell-LLM-7B v1",
        developer="Turkcell",
        category="yerli",
        model_tag="hf.co/QuantFactory/Turkcell-LLM-7b-v1-GGUF:Q4_K_M",
        min_vram_gb=4.5,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Resmî Türkçe yazışma ve kurumsal metinler için Apache 2.0 model.",
    ),
    # --- TÜRKÇE İNCE-AYARLI MODELLER ---
    CatalogModel(
        id="gemma3-4b-tr",
        display_name="Gemma-3-4B-TR (Hafif Türkçe)",
        developer="AlienTurk",
        category="turkce",
        model_tag="hf.co/AlienTurk/Gemma-3-4B-TR:Q4_K_M",
        min_vram_gb=3.0,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Düşük VRAM'li dizüstü bilgisayarlar için hızlı Türkçe Gemma 3 modeli.",
    ),
    CatalogModel(
        id="gemma4-turkish-26b",
        display_name="Gemma-4-Turkish-26B-A4B (MoE)",
        developer="Topluluk",
        category="turkce",
        model_tag="hf.co/webbrain-one/gemma4-turkish-26b-a4b-pruned-gguf:Q4_K_M",
        min_vram_gb=15.0,
        supports_vision=False,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="planner",
        description="Yüksek VRAM sistemler için yüksek kaliteli Türkçe uzmanlar karışımı (MoE) model.",
    ),
    # --- YEREL GÖRSEL & GUI AJAN MODELLERİ (VLM) ---
    CatalogModel(
        id="qwen3-vl-8b",
        display_name="Qwen3-VL 8B (Önerilen Ekran Ajanı)",
        developer="Qwen",
        category="yerel_vlm",
        model_tag="qwen3-vl:8b",
        min_vram_gb=6.0,
        supports_vision=True,
        supports_thinking=True,
        ollama_pullable=True,
        recommended_role="both",
        description="Ekran okuma, OCR ve bilgisayar kullanım koordinatlarında en dengeli yerel VLM.",
    ),
    CatalogModel(
        id="qwen3-vl-4b",
        display_name="Qwen3-VL 4B (Hızlı / Düşük VRAM)",
        developer="Qwen",
        category="yerel_vlm",
        model_tag="qwen3-vl:4b",
        min_vram_gb=3.2,
        supports_vision=True,
        supports_thinking=True,
        ollama_pullable=True,
        recommended_role="both",
        description="4-6 GB VRAM'li dizüstü GPU'lar için hızlı görsel kontrol modeli.",
    ),
    CatalogModel(
        id="qwen25-vl-7b",
        display_name="Qwen2.5-VL 7B",
        developer="Qwen",
        category="yerel_vlm",
        model_tag="qwen2.5vl:7b",
        min_vram_gb=5.5,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="both",
        description="Doğrudan JSON ve ekran koordinatı çıkaran güvenilir görsel model.",
    ),
    CatalogModel(
        id="qwen25-vl-3b",
        display_name="Qwen2.5-VL 3B (Çok Hafif)",
        developer="Qwen",
        category="yerel_vlm",
        model_tag="qwen2.5vl:3b",
        min_vram_gb=2.5,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="vision",
        description="Sınırlı donanım için ultra hafif görsel konumlandırma modeli.",
    ),
    CatalogModel(
        id="ui-tars-7b",
        display_name="UI-TARS 7B (GUI Uzmanı)",
        developer="ByteDance",
        category="yerel_vlm",
        model_tag="ui-tars:7b",
        min_vram_gb=5.5,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="both",
        description="Masaüstü arayüz öğelerini bulmak ve tıklamak üzere özel eğitilmiş GUI modeli.",
    ),
    CatalogModel(
        id="gemma3-12b",
        display_name="Gemma 3 12B (Çok Dilli Görsel)",
        developer="Google",
        category="yerel_vlm",
        model_tag="gemma3:12b",
        min_vram_gb=8.0,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="both",
        description="Güçlü Türkçe dil becerisi ile görsel anlamayı birleştirir.",
    ),
    CatalogModel(
        id="gemma3-4b",
        display_name="Gemma 3 4B (Hafif Görsel)",
        developer="Google",
        category="yerel_vlm",
        model_tag="gemma3:4b",
        min_vram_gb=3.3,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="both",
        description="Orta/düşük donanımda hızlı Türkçe + görsel anlama.",
    ),
    CatalogModel(
        id="minicpm-v-8b",
        display_name="MiniCPM-V 8B",
        developer="OpenBMB",
        category="yerel_vlm",
        model_tag="minicpm-v:8b",
        min_vram_gb=5.5,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="vision",
        description="Küçük metinleri ve ekran görüntülerini yüksek doğrulukla okur.",
    ),
    CatalogModel(
        id="llama32-vision-11b",
        display_name="Llama 3.2 Vision 11B",
        developer="Meta",
        category="yerel_vlm",
        model_tag="llama3.2-vision:11b",
        min_vram_gb=7.5,
        supports_vision=True,
        supports_thinking=False,
        ollama_pullable=True,
        recommended_role="both",
        description="Geniş ekosistem desteğine sahip genel amaçlı yerel görsel model.",
    ),
)

TURKISH_WHISPER_PRESETS: tuple[WhisperPreset, ...] = (
    WhisperPreset(
        id="faster-whisper-small-tr",
        label="Türkçe Optimize — small-tr (Önerilen, INT8)",
        model_name="ogulcanakca/faster-whisper-small-tr",
        note="Türkçe komutlar için ince-ayarlı ve CPU'da dahi hızlı CTranslate2 modeli.",
    ),
    WhisperPreset(
        id="whisper-large-v3-turkish-int8",
        label="Türkçe Yüksek Doğruluk — large-v3-tr (INT8)",
        model_name="altintasutku/whisper-large-v3-turkish-ct2-int8",
        note="En yüksek Türkçe doğruluk; güçlü CPU veya GPU önerilir.",
    ),
    WhisperPreset(
        id="whisper-large-v3-tr-fp16",
        label="Türkçe GPU — large-v3-tr (FP16)",
        model_name="oguzhangokboru/whisper-large-v3-tr",
        note="NVIDIA CUDA ekran kartı için yüksek hızlı Türkçe tanıma.",
    ),
    WhisperPreset(
        id="large-v3-turbo",
        label="Çok Dilli Hızlı — large-v3-turbo",
        model_name="large-v3-turbo",
        note="Standart Faster-Whisper turbo modeli.",
    ),
    WhisperPreset(
        id="medium",
        label="Standart — medium",
        model_name="medium",
        note="Dengeli boyut ve doğruluk.",
    ),
    WhisperPreset(
        id="small",
        label="Standart — small",
        model_name="small",
        note="Hafif ve genel amaçlı.",
    ),
    WhisperPreset(
        id="base",
        label="Standart — base (Çok Hızlı)",
        model_name="base",
        note="Düşük bellek tüketimi.",
    ),
    WhisperPreset(
        id="tiny",
        label="Standart — tiny (En Hafif)",
        model_name="tiny",
        note="Eski bilgisayarlar için minimum kaynak kullanımı.",
    ),
)

TURKISH_PIPER_VOICES: tuple[PiperVoicePreset, ...] = (
    PiperVoicePreset(
        id="dcx514ai-cem-high",
        label="Cem — Türkçe Erkek (Yüksek Kalite, dcx514ai)",
        onnx_url="https://huggingface.co/dcx514ai/piper-tr-turkish-tts-high/resolve/main/last.onnx",
        json_url="https://huggingface.co/dcx514ai/piper-tr-turkish-tts-high/resolve/main/last.onnx.json",
        filename_stem="tr_TR-cem-high",
        note="Tek konuşmacılı yüksek kaliteli çevrimdışı Türkçe Piper ONNX sesi.",
    ),
    PiperVoicePreset(
        id="rhasspy-dfki-medium",
        label="DFKI — Türkçe (Orta Kalite, Hafif)",
        onnx_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/tr/tr_TR/dfki/medium/tr_TR-dfki-medium.onnx",
        json_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/tr/tr_TR/dfki/medium/tr_TR-dfki-medium.onnx.json",
        filename_stem="tr_TR-dfki-medium",
        note="Hızlı ve kompakt resmi rhasspy Türkçe ses modeli.",
    ),
)

EDGE_TURKISH_VOICES: tuple[tuple[str, str], ...] = (
    ("tr-TR-EmelNeural", "Emel — Türkçe Kadın (Doğal Neural)"),
    ("tr-TR-AhmetNeural", "Ahmet — Türkçe Erkek (Doğal Neural)"),
)


def get_server_preset(preset_id: str) -> Optional[ServerPreset]:
    for preset in SERVER_PRESETS:
        if preset.id == preset_id:
            return preset
    return None


def find_catalog_model(model_id_or_tag: str) -> Optional[CatalogModel]:
    needle = model_id_or_tag.strip().lower()
    for item in CATALOG_MODELS:
        if item.id.lower() == needle or item.model_tag.lower() == needle:
            return item
    return None


def get_catalog_by_role(role: Literal["planner", "vision"]) -> list[CatalogModel]:
    if role == "planner":
        return [m for m in CATALOG_MODELS if m.category in ("yerli", "turkce")]
    return [m for m in CATALOG_MODELS if m.supports_vision]


def get_piper_voice_preset(preset_id: str) -> Optional[PiperVoicePreset]:
    for preset in TURKISH_PIPER_VOICES:
        if preset.id == preset_id:
            return preset
    return None
