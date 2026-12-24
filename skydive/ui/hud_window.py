"""Floating Skydive HUD bar with live steering input, voice control, inline confirmation, and system tray."""

from __future__ import annotations

import html
from typing import Optional

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from skydive.config import ProviderMode
from skydive.core.orchestrator import SkydiveOrchestrator
from skydive.models.actions import AgentStatus, DesktopAction
from skydive.platform.win32_utils import (
    apply_win32_toolwindow,
    exclude_window_from_capture,
)
from skydive.ui.annotation_overlay import AnnotationOverlay
from skydive.ui.settings_dialog import SettingsDialog
from skydive.ui.theme import SKYDIVE_STYLESHEET, create_skydive_icon
from skydive.ui.waveform_widget import WaveformWidget


class SkydiveHUD(QWidget):
    """Compact floating glassmorphic Skydive desktop control bar."""

    COLLAPSED_HEIGHT = 94
    EXPANDED_HEIGHT = 310
    HUD_WIDTH = 740

    def __init__(self, orchestrator: SkydiveOrchestrator) -> None:
        super().__init__()
        self.orchestrator = orchestrator
        self._drag_offset: Optional[QPoint] = None
        self._drawer_open = False

        self.setWindowTitle("Skydive AI")
        self.setWindowIcon(create_skydive_icon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(SKYDIVE_STYLESHEET)

        # Transparent click-through full-screen canvas
        self.overlay = AnnotationOverlay()

        self._build_ui()
        self._setup_tray()
        self._connect_signals()
        self._position_top_center()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            hwnd = int(self.winId())
            apply_win32_toolwindow(hwnd)
            exclude_window_from_capture(hwnd)
            self.orchestrator.set_hud_hwnd(hwnd)
        except Exception:
            pass

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(0)

        self.container = QFrame(self)
        self.container.setObjectName("HudContainer")
        vbox = QVBoxLayout(self.container)
        vbox.setContentsMargins(14, 10, 14, 10)
        vbox.setSpacing(6)

        # --- Row 1: Main Pill Controls ---
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.waveform = WaveformWidget(self.container)
        top_row.addWidget(self.waveform)

        self.mic_btn = QPushButton("🎙 Ses")
        self.mic_btn.setObjectName("MicBtn")
        self.mic_btn.setProperty("active", "false")
        self.mic_btn.setToolTip("Canlı sesli kontrolü başlat / durdur")
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.clicked.connect(self.orchestrator.toggle_microphone)
        top_row.addWidget(self.mic_btn)

        self.input_box = QLineEdit()
        self.input_box.setObjectName("HudInput")
        self.input_box.setPlaceholderText(
            "Konuşun veya komut yazın... (Çalışırken yönlendirebilirsiniz • Çift Esc: Durdur)"
        )
        self.input_box.returnPressed.connect(self._on_submit_text)
        top_row.addWidget(self.input_box, 1)

        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName("ModeCombo")
        self.mode_combo.addItem("⚡ Gemini Live", ProviderMode.GEMINI_LIVE.value)
        self.mode_combo.addItem("💬 Live Sohbet", ProviderMode.GEMINI_LIVE_CHAT.value)
        self.mode_combo.addItem("👁 Gemini Vision", ProviderMode.GEMINI_VISION.value)
        self.mode_combo.addItem("🇹🇷 Yerli Hibrit", ProviderMode.TURKISH_HYBRID.value)
        self.mode_combo.addItem("🖥 Yerel Model", ProviderMode.LOCAL_VLM.value)
        idx = self.mode_combo.findData(self.orchestrator.config.provider.value)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top_row.addWidget(self.mode_combo)

        self.pause_btn = QPushButton("⏸")
        self.pause_btn.setFixedWidth(34)
        self.pause_btn.setToolTip("Duraklat / Devam Et")
        self.pause_btn.clicked.connect(self.orchestrator.toggle_pause)
        top_row.addWidget(self.pause_btn)

        self.stop_btn = QPushButton("■")
        self.stop_btn.setObjectName("StopBtn")
        self.stop_btn.setFixedWidth(34)
        self.stop_btn.setToolTip("Acil Durdur (Esc × 2)")
        self.stop_btn.clicked.connect(self.orchestrator.emergency_stop)
        top_row.addWidget(self.stop_btn)

        self.drawer_btn = QPushButton("▾")
        self.drawer_btn.setFixedWidth(32)
        self.drawer_btn.setToolTip("Canlı İşlem Akışını Aç / Kapat")
        self.drawer_btn.clicked.connect(self.toggle_drawer)
        top_row.addWidget(self.drawer_btn)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setFixedWidth(34)
        self.settings_btn.setToolTip("Skydive Ayarları")
        self.settings_btn.clicked.connect(self.open_settings)
        top_row.addWidget(self.settings_btn)

        self.hide_btn = QPushButton("✕")
        self.hide_btn.setFixedWidth(30)
        self.hide_btn.setToolTip("Sistem Tepsisine Küçült (Ctrl+Shift+Space ile geri açılır)")
        self.hide_btn.clicked.connect(self.hide)
        top_row.addWidget(self.hide_btn)

        vbox.addLayout(top_row)

        # --- Row 2: Compact Live Status Strip ---
        status_row = QHBoxLayout()
        status_row.setContentsMargins(6, 0, 6, 0)
        self.status_badge = QLabel("● Hazır")
        self.status_badge.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600;")
        self.last_action_lbl = QLabel("Ctrl+Shift+Space: Aç/Gizle • Fareyi oynat: Devral • Esc×2: Durdur")
        self.last_action_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        self.last_action_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        status_row.addWidget(self.status_badge)
        status_row.addWidget(self.last_action_lbl, 1)
        vbox.addLayout(status_row)

        # --- Row 3: Inline Destructive Action Confirmation Banner (hidden until needed) ---
        self.confirm_banner = QFrame(self.container)
        self.confirm_banner.setObjectName("ConfirmBanner")
        c_layout = QHBoxLayout(self.confirm_banner)
        c_layout.setContentsMargins(12, 8, 12, 8)
        self.confirm_lbl = QLabel("Kritik işlem onayı bekleniyor...")
        self.confirm_lbl.setWordWrap(True)
        self.confirm_lbl.setStyleSheet("color: #FEF3C7; font-weight: 600; font-size: 12px;")
        approve_btn = QPushButton("✓ Onayla")
        approve_btn.setObjectName("ApproveBtn")
        approve_btn.clicked.connect(lambda: self._resolve_confirm(True))
        reject_btn = QPushButton("✕ İptal Et")
        reject_btn.setObjectName("RejectBtn")
        reject_btn.clicked.connect(lambda: self._resolve_confirm(False))
        c_layout.addWidget(self.confirm_lbl, 1)
        c_layout.addWidget(approve_btn)
        c_layout.addWidget(reject_btn)
        self.confirm_banner.setVisible(False)
        vbox.addWidget(self.confirm_banner)

        # --- Row 4: Collapsible Live Transcript & Action Drawer ---
        self.drawer_frame = QFrame(self.container)
        self.drawer_frame.setObjectName("DrawerFrame")
        d_layout = QVBoxLayout(self.drawer_frame)
        d_layout.setContentsMargins(10, 8, 10, 8)
        d_layout.setSpacing(4)

        self.feed_log = QTextEdit()
        self.feed_log.setObjectName("FeedLog")
        self.feed_log.setReadOnly(True)
        d_layout.addWidget(self.feed_log, 1)

        drawer_footer = QHBoxLayout()
        clear_ann_btn = QPushButton("Ekran Çizimlerini Temizle")
        clear_ann_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        clear_ann_btn.clicked.connect(self.overlay.clear_all)
        clear_log_btn = QPushButton("Günlüğü Temizle")
        clear_log_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        clear_log_btn.clicked.connect(self.feed_log.clear)
        drawer_footer.addWidget(clear_ann_btn)
        drawer_footer.addStretch()
        drawer_footer.addWidget(clear_log_btn)
        d_layout.addLayout(drawer_footer)

        self.drawer_frame.setVisible(False)
        vbox.addWidget(self.drawer_frame, 1)

        outer.addWidget(self.container)
        self._refresh_window_height()

        # Local Esc shortcut when HUD itself is focused
        esc_shortcut = QShortcut(QKeySequence("Escape"), self)
        esc_shortcut.activated.connect(self.orchestrator.safety_monitor.record_esc_press)

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = None
            return
        self.tray_icon = QSystemTrayIcon(create_skydive_icon(), self)
        self.tray_icon.setToolTip("Skydive AI — Masaüstü Kontrol Asistanı")

        menu = QMenu()
        show_act = QAction("Skydive Barını Göster / Gizle", self)
        show_act.triggered.connect(self.toggle_visibility)
        voice_act = QAction("Sesli Kontrolü Başlat / Durdur", self)
        voice_act.triggered.connect(self.orchestrator.toggle_microphone)
        stop_act = QAction("Acil Durdur (Esc × 2)", self)
        stop_act.triggered.connect(self.orchestrator.emergency_stop)
        settings_act = QAction("Ayarlar...", self)
        settings_act.triggered.connect(self.open_settings)
        quit_act = QAction("Çıkış", self)
        quit_act.triggered.connect(self._quit_app)

        menu.addAction(show_act)
        menu.addAction(voice_act)
        menu.addAction(stop_act)
        menu.addSeparator()
        menu.addAction(settings_act)
        menu.addSeparator()
        menu.addAction(quit_act)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(
            lambda reason: self.toggle_visibility()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray_icon.show()

    def _connect_signals(self) -> None:
        orch = self.orchestrator
        orch.status_changed.connect(self._on_status_changed)
        orch.transcript_added.connect(self._on_transcript_added)
        orch.action_logged.connect(self._on_action_logged)
        orch.annotation_requested.connect(self.overlay.add_annotation)
        orch.annotations_cleared.connect(self.overlay.clear_all)
        orch.audio_level_changed.connect(self.waveform.set_audio_level)
        orch.mic_state_changed.connect(self._on_mic_state_changed)
        orch.confirmation_requested.connect(self._on_confirmation_requested)
        orch.toggle_hud_requested.connect(self.toggle_visibility)
        orch.error_occurred.connect(self._on_error)

    def _position_top_center(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.HUD_WIDTH) // 2
            y = geo.y() + 18
            self.move(max(0, x), max(0, y))

    def _refresh_window_height(self) -> None:
        extra_confirm = 56 if self.confirm_banner.isVisible() else 0
        base_h = self.EXPANDED_HEIGHT if self._drawer_open else self.COLLAPSED_HEIGHT
        self.setFixedSize(self.HUD_WIDTH, base_h + extra_confirm)

    def toggle_drawer(self) -> None:
        self._drawer_open = not self._drawer_open
        self.drawer_frame.setVisible(self._drawer_open)
        self.drawer_btn.setText("▴" if self._drawer_open else "▾")
        self._refresh_window_height()

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.input_box.setFocus()

    def _on_submit_text(self) -> None:
        txt = self.input_box.text().strip()
        if not txt:
            return
        self.input_box.clear()
        self.input_box.clearFocus()
        self.orchestrator.submit_text_instruction(txt)

    def _on_mode_changed(self) -> None:
        mode = ProviderMode(self.mode_combo.currentData())
        self.orchestrator.set_provider_mode(mode)

    def _on_mic_state_changed(self, active: bool) -> None:
        self.mic_btn.setProperty("active", "true" if active else "false")
        self.mic_btn.setText("⏹ Dinliyor" if active else "🎙 Ses")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _on_status_changed(self, status_val: str, detail: str) -> None:
        self.waveform.set_status(status_val)
        badge_map = {
            AgentStatus.IDLE.value: ("● Hazır", "#94A3B8"),
            AgentStatus.CONNECTING.value: ("◌ Bağlanıyor...", "#38BDF8"),
            AgentStatus.LISTENING.value: ("◉ Dinliyor", "#34D399"),
            AgentStatus.THINKING.value: ("◈ Düşünüyor", "#818CF8"),
            AgentStatus.ACTING.value: ("⚡ Uyguluyor", "#38BDF8"),
            AgentStatus.HUMAN_TAKEOVER.value: ("🤚 Kontrol Sizde", "#FBBF24"),
            AgentStatus.WAITING_CONFIRMATION.value: ("⚠ Onay Bekliyor", "#F59E0B"),
            AgentStatus.PAUSED.value: ("⏸ Duraklatıldı", "#CBD5E1"),
            AgentStatus.ERROR.value: ("✖ Hata", "#FB7185"),
        }
        title, color = badge_map.get(status_val, ("● Durum", "#94A3B8"))
        self.status_badge.setText(title)
        self.status_badge.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: 700;"
        )
        self.pause_btn.setText(
            "▶"
            if status_val in (AgentStatus.PAUSED.value, AgentStatus.HUMAN_TAKEOVER.value)
            else "⏸"
        )
        if detail:
            self.last_action_lbl.setText(detail[:85])

    def _on_transcript_added(self, role: str, text: str) -> None:
        if role == "user":
            prefix = '<span style="color:#38BDF8; font-weight:700;">Siz:</span>'
        elif role == "assistant":
            prefix = '<span style="color:#34D399; font-weight:700;">Skydive:</span>'
        else:
            prefix = '<span style="color:#94A3B8; font-weight:700;">Sistem:</span>'
        safe_text = html.escape(text).replace("\n", "<br>")
        self.feed_log.append(f"{prefix} {safe_text}")
        self.last_action_lbl.setText(text[:85])

    def _on_action_logged(self, summary: str) -> None:
        safe_summary = html.escape(summary)
        self.feed_log.append(f'<span style="color:#A5B4FC;">{safe_summary}</span>')
        self.last_action_lbl.setText(summary[:85])

    def _on_confirmation_requested(self, action: DesktopAction) -> None:
        self.confirm_lbl.setText(f"⚠️ Onay Gerekiyor: {action.summary_tr()}")
        self.confirm_banner.setVisible(True)
        self._refresh_window_height()
        if not self.isVisible():
            self.show()

    def _resolve_confirm(self, approved: bool) -> None:
        self.confirm_banner.setVisible(False)
        self._refresh_window_height()
        self.orchestrator.resolve_confirmation(approved)

    def _on_error(self, message: str) -> None:
        self._on_status_changed(AgentStatus.ERROR.value, message)
        safe_msg = html.escape(message).replace("\n", "<br>")
        self.feed_log.append(
            f'<span style="color:#FB7185; font-weight:700;">Hata:</span> {safe_msg}'
        )
        if not self._drawer_open:
            self.toggle_drawer()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.orchestrator.config, self.orchestrator.capturer, self)
        if dlg.exec():
            updated = dlg.result_config()
            self.orchestrator.apply_config(updated)
            idx = self.mode_combo.findData(updated.provider.value)
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
            self._on_transcript_added("system", "Ayarlar kaydedildi ve uygulandı.")

    def _quit_app(self) -> None:
        self.overlay.close()
        if self.tray_icon:
            self.tray_icon.hide()
        self.orchestrator.shutdown()
        QApplication.quit()

    # --- Frameless Window Dragging ---
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def closeEvent(self, event) -> None:
        self._quit_app()
        super().closeEvent(event)
