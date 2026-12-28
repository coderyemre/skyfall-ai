"""Floating Skyfall HUD bar with live steering input, voice control, inline confirmation, and system tray."""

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

from skyfall.config import ProviderMode
from skyfall.core.orchestrator import SkyfallOrchestrator
from skyfall.models.actions import AgentStatus, DesktopAction
from skyfall.platform.win32_utils import (
    apply_win32_toolwindow,
    exclude_window_from_capture,
)
from skyfall.ui.annotation_overlay import AnnotationOverlay
from skyfall.ui.i18n import normalize_ui_language, tr
from skyfall.ui.settings_dialog import SettingsDialog
from skyfall.ui.theme import SKYFALL_STYLESHEET, create_skyfall_icon
from skyfall.ui.waveform_widget import WaveformWidget


class SkyfallHUD(QWidget):
    """Compact floating glassmorphic Skyfall desktop control bar."""

    COLLAPSED_HEIGHT = 94
    EXPANDED_HEIGHT = 310
    HUD_WIDTH = 740

    def __init__(self, orchestrator: SkyfallOrchestrator) -> None:
        super().__init__()
        self.orchestrator = orchestrator
        self._drag_offset: Optional[QPoint] = None
        self._drawer_open = False
        self._lang = normalize_ui_language(getattr(orchestrator.config, "ui_language", "tr"))
        self._last_status_val = AgentStatus.IDLE.value
        self._mic_active = False

        self.setWindowTitle("Skyfall AI")
        self.setWindowIcon(create_skyfall_icon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(SKYFALL_STYLESHEET)

        # Transparent click-through full-screen canvas
        self.overlay = AnnotationOverlay()

        self._build_ui()
        self._setup_tray()
        self._connect_signals()
        self.apply_language(self._lang)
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
        self.settings_btn.setToolTip("Skyfall Ayarları")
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
        self.approve_btn = QPushButton("✓ Onayla")
        self.approve_btn.setObjectName("ApproveBtn")
        self.approve_btn.clicked.connect(lambda: self._resolve_confirm(True))
        self.reject_btn = QPushButton("✕ İptal Et")
        self.reject_btn.setObjectName("RejectBtn")
        self.reject_btn.clicked.connect(lambda: self._resolve_confirm(False))
        c_layout.addWidget(self.confirm_lbl, 1)
        c_layout.addWidget(self.approve_btn)
        c_layout.addWidget(self.reject_btn)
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
        self.clear_ann_btn = QPushButton("Ekran Çizimlerini Temizle")
        self.clear_ann_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        self.clear_ann_btn.clicked.connect(self.overlay.clear_all)
        self.clear_log_btn = QPushButton("Günlüğü Temizle")
        self.clear_log_btn.setStyleSheet("font-size: 11px; padding: 3px 8px;")
        self.clear_log_btn.clicked.connect(self.feed_log.clear)
        drawer_footer.addWidget(self.clear_ann_btn)
        drawer_footer.addStretch()
        drawer_footer.addWidget(self.clear_log_btn)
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
        self.tray_icon = QSystemTrayIcon(create_skyfall_icon(), self)
        self.tray_icon.setToolTip("Skyfall AI — Masaüstü Kontrol Asistanı")

        menu = QMenu()
        self.tray_show_act = QAction("Skyfall Barını Göster / Gizle", self)
        self.tray_show_act.triggered.connect(self.toggle_visibility)
        self.tray_voice_act = QAction("Sesli Kontrolü Başlat / Durdur", self)
        self.tray_voice_act.triggered.connect(self.orchestrator.toggle_microphone)
        self.tray_stop_act = QAction("Acil Durdur (Esc × 2)", self)
        self.tray_stop_act.triggered.connect(self.orchestrator.emergency_stop)
        self.tray_settings_act = QAction("Ayarlar...", self)
        self.tray_settings_act.triggered.connect(self.open_settings)
        self.tray_quit_act = QAction("Çıkış", self)
        self.tray_quit_act.triggered.connect(self._quit_app)

        menu.addAction(self.tray_show_act)
        menu.addAction(self.tray_voice_act)
        menu.addAction(self.tray_stop_act)
        menu.addSeparator()
        menu.addAction(self.tray_settings_act)
        menu.addSeparator()
        menu.addAction(self.tray_quit_act)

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

    def apply_language(self, lang: str) -> None:
        """Dynamically switch all HUD labels, tooltips, modes, and tray menu between Turkish and English."""
        self._lang = normalize_ui_language(lang)
        self.setWindowTitle(tr("app_title", self._lang))
        self.mic_btn.setText(tr("mic_active" if self._mic_active else "mic_idle", self._lang))
        self.mic_btn.setToolTip(tr("mic_tooltip", self._lang))
        self.input_box.setPlaceholderText(tr("input_placeholder", self._lang))

        mode_keys = {
            ProviderMode.GEMINI_LIVE.value: "mode_gemini_live",
            ProviderMode.GEMINI_LIVE_CHAT.value: "mode_gemini_live_chat",
            ProviderMode.GEMINI_VISION.value: "mode_gemini_vision",
            ProviderMode.TURKISH_HYBRID.value: "mode_turkish_hybrid",
            ProviderMode.LOCAL_VLM.value: "mode_local_vlm",
        }
        for i in range(self.mode_combo.count()):
            data = self.mode_combo.itemData(i)
            key = mode_keys.get(str(data))
            if key:
                self.mode_combo.setItemText(i, tr(key, self._lang))

        self.pause_btn.setToolTip(tr("pause_tooltip", self._lang))
        self.stop_btn.setToolTip(tr("stop_tooltip", self._lang))
        self.drawer_btn.setToolTip(tr("drawer_tooltip", self._lang))
        self.settings_btn.setToolTip(tr("settings_tooltip", self._lang))
        self.hide_btn.setToolTip(tr("hide_tooltip", self._lang))
        self.approve_btn.setText(tr("approve_btn", self._lang))
        self.reject_btn.setText(tr("reject_btn", self._lang))
        self.clear_ann_btn.setText(tr("clear_ann_btn", self._lang))
        self.clear_log_btn.setText(tr("clear_log_btn", self._lang))

        if self.tray_icon is not None:
            self.tray_icon.setToolTip(tr("tray_tooltip", self._lang))
            self.tray_show_act.setText(tr("tray_show", self._lang))
            self.tray_voice_act.setText(tr("tray_voice", self._lang))
            self.tray_stop_act.setText(tr("tray_stop", self._lang))
            self.tray_settings_act.setText(tr("tray_settings", self._lang))
            self.tray_quit_act.setText(tr("tray_quit", self._lang))

        self._on_status_changed(self._last_status_val, "")
        if self._last_status_val == AgentStatus.IDLE.value:
            self.last_action_lbl.setText(tr("status_hint", self._lang))

    def _on_mic_state_changed(self, active: bool) -> None:
        self._mic_active = active
        self.mic_btn.setProperty("active", "true" if active else "false")
        self.mic_btn.setText(tr("mic_active" if active else "mic_idle", self._lang))
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _on_status_changed(self, status_val: str, detail: str) -> None:
        self._last_status_val = status_val
        self.waveform.set_status(status_val)
        badge_map = {
            AgentStatus.IDLE.value: (tr("status_idle", self._lang), "#94A3B8"),
            AgentStatus.CONNECTING.value: (tr("status_connecting", self._lang), "#38BDF8"),
            AgentStatus.LISTENING.value: (tr("status_listening", self._lang), "#34D399"),
            AgentStatus.THINKING.value: (tr("status_thinking", self._lang), "#818CF8"),
            AgentStatus.ACTING.value: (tr("status_acting", self._lang), "#38BDF8"),
            AgentStatus.HUMAN_TAKEOVER.value: (tr("status_takeover", self._lang), "#FBBF24"),
            AgentStatus.WAITING_CONFIRMATION.value: (tr("status_confirm", self._lang), "#F59E0B"),
            AgentStatus.PAUSED.value: (tr("status_paused", self._lang), "#CBD5E1"),
            AgentStatus.ERROR.value: (tr("status_error", self._lang), "#FB7185"),
        }
        title, color = badge_map.get(status_val, (tr("status_default", self._lang), "#94A3B8"))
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
            prefix = f'<span style="color:#38BDF8; font-weight:700;">{tr("role_user", self._lang)}</span>'
        elif role == "assistant":
            prefix = f'<span style="color:#34D399; font-weight:700;">{tr("role_assistant", self._lang)}</span>'
        else:
            prefix = f'<span style="color:#94A3B8; font-weight:700;">{tr("role_system", self._lang)}</span>'
        safe_text = html.escape(text).replace("\n", "<br>")
        self.feed_log.append(f"{prefix} {safe_text}")
        self.last_action_lbl.setText(text[:85])

    def _on_action_logged(self, summary: str) -> None:
        safe_summary = html.escape(summary)
        self.feed_log.append(f'<span style="color:#A5B4FC;">{safe_summary}</span>')
        self.last_action_lbl.setText(summary[:85])

    def _on_confirmation_requested(self, action: DesktopAction) -> None:
        self.confirm_lbl.setText(f"{tr('confirm_prefix', self._lang)} {action.summary(self._lang)}")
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
            f'<span style="color:#FB7185; font-weight:700;">{tr("role_error", self._lang)}</span> {safe_msg}'
        )
        if not self._drawer_open:
            self.toggle_drawer()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.orchestrator.config, self.orchestrator.capturer, self)
        if dlg.exec():
            updated = dlg.result_config()
            self.orchestrator.apply_config(updated)
            self.apply_language(updated.ui_language)
            idx = self.mode_combo.findData(updated.provider.value)
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
            self._on_transcript_added("system", tr("settings_saved", self._lang))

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
