"""Dark glassmorphic Skydive UI theme and programmatic vector app icon."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


SKYDIVE_STYLESHEET = """
QWidget {
    font-family: "Segoe UI", "Inter", "Ubuntu", sans-serif;
    color: #F1F5F9;
    font-size: 13px;
}

QFrame#HudContainer {
    background-color: rgba(11, 16, 28, 240);
    border: 1px solid rgba(56, 189, 248, 85);
    border-radius: 22px;
}

QFrame#DrawerFrame {
    background-color: rgba(15, 23, 42, 230);
    border: 1px solid rgba(148, 163, 184, 45);
    border-radius: 14px;
}

QFrame#ConfirmBanner {
    background-color: rgba(120, 53, 15, 210);
    border: 1px solid #F59E0B;
    border-radius: 12px;
}

QLineEdit#HudInput {
    background-color: rgba(30, 41, 59, 195);
    border: 1px solid rgba(148, 163, 184, 65);
    border-radius: 15px;
    padding: 6px 14px;
    color: #F8FAFC;
    font-size: 13px;
    selection-background-color: #0284C7;
}

QLineEdit#HudInput:focus {
    border: 1px solid #38BDF8;
    background-color: rgba(30, 41, 59, 240);
}

QComboBox#ModeCombo {
    background-color: rgba(30, 41, 59, 210);
    border: 1px solid rgba(129, 140, 248, 85);
    border-radius: 13px;
    padding: 4px 10px;
    color: #E0E7FF;
    font-weight: 600;
    font-size: 12px;
}

QComboBox#ModeCombo:hover {
    border-color: #818CF8;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}

QComboBox QAbstractItemView {
    background-color: #0F172A;
    border: 1px solid #334155;
    selection-background-color: #1E293B;
    color: #F1F5F9;
    padding: 4px;
}

QPushButton {
    background-color: rgba(30, 41, 59, 210);
    border: 1px solid rgba(148, 163, 184, 55);
    border-radius: 14px;
    padding: 5px 11px;
    color: #E2E8F0;
    font-weight: 600;
}

QPushButton:hover {
    background-color: rgba(51, 65, 85, 235);
    border-color: rgba(56, 189, 248, 130);
}

QPushButton:pressed {
    background-color: rgba(15, 23, 42, 255);
}

QPushButton#MicBtn {
    background-color: rgba(14, 165, 233, 45);
    border: 1px solid rgba(56, 189, 248, 140);
    color: #38BDF8;
    font-size: 14px;
    border-radius: 16px;
}

QPushButton#MicBtn[active="true"] {
    background-color: rgba(16, 185, 129, 215);
    border: 1px solid #34D399;
    color: #042F2E;
}

QPushButton#StopBtn {
    background-color: rgba(244, 63, 94, 40);
    border: 1px solid rgba(244, 63, 94, 130);
    color: #FDA4AF;
}

QPushButton#StopBtn:hover {
    background-color: rgba(244, 63, 94, 210);
    color: #FFFFFF;
}

QPushButton#ApproveBtn {
    background-color: #10B981;
    border: none;
    color: #022C22;
    font-weight: 700;
    border-radius: 10px;
    padding: 5px 14px;
}

QPushButton#RejectBtn {
    background-color: #EF4444;
    border: none;
    color: #FFFFFF;
    font-weight: 700;
    border-radius: 10px;
    padding: 5px 14px;
}

QTextEdit#FeedLog {
    background-color: transparent;
    border: none;
    color: #CBD5E1;
    font-size: 12px;
}

QDialog {
    background-color: #0B1120;
}

QTabWidget::pane {
    border: 1px solid #1E293B;
    background-color: #0F172A;
    border-radius: 10px;
    padding: 8px;
}

QTabBar::tab {
    background-color: #1E293B;
    color: #94A3B8;
    padding: 8px 14px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #0284C7;
    color: #FFFFFF;
}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 6px 10px;
    color: #F1F5F9;
}

QCheckBox {
    spacing: 8px;
    color: #E2E8F0;
}
"""


_ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"


def create_skydive_icon(size: int = 64) -> QIcon:
    """Load the Skydive brand icon from assets/ (with programmatic vector fallback)."""
    for fname in ("skydive.ico", "skydive.png"):
        icon_path = _ASSETS_DIR / fname
        if icon_path.exists():
            icon = QIcon(str(icon_path))
            if not icon.isNull():
                return icon

    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#38BDF8"))
    grad.setColorAt(0.55, QColor("#6366F1"))
    grad.setColorAt(1.0, QColor("#A855F7"))

    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen)
    margin = size * 0.08
    painter.drawRoundedRect(
        margin, margin, size - 2 * margin, size - 2 * margin, size * 0.26, size * 0.26
    )

    # Stylized Skydive delta wing / cursor glyph
    path = QPainterPath()
    path.moveTo(QPointF(size * 0.50, size * 0.20))
    path.lineTo(QPointF(size * 0.77, size * 0.73))
    path.lineTo(QPointF(size * 0.50, size * 0.61))
    path.lineTo(QPointF(size * 0.23, size * 0.73))
    path.closeSubpath()

    painter.setBrush(QColor("#FFFFFF"))
    painter.setPen(QPen(QColor("#E0F2FE"), 1.2))
    painter.drawPath(path)
    painter.end()

    return QIcon(pix)
