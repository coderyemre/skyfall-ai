"""Entrypoint for Skydive AI Desktop Control Agent."""

from __future__ import annotations

import argparse
import logging
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Skydive AI v1.1.0 — Gemini Live, Yerli/Türkçe Hibrit & Yerel Model Masaüstü Kontrol Asistanı"
    )
    parser.add_argument(
        "--provider",
        choices=["gemini_live", "gemini_vision", "turkish_hybrid", "local_vlm"],
        help="Başlangıç sağlayıcı modunu seçin",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fare ve klavyeye fiziksel tıklama göndermeden simülasyon modunda çalıştır",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Ayrıntılı günlük (log) çıktısını etkinleştir",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # 1. Must enable Windows 10/11 Per-Monitor V2 DPI Awareness BEFORE QApplication init!
    from skydive.platform.win32_utils import enable_windows_dpi_awareness

    enable_windows_dpi_awareness()

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from skydive.config import ProviderMode, SkydiveConfig
    from skydive.core.orchestrator import SkydiveOrchestrator
    from skydive.ui.hud_window import SkydiveHUD

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Skydive AI")
    app.setQuitOnLastWindowClosed(False)

    cfg = SkydiveConfig.load()
    if args.provider:
        cfg.provider = ProviderMode(args.provider)

    orchestrator = SkydiveOrchestrator(config=cfg, dry_run=args.dry_run)
    hud = SkydiveHUD(orchestrator)
    hud.show()
    orchestrator.start_services()

    exit_code = app.exec()
    orchestrator.shutdown()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
