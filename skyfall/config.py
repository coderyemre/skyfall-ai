"""Persistent configuration management for Skyfall."""

from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


class ProviderMode(str, Enum):
    GEMINI_LIVE = "gemini_live"
    GEMINI_LIVE_CHAT = "gemini_live_chat"
    GEMINI_VISION = "gemini_vision"
    TURKISH_HYBRID = "turkish_hybrid"
    LOCAL_VLM = "local_vlm"


class MouseSpeed(str, Enum):
    SLOW = "slow"
    NORMAL = "normal"
    FAST = "fast"
    INSTANT = "instant"


class LocalTTSEngine(str, Enum):
    EDGE_NEURAL = "edge_neural"
    PYTTSX3 = "pyttsx3"
    PIPER = "piper"
    DISABLED = "disabled"


class CoordinateFormat(str, Enum):
    AUTO = "auto"
    NORM_1000 = "norm_1000"  # 0..1000 grid (Gemini, Qwen2.5-VL, Qwen3-VL, UI-TARS)
    NORM_1 = "norm_1"        # 0.0..1.0 normalized floats
    IMAGE_PX = "image_px"    # Raw pixels relative to sent screenshot dimensions


DEFAULT_CONFIG_DIR = Path.home() / ".skyfall"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.json"


class SkyfallConfig(BaseModel):
    """Complete runtime configuration for Skyfall."""

    # Active AI Backend & UI Language ("tr" | "en")
    ui_language: str = Field(
        default_factory=lambda: (
            os.getenv("SKYFALL_UI_LANGUAGE", "tr").strip().lower()
            if os.getenv("SKYFALL_UI_LANGUAGE", "tr").strip().lower() in ("tr", "en")
            else "tr"
        )
    )
    provider: ProviderMode = Field(
        default_factory=lambda: ProviderMode(
            os.getenv("SKYFALL_PROVIDER", ProviderMode.GEMINI_LIVE.value)
        )
    )

    # Gemini Settings
    gemini_api_key: str = Field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "")
    )
    gemini_live_model: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_GEMINI_LIVE_MODEL",
            "gemini-4-live",
        )
    )
    gemini_vision_model: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_GEMINI_VISION_MODEL",
            "gemini-3.5-flash-lite",
        )
    )
    gemini_voice: str = "Aoede"
    live_screen_fps: float = 1.5

    # Gemini 4 Live Maximum Performance Mode (Full HD high-FPS stream, proactive video, session resumption)
    live_max_performance_mode: bool = Field(
        default_factory=lambda: os.getenv("SKYFALL_LIVE_MAX_PERF", "false")
        .strip()
        .lower()
        in ("1", "true", "yes", "on")
    )
    live_thinking_level: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_LIVE_THINKING_LEVEL", "medium")
        .strip()
        .lower()
        or "medium"
    )

    # Request Saver Mode (Multi-action batch planning + 15 RPM quota protection)
    request_saver_mode: bool = Field(
        default_factory=lambda: os.getenv("SKYFALL_REQUEST_SAVER", "false")
        .strip()
        .lower()
        in ("1", "true", "yes", "on")
    )
    request_saver_rpm_limit: int = Field(
        default_factory=lambda: max(
            3, min(60, int(os.getenv("SKYFALL_RPM_LIMIT", "14")))
        )
    )

    # Local Vision Model Settings (Ollama / LM Studio / vLLM / llama.cpp / EVREN)
    local_base_url: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_LOCAL_BASE_URL", "http://localhost:11434/v1"
        )
    )
    local_api_key: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_LOCAL_API_KEY", "ollama")
    )
    local_model: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_LOCAL_MODEL", "qwen2.5vl:7b")
    )
    local_coordinate_format: CoordinateFormat = CoordinateFormat.AUTO
    local_num_ctx: int = 8192
    local_keep_alive: str = "15m"
    local_disable_thinking: bool = False
    max_agent_steps: int = 25

    # Turkish / Domestic Hybrid Planner Settings (e.g. BİLGE, COSMOS, Kumru, Trendyol, EVREN)
    turkish_planner_base_url: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_TURKISH_PLANNER_BASE_URL", "http://localhost:11434/v1"
        )
    )
    turkish_planner_api_key: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_TURKISH_PLANNER_API_KEY", "ollama"
        )
    )
    turkish_planner_model: str = Field(
        default_factory=lambda: os.getenv(
            "SKYFALL_TURKISH_PLANNER_MODEL",
            "hf.co/ytu-ce-cosmos/Turkish-Gemma-9b-T1-GGUF:Q4_K_M",
        )
    )
    fast_turkish_router_enabled: bool = True

    # Offline & Turkish Voice (Faster-Whisper STT + Edge Neural / Piper / SAPI5 TTS)
    offline_stt_enabled: bool = True
    whisper_model_size: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_WHISPER_MODEL", "small")
    )
    whisper_device: str = "auto"  # auto | cuda | cpu
    whisper_initial_prompt: str = (
        "Masaüstü bilgisayar kontrol komutları: tıkla, çift tıkla, sağ tıkla, "
        "aşağı kaydır, yukarı kaydır, yeni sekme, kapat, kaydet, kopyala, yapıştır, "
        "Dosya Gezgini, Ayarlar, Başlat, Not Defteri, Hesap Makinesi, Chrome."
    )
    language: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_LANGUAGE", "tr")
    )
    vad_energy_threshold: float = 0.018
    vad_silence_duration_sec: float = 0.85
    echo_protection_enabled: bool = True
    local_tts_engine: LocalTTSEngine = LocalTTSEngine.PYTTSX3
    edge_tts_voice: str = Field(
        default_factory=lambda: os.getenv("SKYFALL_EDGE_TTS_VOICE", "tr-TR-EmelNeural")
    )
    piper_voice_preset: str = "dcx514ai-cem-high"
    piper_executable_path: str = ""
    piper_model_path: str = ""

    # Screen Capture Settings
    monitor_index: int = 1  # 1 = Primary monitor in mss
    capture_max_dimension: int = 1366
    capture_jpeg_quality: int = 78
    hide_hud_on_capture: bool = False

    # Control, Overlay & Safety Settings
    mouse_speed: MouseSpeed = MouseSpeed.FAST
    annotations_enabled: bool = True
    toggle_hotkey: str = "<ctrl>+<shift>+<space>"
    double_esc_window_ms: int = 800
    human_takeover_enabled: bool = True
    takeover_distance_px: int = 42
    auto_resume_after_takeover: bool = True
    auto_resume_delay_sec: float = 2.5
    confirm_destructive_actions: bool = True
    custom_instructions: str = (
        "Kullanıcıyla Türkçe iletişim kur. İşlemleri hızlı, kararlı ve adım adım gerçekleştir. "
        "Önemli bir hedefe tıklamadan önce gerekirse ekran üzerinde işaretleme yap. "
        "Dosya silme, ödeme onaylama, şifre gönderme veya sistemi kapatma gibi geri alınamaz "
        "işlemlerde mutlaka requires_confirmation=true kullan."
    )

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "SkyfallConfig":
        target = path or DEFAULT_CONFIG_PATH
        data: dict = {}
        if target.exists():
            try:
                data = json.loads(target.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        cfg = cls(**data)
        # Allow environment variable override if key was not saved in JSON
        env_key = os.getenv("GEMINI_API_KEY", "").strip()
        if env_key and not cfg.gemini_api_key:
            cfg.gemini_api_key = env_key
        return cfg

    def save(self, path: Optional[Path] = None) -> Path:
        target = path or DEFAULT_CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return target
