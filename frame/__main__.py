"""Entry point: python -m frame"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# ── MUST: import QtWebEngineWidgets BEFORE QApplication is created. ──
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
from PyQt6.QtWebEngineCore import QWebEngineProfile  # noqa: F401

from PyQt6.QtCore import QTimer, Qt, QUrl
from PyQt6.QtWidgets import QApplication, QMessageBox

from .core import (
    APP_NAME, _read_settings_raw, build_chromium_flags, detect_total_ram_gb,
    i18n_load, log, normalize_cli_url, pre_init_should_use_low_end,
    setup_file_logging, tr,
)
from .internal import register_scheme
from .singleton import start_server, try_forward_to_existing


_singleton_server = None
_crash_file = None      # tetap terbuka selama proses hidup agar faulthandler bisa menulis


def _extract_urls_from_argv() -> list[str]:
    out: list[str] = []
    for arg in sys.argv[1:]:
        if not arg or arg.startswith("-"):
            continue
        # Path file lokal → file:// (di-resolve di proses pengirim).
        out.append(normalize_cli_url(arg))
    return out


def _init_file_logging(enabled: bool) -> None:
    """Log ke file (Menu -> Open log folder) + banner versi + crash log."""
    if not enabled:
        return
    path = setup_file_logging()
    if path is None:
        return
    import platform
    from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    from . import __version__
    log.info(
        "=== Frame %s | Python %s | PyQt %s | Qt %s | %s ===",
        __version__, platform.python_version(), PYQT_VERSION_STR,
        QT_VERSION_STR, platform.platform(),
    )

    # Crash native (Qt/Chromium) tidak lewat excepthook: tulis jejak Python-nya ke crash.log.
    global _crash_file
    try:
        import faulthandler
        from .core import log_dir
        _crash_file = open(log_dir() / "crash.log", "a", encoding="utf-8")
        faulthandler.enable(_crash_file, all_threads=True)
    except (OSError, RuntimeError, ValueError) as exc:
        log.debug("faulthandler tidak aktif: %s", exc)

    previous = sys.excepthook

    def _hook(exc_type, exc, tb):
        log.error("Uncaught exception", exc_info=(exc_type, exc, tb))
        previous(exc_type, exc, tb)

    sys.excepthook = _hook


def main() -> int:
    global _singleton_server

    low_end = pre_init_should_use_low_end()

    settings = _read_settings_raw()
    _init_file_logging(bool(settings.get("debug_log", True)))
    flags = build_chromium_flags(
        low_end=low_end,
        aggressive_process=bool(settings.get("aggressive_process_mode", True)),
        disable_gpu=not settings.get("hardware_acceleration", True),
    )
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", flags)
    log.info("Mode: %s", "LOW POWER" if low_end else "Normal")

    urls_from_cli = _extract_urls_from_argv()

    if try_forward_to_existing(urls_from_cli):
        log.info("URL forwarded to running instance.")
        return 0

    register_scheme()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)

    i18n_load("en", Path(__file__).parent / "data")

    if low_end:
        try:
            QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateMenu, False)
            QApplication.setEffectEnabled(Qt.UIEffect.UI_FadeMenu, False)
            QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, False)
            QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateTooltip, False)
        except (AttributeError, RuntimeError) as exc:
            log.debug("Cannot disable UI animations: %s", exc)

    # Mulai server IPC lebih dulu; URL yang datang sebelum window siap
    # ditampung lalu dibuka setelah window ada.
    holder: dict = {"window": None, "pending": []}

    def _on_external_urls(new_urls: list[str]) -> None:
        window = holder["window"]
        if window is None:
            holder["pending"].extend(new_urls)
            return
        for u in new_urls:
            window.add_new_tab(QUrl(u), "New Tab", switch=True)
        window.raise_()
        window.activateWindow()

    def _raise_window() -> None:
        window = holder["window"]
        if window is None:
            return
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()

    _singleton_server = start_server(_on_external_urls, _raise_window)
    if not _singleton_server.listening:
        # Kalah balapan: instance lain memegang socket → teruskan & keluar.
        if try_forward_to_existing(urls_from_cli):
            log.info("URL forwarded to running instance (race).")
            return 0
        log.warning("Single-instance IPC tidak aktif; lanjut tanpa IPC.")

    from .main_window import MainWindow
    window = MainWindow(pre_init_low_end=low_end)

    if urls_from_cli:
        while window.tabs.count():
            window.tabs.removeTab(0)
        for u in urls_from_cli:
            window.add_new_tab(QUrl(u), "New Tab", switch=False, force=True)
        if window.tabs.count():
            window.tabs.setCurrentIndex(0)

    holder["window"] = window
    if holder["pending"]:
        _on_external_urls(holder.pop("pending"))
        holder["pending"] = []

    if low_end:
        ram = detect_total_ram_gb()
        if ram is not None:
            QTimer.singleShot(400, lambda: QMessageBox.information(
                window, tr("low_end.title"), tr("low_end.body", ram=ram)
            ))

    window.show()
    exit_code = app.exec()

    if _singleton_server is not None:
        _singleton_server.close()
        _singleton_server = None

    return exit_code


if __name__ == "__main__":
    sys.exit(main())