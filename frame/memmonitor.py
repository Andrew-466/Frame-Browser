"""Monitor memori berkala + pemeriksaan sebelum/sesudah suspend tab.

Semua keluaran masuk ke `frame.log` lewat logger `frame` (baris berawalan
`MEM`). Tidak ada yang dicatat bila psutil tidak terpasang.
"""
from __future__ import annotations

import time
from urllib.parse import urlparse

from PyQt6.QtCore import QObject, QTimer

from . import memlog
from .core import log

# Jeda pengukuran "sesudah" suspend: Chromium butuh waktu melepas renderer.
_AFTER_DELAYS_MS = (5_000, 30_000)


def renderer_pid(tab) -> int | None:
    """PID renderer sebuah tab, atau None bila API/Qt tidak menyediakan."""
    try:
        page = tab.view.page()
        fn = getattr(page, "renderProcessPid", None)
        pid = int(fn()) if callable(fn) else int(fn or 0)
        return pid or None
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None


class MemoryMonitor(QObject):
    def __init__(self, window, parent=None) -> None:
        super().__init__(parent or window)
        self._window = window
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.log_now)
        self._warned = False

    # ── Kontrol ─────────────────────────────────────────────────────
    def apply_settings(self) -> None:
        s = self._window.store.settings
        enabled = bool(s.get("memlog_enabled", True)) and not getattr(
            self._window, "_private", False
        )
        if enabled and not memlog.available():
            if not self._warned:
                log.info("MEM: psutil tidak terpasang; pencatatan memori nonaktif")
                self._warned = True
            enabled = False
        if not enabled:
            self._timer.stop()
            return
        try:
            sec = int(s.get("memlog_interval_sec", 120))
        except (TypeError, ValueError):
            sec = 120
        self._timer.setInterval(max(30, min(3600, sec)) * 1000)
        if not self._timer.isActive():
            self._timer.start()
            QTimer.singleShot(3_000, self.log_now)   # baseline awal

    def stop(self) -> None:
        self._timer.stop()

    # ── Pencatatan berkala ──────────────────────────────────────────
    def _tab_map(self) -> dict[str, int | None]:
        """label tab -> PID renderer (tab suspend ditandai)."""
        win = self._window
        out: dict[str, int | None] = {}
        for i in range(win.tabs.count()):
            tab = win.tabs.widget(i)
            if tab is None:
                continue
            if win.suspend_mgr.is_suspended(tab):
                sus = urlparse(win.suspend_mgr.suspended_url(tab) or "")
                host = "zzz:" + (sus.hostname or "sleep")
                pid = None
            else:
                host = tab.view.url().host() or "blank"
                pid = renderer_pid(tab)
            label = f"#{i}:{host[:24]}"
            out[label] = pid
        return out

    def log_now(self) -> None:
        snap = memlog.take_snapshot()
        if snap is None:
            return
        try:
            tabs = self._tab_map()
        except RuntimeError:          # window sedang ditutup
            return
        n_sus = sum(
            1 for i in range(self._window.tabs.count())
            if self._window.suspend_mgr.is_suspended(self._window.tabs.widget(i))
        )
        log.info(
            "MEM %s tabs_total=%d suspended=%d",
            memlog.format_snapshot(snap, tabs), len(tabs), n_sus,
        )

    # ── Sebelum/sesudah suspend ─────────────────────────────────────
    def before_suspend(self, tab) -> dict | None:
        """Panggil SEBELUM tab disuspend. Kembalikan konteks untuk
        `after_suspend`, atau None bila pencatatan nonaktif."""
        if not self._timer.isActive():
            return None
        snap = memlog.take_snapshot()
        if snap is None:
            return None
        pid = renderer_pid(tab)
        label = (tab.view.url().host() or "blank")[:24]
        log.info(
            "MEM suspend-before %s renderer_pid=%s %s",
            label, pid, memlog.format_snapshot(snap),
        )
        return {"label": label, "pid": pid, "snap": snap, "t0": time.monotonic()}

    def after_suspend(self, ctx: dict | None) -> None:
        if not ctx:
            return
        for delay in _AFTER_DELAYS_MS:
            QTimer.singleShot(delay, lambda c=ctx: self._log_after(c))

    def _log_after(self, ctx: dict) -> None:
        snap = memlog.take_snapshot()
        if snap is None:
            return
        elapsed = time.monotonic() - ctx["t0"]
        log.info(
            "MEM %s",
            memlog.format_delta(
                ctx["label"], ctx["snap"], snap,
                ctx["snap"].mem_of(ctx["pid"]), snap.mem_of(ctx["pid"]),
                elapsed,
            ),
        )
