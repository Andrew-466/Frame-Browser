"""Saklar on/off dengan animasi geser (pengganti QCheckBox bergaya saklar)."""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, pyqtProperty,
)
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QCheckBox

from .theme import current_colors

_W, _H, _GAP, _PAD = 36, 20, 10, 3


class Switch(QCheckBox):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._pos = 1.0 if self.isChecked() else 0.0
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, v: float) -> None:
        self._pos = v
        self.update()

    pos = pyqtProperty(float, _get_pos, _set_pos)

    def _slide(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on: bool) -> None:           # kondisi awal: tanpa animasi
        super().setChecked(on)
        if not self.isVisible():
            self._anim.stop()
            self._pos = 1.0 if on else 0.0

    def sizeHint(self) -> QSize:
        w = _W + (_GAP + self.fontMetrics().horizontalAdvance(self.text()) if self.text() else 0)
        return QSize(w + 2, max(_H + 4, self.fontMetrics().height() + 4))

    def minimumSizeHint(self) -> QSize:
        return QSize(_W + 2, _H + 4)

    def paintEvent(self, _e) -> None:
        c = current_colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        y = (self.height() - _H) / 2
        track = QRectF(1, y, _W, _H)
        off, on = QColor(c["bg_lighter"]), QColor(c["accent"])
        t = self._pos
        mix = QColor(*(round(off.getRgb()[i] + (on.getRgb()[i] - off.getRgb()[i]) * t) for i in range(3)))
        if self.underMouse() and self.isEnabled() and t < 1:
            mix = mix.lighter(112)
        p.setPen(QPen(QColor(c["border_light"]), 1) if t < 1 else Qt.PenStyle.NoPen)
        p.setBrush(mix)
        p.drawRoundedRect(track, _H / 2, _H / 2)
        d = _H - 2 * _PAD
        x = track.left() + _PAD + (_W - 2 * _PAD - d) * t
        p.setPen(Qt.PenStyle.NoPen)
        thumb_off, thumb_on = QColor(c["text_dim"]), QColor(c["check_fg"])
        p.setBrush(QColor(*(round(thumb_off.getRgb()[i] + (thumb_on.getRgb()[i] - thumb_off.getRgb()[i]) * t) for i in range(3))))
        p.drawEllipse(QRectF(x, y + _PAD, d, d))
        if self.text():
            p.setOpacity(0.45 if not self.isEnabled() else 1.0)
            p.setPen(self.palette().windowText().color())
            r = QRectF(_W + _GAP + 1, 0, self.width() - _W - _GAP - 1, self.height())
            txt = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, int(r.width()))
            p.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
        p.end()

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)
