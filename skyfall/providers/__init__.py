"""AI Providers subpackage."""

from skyfall.providers.action_parser import parse_vlm_response, strip_thinking_blocks
from skyfall.providers.base import (
    build_desktop_system_prompt,
    get_gemini_desktop_tools,
    tool_call_to_desktop_action,
)
from skyfall.providers.gemini_live import GeminiLiveProvider
from skyfall.providers.gemini_vision import GeminiVisionProvider
from skyfall.providers.local_vlm import (
    LocalVLMProvider,
    chat_completions_url,
    discover_local_models,
    pull_ollama_model,
)
from skyfall.providers.model_catalog import (
    CATALOG_MODELS,
    EDGE_TURKISH_VOICES,
    SERVER_PRESETS,
    TURKISH_PIPER_VOICES,
    TURKISH_WHISPER_PRESETS,
    CatalogModel,
    PiperVoicePreset,
    ServerPreset,
    WhisperPreset,
    find_catalog_model,
    get_catalog_by_role,
    get_piper_voice_preset,
    get_server_preset,
)
from skyfall.providers.turkish_hybrid import TurkishHybridProvider

__all__ = [
    "CATALOG_MODELS",
    "CatalogModel",
    "EDGE_TURKISH_VOICES",
    "GeminiLiveProvider",
    "GeminiVisionProvider",
    "LocalVLMProvider",
    "PiperVoicePreset",
    "SERVER_PRESETS",
    "ServerPreset",
    "TURKISH_PIPER_VOICES",
    "TURKISH_WHISPER_PRESETS",
    "TurkishHybridProvider",
    "WhisperPreset",
    "build_desktop_system_prompt",
    "chat_completions_url",
    "discover_local_models",
    "find_catalog_model",
    "get_catalog_by_role",
    "get_gemini_desktop_tools",
    "get_piper_voice_preset",
    "get_server_preset",
    "parse_vlm_response",
    "pull_ollama_model",
    "strip_thinking_blocks",
    "tool_call_to_desktop_action",
]
