"""Transparent, click-through full-screen annotation canvas (ripples, callout boxes, drag vectors)."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from skyfall.models.actions import ScreenAnnotation
from skyfall.platform.win32_utils import (
    apply_win32_click_through,
    exclude_window_from_capture,
)


class AnnotationOverlay(QWidget):
    """Click-through desktop canvas drawing live AI cursor ripples, target boxes, and arrows."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._annotations: list[ScreenAnnotation] = []
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(25)  # 40 FPS smooth fade & ripple
        self._anim_timer.timeout.connect(self._on_tick)

        self.sync_virtual_desktop_geometry()

    def sync_virtual_desktop_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            virt = screen.virtualGeometry()
            self.setGeometry(virt)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            hwnd = int(self.winId())
            apply_win32_click_through(hwnd)
            exclude_window_from_capture(hwnd)
        except Exception:
            pass

    def add_annotation(self, ann: ScreenAnnotation) -> None:
        self.sync_virtual_desktop_geometry()
        self._annotations.append(ann)
        if not self.isVisible():
            self.show()
            try:
                hwnd = int(self.winId())
                apply_win32_click_through(hwnd)
                exclude_window_from_capture(hwnd)
            except Exception:
                pass
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def clear_all(self) -> None:
        self._annotations.clear()
        self._anim_timer.stop()
        self.update()

    def _on_tick(self) -> None:
        now = time.monotonic()
        self._annotations = [a for a in self._annotations if not a.is_expired(now)]
        if not self._annotations:
            self._anim_timer.stop()
        self.update()

    def _to_local_point(self, phys_x: int, phys_y: int) -> QPointF:
        """Convert physical monitor pixel coordinates to logical overlay widget coordinates."""
        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen is not None else 1.0
        # On Per-Monitor DPI V2 Windows, Qt logical coordinates = physical / dpr
        lx = (phys_x / dpr) - self.geometry().x()
        ly = (phys_y / dpr) - self.geometry().y()
        return QPointF(lx, ly)

    def paintEvent(self, event) -> None:
        if not self._annotations:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()

        font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetrics(font)

        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen is not None else 1.0

        for ann in self._annotations:
            prog = ann.progress(now)
            alpha = max(0.0, 1.0 - (prog ** 1.6))
            base_color = QColor(ann.color or "#38BDF8")
            pt = self._to_local_point(ann.x, ann.y)

            if ann.kind == "ripple":
                # Expanding outer ring + inner pulse + crosshair dot
                radius_outer = 10.0 + prog * 42.0
                c_outer = QColor(base_color)
                c_outer.setAlphaF(alpha * 0.85)
                painter.setPen(QPen(c_outer, 2.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(pt, radius_outer, radius_outer)

                radius_inner = 5.0 + prog * 18.0
                c_fill = QColor(base_color)
                c_fill.setAlphaF(alpha * 0.25)
                painter.setBrush(c_fill)
                painter.drawEllipse(pt, radius_inner, radius_inner)

                c_dot = QColor("#FFFFFF")
                c_dot.setAlphaF(alpha)
                painter.setBrush(c_dot)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(pt, 3.5, 3.5)

                if ann.label:
                    self._draw_badge(
                        painter, fm, QPointF(pt.x() + 18, pt.y() - 18), ann.label, base_color, alpha
                    )

            elif ann.kind == "box":
                bw = max(28.0, ann.width / dpr)
                bh = max(24.0, ann.height / dpr)
                rect = QRectF(pt.x() - bw / 2.0, pt.y() - bh / 2.0, bw, bh)

                fill = QColor(base_color)
                fill.setAlphaF(alpha * 0.14)
                stroke = QColor(base_color)
                stroke.setAlphaF(alpha * 0.92)

                painter.setBrush(fill)
                painter.setPen(QPen(stroke, 2.2))
                painter.drawRoundedRect(rect, 8.0, 8.0)

                if ann.label:
                    self._draw_badge(
                        painter,
                        fm,
                        QPointF(rect.left(), max(8.0, rect.top() - 28.0)),
                        ann.label,
                        base_color,
                        alpha,
                    )

            elif ann.kind == "arrow" and ann.end_x is not None and ann.end_y is not None:
                end_pt = self._to_local_point(ann.end_x, ann.end_y)
                stroke = QColor(base_color)
                stroke.setAlphaF(alpha * 0.9)
                pen = QPen(stroke, 2.8, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawLine(pt, end_pt)

                # Arrowhead at end_pt
                angle = math.atan2(end_pt.y() - pt.y(), end_pt.x() - pt.x())
                head_len = 13.0
                p1 = QPointF(
                    end_pt.x() - head_len * math.cos(angle - math.pi / 6),
                    end_pt.y() - head_len * math.sin(angle - math.pi / 6),
                )
                p2 = QPointF(
                    end_pt.x() - head_len * math.cos(angle + math.pi / 6),
                    end_pt.y() - head_len * math.sin(angle + math.pi / 6),
                )
                painter.setPen(QPen(stroke, 2.8, Qt.PenStyle.SolidLine))
                painter.drawLine(end_pt, p1)
                painter.drawLine(end_pt, p2)

                if ann.label:
                    mid = QPointF((pt.x() + end_pt.x()) / 2.0, (pt.y() + end_pt.y()) / 2.0 - 16.0)
                    self._draw_badge(painter, fm, mid, ann.label, base_color, alpha)

        painter.end()

    @staticmethod
    def _draw_badge(
        painter: QPainter,
        fm: QFontMetrics,
        top_left: QPointF,
        text: str,
        accent: QColor,
        alpha: float,
    ) -> None:
        clean = text.strip()[:48]
        if not clean:
            return
        tw = fm.horizontalAdvance(clean) + 18
        th = fm.height() + 8
        rect = QRectF(top_left.x(), top_left.y(), tw, th)

        bg = QColor(11, 16, 28)
        bg.setAlphaF(min(0.92, alpha * 0.94))
        border = QColor(accent)
        border.setAlphaF(alpha * 0.9)

        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.3))
        painter.drawRoundedRect(rect, 7.0, 7.0)

        fg = QColor("#F8FAFC")
        fg.setAlphaF(alpha)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, clean)
