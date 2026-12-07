"""Overlay pemilih warna & penggaris piksel di atas area web.

Cara kerja: area web difoto sekali (snapshot beku) lalu ditampilkan
kembali di overlay, sehingga yang dilihat = yang diukur. Tidak ada
script yang disuntikkan ke halaman dan tidak ada akses ke isi DOM.

- Mode "color": klik = salin warna piksel ke clipboard (HEX/RGB/HSL).
  Tab = ganti format. Esc / klik kanan = batal.
- Mode "ruler": tarik (drag) untuk mengukur; lepas = salin "LxT" ke
  clipboard. Esc / klik kanan = batal.
"""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QPainter, QPen,
)
from PyQt6.QtWidgets import QWidget

from .colorutil import format_color, next_format, text_color_for
from .core import log

LOUPE_CELLS = 11          # harus ganjil
LOUPE_CELL_PX = 9


def grab_view_image(view) -> QImage | None:
    """Foto area `view`. Utama: tangkap layar (apa adanya yang terlihat);
    cadangan: `view.grab()` (mis. Wayland yang melarang tangkap layar)."""
    try:
        screen = view.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            origin = view.mapToGlobal(QPoint(0, 0)) - screen.geometry().topLeft()
            pm = screen.grabWindow(0, origin.x(), origin.y(),
                                   view.width(), view.height())
            if not pm.isNull():
                return pm.toImage()
    except (RuntimeError, AttributeError) as exc:
        log.debug("screen grab failed: %s", exc)
    try:
        pm = view.grab()
        return None if pm.isNull() else pm.toImage()
    except RuntimeError as exc:
        log.debug("view.grab failed: %s", exc)
        return None


class PickerOverlay(QWidget):
    done = pyqtSignal(str)        # pesan hasil untuk toast

    def __init__(self, view, image: QImage, mode: str = "color",
                 fmt: str = "hex") -> None:
        super().__init__(view)
        self._view = view
        self._img = image
        self._mode = mode if mode in ("color", "ruler") else "color"
        self._fmt = fmt
        self._pos = QPoint(-1, -1)
        self._drag_start: QPoint | None = None
        self._drag_rect = QRect()
        self._closed = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(view.rect())
        view.installEventFilter(self)

    # ── Siklus hidup ────────────────────────────────────────────────
    def start(self) -> None:
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def eventFilter(self, obj, event):  # type: ignore[override]
        if obj is self._view and event.type() in (
            QEvent.Type.Resize, QEvent.Type.Hide,
        ):
            self._finish("")          # ukuran berubah: foto sudah usang
        return False

    def _finish(self, message: str) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._view.removeEventFilter(self)
        except RuntimeError:
            pass
        self.hide()
        self.deleteLater()
        if message:
            self.done.emit(message)

    # ── Koordinat → piksel gambar ───────────────────────────────────
    def _scale(self) -> tuple[float, float]:
        w, h = max(1, self.width()), max(1, self.height())
        return self._img.width() / w, self._img.height() / h

    def _img_xy(self, p: QPoint) -> tuple[int, int]:
        sx, sy = self._scale()
        x = min(max(int(p.x() * sx), 0), self._img.width() - 1)
        y = min(max(int(p.y() * sy), 0), self._img.height() - 1)
        return x, y

    def _rgb_at(self, p: QPoint) -> tuple[int, int, int]:
        x, y = self._img_xy(p)
        c = self._img.pixelColor(x, y)
        return c.red(), c.green(), c.blue()

    # ── Input ───────────────────────────────────────────────────────
    def mouseMoveEvent(self, e) -> None:
        self._pos = e.position().toPoint()
        if self._mode == "ruler" and self._drag_start is not None:
            self._drag_rect = QRect(self._drag_start, self._pos).normalized()
        self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.RightButton:
            self._finish("")
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = e.position().toPoint()
        if self._mode == "color":
            text = format_color(self._rgb_at(p), self._fmt)
            QGuiApplication.clipboard().setText(text)
            self._finish(f"Color {text} copied")
        else:
            self._drag_start = p
            self._drag_rect = QRect(p, p)
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if (self._mode != "ruler" or self._drag_start is None
                or e.button() != Qt.MouseButton.LeftButton):
            return
        r = self._drag_rect
        self._drag_start = None
        if r.width() < 2 and r.height() < 2:
            self._drag_rect = QRect()
            self.update()
            return
        text = self._measure_text(r)
        QGuiApplication.clipboard().setText(text.split(" ")[0])
        self._finish(f"Size {text} copied")

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self._finish("")
        elif e.key() == Qt.Key.Key_Tab and self._mode == "color":
            self._fmt = next_format(self._fmt)
            self.update()
        else:
            super().keyPressEvent(e)

    # ── Gambar ──────────────────────────────────────────────────────
    def _measure_text(self, r: QRect) -> str:
        sx, sy = self._scale()
        w_dev, h_dev = round(r.width() * sx), round(r.height() * sy)
        text = f"{r.width()}x{r.height()}px"
        if (sx, sy) != (1.0, 1.0):
            text += f" ({w_dev}x{h_dev} device px)"
        return text

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.drawImage(self.rect(), self._img)
        p.fillRect(self.rect(), QColor(0, 0, 0, 28))      # redam sedikit
        self._paint_hint(p)
        if self._pos.x() >= 0:
            if self._mode == "color":
                self._paint_loupe(p)
            else:
                self._paint_ruler(p)
        p.end()

    def _paint_hint(self, p: QPainter) -> None:
        if self._mode == "color":
            msg = (f"Click: copy {self._fmt.upper()}   •   Tab: switch format"
                   "   •   Esc/right-click: cancel")
        else:
            msg = "Drag to measure   •   Esc/right-click: cancel"
        p.setFont(QFont(self.font().family(), 9))
        w = p.fontMetrics().horizontalAdvance(msg) + 20
        box = QRect((self.width() - w) // 2, 8, w, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 20, 215))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, msg)

    def _paint_loupe(self, p: QPainter) -> None:
        cx, cy = self._img_xy(self._pos)
        half = LOUPE_CELLS // 2
        size = LOUPE_CELLS * LOUPE_CELL_PX
        x0, y0 = self._pos.x() + 22, self._pos.y() + 22
        if x0 + size + 4 > self.width():
            x0 = self._pos.x() - 22 - size
        if y0 + size + 34 > self.height():
            y0 = self._pos.y() - 22 - size - 30
        p.setPen(Qt.PenStyle.NoPen)
        for iy in range(LOUPE_CELLS):
            for ix in range(LOUPE_CELLS):
                sx, sy = cx + ix - half, cy + iy - half
                if 0 <= sx < self._img.width() and 0 <= sy < self._img.height():
                    p.setBrush(self._img.pixelColor(sx, sy))
                else:
                    p.setBrush(QColor(40, 40, 40))
                p.drawRect(x0 + ix * LOUPE_CELL_PX, y0 + iy * LOUPE_CELL_PX,
                           LOUPE_CELL_PX, LOUPE_CELL_PX)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawRect(x0 + half * LOUPE_CELL_PX, y0 + half * LOUPE_CELL_PX,
                   LOUPE_CELL_PX, LOUPE_CELL_PX)
        p.setPen(QPen(QColor("#202020"), 1))
        p.drawRect(x0 - 1, y0 - 1, size + 1, size + 1)

        rgb = self._rgb_at(self._pos)
        label = QRect(x0, y0 + size + 2, size, 26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*rgb))
        p.drawRoundedRect(label, 4, 4)
        p.setPen(QColor(text_color_for(rgb)))
        p.setFont(QFont(self.font().family(), 9, QFont.Weight.DemiBold))
        p.drawText(label, Qt.AlignmentFlag.AlignCenter,
                   format_color(rgb, self._fmt))

    def _paint_ruler(self, p: QPainter) -> None:
        # Garis bantu silang di kursor.
        p.setPen(QPen(QColor(255, 255, 255, 140), 1, Qt.PenStyle.DashLine))
        p.drawLine(0, self._pos.y(), self.width(), self._pos.y())
        p.drawLine(self._pos.x(), 0, self._pos.x(), self.height())
        r = self._drag_rect
        if self._drag_start is None or r.isNull():
            return
        p.setBrush(QColor(80, 160, 255, 50))
        p.setPen(QPen(QColor("#4FA3FF"), 1))
        p.drawRect(r)
        text = self._measure_text(r)
        p.setFont(QFont(self.font().family(), 9, QFont.Weight.DemiBold))
        w = p.fontMetrics().horizontalAdvance(text) + 14
        ty = r.bottom() + 6 if r.bottom() + 30 < self.height() else r.top() - 28
        box = QRect(min(r.left(), max(0, self.width() - w)), ty, w, 22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 20, 225))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


def start_picker(view, mode: str, fmt: str, on_done) -> PickerOverlay | None:
    """Foto `view` lalu pasang overlay. None bila foto gagal."""
    img = grab_view_image(view)
    if img is None or img.isNull():
        return None
    overlay = PickerOverlay(view, img, mode=mode, fmt=fmt)
    overlay.done.connect(on_done)
    overlay.start()
    return overlay
