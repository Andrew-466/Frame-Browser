"""DownloadManager: antrean + retry otomatis untuk QWebEngineDownloadRequest.

Catatan penting tentang Qt: unduhan HARUS di-`accept()` di dalam handler
`downloadRequested`; kalau tidak, objeknya langsung dibuang. Jadi antrean
di sini bekerja dengan cara: accept semua -> `pause()` yang melebihi batas
-> `resume()` saat ada slot kosong. Semuanya dijalankan ulang tiap detik
(reconcile loop), sehingga `pause()` yang "tidak kena" karena unduhan belum
benar-benar mulai akan diulang sendiri.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest

from .core import human_size, human_speed, log
from .download_logic import (
    DownloadScheduler, format_eta, retry_delay, should_retry,
)

_State = QWebEngineDownloadRequest.DownloadState


def _safe(fn, default=None):
    """Panggil method Qt; objek C++ yang sudah dihapus -> `default`."""
    try:
        return fn()
    except RuntimeError:
        return default


def is_req_paused(req) -> bool:
    fn = getattr(req, "isPaused", None)
    return bool(_safe(fn, False)) if fn else False


@dataclass
class _Retry:
    attempts: int = 0
    due: float = 0.0          # kapan resume() dipanggil
    fired_at: float = 0.0     # kapan resume() dipanggil terakhir (0 = belum)


class DownloadManager(QObject):
    """Satu instance per jendela (tiap jendela punya profil sendiri)."""

    changed = pyqtSignal()               # status/antrean berubah
    download_finished = pyqtSignal(object)
    download_failed = pyqtSignal(object)

    MAX_RETRIES = 3
    _RESUME_WATCHDOG_S = 6.0             # resume() tanpa efek -> anggap gagal

    def __init__(self, max_active: int = 3, parent: QObject | None = None):
        super().__init__(parent)
        self._sched = DownloadScheduler(max_active)
        self._retries: dict[object, _Retry] = {}
        self._user_cancelled: set[object] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ── Pengaturan ────────────────────────────────────────────────
    @property
    def max_active(self) -> int:
        return self._sched.max_active

    def set_max_active(self, n: int) -> None:
        self._sched.set_max_active(n)
        self._reconcile()
        self.changed.emit()

    # ── Daftar unduhan ────────────────────────────────────────────
    def add(self, req: QWebEngineDownloadRequest) -> None:
        """Panggil SESUDAH `req.accept()`."""
        self._sched.add(req)
        req.stateChanged.connect(lambda *_a, r=req: self._on_state(r))
        self._reconcile()        # pause langsung bila melebihi batas
        self.changed.emit()

    def forget(self, req) -> None:
        self._sched.remove(req)
        self._retries.pop(req, None)
        self.changed.emit()

    # ── Aksi dari UI ──────────────────────────────────────────────
    def user_pause(self, req) -> None:
        self._sched.set_user_paused(req, True)
        self._reconcile()
        self.changed.emit()

    def user_resume(self, req) -> None:
        self._sched.set_user_paused(req, False)
        self._reconcile()
        self.changed.emit()

    def user_cancel(self, req) -> None:
        self._user_cancelled.add(req)
        _safe(req.cancel)

    def find_active_duplicate(self, url: str, filename: str):
        """Unduhan aktif dengan URL + nama file yang sama (atau None)."""
        for r in self._sched.keys():
            if self.status(r) in ("done", "failed", "cancelled"):
                continue
            u = _safe(lambda r=r: r.url().toString(), "")
            if u == url and _safe(r.downloadFileName, "") == filename:
                return r
        return None

    def retry_now(self, req) -> None:
        """Coba lanjutkan unduhan yang gagal (tombol Retry)."""
        rs = self._retries.setdefault(req, _Retry())
        rs.attempts = 0
        self._begin_retry(req, rs, delay=0.0)
        self.changed.emit()

    # ── Status untuk UI ───────────────────────────────────────────
    def status(self, req) -> str:
        """downloading | queued | paused | retrying | done | failed |
        cancelled"""
        state = _safe(req.state)
        if state is None:
            return "cancelled"
        if state == _State.DownloadCompleted:
            return "done"
        if state == _State.DownloadCancelled:
            return "cancelled"
        if state == _State.DownloadInterrupted:
            if self._sched.phase(req) == "retrying":
                return "retrying"
            return "failed"
        if self._sched.phase(req) == "retrying":
            return "retrying"
        if is_req_paused(req):
            return "paused" if self._sched.is_user_paused(req) else "queued"
        return "downloading"

    def retry_info(self, req) -> tuple[int, int]:
        rs = self._retries.get(req)
        return (rs.attempts if rs else 0, self.MAX_RETRIES)

    def counts(self) -> dict[str, int]:
        out = {"downloading": 0, "queued": 0, "paused": 0, "retrying": 0,
               "done": 0, "failed": 0, "cancelled": 0}
        for req in self._sched.keys():
            out[self.status(req)] += 1
        return out

    # ── Internal ──────────────────────────────────────────────────
    def _reconcile(self) -> bool:
        paused = {
            r: is_req_paused(r) for r in self._sched.keys()
            if self._sched.phase(r) == "normal"
        }
        to_pause, to_resume = self._sched.plan(paused)
        for r in to_pause:
            _safe(r.pause)
        for r in to_resume:
            _safe(r.resume)
        return bool(to_pause or to_resume)

    def _on_state(self, req) -> None:
        state = _safe(req.state)
        if state is None:
            return
        if state == _State.DownloadCompleted:
            self._sched.set_phase(req, "finished")
            self._retries.pop(req, None)
            log.info(
                "Download completed: %s (%s)",
                _safe(req.downloadFileName, "?"),
                human_size(_safe(req.receivedBytes, 0) or 0),
            )
            self.download_finished.emit(req)
        elif state == _State.DownloadCancelled:
            self._sched.set_phase(req, "finished")
            self._retries.pop(req, None)
            log.info(
                "Download cancelled %s: %s",
                "by user" if req in self._user_cancelled
                else "NOT by user (page/server/app)",
                _safe(req.downloadFileName, "?"),
            )
            self._user_cancelled.discard(req)
        elif state == _State.DownloadInterrupted:
            self._on_interrupted(req)
        elif state == _State.DownloadInProgress:
            if self._sched.phase(req) == "retrying":
                self._sched.set_phase(req, "normal")   # retry berhasil
        self._reconcile()
        self.changed.emit()

    def _on_interrupted(self, req) -> None:
        if self._sched.phase(req) == "finished":
            return
        rs = self._retries.setdefault(req, _Retry())
        reason = _safe(req.interruptReason)
        log.info(
            "Download interrupted: %s reason=%s (%s) at %s/%s bytes",
            _safe(req.downloadFileName, "?"),
            getattr(reason, "name", reason),
            _safe(getattr(req, "interruptReasonString", lambda: ""), ""),
            _safe(req.receivedBytes, 0), _safe(req.totalBytes, 0),
        )
        if should_retry(reason, rs.attempts, self.MAX_RETRIES):
            rs.attempts += 1
            log.info("Retry %d/%d scheduled", rs.attempts, self.MAX_RETRIES)
            self._begin_retry(req, rs, delay=retry_delay(rs.attempts))
        else:
            log.warning(
                "Download FAILED (no more retries): %s",
                _safe(req.downloadFileName, "?"),
            )
            self._sched.set_phase(req, "finished")
            self.download_failed.emit(req)

    def _begin_retry(self, req, rs: _Retry, delay: float) -> None:
        self._sched.set_phase(req, "retrying")
        rs.due = time.monotonic() + delay
        rs.fired_at = 0.0

    def _tick(self) -> None:
        changed = self._reconcile()
        now = time.monotonic()
        for req, rs in list(self._retries.items()):
            if self._sched.phase(req) != "retrying":
                continue
            if rs.fired_at == 0.0:
                if now >= rs.due:
                    rs.fired_at = now
                    _safe(req.resume)
            elif now - rs.fired_at > self._RESUME_WATCHDOG_S:
                # resume() tidak membuat unduhan berjalan lagi.
                if _safe(req.state) == _State.DownloadInterrupted:
                    self._on_interrupted(req)
                else:
                    self._sched.set_phase(req, "normal")
                changed = True
        if changed:
            self.changed.emit()


# ── Helper tampilan (dipakai shelf dan dialog) ───────────────────────
def request_status(req, manager: "DownloadManager | None") -> str:
    """Status unduhan; dengan `manager` hasilnya lebih lengkap (queued,
    retrying). Tanpa manager diturunkan dari state Qt saja."""
    if manager is not None:
        return manager.status(req)
    state = _safe(req.state)
    if state == _State.DownloadCompleted:
        return "done"
    if state == _State.DownloadCancelled:
        return "cancelled"
    if state == _State.DownloadInterrupted:
        return "failed"
    return "paused" if is_req_paused(req) else "downloading"


def status_text(req, status: str, speed: float,
                manager: "DownloadManager | None" = None,
                compact: bool = False) -> str:
    got = _safe(req.receivedBytes, 0) or 0
    total = _safe(req.totalBytes, 0) or 0
    size = (f"{human_size(got)} / {human_size(total)}"
            if total > 0 else human_size(got))
    if status == "done":
        return f"Done · {human_size(got)}"
    if status == "cancelled":
        return "Cancelled"
    if status == "failed":
        fn = getattr(req, "interruptReasonString", None)
        why = _safe(fn, "") if fn else ""
        return f"Failed: {why}" if why else "Failed"
    if status == "retrying":
        n, m = manager.retry_info(req) if manager else (0, 0)
        return f"Reconnecting… ({n}/{m})" if m else "Reconnecting…"
    if status == "queued":
        return f"Queued · {size}"
    if status == "paused":
        return f"Paused · {size}"
    parts = [f"{int(got * 100 / total)}%" if compact and total > 0 else size]
    if speed > 0:
        parts.append(human_speed(speed))
    eta = format_eta(total - got, speed) if total > 0 else ""
    if eta:
        parts.append(eta)
    return " · ".join(parts)


def set_dl_state(widget, key: str) -> None:
    """Set property `dl` (dipakai QSS progress bar) dan re-polish."""
    if widget.property("dl") == key:
        return
    widget.setProperty("dl", key)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
