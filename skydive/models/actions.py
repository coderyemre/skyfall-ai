"""Action, annotation, state, and coordinate mapping models."""

from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    IDLE = "idle"
    CONNECTING = "connecting"
    LISTENING = "listening"
    THINKING = "thinking"
    ACTING = "acting"
    HUMAN_TAKEOVER = "human_takeover"
    WAITING_CONFIRMATION = "waiting_confirmation"
    PAUSED = "paused"
    ERROR = "error"


class ActionType(str, Enum):
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    MOVE = "move"
    DRAG = "drag"
    TYPE_TEXT = "type_text"
    HOTKEY = "hotkey"
    PRESS_KEY = "press_key"
    SCROLL = "scroll"
    ANNOTATE = "annotate"
    CLEAR_ANNOTATIONS = "clear_annotations"
    WAIT = "wait"
    ASK_USER = "ask_user"
    DONE = "done"


class MonitorBounds(BaseModel):
    """Physical pixel bounds of a captured monitor."""

    left: int = 0
    top: int = 0
    width: int = 1920
    height: int = 1080
    image_width: int = 1280
    image_height: int = 720


class DesktopAction(BaseModel):
    """Unified desktop control action produced by Gemini or Local VLMs."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    action: ActionType
    x: Optional[float] = None
    y: Optional[float] = None
    end_x: Optional[float] = None
    end_y: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    text: Optional[str] = None
    keys: Optional[list[str]] = None
    press_enter: bool = False
    clear_before_typing: bool = False
    scroll_dx: int = 0
    scroll_dy: int = 0  # Positive = up, Negative = down
    duration_sec: float = 0.5
    color: str = "#38BDF8"
    label: str = ""
    thought: str = ""
    requires_confirmation: bool = False
    coordinate_space: Literal["norm_1000", "norm_1", "image_px", "screen_px"] = "norm_1000"

    def resolve_point(
        self, px: Optional[float], py: Optional[float], bounds: MonitorBounds
    ) -> tuple[int, int]:
        """Convert action coordinates from normalized/image space to physical OS screen pixels."""
        if px is None or py is None:
            return (
                bounds.left + bounds.width // 2,
                bounds.top + bounds.height // 2,
            )

        space = self.coordinate_space
        if space == "screen_px":
            abs_x = int(round(px))
            abs_y = int(round(py))
        elif space == "norm_1" or (
            space == "norm_1000" and 0.0 < px <= 1.0 and 0.0 < py <= 1.0
        ):
            abs_x = bounds.left + int(round(px * bounds.width))
            abs_y = bounds.top + int(round(py * bounds.height))
        elif space == "image_px":
            scale_x = bounds.width / max(1, bounds.image_width)
            scale_y = bounds.height / max(1, bounds.image_height)
            abs_x = bounds.left + int(round(px * scale_x))
            abs_y = bounds.top + int(round(py * scale_y))
        else:
            # Default 0..1000 grid (Gemini Computer Use, Qwen-VL, UI-TARS)
            clamped_x = max(0.0, min(1000.0, float(px)))
            clamped_y = max(0.0, min(1000.0, float(py)))
            abs_x = bounds.left + int(round((clamped_x / 1000.0) * bounds.width))
            abs_y = bounds.top + int(round((clamped_y / 1000.0) * bounds.height))

        # Clamp strictly inside monitor bounds (1px margin to avoid corner fail-safe triggers)
        min_x = bounds.left + 1
        max_x = bounds.left + max(1, bounds.width - 2)
        min_y = bounds.top + 1
        max_y = bounds.top + max(1, bounds.height - 2)
        return (
            max(min_x, min(max_x, abs_x)),
            max(min_y, min(max_y, abs_y)),
        )

    def resolve_primary_xy(self, bounds: MonitorBounds) -> tuple[int, int]:
        return self.resolve_point(self.x, self.y, bounds)

    def resolve_end_xy(self, bounds: MonitorBounds) -> tuple[int, int]:
        return self.resolve_point(self.end_x, self.end_y, bounds)

    def resolve_box_size(self, bounds: MonitorBounds) -> tuple[int, int]:
        w = self.width if self.width is not None else 120.0
        h = self.height if self.height is not None else 48.0
        if self.coordinate_space == "screen_px":
            return int(round(w)), int(round(h))
        if self.coordinate_space == "norm_1" or (0.0 < w <= 1.0 and 0.0 < h <= 1.0):
            return int(round(w * bounds.width)), int(round(h * bounds.height))
        if self.coordinate_space == "image_px":
            return (
                int(round(w * (bounds.width / max(1, bounds.image_width)))),
                int(round(h * (bounds.height / max(1, bounds.image_height)))),
            )
        return (
            max(24, int(round((w / 1000.0) * bounds.width))),
            max(24, int(round((h / 1000.0) * bounds.height))),
        )

    def summary_tr(self) -> str:
        """Human-friendly Turkish description for the HUD activity stream."""
        desc = self.label or self.thought or ""
        suffix = f" — {desc}" if desc else ""
        if self.action == ActionType.CLICK:
            return f"Sol Tık ({self.x}, {self.y}){suffix}"
        if self.action == ActionType.DOUBLE_CLICK:
            return f"Çift Tık ({self.x}, {self.y}){suffix}"
        if self.action == ActionType.RIGHT_CLICK:
            return f"Sağ Tık ({self.x}, {self.y}){suffix}"
        if self.action == ActionType.MOVE:
            return f"İmleç Taşı ({self.x}, {self.y}){suffix}"
        if self.action == ActionType.DRAG:
            return f"Sürükle ({self.x}, {self.y}) → ({self.end_x}, {self.end_y}){suffix}"
        if self.action == ActionType.TYPE_TEXT:
            preview = (self.text or "")[:36]
            return f"Yaz: \"{preview}\"{suffix}"
        if self.action == ActionType.HOTKEY:
            combo = "+".join(self.keys or [])
            return f"Kısayol: {combo}{suffix}"
        if self.action == ActionType.PRESS_KEY:
            key = (self.keys[0] if self.keys else self.text) or ""
            return f"Tuş: {key}{suffix}"
        if self.action == ActionType.SCROLL:
            direction = "Yukarı" if self.scroll_dy > 0 else "Aşağı"
            return f"Kaydır ({direction} {abs(self.scroll_dy)}){suffix}"
        if self.action == ActionType.ANNOTATE:
            return f"Ekran İşareti: {self.label or 'Vurgu'}"
        if self.action == ActionType.CLEAR_ANNOTATIONS:
            return "Ekran işaretleri temizlendi"
        if self.action == ActionType.WAIT:
            return f"Bekle ({self.duration_sec:.1f} sn){suffix}"
        if self.action == ActionType.ASK_USER:
            return f"Kullanıcıya Sor: {self.text or desc}"
        if self.action == ActionType.DONE:
            return f"Tamamlandı: {self.text or desc or 'Görev bitti'}"
        return f"{self.action.value}{suffix}"


class ScreenAnnotation(BaseModel):
    """Visual overlay element rendered on the transparent desktop canvas."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    kind: Literal["ripple", "box", "arrow", "spotlight"] = "ripple"
    x: int
    y: int
    end_x: Optional[int] = None
    end_y: Optional[int] = None
    width: int = 120
    height: int = 48
    label: str = ""
    color: str = "#38BDF8"
    created_at: float = Field(default_factory=time.monotonic)
    ttl_sec: float = 2.6

    def progress(self, now: Optional[float] = None) -> float:
        t = now if now is not None else time.monotonic()
        if self.ttl_sec <= 0:
            return 1.0
        return max(0.0, min(1.0, (t - self.created_at) / self.ttl_sec))

    def is_expired(self, now: Optional[float] = None) -> bool:
        return self.progress(now) >= 1.0


def contains_risky_intent(action: DesktopAction) -> bool:
    """Heuristic guardrail catching destructive commands even if model forgot requires_confirmation."""
    if action.requires_confirmation:
        return True
    combined = " ".join(
        filter(
            None,
            [
                action.text,
                action.label,
                action.thought,
                " ".join(action.keys or []),
            ],
        )
    ).lower()
    risky_tokens = (
        "rm -rf",
        "del /f",
        "format ",
        "reg delete",
        "remove-item -recurse",
        "shutdown",
        "kalıcı olarak sil",
        "permanently delete",
        "satın al",
        "ödeme yap",
        "place order",
        "confirm payment",
        "shift+delete",
    )
    return any(tok in combined for tok in risky_tokens)
