"""End-to-end X11/Xvfb integration tests for ScreenCapturer, PySide6 HUD, AnnotationOverlay, and Orchestrator."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from skyfall.config import ProviderMode, SkyfallConfig
from skyfall.core.orchestrator import SkyfallOrchestrator
from skyfall.models.actions import ActionType, AgentStatus, DesktopAction, ScreenAnnotation
from skyfall.ui.hud_window import SkyfallHUD
from skyfall.ui.settings_dialog import SettingsDialog
from skyfall.vision.screen_capture import ScreenCapturer


def test_screen_capturer_live_frame_and_diff() -> None:
    cap = ScreenCapturer(monitor_index=1, max_dimension=1280, jpeg_quality=75)
    monitors = cap.list_monitors()
    assert len(monitors) >= 1

    f1 = cap.capture()
    assert len(f1.jpeg_bytes) > 500
    assert f1.bounds.width > 0 and f1.bounds.height > 0
    assert f1.diff_score == 1.0

    # Immediate second capture of static virtual display should have near-zero diff
    f2 = cap.capture()
    assert f2.diff_score < 0.05


def test_pyside6_hud_overlay_and_confirmation_flow() -> None:
    app = QApplication.instance() or QApplication(sys.argv)

    cfg = SkyfallConfig(provider=ProviderMode.LOCAL_VLM, local_model="qwen2.5vl:7b")
    orch = SkyfallOrchestrator(config=cfg, dry_run=True)
    hud = SkyfallHUD(orch)
    hud.show()
    app.processEvents()

    assert hud.isVisible()

    # Test status updates & waveform rendering
    orch.status_changed.emit(AgentStatus.LISTENING.value, "Test dinleme aktif")
    orch.audio_level_changed.emit(0.75)
    orch.transcript_added.emit("user", "Masaüstündeki tarayıcıyı aç")
    orch.transcript_added.emit("assistant", "Hemen Chrome tarayıcısını açıyorum.")
    app.processEvents()

    # Test transparent click-through screen annotations (ripple, box, drag arrow)
    hud.overlay.add_annotation(
        ScreenAnnotation(kind="ripple", x=320, y=240, label="Chrome İkonu")
    )
    hud.overlay.add_annotation(
        ScreenAnnotation(kind="box", x=500, y=300, width=180, height=64, label="Arama Kutusu")
    )
    hud.overlay.add_annotation(
        ScreenAnnotation(kind="arrow", x=200, y=200, end_x=450, end_y=360, label="Dosyayı Taşı")
    )
    hud.overlay.repaint()
    hud.waveform.repaint()
    app.processEvents()

    # Test destructive action inline confirmation banner
    risky_act = DesktopAction(
        action=ActionType.CLICK,
        x=600,
        y=400,
        label="Tüm dosyaları kalıcı olarak sil",
        requires_confirmation=True,
    )
    orch.confirmation_requested.emit(risky_act)
    app.processEvents()
    assert hud.confirm_banner.isVisible()

    # Reject confirmation and verify banner collapses
    hud._resolve_confirm(False)
    app.processEvents()
    assert not hud.confirm_banner.isVisible()

    # Verify TURKISH_HYBRID appears in mode selector
    assert hud.mode_combo.findData(ProviderMode.TURKISH_HYBRID.value) >= 0

    # Test SettingsDialog instantiation and 5 tabs
    dlg = SettingsDialog(cfg, orch.capturer, hud)
    from PySide6.QtWidgets import QTabWidget

    tabs = dlg.findChild(QTabWidget)
    assert tabs is not None and tabs.count() == 5
    assert dlg.result_config().local_model == "qwen2.5vl:7b"
    dlg.close()

    hud.overlay.clear_all()
    hud.close()
    orch.shutdown()


def test_bilingual_ui_language_switching() -> None:
    from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QPushButton
    from skyfall.ui.i18n import tr

    # Fresh install defaults to English
    fresh_cfg = SkyfallConfig()
    assert fresh_cfg.ui_language == "en"
    assert fresh_cfg.language == "en"

    assert tr("mic_idle", "tr") == "🎙 Ses"
    assert tr("mic_idle", "en") == "🎙 Voice"
    assert tr("mode_gemini_live_chat", "en") == "💬 Live Chat"

    # Localized DesktopAction summary
    click_act = DesktopAction(action=ActionType.CLICK, x=500, y=500)
    assert click_act.summary("en").startswith("Left Click")
    assert click_act.summary("tr").startswith("Sol Tık")

    app = QApplication.instance() or QApplication(sys.argv)
    cfg = SkyfallConfig(ui_language="en", provider=ProviderMode.GEMINI_LIVE_CHAT)
    orch = SkyfallOrchestrator(config=cfg, dry_run=True)
    hud = SkyfallHUD(orch)
    assert hud.mic_btn.text() == "🎙 Voice"
    assert "Double Esc" in hud.input_box.placeholderText()

    # Open SettingsDialog in English and assert ZERO leftover Turkish UI labels across all 5 tabs
    dlg = SettingsDialog(cfg, orch.capturer, hud)
    assert dlg.windowTitle().startswith("Skyfall Settings")

    forbidden_tr = (
        "Ayarlar", "Göster", "İptal", "Kaydet", "Planlayıcı", "Koordinat",
        "Seslendirme", "Kontrol Edilecek", "Fare Hareket", "Çalıştırma Cihazı",
        "Hızlı Sunucu", "Özel Talimatlar", "Maksimum Otonom", "Canlı Ekran",
        "Dakika Başına", "Yerli & Türkçe", "Türkçe Ses", "Kontrol & Güvenlik",
        "Otomatik Algıla", "Silme / ödeme", "Fareyi bıraktıktan",
    )
    visible_texts: list[str] = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    for cls in (QLabel, QPushButton, QCheckBox):
        for w in dlg.findChildren(cls):
            txt = w.text().strip()
            if txt and w is not dlg.ui_lang_lbl:
                visible_texts.append(txt)
    for combo in dlg.findChildren(QComboBox):
        if combo is dlg.ui_lang_combo or combo is dlg.tr_catalog_combo:
            continue
        for i in range(combo.count()):
            visible_texts.append(combo.itemText(i))

    # Skip catalog description text (Turkish model names/descriptions intentionally stay readable)
    info_txt = dlg.tr_catalog_info_lbl.text()
    for text in visible_texts:
        if text == info_txt or text in ("🇹🇷 Türkçe", "🇹🇷 SSB EVREN", "🇹🇷 EVREN"):
            continue
        for bad in forbidden_tr:
            assert bad not in text, f"Leftover Turkish UI string {bad!r} found in {text!r}"

    # Live switch back to Turkish and confirm translation updates
    hud.apply_language("tr")
    assert hud.mic_btn.text() == "🎙 Ses"
    assert "Çift Esc" in hud.input_box.placeholderText()

    idx_tr = dlg.ui_lang_combo.findData("tr")
    dlg.ui_lang_combo.setCurrentIndex(idx_tr)
    app.processEvents()
    assert dlg.windowTitle().startswith("Skyfall Ayarları")
    assert dlg.save_btn.text() == "Kaydet ve Uygula"

    dlg.close()
    hud.close()
    orch.shutdown()
