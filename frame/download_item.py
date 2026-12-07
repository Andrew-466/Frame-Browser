"""Kartu unduhan untuk dialog Downloads, dipecah dua supaya mudah dirawat.

    ┌───────────────────────────────────────────┐
    │ [ikon jenis file]  nama file              │  ← DownloadHeader (tampilan)
    ├───────────────────────────────────────────┤
    │ status / ETA                 ⏸  ✕  ↗  📁   │  ← DownloadFooter (kontrol)
    │ ━━━━━━━━━━━━━━━━━━━━━━━░░░░░░░░░░░░░░░░░░ │
    └───────────────────────────────────────────┘

* `DownloadHeader`  : hanya menampilkan ikon + nama.
* `DownloadFooter`  : status/ETA, tombol ikon (tanpa teks), progress bar.
* `DownloadProgressBar` : bar gambar-sendiri, warna mengikuti tema Frame.
* `DownloadItemWidget`  : merangkai keduanya + logika unduhan.
"""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QColor, QDesktopServices, QFontMetrics, QIcon, QLinearGradient, QPainter,
    QPainterPath,
)
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .download_logic import SpeedMeter, file_kind
from .downloads import request_status, set_dl_state, status_text
from .icons import (
    SVG_CLOSE, SVG_FOLDER, SVG_OPEN_FILE, SVG_PAUSE, SVG_PLAY, SVG_RETRY,
    file_icon, icon_from_svg,
)
from .theme import current_colors

_ICON_PX = 16
_BTN_PX = 28


# ══════════════════════════════════════════════════════════════════════
#  Progress bar
# ══════════════════════════════════════════════════════════════════════
def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


class DownloadProgressBar(QProgressBar):
    """Bar pil tipis: isi gradasi warna aksen Frame + kilau yang bergerak.

    Warna mengikuti status (property `dl` yang diset `set_dl_state`):
    aksen saat mengunduh, kuning saat jeda/antre, hijau saat selesai,
    merah saat gagal/batal. Mode tak-tentu (range 0..0) memakai sapuan.
    """

    _TICK_MS = 33

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadBar")
        self.setTextVisible(False)
        self.setRange(0, 100)
        self.setFixedHeight(6)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK_MS)
        self._timer.timeout.connect(self._tick)

    # -- animasi hanya jalan kalau perlu (mengunduh / tak-tentu) ------
    def _animating(self) -> bool:
        busy = self.maximum() == self.minimum()
        return self.isVisible() and (
            busy or self.property("dl") in (None, "", "downloading")
        )

    def _sync_timer(self) -> None:
        if getattr(self, "_timer", None) is None:
            return          # dipanggil dari QProgressBar.__init__
        if self._animating():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.018) % 1.0
        self.update()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._sync_timer()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self._timer.stop()

    def setValue(self, v: int) -> None:
        super().setValue(v)
        self._sync_timer()

    def setRange(self, lo: int, hi: int) -> None:
        super().setRange(lo, hi)
        self._sync_timer()

    def setProperty(self, name, value) -> bool:
        ok = super().setProperty(name, value)
        if name == "dl":
            self._sync_timer()
        return ok

    def sizeHint(self) -> QSize:
        return QSize(120, 6)

    # -- gambar -------------------------------------------------------
    def _fill_color(self) -> QColor:
        c = current_colors()
        key = {
            "done": "success",
            "paused": "warn", "queued": "warn", "retrying": "warn",
            "failed": "danger", "cancelled": "danger",
        }.get(self.property("dl") or "downloading", "accent")
        return QColor(c[key])

    def paintEvent(self, _event) -> None:
        c = current_colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect())
        radius = r.height() / 2

        track = QPainterPath()
        track.addRoundedRect(r, radius, radius)
        p.fillPath(track, QColor(c["bg_lighter"]))

        base = self._fill_color()
        bright = _mix(base, QColor("#ffffff"), 0.28)
        busy = self.maximum() == self.minimum()

        if busy:
            seg = r.width() * 0.32
            x = -seg + (r.width() + seg) * self._phase
            fill = QRectF(max(0.0, x), 0, 0, r.height())
            fill.setRight(min(r.width(), x + seg))
            if fill.width() <= 0:
                p.end()
                return
        else:
            span = max(1, self.maximum() - self.minimum())
            frac = (self.value() - self.minimum()) / span
            frac = max(0.0, min(1.0, frac))
            w = r.width() * frac
            if w <= 0:
                p.end()
                return
            # Minimal selebar diameter supaya ujung kiri tetap bulat.
            fill = QRectF(0, 0, max(w, r.height()), r.height())

        p.save()
        p.setClipPath(track)
        grad = QLinearGradient(fill.left(), 0, max(fill.right(), 1), 0)
        grad.setColorAt(0.0, base)
        grad.setColorAt(1.0, bright)
        fp = QPainterPath()
        fp.addRoundedRect(fill, radius, radius)
        p.fillPath(fp, grad)

        # Kilau halus yang menyapu isi bar (hanya saat mengunduh).
        if not busy and self.property("dl") in (None, "", "downloading"):
            gw = min(fill.width(), 46.0)
            gx = fill.left() + (fill.width() + gw) * self._phase - gw
            sheen = QLinearGradient(gx, 0, gx + gw, 0)
            hi = QColor(255, 255, 255, 0)
            mid = QColor(255, 255, 255, 70)
            sheen.setColorAt(0.0, hi)
            sheen.setColorAt(0.5, mid)
            sheen.setColorAt(1.0, hi)
            p.setClipPath(fp)
            p.fillRect(QRectF(gx, 0, gw, r.height()), sheen)
        p.restore()
        p.end()


# ══════════════════════════════════════════════════════════════════════
#  Bagian-bagian kartu
# ══════════════════════════════════════════════════════════════════════
class _ElidedLabel(QLabel):
    """Label satu baris yang dipotong dengan '…' di tengah-akhir."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.setMinimumWidth(0)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._apply()

    def full_text(self) -> str:
        return self._full

    def _apply(self) -> None:
        fm = QFontMetrics(self.font())
        self.setText(fm.elidedText(
            self._full, Qt.TextElideMode.ElideRight, max(0, self.width())
        ))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._apply()

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        # Font bisa berubah setelah QSS diterapkan.
        if e.type().name == "FontChange":
            self._apply()


def _tool_icon(svg: str) -> QIcon:
    """Ikon tombol: warna redam saat aktif, lebih pudar saat nonaktif."""
    c = current_colors()
    icon = QIcon()
    on = icon_from_svg(svg, color=c["muted"], size=_ICON_PX)
    off = icon_from_svg(svg, color=c["border_light"], size=_ICON_PX)
    px = QSize(_ICON_PX, _ICON_PX)
    for mode, src in ((QIcon.Mode.Normal, on), (QIcon.Mode.Active, on),
                      (QIcon.Mode.Disabled, off)):
        icon.addPixmap(src.pixmap(px), mode)
    return icon


class DownloadHeader(QWidget):
    """Bagian atas: ikon jenis file (.zip, .mp3, ...) dan nama file."""

    def __init__(self, filename: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadHeader")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        self.kind_icon = QLabel()
        self.kind_icon.setFixedSize(32, 32)
        lay.addWidget(self.kind_icon)

        self.name = _ElidedLabel()
        self.name.setObjectName("DownloadName")
        lay.addWidget(self.name, 1)

        self.set_filename(filename)

    def set_filename(self, filename: str) -> None:
        self.kind_icon.setPixmap(
            file_icon(file_kind(filename), 32).pixmap(32, 32)
        )
        self.name.set_full_text(filename)


class DownloadFooter(QWidget):
    """Bagian bawah: status/ETA, tombol ikon (tanpa teks), progress bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadFooter")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        col = QVBoxLayout(self)
        col.setContentsMargins(12, 8, 10, 10)
        col.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(2)
        self.status = QLabel("Waiting…")
        self.status.setObjectName("DownloadStatus")
        self.status.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.status.setMinimumWidth(0)
        row.addWidget(self.status, 1)

        self.pause_btn = self._icon_btn(SVG_PAUSE, "Pause")
        self.retry_btn = self._icon_btn(SVG_RETRY, "Retry")
        self.retry_btn.hide()
        self.cancel_btn = self._icon_btn(SVG_CLOSE, "Cancel")
        self.open_btn = self._icon_btn(SVG_OPEN_FILE, "Open file")
        self.folder_btn = self._icon_btn(SVG_FOLDER, "Show in folder")
        for b in (self.pause_btn, self.retry_btn, self.cancel_btn,
                  self.open_btn, self.folder_btn):
            row.addWidget(b)
        col.addLayout(row)

        self.bar = DownloadProgressBar()
        col.addWidget(self.bar)

    @staticmethod
    def _icon_btn(svg: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("DownloadIconButton")
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setFixedSize(_BTN_PX, _BTN_PX)
        b.setIconSize(QSize(_ICON_PX, _ICON_PX))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setIcon(_tool_icon(svg))
        return b

    def set_pause_mode(self, paused: bool) -> None:
        svg = SVG_PLAY if paused else SVG_PAUSE
        tip = "Resume" if paused else "Pause"
        self.pause_btn.setToolTip(tip)
        self.pause_btn.setAccessibleName(tip)
        self.pause_btn.setIcon(_tool_icon(svg))


# ══════════════════════════════════════════════════════════════════════
#  Kartu utuh
# ══════════════════════════════════════════════════════════════════════
class DownloadItemWidget(QFrame):
    _TERMINAL = ("done", "failed", "cancelled")

    def __init__(self, req: QWebEngineDownloadRequest, manager=None,
                 parent=None) -> None:
        super().__init__(parent)
        self.req = req
        self._manager = manager
        self._meter = SpeedMeter()
        self._finished = False
        self._status = ""
        self.speed = 0.0

        self.setObjectName("DownloadCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = DownloadHeader(req.downloadFileName())
        self.footer = DownloadFooter()
        lay.addWidget(self.header)
        lay.addWidget(self.footer)

        # Alias lama supaya kode/tes lain tetap jalan.
        self.kind_icon = self.header.kind_icon
        self.name = self.header.name
        self.status = self.footer.status
        self.bar = self.footer.bar
        self.pause_btn = self.footer.pause_btn
        self.retry_btn = self.footer.retry_btn
        self.cancel_btn = self.footer.cancel_btn
        self.open_btn = self.footer.open_btn
        self.folder_btn = self.footer.folder_btn

        self.pause_btn.clicked.connect(self._toggle_pause)
        self.retry_btn.clicked.connect(self._retry)
        self.cancel_btn.clicked.connect(self._cancel)
        self.open_btn.clicked.connect(self._open_file)
        self.open_btn.setEnabled(False)
        self.folder_btn.clicked.connect(self._open_folder)

        # receivedBytesChanged sengaja tidak dipakai (terlalu sering saat
        # banyak unduhan); dialog memanggil `tick()` berkala.
        self.req.totalBytesChanged.connect(self._refresh)
        self.req.stateChanged.connect(self._refresh)
        self.req.isPausedChanged.connect(self._refresh)
        self._refresh()

    def path(self) -> Path:
        return Path(self.req.downloadDirectory()) / self.req.downloadFileName()

    def status_key(self) -> str:
        return self._status

    def is_finished(self) -> bool:
        return self._status in self._TERMINAL

    def _refresh(self, *_):
        req = self.req
        status = request_status(req, self._manager)
        total = req.totalBytes()
        got = req.receivedBytes()
        now = time.monotonic()
        if status == "downloading":
            self.speed = self._meter.update(got, now)
        else:
            self._meter.reset(got, now)
            self.speed = 0.0

        if total > 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(got * 100 / total))
        elif status == "downloading":
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
        if status == "done":
            self.bar.setRange(0, 100)
            self.bar.setValue(100)

        self.status.setText(
            status_text(req, status, self.speed, self._manager)
        )
        set_dl_state(self.bar, status)
        set_dl_state(self.status, status)
        self.bar.update()
        self._status = status
        self._finished = status in self._TERMINAL

        active = status not in self._TERMINAL
        self.pause_btn.setVisible(active)
        paused = status == "paused"
        self.footer.set_pause_mode(paused)
        self.pause_btn.setEnabled(status != "retrying")
        self.cancel_btn.setVisible(active)
        self.retry_btn.setVisible(status == "failed")
        self.open_btn.setEnabled(status == "done")

    def tick(self):
        if self._finished:
            return
        self._refresh()

    def _toggle_pause(self):
        if self._manager is not None:
            if self._status == "paused":
                self._manager.user_resume(self.req)
            else:
                self._manager.user_pause(self.req)
        elif self.req.isPaused():
            self.req.resume()
        else:
            self.req.pause()
        self._refresh()

    def _retry(self):
        if self._manager is not None:
            self._manager.retry_now(self.req)
        else:
            self.req.resume()
        self._refresh()

    def _cancel(self):
        if self._manager is not None:
            self._manager.user_cancel(self.req)
        else:
            self.req.cancel()

    def _open_file(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path())))

    def _open_folder(self):
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(self.req.downloadDirectory())
        )
