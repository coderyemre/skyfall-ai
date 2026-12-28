"""5-tab dark-mode Settings dialog with Turkish/Domestic model catalog, Ollama puller, EVREN API, and Turkish Voice setup."""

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
    """Configuration dialog for Gemini Live, Turkish/Domestic Hybrid, Local VLMs, Turkish Voice, and Safety."""

    models_discovered = Signal(str, list)  # (target: "planner"|"vlm", models)
    pull_progress = Signal(str, str, int)  # (target: "planner"|"vlm", message, pct)
    pull_finished = Signal(str, bool, str)  # (target: "planner"|"vlm", success, model_tag)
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
        self._lang = normalize_ui_language(getattr(self._config, "ui_language", "tr"))
        self.setWindowTitle(tr("settings_title", self._lang))
        self.setMinimumSize(660, 650)
        self._capturer = capturer
        self._pull_cancel_flags = {"planner": False, "vlm": False}

        self.models_discovered.connect(self._on_models_discovered)
        self.pull_progress.connect(self._on_pull_progress)
        self.pull_finished.connect(self._on_pull_finished)
        self.piper_progress.connect(self._on_piper_progress)
        self.piper_finished.connect(self._on_piper_finished)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)

        lang_row = QHBoxLayout()
        self.ui_lang_lbl = QLabel(tr("ui_lang_label", self._lang))
        self.ui_lang_combo = QComboBox()
        self.ui_lang_combo.addItem("🇹🇷 Türkçe", "tr")
        self.ui_lang_combo.addItem("🇬🇧 English", "en")
        idx_lang = self.ui_lang_combo.findData(self._lang)
        if idx_lang >= 0:
            self.ui_lang_combo.setCurrentIndex(idx_lang)
        self.ui_lang_combo.currentIndexChanged.connect(self._on_ui_lang_preview)
        lang_row.addWidget(self.ui_lang_lbl)
        lang_row.addWidget(self.ui_lang_combo)
        lang_row.addStretch()
        root.addLayout(lang_row)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_gemini_tab(), tr("tab_gemini", self._lang))
        self.tabs.addTab(self._build_turkish_tab(), tr("tab_turkish", self._lang))
        self.tabs.addTab(self._build_local_tab(), tr("tab_local", self._lang))
        self.tabs.addTab(self._build_voice_tab(), tr("tab_voice", self._lang))
        self.tabs.addTab(self._build_safety_tab(), tr("tab_safety", self._lang))
        root.addWidget(self.tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton(tr("btn_cancel", self._lang))
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton(tr("btn_save", self._lang))
        self.save_btn.setObjectName("ApproveBtn")
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

    def _on_ui_lang_preview(self) -> None:
        self._lang = normalize_ui_language(str(self.ui_lang_combo.currentData() or "tr"))
        self.setWindowTitle(tr("settings_title", self._lang))
        self.ui_lang_lbl.setText(tr("ui_lang_label", self._lang))
        tab_keys = ("tab_gemini", "tab_turkish", "tab_local", "tab_voice", "tab_safety")
        for i, key in enumerate(tab_keys):
            self.tabs.setTabText(i, tr(key, self._lang))
        self.cancel_btn.setText(tr("btn_cancel", self._lang))
        self.save_btn.setText(tr("btn_save", self._lang))
        self.chk_live_max_perf.setText(tr("chk_live_max_perf", self._lang))
        self.chk_request_saver.setText(tr("chk_request_saver", self._lang))
        self.chk_echo_protection.setText(tr("chk_echo_protection", self._lang))
        self.chk_annotations.setText(tr("chk_annotations", self._lang))
        self.chk_takeover.setText(tr("chk_takeover", self._lang))
        self.chk_autoresume.setText(tr("chk_autoresume", self._lang))
        self.chk_confirm.setText(tr("chk_confirm", self._lang))

    # ------------------------------------------------------------------
    # Tab 1: Gemini
    # ------------------------------------------------------------------
    def _build_gemini_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit(self._config.gemini_api_key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("AIzaSy... (Google AI Studio API Anahtarı)")
        toggle_key_btn = QPushButton("Göster")
        toggle_key_btn.setCheckable(True)
        toggle_key_btn.toggled.connect(
            lambda checked: self.api_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(toggle_key_btn)
        form.addRow("Gemini API Anahtarı:", key_row)

        self.live_model_combo = QComboBox()
        self.live_model_combo.setEditable(True)
        for m in [
            "gemini-4-live",
        ]:
            self.live_model_combo.addItem(m)
        self.live_model_combo.setCurrentText(self._config.gemini_live_model)
        form.addRow("Gemini Live Modeli:", self.live_model_combo)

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
        form.addRow("Gemini Vision Modeli:", self.vision_model_combo)

        self.voice_combo = QComboBox()
        for v in ["Aoede", "Puck", "Charon", "Kore", "Fenrir"]:
            self.voice_combo.addItem(v)
        self.voice_combo.setCurrentText(self._config.gemini_voice)
        form.addRow("Gemini Live Ses Tonu:", self.voice_combo)

        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(0.5, 4.0)
        self.fps_spin.setSingleStep(0.5)
        self.fps_spin.setSuffix(" FPS")
        self.fps_spin.setValue(self._config.live_screen_fps)
        form.addRow("Canlı Ekran Akış Hızı:", self.fps_spin)

        self.chk_live_max_perf = QCheckBox(
            "🔥 Live Maksimum Performans Modu (Full HD 3+ FPS, Yüksek Görsel Detay & Proaktif Video)"
        )
        self.chk_live_max_perf.setChecked(self._config.live_max_performance_mode)
        self.chk_live_max_perf.setToolTip(
            "Gemini 4 Live için en yüksek görsel ve tepki performansını açar: Full HD (1920p) yüksek kaliteli 3+ FPS akış, "
            "MEDIA_RESOLUTION_HIGH, Proaktif Video, kesintisiz oturum yenileme ve güvenilir hızlı araç çağrısı."
        )
        form.addRow(self.chk_live_max_perf)

        self.chk_request_saver = QCheckBox(
            "🚀 Request Tasarrufu Modu (Vision/Yerel İçin Çoklu Adım Planlama & RPM Koruma)"
        )
        self.chk_request_saver.setChecked(self._config.request_saver_mode)
        self.chk_request_saver.setToolTip(
            "Vision / Yerel model modlarında tek istekte tüm içerik/plan taslağını üretir ve 2-8 aksiyonu "
            "zincirleyerek dakikadaki istek (15 RPM) sınırına takılmadan akıcılığı korur."
        )
        form.addRow(self.chk_request_saver)

        self.rpm_limit_spin = QSpinBox()
        self.rpm_limit_spin.setRange(3, 60)
        self.rpm_limit_spin.setSuffix(" RPM")
        self.rpm_limit_spin.setValue(self._config.request_saver_rpm_limit)
        self.rpm_limit_spin.setEnabled(self._config.request_saver_mode)
        self.chk_request_saver.toggled.connect(self.rpm_limit_spin.setEnabled)
        form.addRow("Dakika Başına İstek Sınırı:", self.rpm_limit_spin)

        hint = QLabel(
            "🔥 Live Maksimum Performans: Gemini 4 Live'da Full HD 3+ FPS, yüksek görsel detay, Proaktif Video "
            "ve kesintisiz oturum yenileme ile en güçlü deneyimi sunar.\n"
            "💬 Live Sohbet Modu: Üst bardan seçerek ekrana hiç müdahale etmeden sadece konuşarak yorum/rehberlik alabilirsiniz.\n"
            "🚀 Request Tasarrufu: Vision/Yerel modda 15 RPM sınırına takılmamak için çoklu adım planlama yapar."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94A3B8; font-size: 12px; padding-top: 6px;")
        form.addRow(hint)
        return w

    # ------------------------------------------------------------------
    # Tab 2: Turkish & Domestic Models (Planner / EVREN / Catalog)
    # ------------------------------------------------------------------
    def _build_turkish_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.tr_catalog_combo = QComboBox()
        for item in get_catalog_by_role("planner"):
            self.tr_catalog_combo.addItem(item.display_name, item)
        self.tr_catalog_combo.currentIndexChanged.connect(self._update_tr_catalog_info)
        form.addRow("Yerli / Türkçe Model Kataloğu:", self.tr_catalog_combo)

        self.tr_catalog_info_lbl = QLabel("")
        self.tr_catalog_info_lbl.setWordWrap(True)
        self.tr_catalog_info_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px; padding: 2px 0;")
        form.addRow("", self.tr_catalog_info_lbl)

        cat_actions = QHBoxLayout()
        assign_btn = QPushButton("📌 Planlayıcıya Ata")
        assign_btn.clicked.connect(self._assign_selected_tr_model)
        self.planner_pull_btn = QPushButton("⬇ Ollama ile İndir")
        self.planner_pull_btn.clicked.connect(lambda: self._start_ollama_pull("planner"))
        copy_cmd_btn = QPushButton("📋 Komutu Kopyala")
        copy_cmd_btn.clicked.connect(self._copy_selected_tr_command)
        cat_actions.addWidget(assign_btn)
        cat_actions.addWidget(self.planner_pull_btn)
        cat_actions.addWidget(copy_cmd_btn)
        form.addRow("", cat_actions)

        self.planner_pull_bar = QProgressBar()
        self.planner_pull_bar.setRange(0, 100)
        self.planner_pull_bar.setVisible(False)
        form.addRow("", self.planner_pull_bar)

        self.planner_status_lbl = QLabel(
            "🇹🇷 Hibrit Kip: Türkçe planlama için yerli LLM + ekranda tıklama için yerel VLM birlikte çalışır."
        )
        self.planner_status_lbl.setWordWrap(True)
        self.planner_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow("", self.planner_status_lbl)

        # Server presets (Ollama, LM Studio, vLLM, SSB EVREN)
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
        form.addRow("Planlayıcı Sunucusu:", preset_row)

        self.planner_url_edit = QLineEdit(self._config.turkish_planner_base_url)
        form.addRow("Planlayıcı API URL:", self.planner_url_edit)

        pk_row = QHBoxLayout()
        self.planner_key_edit = QLineEdit(self._config.turkish_planner_api_key)
        self.planner_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.planner_key_edit.setPlaceholderText("Ollama için 'ollama', SSB EVREN için API anahtarınız")
        pk_show = QPushButton("Göster")
        pk_show.setCheckable(True)
        pk_show.toggled.connect(
            lambda checked: self.planner_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        pk_row.addWidget(self.planner_key_edit, 1)
        pk_row.addWidget(pk_show)
        form.addRow("Planlayıcı API Anahtarı:", pk_row)

        pmodel_row = QHBoxLayout()
        self.planner_model_combo = QComboBox()
        self.planner_model_combo.setEditable(True)
        for item in get_catalog_by_role("planner"):
            self.planner_model_combo.addItem(item.model_tag)
        self.planner_model_combo.setCurrentText(self._config.turkish_planner_model)
        self.planner_scan_btn = QPushButton("🔍 Tara")
        self.planner_scan_btn.clicked.connect(lambda: self._scan_models("planner"))
        pmodel_row.addWidget(self.planner_model_combo, 1)
        pmodel_row.addWidget(self.planner_scan_btn)
        form.addRow("Aktif Planlayıcı Model:", pmodel_row)

        self.chk_fast_tr_router = QCheckBox(
            "⚡ Türkçe Hızlı Komut Yönlendirici (<5ms — 'kopyala', 'yeni sekme aç', 'ayarları aç' vb.)"
        )
        self.chk_fast_tr_router.setChecked(self._config.fast_turkish_router_enabled)
        form.addRow(self.chk_fast_tr_router)

        self._update_tr_catalog_info()
        return w

    def _update_tr_catalog_info(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if not item:
            return
        cat_badge = "🇹🇷 Yerli" if item.category == "yerli" else "Türkçe İnce-Ayarlı"
        think_badge = " • Düşünme (<think>) destekli" if item.supports_thinking else ""
        self.tr_catalog_info_lbl.setText(
            f"{cat_badge} • {item.developer} • Min ~{item.min_vram_gb:.1f} GB VRAM{think_badge}\n"
            f"Etiket: {item.model_tag}\n{item.description}"
        )
        self.planner_pull_btn.setEnabled(item.ollama_pullable)

    def _assign_selected_tr_model(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if item:
            self.planner_model_combo.setCurrentText(item.model_tag)
            self.planner_status_lbl.setText(f"📌 Planlayıcı olarak atandı: {item.display_name}")

    def _copy_selected_tr_command(self) -> None:
        item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
        if not item:
            return
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(item.pull_command)
        self.planner_status_lbl.setText(f"📋 Panoya kopyalandı: {item.pull_command}")

    # ------------------------------------------------------------------
    # Tab 3: Local Vision Models (VLM)
    # ------------------------------------------------------------------
    def _build_local_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        preset_row = QHBoxLayout()
        for preset in SERVER_PRESETS:
            short = preset.label.split("(")[0].strip()
            if preset.id == "evren":
                short = "🇹🇷 EVREN"
            btn = QPushButton(short)
            btn.setToolTip(preset.note)
            btn.clicked.connect(lambda _=False, pid=preset.id: self._apply_server_preset("vlm", pid))
            preset_row.addWidget(btn)
        form.addRow("Hızlı Sunucu Seçimi:", preset_row)

        self.local_url_edit = QLineEdit(self._config.local_base_url)
        form.addRow("OpenAI-Uyumlu API URL:", self.local_url_edit)

        vk_row = QHBoxLayout()
        self.local_key_edit = QLineEdit(self._config.local_api_key)
        self.local_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.local_key_edit.setPlaceholderText("Ollama için 'ollama', EVREN/vLLM için API anahtarı")
        vk_show = QPushButton("Göster")
        vk_show.setCheckable(True)
        vk_show.toggled.connect(
            lambda checked: self.local_key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        vk_row.addWidget(self.local_key_edit, 1)
        vk_row.addWidget(vk_show)
        form.addRow("API Anahtarı:", vk_row)

        model_row = QHBoxLayout()
        self.local_model_combo = QComboBox()
        self.local_model_combo.setEditable(True)
        for item in get_catalog_by_role("vision"):
            self.local_model_combo.addItem(item.model_tag)
        self.local_model_combo.setCurrentText(self._config.local_model)

        self.scan_btn = QPushButton("🔍 Tara")
        self.scan_btn.clicked.connect(lambda: self._scan_models("vlm"))
        self.vlm_pull_btn = QPushButton("⬇ Ollama ile İndir")
        self.vlm_pull_btn.clicked.connect(lambda: self._start_ollama_pull("vlm"))
        model_row.addWidget(self.local_model_combo, 1)
        model_row.addWidget(self.scan_btn)
        model_row.addWidget(self.vlm_pull_btn)
        form.addRow("Yerel Görsel Model (VLM):", model_row)

        self.vlm_pull_bar = QProgressBar()
        self.vlm_pull_bar.setRange(0, 100)
        self.vlm_pull_bar.setVisible(False)
        form.addRow("", self.vlm_pull_bar)

        self.coord_combo = QComboBox()
        self.coord_combo.addItem("Otomatik Algıla (Önerilen)", CoordinateFormat.AUTO.value)
        self.coord_combo.addItem("0 - 1000 Grid (Qwen-VL / UI-TARS)", CoordinateFormat.NORM_1000.value)
        self.coord_combo.addItem("0.0 - 1.0 Oransal", CoordinateFormat.NORM_1.value)
        self.coord_combo.addItem("Görüntü Pikseli", CoordinateFormat.IMAGE_PX.value)
        idx = self.coord_combo.findData(self._config.local_coordinate_format.value)
        if idx >= 0:
            self.coord_combo.setCurrentIndex(idx)
        form.addRow("Koordinat Ölçeği:", self.coord_combo)

        self.chk_disable_thinking = QCheckBox(
            "⚡ /no_think Hızlı Mod (Qwen3 / Trendyol-T1 modellerinde düşünme bloğunu kısaltır)"
        )
        self.chk_disable_thinking.setChecked(self._config.local_disable_thinking)
        form.addRow(self.chk_disable_thinking)

        self.scan_status_lbl = QLabel(
            "💡 Önerilen: ollama pull qwen3-vl:8b  veya  ollama pull qwen2.5vl:7b  |  "
            "Yerli VLM: Trendyol/Trendyol-Vision-Flash (vLLM / LM Studio ile)"
        )
        self.scan_status_lbl.setWordWrap(True)
        self.scan_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow(self.scan_status_lbl)
        return w

    # ------------------------------------------------------------------
    # Tab 4: Turkish Voice (Whisper TR + Edge Neural + Piper + SAPI5)
    # ------------------------------------------------------------------
    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.whisper_size_combo = QComboBox()
        self.whisper_size_combo.setEditable(True)
        for preset in TURKISH_WHISPER_PRESETS:
            self.whisper_size_combo.addItem(f"{preset.model_name}", preset.model_name)
        self.whisper_size_combo.setCurrentText(self._config.whisper_model_size)
        form.addRow("Türkçe / Whisper STT Modeli:", self.whisper_size_combo)

        whisper_hint = QLabel(
            "Önerilen: ogulcanakca/faster-whisper-small-tr (hızlı INT8) • "
            "Yüksek doğruluk: altintasutku/whisper-large-v3-turkish-ct2-int8"
        )
        whisper_hint.setWordWrap(True)
        whisper_hint.setStyleSheet("color: #94A3B8; font-size: 11px;")
        form.addRow("", whisper_hint)

        self.whisper_dev_combo = QComboBox()
        self.whisper_dev_combo.addItem("Otomatik (GPU varsa CUDA, yoksa CPU)", "auto")
        self.whisper_dev_combo.addItem("NVIDIA CUDA (GPU)", "cuda")
        self.whisper_dev_combo.addItem("CPU (int8 Hızlı Mod)", "cpu")
        idx = self.whisper_dev_combo.findData(self._config.whisper_device)
        if idx >= 0:
            self.whisper_dev_combo.setCurrentIndex(idx)
        form.addRow("Çalıştırma Cihazı:", self.whisper_dev_combo)

        self.lang_edit = QLineEdit(self._config.language)
        self.lang_edit.setPlaceholderText("tr (Otomatik algılama için boş bırakın)")
        form.addRow("Konuşma Dili:", self.lang_edit)

        self.chk_echo_protection = QCheckBox(
            "🔇 Konuşurken Yankı Koruması (Hoparlör kullanırken modelin kendi sesini kesmesini önler)"
        )
        self.chk_echo_protection.setChecked(self._config.echo_protection_enabled)
        self.chk_echo_protection.setToolTip(
            "Açıkken model konuşurken hoparlörden mikrofona sızan yankıyı bastırır; "
            "sadece yüksek sesle araya girdiğinizde sözünü keser."
        )
        form.addRow(self.chk_echo_protection)

        self.whisper_prompt_edit = QPlainTextEdit(self._config.whisper_initial_prompt)
        self.whisper_prompt_edit.setFixedHeight(58)
        form.addRow("Türkçe Komut İpucu (Prompt):", self.whisper_prompt_edit)

        self.tts_combo = QComboBox()
        self.tts_combo.addItem("Edge Neural Türkçe (Doğal — Çevrimiçi)", LocalTTSEngine.EDGE_NEURAL.value)
        self.tts_combo.addItem("Piper Neural TTS (Çevrimdışı ONNX)", LocalTTSEngine.PIPER.value)
        self.tts_combo.addItem("Windows Yerel Ses (SAPI5 / pyttsx3)", LocalTTSEngine.PYTTSX3.value)
        self.tts_combo.addItem("Kapalı (Sadece Metin)", LocalTTSEngine.DISABLED.value)
        idx_tts = self.tts_combo.findData(self._config.local_tts_engine.value)
        if idx_tts >= 0:
            self.tts_combo.setCurrentIndex(idx_tts)
        form.addRow("Seslendirme Motoru (TTS):", self.tts_combo)

        self.edge_voice_combo = QComboBox()
        for voice_id, voice_label in EDGE_TURKISH_VOICES:
            self.edge_voice_combo.addItem(voice_label, voice_id)
        idx_e = self.edge_voice_combo.findData(self._config.edge_tts_voice)
        if idx_e >= 0:
            self.edge_voice_combo.setCurrentIndex(idx_e)
        form.addRow("Edge Neural Türkçe Ses:", self.edge_voice_combo)

        self.piper_preset_combo = QComboBox()
        for pvoice in TURKISH_PIPER_VOICES:
            self.piper_preset_combo.addItem(pvoice.label, pvoice.id)
        idx_p = self.piper_preset_combo.findData(self._config.piper_voice_preset)
        if idx_p >= 0:
            self.piper_preset_combo.setCurrentIndex(idx_p)
        form.addRow("Türkçe Piper Ses Paketi:", self.piper_preset_combo)

        piper_btn_row = QHBoxLayout()
        self.piper_install_btn = QPushButton("⬇ Türkçe Piper Sesini Otomatik Kur")
        self.piper_install_btn.clicked.connect(self._install_piper_voice)
        self.test_tts_btn = QPushButton("🔊 Türkçe Sesi Test Et")
        self.test_tts_btn.clicked.connect(self._test_turkish_tts)
        piper_btn_row.addWidget(self.piper_install_btn)
        piper_btn_row.addWidget(self.test_tts_btn)
        form.addRow("", piper_btn_row)

        self.piper_exe_edit = QLineEdit(self._config.piper_executable_path)
        self.piper_exe_edit.setPlaceholderText("Otomatik kurulur veya özel yol: C:\\piper\\piper.exe")
        form.addRow("Piper Çalıştırılabilir:", self.piper_exe_edit)

        self.piper_model_edit = QLineEdit(self._config.piper_model_path)
        self.piper_model_edit.setPlaceholderText("Otomatik kurulur veya özel .onnx yolu")
        form.addRow("Piper Ses Modeli (.onnx):", self.piper_model_edit)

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

        self.monitor_combo = QComboBox()
        for mon in self._capturer.list_monitors():
            self.monitor_combo.addItem(mon["label"], mon["index"])
        idx_m = self.monitor_combo.findData(self._config.monitor_index)
        if idx_m >= 0:
            self.monitor_combo.setCurrentIndex(idx_m)
        form.addRow("Kontrol Edilecek Ekran:", self.monitor_combo)

        self.speed_combo = QComboBox()
        self.speed_combo.addItem("Hızlı (Skyfall Varsayılan)", MouseSpeed.FAST.value)
        self.speed_combo.addItem("Normal (Takip Etmesi Kolay)", MouseSpeed.NORMAL.value)
        self.speed_combo.addItem("Yavaş", MouseSpeed.SLOW.value)
        self.speed_combo.addItem("Anında (Işınlanma)", MouseSpeed.INSTANT.value)
        idx_s = self.speed_combo.findData(self._config.mouse_speed.value)
        if idx_s >= 0:
            self.speed_combo.setCurrentIndex(idx_s)
        form.addRow("Fare Hareket Hızı:", self.speed_combo)

        self.max_steps_spin = QSpinBox()
        self.max_steps_spin.setRange(3, 100)
        self.max_steps_spin.setValue(self._config.max_agent_steps)
        form.addRow("Maksimum Otonom Adım:", self.max_steps_spin)

        self.chk_annotations = QCheckBox("Ekranda canlı tıklama halkası ve vurgu çizimlerini göster")
        self.chk_annotations.setChecked(self._config.annotations_enabled)
        form.addRow(self.chk_annotations)

        self.chk_takeover = QCheckBox("Fareyi hareket ettirdiğimde kontrolü anında bana devret (Human Takeover)")
        self.chk_takeover.setChecked(self._config.human_takeover_enabled)
        form.addRow(self.chk_takeover)

        self.chk_autoresume = QCheckBox("Fareyi bıraktıktan 2.5 sn sonra otomatik devam et")
        self.chk_autoresume.setChecked(self._config.auto_resume_after_takeover)
        form.addRow(self.chk_autoresume)

        self.chk_confirm = QCheckBox("Silme / ödeme / kritik sistem işlemlerinde onayımı iste")
        self.chk_confirm.setChecked(self._config.confirm_destructive_actions)
        form.addRow(self.chk_confirm)

        self.custom_prompt_edit = QPlainTextEdit(self._config.custom_instructions)
        self.custom_prompt_edit.setFixedHeight(80)
        form.addRow("Özel Talimatlar:", self.custom_prompt_edit)
        return w

    # ------------------------------------------------------------------
    # Server Presets, Model Discovery, Streaming Ollama Pull & Piper Setup
    # ------------------------------------------------------------------
    def _apply_server_preset(self, target: str, preset_id: str) -> None:
        preset = get_server_preset(preset_id)
        if not preset:
            return
        if target == "planner":
            self.planner_url_edit.setText(preset.base_url)
            if not preset.requires_api_key:
                self.planner_key_edit.setText(preset.default_api_key)
            self.planner_status_lbl.setText(f"Sunucu seçildi: {preset.label} — {preset.note}")
        else:
            self.local_url_edit.setText(preset.base_url)
            if not preset.requires_api_key:
                self.local_key_edit.setText(preset.default_api_key)
            self.scan_status_lbl.setText(f"Sunucu seçildi: {preset.label} — {preset.note}")

    def _scan_models(self, target: str) -> None:
        if target == "planner":
            url = self.planner_url_edit.text().strip()
            api_key = self.planner_key_edit.text().strip()
            self.planner_scan_btn.setEnabled(False)
            self.planner_status_lbl.setText("⏳ Planlayıcı sunucusu taranıyor...")
        else:
            url = self.local_url_edit.text().strip()
            api_key = self.local_key_edit.text().strip()
            self.scan_btn.setEnabled(False)
            self.scan_status_lbl.setText("⏳ Görsel model sunucusu taranıyor...")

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
            lbl.setText("⚠️ Sunucuda model bulunamadı veya sunucu / API anahtarı erişilemiyor.")
            return
        current = combo.currentText()
        combo.clear()
        for m in models:
            combo.addItem(str(m))
        if current in models:
            combo.setCurrentText(current)
        lbl.setText(f"✅ {len(models)} model bulundu!")

    def _start_ollama_pull(self, target: str) -> None:
        if target == "planner":
            url = self.planner_url_edit.text().strip()
            item: Optional[CatalogModel] = self.tr_catalog_combo.currentData()
            tag = item.model_tag if item else self.planner_model_combo.currentText().strip()
            self.planner_pull_btn.setEnabled(False)
            self.planner_pull_bar.setValue(0)
            self.planner_pull_bar.setVisible(True)
        else:
            url = self.local_url_edit.text().strip()
            tag = self.local_model_combo.currentText().strip()
            self.vlm_pull_btn.setEnabled(False)
            self.vlm_pull_bar.setValue(0)
            self.vlm_pull_bar.setVisible(True)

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
        self.voice_status_lbl.setText("⏳ Türkçe Piper ses paketi indiriliyor...")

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
            self.voice_status_lbl.setText("✅ Türkçe Piper sesi kuruldu ve seçildi!")
        else:
            self.voice_status_lbl.setText(f"⚠️ Piper kurulum hatası: {exe_or_err}")

    def _test_turkish_tts(self) -> None:
        temp_cfg = self._config.model_copy(deep=True)
        temp_cfg.local_tts_engine = LocalTTSEngine(self.tts_combo.currentData())
        temp_cfg.edge_tts_voice = str(self.edge_voice_combo.currentData() or "tr-TR-EmelNeural")
        temp_cfg.piper_executable_path = self.piper_exe_edit.text().strip()
        temp_cfg.piper_model_path = self.piper_model_edit.text().strip()
        speaker = LocalTTSSpeaker(temp_cfg)
        speaker.speak("Merhaba! Skyfall Türkçe ses testi başarılı.")
        self.voice_status_lbl.setText("🔊 Ses testi başlatıldı...")

    def _on_save(self) -> None:
        self._config.ui_language = normalize_ui_language(str(self.ui_lang_combo.currentData() or "tr"))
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
