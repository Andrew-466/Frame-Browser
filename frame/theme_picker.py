"""Pemilih tema berupa kartu pratinjau (bukan dropdown)."""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QAbstractButton, QButtonGroup, QGridLayout, QWidget

from .theme import THEMES, current_colors

TILE_W, TILE_H, LABEL_H = 148, 106, 24
_DOTS = ((.12, .18, 3), (.30, .08, 2), (.78, .16, 3), (.90, .34, 2), (.08, .52, 2),
         (.92, .62, 3), (.20, .84, 3), (.70, .88, 2), (.50, .12, 2), (.38, .90, 2))


def _draw_preview(p: QPainter, r: QRectF, c: dict, mode: str) -> None:
    """Gambar mini halaman New Tab (mode "newtab") atau jendela browser ("browser")."""
    p.fillRect(r, QColor(c["bg"]))
    rad = 7 * c.get("shape", 1.0)
    top = r.top()
    if mode == "browser":
        p.fillRect(QRectF(r.left(), top, r.width(), 20), QColor(c["toolbar"]))
        for i in range(3):                              # deretan tab
            tab = QRectF(r.left() + 8 + i * 44, top + 8, 40, 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["tab_active"] if i == 0 else c["bg_light"]))
            p.drawRoundedRect(tab, 3, 3)
            if i == 0:
                p.setBrush(QColor(c["accent"]))
                p.drawRect(QRectF(tab.left() + 3, tab.top(), tab.width() - 6, 2))
        top += 20
        r = QRectF(r.left(), top, r.width(), r.height() - 20)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["text_dim"]))                   # titik/animasi
    p.setOpacity(.55)
    for fx, fy, s in _DOTS:
        p.drawRect(QRectF(r.left() + fx * r.width(), top + fy * r.height(), s, s))
    p.setOpacity(1)
    font = QFont(); font.setBold(True); font.setPixelSize(15)
    p.setFont(font)
    fm = QFontMetrics(font)
    tw = fm.horizontalAdvance("Frame")
    x = r.center().x() - (tw + 8) / 2
    y = top + r.height() * .36
    p.setPen(QColor(c["text"]))
    p.drawText(int(x), int(y), "Frame")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["accent"]))
    p.drawEllipse(QRectF(x + tw + 1, y - 5, 5, 5))
    pill = QRectF(r.center().x() - r.width() * .31, top + r.height() * .52, r.width() * .62, 16)
    p.setBrush(QColor(c["bg_lighter"]))
    p.setPen(QPen(QColor(c["accent"]), 1))
    p.drawRoundedRect(pill, min(rad, 8), min(rad, 8))
    p.setPen(Qt.PenStyle.NoPen)                         # "chip" aksen, seperti tombol
    p.setBrush(QColor(c["accent"]))
    p.drawRoundedRect(QRectF(r.right() - 34, r.bottom() - 20, 26, 12), 3 * c.get("shape", 1.0), 3 * c.get("shape", 1.0))


class ThemeTile(QAbstractButton):
    def __init__(self, key: str, label: str, mode: str, parent=None) -> None:
        super().__init__(parent)
        self.key, self.label, self.mode = key, label, mode
        self.setCheckable(True)
        self.setFixedSize(TILE_W, TILE_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(label)
        self.setAccessibleName(label)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        prev = QRectF(2, 2, TILE_W - 4, TILE_H - LABEL_H - 2)
        path = QPainterPath()
        path.addRoundedRect(prev, 10, 10)
        p.save()
        p.setClipPath(path)
        if self.key == "auto":                          # separuh gelap, separuh terang
            half = prev.width() / 2
            for i, name in enumerate(("dark", "light")):
                p.save()
                p.setClipRect(QRectF(prev.left() + i * half, prev.top(), half, prev.height()), Qt.ClipOperation.IntersectClip)
                _draw_preview(p, prev, THEMES[name], self.mode)
                p.restore()
        else:
            _draw_preview(p, prev, THEMES[self.key], self.mode)
        p.restore()
        ui = current_colors()
        if self.isChecked():
            p.setPen(QPen(QColor(ui["accent"]), 2.5))
        else:
            p.setPen(QPen(QColor(ui["border_light"] if self.underMouse() else ui["border"]), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.isChecked():                            # lencana centang
            cx, cy = prev.right() - 14, prev.top() + 14
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ui["accent"]))
            p.drawEllipse(QRectF(cx - 8, cy - 8, 16, 16))
            p.setPen(QPen(QColor(ui["check_fg"]), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(cx + dx, cy + dy) for dx, dy in ((-3.5, 0), (-1, 2.8), (3.5, -2.8))])
        p.setPen(QColor(ui["text"]))
        font = QFont(self.font()); font.setPixelSize(12)
        p.setFont(font)
        text = QFontMetrics(font).elidedText(self.label, Qt.TextElideMode.ElideRight, TILE_W - 8)
        p.drawText(QRectF(0, TILE_H - LABEL_H, TILE_W, LABEL_H), Qt.AlignmentFlag.AlignCenter, text)

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


class ThemeGallery(QWidget):
    """Kisi kartu pratinjau; API mirip QComboBox (`currentData`, `setCurrentData`)."""
    changed = pyqtSignal(str)

    def __init__(self, items: list[tuple[str, str]], mode: str, current: str,
                 columns: int = 3, parent=None) -> None:
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._tiles: dict[str, ThemeTile] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        for i, (key, label) in enumerate(items):
            t = ThemeTile(key, label, mode)
            self._group.addButton(t)
            self._tiles[key] = t
            grid.addWidget(t, i // columns, i % columns)
        grid.setColumnStretch(columns, 1)
        self.setCurrentData(current)
        self._group.buttonClicked.connect(lambda b: self.changed.emit(b.key))

    def currentData(self) -> str:
        for key, t in self._tiles.items():
            if t.isChecked():
                return key
        return next(iter(self._tiles))

    def setCurrentData(self, key: str) -> None:
        (self._tiles.get(key) or next(iter(self._tiles.values()))).setChecked(True)
