"""Animated 5-bar Skydive audio waveform & agent state visualizer widget."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from skydive.models.actions import AgentStatus


STATUS_COLORS: dict[str, str] = {
    AgentStatus.IDLE.value: "#64748B",
    AgentStatus.CONNECTING.value: "#38BDF8",
    AgentStatus.LISTENING.value: "#10B981",
    AgentStatus.THINKING.value: "#818CF8",
    AgentStatus.ACTING.value: "#38BDF8",
    AgentStatus.HUMAN_TAKEOVER.value: "#F59E0B",
    AgentStatus.WAITING_CONFIRMATION.value: "#FBBF24",
    AgentStatus.PAUSED.value: "#94A3B8",
    AgentStatus.ERROR.value: "#F43F5E",
}


class WaveformWidget(QWidget):
    """Smooth animated audio equalizer and state orb inside the floating Skydive pill."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 30)
        self._status: str = AgentStatus.IDLE.value
        self._level: float = 0.0
        self._smoothed_level: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS low-CPU smooth animation
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_status(self, status_value: str) -> None:
        self._status = status_value
        self.update()

    def set_audio_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        # Smooth attack/decay envelope
        if self._level > self._smoothed_level:
            self._smoothed_level = self._smoothed_level * 0.45 + self._level * 0.55
        else:
            self._smoothed_level = self._smoothed_level * 0.84
        self._level *= 0.85
        if self._status != AgentStatus.IDLE.value or self._smoothed_level > 0.01:
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        color = QColor(STATUS_COLORS.get(self._status, "#38BDF8"))
        w = self.width()
        h = self.height()
        t = time.monotonic()

        bar_count = 5
        bar_w = 3.6
        gap = 3.2
        total_w = bar_count * bar_w + (bar_count - 1) * gap
        start_x = (w - total_w) / 2.0

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)

        for idx in range(bar_count):
            phase = t * 5.8 + idx * 0.85
            center_weight = 1.0 - abs(idx - 2) * 0.22

            if self._status == AgentStatus.IDLE.value and self._smoothed_level < 0.02:
                norm_h = 0.20
            elif self._status in (AgentStatus.THINKING.value, AgentStatus.CONNECTING.value):
                norm_h = 0.25 + 0.55 * (0.5 + 0.5 * math.sin(phase)) * center_weight
            elif self._status == AgentStatus.ACTING.value:
                norm_h = 0.35 + 0.60 * abs(math.sin(t * 9.0 + idx * 0.7)) * center_weight
            elif self._status == AgentStatus.HUMAN_TAKEOVER.value:
                norm_h = 0.30 + 0.35 * (0.5 + 0.5 * math.sin(t * 3.5))
            else:
                wave = 0.5 + 0.5 * math.sin(phase)
                amp = max(0.16, self._smoothed_level * 1.15)
                norm_h = min(0.96, (0.20 + amp * (0.45 + 0.55 * wave)) * center_weight)

            bh = max(4.0, norm_h * (h - 4.0))
            bx = start_x + idx * (bar_w + gap)
            by = (h - bh) / 2.0
            painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), 1.8, 1.8)

        painter.end()
