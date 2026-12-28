"""Fully bilingual (EN/TR) tabbed dark-mode Settings dialog for Skyfall AI."""

from __future__ import annotations

import asyncio
import threading
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from skyfall.audio.local_voice import LocalTTSSpeaker, download_piper_turkish_voice
from skyfall.config import (
    CoordinateFormat,
    LocalTTSEngine,
    MouseSpeed,
    SkyfallConfig,
)
from skyfall.providers.local_vlm import discover_local_models, pull_ollama_model
from skyfall.providers.model_catalog import (
    EDGE_TURKISH_VOICES,
    SERVER_PRESETS,
    TURKISH_PIPER_VOICES,
    TURKISH_WHISPER_PRESETS,
    CatalogModel,
    get_catalog_by_role,
    get_server_preset,
)
from skyfall.ui.i18n import normalize_ui_language, tr
from skyfall.vision.screen_capture import ScreenCapturer


class SettingsDialog(QDialog):
    """Comprehensive bilingual configuration dialog for Gemini, Hybrid Planners, Local VLMs, Voice, and Safety."""

    models_discovered = Signal(str, list)  # (target: "planner"|"vlm", models)
    pull_progress = Signal(str, str, int)  # (target, status_msg, percent)
    pull_finished = Signal(str, bool, str)  # (target, ok, model_tag)
    piper_progress = Signal(str)
    piper_finished = Signal(bool, str, str)  # (ok, exe_or_err, onnx_path)

    def __init__(
        self,
        config: SkyfallConfig,
        capturer: ScreenCapturer,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._config = config.model_copy(deep=True)
        self._lang = normalize_ui_language(getattr(self._config, "ui_language", "en"))
        self.setMinimumSize(660, 650)
        self._capturer = capturer
        self._pull_cancel_flags = {"planner": False, "vlm": False}
        self._monitors_cache = self._capturer.list_monitors()

        self.models_discovered.connect(self._on_models_discovered)
        self.pull_progress.connect(self._on_pull_progress)
        self.pull_finished.connect(self._on_pull_finished)
        self.piper_progress.connect(self._on_piper_progress)
        self.piper_finished.connect(self._on_piper_finished)
        self._build_ui()
        self._retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)

        lang_row = QHBoxLayout()
        self.ui_lang_lbl = QLabel()
        self.ui_lang_combo = QComboBox()
        self.ui_lang_combo.addItem("🇬🇧 English", "en")
        self.ui_lang_combo.addItem("🇹🇷 Türkçe", "tr")
        idx_lang = self.ui_lang_combo.findData(self._lang)
        if idx_lang >= 0:
            self.ui_lang_combo.setCurrentIndex(idx_lang)
        self.ui_lang_combo.currentIndexChanged.connect(self._on_ui_lang_preview)
        lang_row.addWidget(self.ui_lang_lbl)
        lang_row.addWidget(self.ui_lang_combo)
        lang_row.addStretch()
        root.addLayout(lang_row)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_gemini_tab(), "")
        self.tabs.addTab(self._build_turkish_tab(), "")
        self.tabs.addTab(self._build_local_tab(), "")
        self.tabs.addTab(self._build_voice_tab(), "")
        self.tabs.addTab(self._build_safety_tab(), "")
        root.addWidget(self.tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton()
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton()
        self.save_btn.setObjectName("ApproveBtn")
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

    def _on_ui_lang_preview(self) -> None:
        self._lang = normalize_ui_language(str(self.ui_lang_combo.currentData() or "en"))
        self._retranslate_ui()

    def _retranslate_combo_items(self, combo: QComboBox, mapping: dict[str, str]) -> None:
        for i in range(combo.count()):
            data = str(combo.itemData(i))
            if data in mapping:
                combo.setItemText(i, tr(mapping[data], self._lang))

    def _retranslate_ui(self) -> None:
        L = self._lang
        self.setWindowTitle(tr("settings_title", L))
        self.ui_lang_lbl.setText(tr("ui_lang_label", L))

        for i, key in enumerate(("tab_gemini", "tab_turkish", "tab_local", "tab_voice", "tab_safety")):
            self.tabs.setTabText(i, tr(key, L))

        self.cancel_btn.setText(tr("btn_cancel", L))
        self.save_btn.setText(tr("btn_save", L))

        # Tab 1: Gemini
        self.lbl_api_key.setText(tr("lbl_api_key", L))
        self.api_key_edit.setPlaceholderText(tr("ph_api_key", L))
        self.gemini_key_show_btn.setText(tr("btn_show", L))
        self.lbl_live_model.setText(tr("lbl_live_model", L))
        self.lbl_vision_model.setText(tr("lbl_vision_model", L))
        self.lbl_live_voice.setText(tr("lbl_live_voice", L))
        self.lbl_live_fps.setText(tr("lbl_live_fps", L))
        self.chk_live_max_perf.setText(tr("chk_live_max_perf", L))
        self.chk_live_max_perf.setToolTip(tr("tip_live_max_perf", L))
        self.chk_request_saver.setText(tr("chk_request_saver", L))
        self.chk_request_saver.setToolTip(tr("tip_request_saver", L))
        self.lbl_rpm_limit.setText(tr("lbl_rpm_limit", L))
        self.gemini_hint_lbl.setText(tr("gemini_hint", L))

        # Tab 2: Hybrid / Domestic Planner
        self.lbl_tr_catalog.setText(tr("lbl_tr_catalog", L))
        self.assign_planner_btn.setText(tr("btn_assign_planner", L))
        self.planner_pull_btn.setText(tr("btn_pull_ollama", L))
        self.copy_cmd_btn.setText(tr("btn_copy_cmd", L))
        self.planner_status_lbl.setText(tr("planner_status_default", L))
        self.lbl_planner_server.setText(tr("lbl_planner_server", L))
        self.lbl_planner_url.setText(tr("lbl_planner_url", L))
        self.lbl_planner_key.setText(tr("lbl_planner_key", L))
        self.planner_key_edit.setPlaceholderText(tr("ph_planner_key", L))
        self.planner_key_show_btn.setText(tr("btn_show", L))
        self.lbl_planner_model.setText(tr("lbl_planner_model", L))
        self.planner_scan_btn.setText(tr("btn_scan", L))
        self.chk_fast_tr_router.setText(tr("chk_fast_tr_router", L))
        self._update_tr_catalog_info()

        # Tab 3: Local Vision (VLM)
        self.lbl_quick_server.setText(tr("lbl_quick_server", L))
        self.lbl_local_url.setText(tr("lbl_local_url", L))
        self.lbl_local_key.setText(tr("lbl_local_key", L))
        self.local_key_edit.setPlaceholderText(tr("ph_local_key", L))
        self.local_key_show_btn.setText(tr("btn_show", L))
        self.lbl_local_model.setText(tr("lbl_local_model", L))
        self.scan_btn.setText(tr("btn_scan", L))
        self.vlm_pull_btn.setText(tr("btn_pull_ollama", L))
        self.lbl_coord_scale.setText(tr("lbl_coord_scale", L))
        self._retranslate_combo_items(
            self.coord_combo,
            {
                CoordinateFormat.AUTO.value: "coord_auto",
                CoordinateFormat.NORM_1000.value: "coord_norm_1000",
                CoordinateFormat.NORM_1.value: "coord_norm_1",
                CoordinateFormat.IMAGE_PX.value: "coord_image_px",
            },
        )
        self.chk_disable_thinking.setText(tr("chk_disable_thinking", L))
        self.scan_status_lbl.setText(tr("local_hint", L))

        # Tab 4: Voice & TTS
        self.lbl_whisper_model.setText(tr("lbl_whisper_model", L))
        self.whisper_hint_lbl.setText(tr("whisper_hint", L))
        self.lbl_compute_device.setText(tr("lbl_compute_device", L))
        self._retranslate_combo_items(
            self.whisper_dev_combo,
            {
                "auto": "dev_auto",
                "cuda": "dev_cuda",
                "cpu": "dev_cpu",
            },
        )
        self.lbl_speech_lang.setText(tr("lbl_speech_lang", L))
        self.lang_edit.setPlaceholderText(tr("ph_speech_lang", L))
        self.chk_echo_protection.setText(tr("chk_echo_protection", L))
        self.chk_echo_protection.setToolTip(tr("tip_echo_protection", L))
        self.lbl_whisper_prompt.setText(tr("lbl_whisper_prompt", L))
        self.lbl_tts_engine.setText(tr("lbl_tts_engine", L))
        self._retranslate_combo_items(
            self.tts_combo,
            {
                LocalTTSEngine.EDGE_NEURAL.value: "tts_edge",
                LocalTTSEngine.PIPER.value: "tts_piper",
                LocalTTSEngine.PYTTSX3.value: "tts_sapi",
                LocalTTSEngine.DISABLED.value: "tts_disabled",
            },
        )
        self.lbl_edge_voice.setText(tr("lbl_edge_voice", L))
        self.lbl_piper_preset.setText(tr("lbl_piper_preset", L))
        self.piper_install_btn.setText(tr("btn_install_piper", L))
        self.test_tts_btn.setText(tr("btn_test_tts", L))
        self.lbl_piper_exe.setText(tr("lbl_piper_exe", L))
        self.piper_exe_edit.setPlaceholderText(tr("ph_piper_exe", L))
        self.lbl_piper_model.setText(tr("lbl_piper_model", L))
        self.piper_model_edit.setPlaceholderText(tr("ph_piper_model", L))

        # Tab 5: Control & Safety
        self.lbl_monitor.setText(tr("lbl_monitor", L))
        for i, mon in enumerate(self._monitors_cache):
            self.monitor_combo.setItemText(
                i,
                tr("display_label", L, idx=mon["index"], w=mon["width"], h=mon["height"]),
            )
        self.lbl_mouse_speed.setText(tr("lbl_mouse_speed", L))
        self._retranslate_combo_items(
            self.speed_combo,
            {
                MouseSpeed.FAST.value: "speed_fast",
                MouseSpeed.NORMAL.value: "speed_normal",
                MouseSpeed.SLOW.value: "speed_slow",
                MouseSpeed.INSTANT.value: "speed_instant",
            },
        )
        self.lbl_max_steps.setText(tr("lbl_max_steps", L))
        self.chk_annotations.setText(tr("chk_annotations", L))
        self.chk_takeover.setText(tr("chk_takeover", L))
        self.chk_autoresume.setText(tr("chk_autoresume", L))
        self.chk_confirm.setText(tr("chk_confirm", L))
        self.lbl_custom_prompt.setText(tr("lbl_custom_prompt", L))

    # ------------------------------------------------------------------
    # Tab 1: Gemini
    # ------------------------------------------------------------------
    def _build_gemini_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.lbl_api_key = QLabel()
        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit(self._config.gemini_api_key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_show_btn = QPushButton()
        self.gemini_key_show_btn.setCheckable(True)
        self.gemini_key_show_btn.toggled.connect(
            lambda checked: self.api_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.gemini_key_show_btn)
        form.addRow(self.lbl_api_key, key_row)

        self.lbl_live_model = QLabel()
        self.live_model_combo = QComboBox()
        self.live_model_combo.setEditable(True)
        self.live_model_combo.addItem("gemini-4-live")
        self.live_model_combo.setCurrentText(self._config.gemini_live_model)
        form.addRow(self.lbl_live_model, self.live_model_combo)

        self.lbl_vision_model = QLabel()
        self.vision_model_combo = QComboBox()
        self.vision_model_combo.setEditable(True)
        for m in [
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "gemini-4-carbon",
        ]:
            self.vision_model_combo.addItem(m)
        self.vision_model_combo.setCurrentText(self._config.gemini_vision_model)
        form.addRow(self.lbl_vision_model, self.vision_model_combo)

        self.lbl_live_voice = QLabel()
        self.voice_combo = QComboBox()
        for v in ["Aoede", "Puck", "Charon", "Kore", "Fenrir"]:
            self.voice_combo.addItem(v)
        self.voice_combo.setCurrentText(self._config.gemini_voice)
        form.addRow(self.lbl_live_voice, self.voice_combo)

        self.lbl_live_fps = QLabel()
        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(0.5, 4.0)
        self.fps_spin.setSingleStep(0.5)
        self.fps_spin.setSuffix(" FPS")
        self.fps_spin.setValue(self._config.live_screen_fps)
        form.addRow(self.lbl_live_fps, self.fps_spin)

        self.chk_live_max_perf = QCheckBox()
        self.chk_live_max_perf.setChecked(self._config.live_max_performance_mode)
        form.addRow(self.chk_live_max_perf)

        self.chk_request_saver = QCheckBox()
        self.chk_request_saver.setChecked(self._config.request_saver_mode)
        form.addRow(self.chk_request_saver)

        self.lbl_rpm_limit = QLabel()
        self.rpm_limit_spin = QSpinBox()
        self.rpm_limit_spin.setRange(3, 60)
        self.rpm_limit_spin.setSuffix(" RPM")
        self.rpm_limit_spin.setValue(self._config.request_saver_rpm_limit)
        self.rpm_limit_spin.setEnabled(self._config.request_saver_mode)
        self.chk_request_saver.toggled.connect(self.rpm_limit_spin.setEnabled)
        form.addRow(self.lbl_rpm_limit, self.rpm_limit_spin)

        self.gemini_hint_lbl = QLabel()
        self.gemini_hint_lbl.setWordWrap(True)
        self.gemini_hint_lbl.setStyleSheet("color: #94A3B8; font-size: 12px; padding-top: 6px;")
        form.addRow(self.gemini_hint_lbl)
        return w

    # ------------------------------------------------------------------
    # Tab 2: Hybrid / Domestic Planner (Planner / EVREN / Catalog)
    # ------------------------------------------------------------------
    def _build_turkish_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.lbl_tr_catalog = QLabel()
        self.tr_catalog_combo = QComboBox()
        for item in get_catalog_by_role("planner"):
            self.tr_catalog_combo.addItem(item.display_name, item)
        self.tr_catalog_combo.currentIndexChanged.connect(self._update_tr_catalog_info)
        form.addRow(self.lbl_tr_catalog, self.tr_catalog_combo)

        self.tr_catalog_info_lbl = QLabel("")
        self.tr_catalog_info_lbl.setWordWrap(True)
        self.tr_catalog_info_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px; padding: 2px 0;")
        form.addRow("", self.tr_catalog_info_lbl)

        cat_actions = QHBoxLayout()
        self.assign_planner_btn = QPushButton()
        self.assign_planner_btn.clicked.connect(self._assign_selected_tr_model)
        self.planner_pull_btn = QPushButton()
        self.planner_pull_btn.clicked.connect(lambda: self._start_ollama_pull("planner"))
        self.copy_cmd_btn = QPushButton()
        self.copy_cmd_btn.clicked.connect(self._copy_selected_tr_command)
        cat_actions.addWidget(self.assign_planner_btn)
        cat_actions.addWidget(self.planner_pull_btn)
        cat_actions.addWidget(self.copy_cmd_btn)
        form.addRow("", cat_actions)

        self.planner_pull_bar = QProgressBar()
        self.planner_pull_bar.setRange(0, 100)
        self.planner_pull_bar.setVisible(False)
        form.addRow("", self.planner_pull_bar)

        self.planner_status_lbl = QLabel()
        self.planner_status_lbl.setWordWrap(True)
        self.planner_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow("", self.planner_status_lbl)

        self.lbl_planner_server = QLabel()
        preset_row = QHBoxLayout()
        for preset_id, short_label in (
            ("ollama", "Ollama"),
            ("lm_studio", "LM Studio"),
            ("vllm", "vLLM"),
            ("evren", "🇹🇷 SSB EVREN"),
        ):
            btn = QPushButton(short_label)
            btn.clicked.connect(lambda _=False, pid=preset_id: self._apply_server_preset("planner", pid))
            preset_row.addWidget(btn)
        form.addRow(self.lbl_planner_server, preset_row)

        self.lbl_planner_url = QLabel()
        self.planner_url_edit = QLineEdit(self._config.turkish_planner_base_url)
        form.addRow(self.lbl_planner_url, self.planner_url_edit)

        self.lbl_planner_key = QLabel()
        pk_row = QHBoxLayout()
        self.planner_key_edit = QLineEdit(self._config.turkish_planner_api_key)
        self.planner_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.planner_key_show_btn = QPushButton()
        self.planner_key_show_btn.setCheckable(True)
        self.planner_key_show_btn.toggled.connect(
            lambda checked: self.planner_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        pk_row.addWidget(self.planner_key_edit, 1)
        pk_row.addWidget(self.planner_key_show_btn)
        form.addRow(self.lbl_planner_key, pk_row)

        self.lbl_planner_model = QLabel()
        pmodel_row = QHBoxLayout()
        self.planner_model_combo = QComboBox()
        self.planner_model_combo.setEditable(True)
        for item in get_catalog_by_role("planner"):
            self.planner_model_combo.addItem(item.model_tag)
        self.planner_model_combo.setCurrentText(self._config.turkish_planner_model)
        self.planner_scan_btn = QPushButton()
        self.planner_scan_btn.clicked.connect(lambda: self._scan_models("planner"))
        pmodel_row.addWidget(self.planner_model_combo, 1)
        pmodel_row.addWidget(self.planner_scan_btn)
        form.addRow(self.lbl_planner_model, pmodel_row)

        self.chk_fast_tr_router = QCheckBox()
        self.chk_fast_tr_router.setChecked(self._config.fast_turkish_router_enabled)
        form.addRow(self.chk_fast_tr_router)
        return w

    def _update_tr_catalog_info(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if not item:
            return
        cat_badge = tr("cat_badge_domestic" if item.category == "yerli" else "cat_badge_tuned", self._lang)
        think_badge = tr("cat_think_badge", self._lang) if item.supports_thinking else ""
        self.tr_catalog_info_lbl.setText(
            tr(
                "cat_info_tpl",
                self._lang,
                badge=cat_badge,
                dev=item.developer,
                vram=item.min_vram_gb,
                think=think_badge,
                tag=item.model_tag,
                desc=item.description,
            )
        )
        self.planner_pull_btn.setEnabled(item.ollama_pullable)

    def _assign_selected_tr_model(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if item:
            self.planner_model_combo.setCurrentText(item.model_tag)
            self.planner_status_lbl.setText(tr("planner_assigned", self._lang, name=item.display_name))

    def _copy_selected_tr_command(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if not item:
            return
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(item.pull_command)
        self.planner_status_lbl.setText(tr("copied_cmd", self._lang, cmd=item.pull_command))

    # ------------------------------------------------------------------
    # Tab 3: Local Vision Models (VLM)
    # ------------------------------------------------------------------
    def _build_local_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.lbl_quick_server = QLabel()
        preset_row = QHBoxLayout()
        for preset in SERVER_PRESETS:
            short = preset.label.split("(")[0].strip()
            if preset.id == "evren":
                short = "🇹🇷 EVREN"
            btn = QPushButton(short)
            btn.setToolTip(preset.note)
            btn.clicked.connect(lambda _=False, pid=preset.id: self._apply_server_preset("vlm", pid))
            preset_row.addWidget(btn)
        form.addRow(self.lbl_quick_server, preset_row)

        self.lbl_local_url = QLabel()
        self.local_url_edit = QLineEdit(self._config.local_base_url)
        form.addRow(self.lbl_local_url, self.local_url_edit)

        self.lbl_local_key = QLabel()
        vk_row = QHBoxLayout()
        self.local_key_edit = QLineEdit(self._config.local_api_key)
        self.local_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.local_key_show_btn = QPushButton()
        self.local_key_show_btn.setCheckable(True)
        self.local_key_show_btn.toggled.connect(
            lambda checked: self.local_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        vk_row.addWidget(self.local_key_edit, 1)
        vk_row.addWidget(self.local_key_show_btn)
        form.addRow(self.lbl_local_key, vk_row)

        self.lbl_local_model = QLabel()
        model_row = QHBoxLayout()
        self.local_model_combo = QComboBox()
        self.local_model_combo.setEditable(True)
        for item in get_catalog_by_role("vision"):
            self.local_model_combo.addItem(item.model_tag)
        self.local_model_combo.setCurrentText(self._config.local_model)

        self.scan_btn = QPushButton()
        self.scan_btn.clicked.connect(lambda: self._scan_models("vlm"))
        self.vlm_pull_btn = QPushButton()
        self.vlm_pull_btn.clicked.connect(lambda: self._start_ollama_pull("vlm"))
        model_row.addWidget(self.local_model_combo, 1)
        model_row.addWidget(self.scan_btn)
        model_row.addWidget(self.vlm_pull_btn)
        form.addRow(self.lbl_local_model, model_row)

        self.vlm_pull_bar = QProgressBar()
        self.vlm_pull_bar.setRange(0, 100)
        self.vlm_pull_bar.setVisible(False)
        form.addRow("", self.vlm_pull_bar)

        self.lbl_coord_scale = QLabel()
        self.coord_combo = QComboBox()
        self.coord_combo.addItem("", CoordinateFormat.AUTO.value)
        self.coord_combo.addItem("", CoordinateFormat.NORM_1000.value)
        self.coord_combo.addItem("", CoordinateFormat.NORM_1.value)
        self.coord_combo.addItem("", CoordinateFormat.IMAGE_PX.value)
        idx = self.coord_combo.findData(self._config.local_coordinate_format.value)
        if idx >= 0:
            self.coord_combo.setCurrentIndex(idx)
        form.addRow(self.lbl_coord_scale, self.coord_combo)

        self.chk_disable_thinking = QCheckBox()
        self.chk_disable_thinking.setChecked(self._config.local_disable_thinking)
        form.addRow(self.chk_disable_thinking)

        self.scan_status_lbl = QLabel()
        self.scan_status_lbl.setWordWrap(True)
        self.scan_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow(self.scan_status_lbl)
        return w

    # ------------------------------------------------------------------
    # Tab 4: Voice & TTS
    # ------------------------------------------------------------------
    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.lbl_whisper_model = QLabel()
        self.whisper_size_combo = QComboBox()
        self.whisper_size_combo.setEditable(True)
        for preset in TURKISH_WHISPER_PRESETS:
            self.whisper_size_combo.addItem(f"{preset.model_name}", preset.model_name)
        self.whisper_size_combo.setCurrentText(self._config.whisper_model_size)
        form.addRow(self.lbl_whisper_model, self.whisper_size_combo)

        self.whisper_hint_lbl = QLabel()
        self.whisper_hint_lbl.setWordWrap(True)
        self.whisper_hint_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        form.addRow("", self.whisper_hint_lbl)

        self.lbl_compute_device = QLabel()
        self.whisper_dev_combo = QComboBox()
        self.whisper_dev_combo.addItem("", "auto")
        self.whisper_dev_combo.addItem("", "cuda")
        self.whisper_dev_combo.addItem("", "cpu")
        idx = self.whisper_dev_combo.findData(self._config.whisper_device)
        if idx >= 0:
            self.whisper_dev_combo.setCurrentIndex(idx)
        form.addRow(self.lbl_compute_device, self.whisper_dev_combo)

        self.lbl_speech_lang = QLabel()
        self.lang_edit = QLineEdit(self._config.language)
        form.addRow(self.lbl_speech_lang, self.lang_edit)

        self.chk_echo_protection = QCheckBox()
        self.chk_echo_protection.setChecked(self._config.echo_protection_enabled)
        form.addRow(self.chk_echo_protection)

        self.lbl_whisper_prompt = QLabel()
        self.whisper_prompt_edit = QPlainTextEdit(self._config.whisper_initial_prompt)
        self.whisper_prompt_edit.setFixedHeight(58)
        form.addRow(self.lbl_whisper_prompt, self.whisper_prompt_edit)

        self.lbl_tts_engine = QLabel()
        self.tts_combo = QComboBox()
        self.tts_combo.addItem("", LocalTTSEngine.EDGE_NEURAL.value)
        self.tts_combo.addItem("", LocalTTSEngine.PIPER.value)
        self.tts_combo.addItem("", LocalTTSEngine.PYTTSX3.value)
        self.tts_combo.addItem("", LocalTTSEngine.DISABLED.value)
        idx_tts = self.tts_combo.findData(self._config.local_tts_engine.value)
        if idx_tts >= 0:
            self.tts_combo.setCurrentIndex(idx_tts)
        form.addRow(self.lbl_tts_engine, self.tts_combo)

        self.lbl_edge_voice = QLabel()
        self.edge_voice_combo = QComboBox()
        for voice_id, voice_label in EDGE_TURKISH_VOICES:
            self.edge_voice_combo.addItem(voice_label, voice_id)
        idx_e = self.edge_voice_combo.findData(self._config.edge_tts_voice)
        if idx_e >= 0:
            self.edge_voice_combo.setCurrentIndex(idx_e)
        form.addRow(self.lbl_edge_voice, self.edge_voice_combo)

        self.lbl_piper_preset = QLabel()
        self.piper_preset_combo = QComboBox()
        for pvoice in TURKISH_PIPER_VOICES:
            self.piper_preset_combo.addItem(pvoice.label, pvoice.id)
        idx_p = self.piper_preset_combo.findData(self._config.piper_voice_preset)
        if idx_p >= 0:
            self.piper_preset_combo.setCurrentIndex(idx_p)
        form.addRow(self.lbl_piper_preset, self.piper_preset_combo)

        piper_btn_row = QHBoxLayout()
        self.piper_install_btn = QPushButton()
        self.piper_install_btn.clicked.connect(self._install_piper_voice)
        self.test_tts_btn = QPushButton()
        self.test_tts_btn.clicked.connect(self._test_turkish_tts)
        piper_btn_row.addWidget(self.piper_install_btn)
        piper_btn_row.addWidget(self.test_tts_btn)
        form.addRow("", piper_btn_row)

        self.lbl_piper_exe = QLabel()
        self.piper_exe_edit = QLineEdit(self._config.piper_executable_path)
        form.addRow(self.lbl_piper_exe, self.piper_exe_edit)

        self.lbl_piper_model = QLabel()
        self.piper_model_edit = QLineEdit(self._config.piper_model_path)
        form.addRow(self.lbl_piper_model, self.piper_model_edit)

        self.voice_status_lbl = QLabel("")
        self.voice_status_lbl.setWordWrap(True)
        self.voice_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow("", self.voice_status_lbl)
        return w

    # ------------------------------------------------------------------
    # Tab 5: Control & Safety
    # ------------------------------------------------------------------
    def _build_safety_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.lbl_monitor = QLabel()
        self.monitor_combo = QComboBox()
        for mon in self._monitors_cache:
            self.monitor_combo.addItem(mon["label"], mon["index"])
        idx_m = self.monitor_combo.findData(self._config.monitor_index)
        if idx_m >= 0:
            self.monitor_combo.setCurrentIndex(idx_m)
        form.addRow(self.lbl_monitor, self.monitor_combo)

        self.lbl_mouse_speed = QLabel()
        self.speed_combo = QComboBox()
        self.speed_combo.addItem("", MouseSpeed.FAST.value)
        self.speed_combo.addItem("", MouseSpeed.NORMAL.value)
        self.speed_combo.addItem("", MouseSpeed.SLOW.value)
        self.speed_combo.addItem("", MouseSpeed.INSTANT.value)
        idx_s = self.speed_combo.findData(self._config.mouse_speed.value)
        if idx_s >= 0:
            self.speed_combo.setCurrentIndex(idx_s)
        form.addRow(self.lbl_mouse_speed, self.speed_combo)

        self.lbl_max_steps = QLabel()
        self.max_steps_spin = QSpinBox()
        self.max_steps_spin.setRange(3, 100)
        self.max_steps_spin.setValue(self._config.max_agent_steps)
        form.addRow(self.lbl_max_steps, self.max_steps_spin)

        self.chk_annotations = QCheckBox()
        self.chk_annotations.setChecked(self._config.annotations_enabled)
        form.addRow(self.chk_annotations)

        self.chk_takeover = QCheckBox()
        self.chk_takeover.setChecked(self._config.human_takeover_enabled)
        form.addRow(self.chk_takeover)

        self.chk_autoresume = QCheckBox()
        self.chk_autoresume.setChecked(self._config.auto_resume_after_takeover)
        form.addRow(self.chk_autoresume)

        self.chk_confirm = QCheckBox()
        self.chk_confirm.setChecked(self._config.confirm_destructive_actions)
        form.addRow(self.chk_confirm)

        self.lbl_custom_prompt = QLabel()
        self.custom_prompt_edit = QPlainTextEdit(self._config.custom_instructions)
        self.custom_prompt_edit.setFixedHeight(80)
        form.addRow(self.lbl_custom_prompt, self.custom_prompt_edit)
        return w

    # ------------------------------------------------------------------
    # Server Presets, Model Discovery, Streaming Ollama Pull & Piper Setup
    # ------------------------------------------------------------------
    def _apply_server_preset(self, target: str, preset_id: str) -> None:
        preset = get_server_preset(preset_id)
        if not preset:
            return
        msg = tr("server_selected", self._lang, label=preset.label, note=preset.note)
        if target == "planner":
            self.planner_url_edit.setText(preset.base_url)
            if not preset.requires_api_key:
                self.planner_key_edit.setText(preset.default_api_key)
            self.planner_status_lbl.setText(msg)
        else:
            self.local_url_edit.setText(preset.base_url)
            if not preset.requires_api_key:
                self.local_key_edit.setText(preset.default_api_key)
            self.scan_status_lbl.setText(msg)

    def _scan_models(self, target: str) -> None:
        if target == "planner":
            url = self.planner_url_edit.text().strip()
            api_key = self.planner_key_edit.text().strip()
            self.planner_scan_btn.setEnabled(False)
            self.planner_status_lbl.setText(tr("scanning_planner", self._lang))
        else:
            url = self.local_url_edit.text().strip()
            api_key = self.local_key_edit.text().strip()
            self.scan_btn.setEnabled(False)
            self.scan_status_lbl.setText(tr("scanning_vlm", self._lang))

        def _worker() -> None:
            models = asyncio.run(discover_local_models(url, api_key=api_key))
            self.models_discovered.emit(target, models)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_models_discovered(self, target: str, models: list) -> None:
        if target == "planner":
            btn, combo, lbl = self.planner_scan_btn, self.planner_model_combo, self.planner_status_lbl
        else:
            btn, combo, lbl = self.scan_btn, self.local_model_combo, self.scan_status_lbl

        btn.setEnabled(True)
        if not models:
            lbl.setText(tr("scan_none", self._lang))
            return
        current = combo.currentText()
        combo.clear()
        for m in models:
            combo.addItem(str(m))
        if current in models:
            combo.setCurrentText(current)
        lbl.setText(tr("scan_found", self._lang, count=len(models)))

    def _start_ollama_pull(self, target: str) -> None:
        if target == "planner":
            url = self.planner_url_edit.text().strip()
            item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
            tag = item.model_tag if item else self.planner_model_combo.currentText().strip()
            if not tag:
                self.planner_status_lbl.setText(tr("pull_no_tag", self._lang))
                return
            self.planner_pull_btn.setEnabled(False)
            self.planner_pull_bar.setValue(0)
            self.planner_pull_bar.setVisible(True)
            self.planner_status_lbl.setText(tr("pull_starting", self._lang, tag=tag))
        else:
            url = self.local_url_edit.text().strip()
            tag = self.local_model_combo.currentText().strip()
            if not tag:
                self.scan_status_lbl.setText(tr("pull_no_tag", self._lang))
                return
            self.vlm_pull_btn.setEnabled(False)
            self.vlm_pull_bar.setValue(0)
            self.vlm_pull_bar.setVisible(True)
            self.scan_status_lbl.setText(tr("pull_starting", self._lang, tag=tag))

        self._pull_cancel_flags[target] = False

        def _worker() -> None:
            ok = asyncio.run(
                pull_ollama_model(
                    base_url=url,
                    model_tag=tag,
                    on_progress=lambda msg, pct: self.pull_progress.emit(target, msg, pct),
                    cancel_check=lambda: self._pull_cancel_flags.get(target, False),
                )
            )
            self.pull_finished.emit(target, ok, tag)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_pull_progress(self, target: str, msg: str, pct: int) -> None:
        if target == "planner":
            self.planner_status_lbl.setText(msg)
            self.planner_pull_bar.setValue(pct)
        else:
            self.scan_status_lbl.setText(msg)
            self.vlm_pull_bar.setValue(pct)

    def _on_pull_finished(self, target: str, ok: bool, tag: str) -> None:
        if target == "planner":
            self.planner_pull_btn.setEnabled(True)
            if ok:
                self.planner_model_combo.setCurrentText(tag)
                self.planner_pull_bar.setValue(100)
        else:
            self.vlm_pull_btn.setEnabled(True)
            if ok:
                self.local_model_combo.setCurrentText(tag)
                self.vlm_pull_bar.setValue(100)

    def _install_piper_voice(self) -> None:
        preset_id = str(self.piper_preset_combo.currentData())
        self.piper_install_btn.setEnabled(False)
        self.voice_status_lbl.setText(tr("piper_downloading", self._lang))

        def _worker() -> None:
            try:
                exe_path, onnx_path = asyncio.run(
                    download_piper_turkish_voice(
                        preset_id=preset_id,
                        on_progress=lambda msg: self.piper_progress.emit(msg),
                    )
                )
                self.piper_finished.emit(True, exe_path, onnx_path)
            except Exception as exc:
                self.piper_finished.emit(False, str(exc), "")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_piper_progress(self, msg: str) -> None:
        self.voice_status_lbl.setText(msg)

    def _on_piper_finished(self, ok: bool, exe_or_err: str, onnx_path: str) -> None:
        self.piper_install_btn.setEnabled(True)
        if ok:
            if exe_or_err:
                self.piper_exe_edit.setText(exe_or_err)
            if onnx_path:
                self.piper_model_edit.setText(onnx_path)
            idx_piper = self.tts_combo.findData(LocalTTSEngine.PIPER.value)
            if idx_piper >= 0:
                self.tts_combo.setCurrentIndex(idx_piper)
            self.voice_status_lbl.setText(tr("piper_done", self._lang))
        else:
            self.voice_status_lbl.setText(tr("piper_error", self._lang, err=exe_or_err))

    def _test_turkish_tts(self) -> None:
        temp_cfg = self._config.model_copy(deep=True)
        temp_cfg.local_tts_engine = LocalTTSEngine(self.tts_combo.currentData())
        temp_cfg.edge_tts_voice = str(self.edge_voice_combo.currentData() or "tr-TR-EmelNeural")
        temp_cfg.piper_executable_path = self.piper_exe_edit.text().strip()
        temp_cfg.piper_model_path = self.piper_model_edit.text().strip()
        speaker = LocalTTSSpeaker(temp_cfg)
        speaker.speak(tr("tts_test_phrase", self._lang))
        self.voice_status_lbl.setText(tr("tts_test_started", self._lang))

    def _on_save(self) -> None:
        self._config.ui_language = normalize_ui_language(str(self.ui_lang_combo.currentData() or "en"))
        self._config.gemini_api_key = self.api_key_edit.text().strip()
        self._config.gemini_live_model = self.live_model_combo.currentText().strip()
        self._config.gemini_vision_model = self.vision_model_combo.currentText().strip()
        self._config.gemini_voice = self.voice_combo.currentText().strip()
        self._config.live_screen_fps = float(self.fps_spin.value())
        self._config.live_max_performance_mode = self.chk_live_max_perf.isChecked()
        self._config.request_saver_mode = self.chk_request_saver.isChecked()
        self._config.request_saver_rpm_limit = int(self.rpm_limit_spin.value())

        self._config.turkish_planner_base_url = self.planner_url_edit.text().strip()
        self._config.turkish_planner_api_key = self.planner_key_edit.text().strip()
        self._config.turkish_planner_model = self.planner_model_combo.currentText().strip()
        self._config.fast_turkish_router_enabled = self.chk_fast_tr_router.isChecked()

        self._config.local_base_url = self.local_url_edit.text().strip()
        self._config.local_api_key = self.local_key_edit.text().strip()
        self._config.local_model = self.local_model_combo.currentText().strip()
        self._config.local_coordinate_format = CoordinateFormat(
            self.coord_combo.currentData()
        )
        self._config.local_disable_thinking = self.chk_disable_thinking.isChecked()

        self._config.whisper_model_size = self.whisper_size_combo.currentText().strip()
        self._config.whisper_device = str(self.whisper_dev_combo.currentData())
        self._config.language = self.lang_edit.text().strip()
        self._config.echo_protection_enabled = self.chk_echo_protection.isChecked()
        self._config.whisper_initial_prompt = self.whisper_prompt_edit.toPlainText().strip()
        self._config.local_tts_engine = LocalTTSEngine(self.tts_combo.currentData())
        self._config.edge_tts_voice = str(self.edge_voice_combo.currentData() or "tr-TR-EmelNeural")
        self._config.piper_voice_preset = str(self.piper_preset_combo.currentData() or "dcx514ai-cem-high")
        self._config.piper_executable_path = self.piper_exe_edit.text().strip()
        self._config.piper_model_path = self.piper_model_edit.text().strip()

        self._config.monitor_index = int(self.monitor_combo.currentData() or 1)
        self._config.mouse_speed = MouseSpeed(self.speed_combo.currentData())
        self._config.max_agent_steps = int(self.max_steps_spin.value())
        self._config.annotations_enabled = self.chk_annotations.isChecked()
        self._config.human_takeover_enabled = self.chk_takeover.isChecked()
        self._config.auto_resume_after_takeover = self.chk_autoresume.isChecked()
        self._config.confirm_destructive_actions = self.chk_confirm.isChecked()
        self._config.custom_instructions = self.custom_prompt_edit.toPlainText().strip()
        self.accept()

    def result_config(self) -> SkyfallConfig:
        return self._config
