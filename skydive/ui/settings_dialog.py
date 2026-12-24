"""Tabbed dark-mode Settings dialog with Ollama / LM Studio model auto-discovery."""

from __future__ import annotations

import asyncio
import threading
from typing import Optional

from PySide6.QtCore import Qt, Signal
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
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from skydive.config import (
    CoordinateFormat,
    LocalTTSEngine,
    MouseSpeed,
    ProviderMode,
    SkydiveConfig,
)
from skydive.providers.local_vlm import discover_local_models
from skydive.vision.screen_capture import ScreenCapturer


class SettingsDialog(QDialog):
    """Comprehensive configuration dialog for Gemini Live, Local VLMs, Offline Voice, and Safety."""

    models_discovered = Signal(list)

    def __init__(
        self,
        config: SkydiveConfig,
        capturer: ScreenCapturer,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Skydive Ayarları")
        self.setMinimumSize(580, 620)
        self._config = config.model_copy(deep=True)
        self._capturer = capturer

        self.models_discovered.connect(self._populate_discovered_models)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)

        tabs = QTabWidget(self)
        tabs.addTab(self._build_gemini_tab(), "⚡ Gemini")
        tabs.addTab(self._build_local_tab(), "🖥 Yerel Model")
        tabs.addTab(self._build_voice_tab(), "🎙 Çevrimdışı Ses")
        tabs.addTab(self._build_safety_tab(), "🛡 Kontrol & Güvenlik")
        root.addWidget(tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Kaydet ve Uygula")
        save_btn.setObjectName("ApproveBtn")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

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
        live_presets = [
            "gemini-4-live",
        ]
        for m in live_presets:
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

    def _build_local_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        preset_row = QHBoxLayout()
        ollama_btn = QPushButton("Ollama (localhost:11434)")
        ollama_btn.clicked.connect(
            lambda: self.local_url_edit.setText("http://localhost:11434/v1")
        )
        lmstudio_btn = QPushButton("LM Studio (localhost:1234)")
        lmstudio_btn.clicked.connect(
            lambda: self.local_url_edit.setText("http://localhost:1234/v1")
        )
        preset_row.addWidget(ollama_btn)
        preset_row.addWidget(lmstudio_btn)
        form.addRow("Hızlı Sunucu Seçimi:", preset_row)

        self.local_url_edit = QLineEdit(self._config.local_base_url)
        form.addRow("OpenAI-Uyumlu API URL:", self.local_url_edit)

        model_row = QHBoxLayout()
        self.local_model_combo = QComboBox()
        self.local_model_combo.setEditable(True)
        for m in [
            "qwen2.5vl:7b",
            "qwen3-vl:8b",
            "ui-tars:7b",
            "gemma3:12b",
            "llama3.2-vision:11b",
        ]:
            self.local_model_combo.addItem(m)
        self.local_model_combo.setCurrentText(self._config.local_model)

        self.scan_btn = QPushButton("🔍 Modelleri Tara")
        self.scan_btn.clicked.connect(self._scan_local_models)
        model_row.addWidget(self.local_model_combo, 1)
        model_row.addWidget(self.scan_btn)
        form.addRow("Yerel Görsel Model:", model_row)

        self.coord_combo = QComboBox()
        self.coord_combo.addItem("Otomatik Algıla (Önerilen)", CoordinateFormat.AUTO.value)
        self.coord_combo.addItem("0 - 1000 Grid (Qwen-VL / UI-TARS)", CoordinateFormat.NORM_1000.value)
        self.coord_combo.addItem("0.0 - 1.0 Oransal", CoordinateFormat.NORM_1.value)
        self.coord_combo.addItem("Görüntü Pikseli", CoordinateFormat.IMAGE_PX.value)
        idx = self.coord_combo.findData(self._config.local_coordinate_format.value)
        if idx >= 0:
            self.coord_combo.setCurrentIndex(idx)
        form.addRow("Koordinat Ölçeği:", self.coord_combo)

        self.scan_status_lbl = QLabel(
            "💡 Ollama'da görsel model indirmek için:  ollama pull qwen2.5vl:7b"
        )
        self.scan_status_lbl.setWordWrap(True)
        self.scan_status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        form.addRow(self.scan_status_lbl)
        return w

    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.whisper_size_combo = QComboBox()
        for s in ["tiny", "base", "small", "medium", "large-v3-turbo"]:
            self.whisper_size_combo.addItem(s)
        self.whisper_size_combo.setCurrentText(self._config.whisper_model_size)
        form.addRow("Faster-Whisper Modeli:", self.whisper_size_combo)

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

        self.tts_combo = QComboBox()
        self.tts_combo.addItem("Windows Yerel Ses (SAPI5 / pyttsx3)", LocalTTSEngine.PYTTSX3.value)
        self.tts_combo.addItem("Piper Neural TTS (Çevrimdışı ONNX)", LocalTTSEngine.PIPER.value)
        self.tts_combo.addItem("Kapalı (Sadece Metin)", LocalTTSEngine.DISABLED.value)
        idx_tts = self.tts_combo.findData(self._config.local_tts_engine.value)
        if idx_tts >= 0:
            self.tts_combo.setCurrentIndex(idx_tts)
        form.addRow("Yerel Konuşma (TTS):", self.tts_combo)

        self.piper_exe_edit = QLineEdit(self._config.piper_executable_path)
        self.piper_exe_edit.setPlaceholderText("İsteğe bağlı: C:\\piper\\piper.exe")
        form.addRow("Piper Çalıştırılabilir:", self.piper_exe_edit)

        self.piper_model_edit = QLineEdit(self._config.piper_model_path)
        self.piper_model_edit.setPlaceholderText("İsteğe bağlı: C:\\piper\\tr_TR-dfki-medium.onnx")
        form.addRow("Piper Ses Modeli (.onnx):", self.piper_model_edit)
        return w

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
        self.speed_combo.addItem("Hızlı (Skydive Varsayılan)", MouseSpeed.FAST.value)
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

    def _scan_local_models(self) -> None:
        url = self.local_url_edit.text().strip()
        self.scan_btn.setEnabled(False)
        self.scan_status_lbl.setText("⏳ Yerel sunucu taranıyor...")

        def _worker() -> None:
            models = asyncio.run(discover_local_models(url))
            self.models_discovered.emit(models)

        threading.Thread(target=_worker, daemon=True).start()

    def _populate_discovered_models(self, models: list) -> None:
        self.scan_btn.setEnabled(True)
        if not models:
            self.scan_status_lbl.setText(
                "⚠️ Sunucuda model bulunamadı veya Ollama / LM Studio çalışmıyor."
            )
            return
        current = self.local_model_combo.currentText()
        self.local_model_combo.clear()
        for m in models:
            self.local_model_combo.addItem(str(m))
        if current in models:
            self.local_model_combo.setCurrentText(current)
        self.scan_status_lbl.setText(f"✅ {len(models)} yerel model bulundu!")

    def _on_save(self) -> None:
        self._config.gemini_api_key = self.api_key_edit.text().strip()
        self._config.gemini_live_model = self.live_model_combo.currentText().strip()
        self._config.gemini_vision_model = self.vision_model_combo.currentText().strip()
        self._config.gemini_voice = self.voice_combo.currentText().strip()
        self._config.live_screen_fps = float(self.fps_spin.value())
        self._config.live_max_performance_mode = self.chk_live_max_perf.isChecked()
        self._config.request_saver_mode = self.chk_request_saver.isChecked()
        self._config.request_saver_rpm_limit = int(self.rpm_limit_spin.value())

        self._config.local_base_url = self.local_url_edit.text().strip()
        self._config.local_model = self.local_model_combo.currentText().strip()
        self._config.local_coordinate_format = CoordinateFormat(
            self.coord_combo.currentData()
        )

        self._config.whisper_model_size = self.whisper_size_combo.currentText().strip()
        self._config.whisper_device = str(self.whisper_dev_combo.currentData())
        self._config.language = self.lang_edit.text().strip()
        self._config.local_tts_engine = LocalTTSEngine(self.tts_combo.currentData())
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

    def result_config(self) -> SkydiveConfig:
        return self._config
