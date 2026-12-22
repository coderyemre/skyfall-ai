"""AI Providers subpackage."""

from skydive.providers.action_parser import parse_vlm_response
from skydive.providers.base import (
    build_desktop_system_prompt,
    get_gemini_desktop_tools,
    tool_call_to_desktop_action,
)
from skydive.providers.gemini_live import GeminiLiveProvider
from skydive.providers.gemini_vision import GeminiVisionProvider
from skydive.providers.local_vlm import LocalVLMProvider, discover_local_models

__all__ = [
    "GeminiLiveProvider",
    "GeminiVisionProvider",
    "LocalVLMProvider",
    "build_desktop_system_prompt",
    "discover_local_models",
    "get_gemini_desktop_tools",
    "parse_vlm_response",
    "tool_call_to_desktop_action",
]
