"""Kartu "Simpan password?" yang mengambang di pojok kanan atas area web."""
from __future__ import annotations

import html

from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout,
)

from .icons import SVG_CLOSE, SVG_KEY, icon_from_svg
from .theme import current_colors

_WIDTH = 320
_MARGIN = 12


class SavePasswordBar(QFrame):
    save_requested = pyqtSignal()
    dismiss_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SavePasswordBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(_WIDTH)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(20, 20)
        head.addWidget(self.icon_label)
        self.title_label = QLabel("Simpan password?")
        self.title_label.setObjectName("SpTitle")
        head.addWidget(self.title_label, 1)
        self.close_btn = QToolButton()
        self.close_btn.setObjectName("SpClose")
        self.close_btn.setIconSize(QSize(14, 14))
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.dismiss_requested.emit)
        head.addWidget(self.close_btn)
        lay.addLayout(head)

        self.text_label = QLabel()
        self.text_label.setObjectName("SpText")
        self.text_label.setTextFormat(Qt.TextFormat.RichText)
        self.text_label.setWordWrap(True)
        lay.addWidget(self.text_label)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        self.dismiss_btn = QPushButton("Jangan sekarang")
        self.dismiss_btn.setObjectName("SpGhost")
        self.dismiss_btn.clicked.connect(self.dismiss_requested.emit)
        self.save_btn = QPushButton("Simpan")
        self.save_btn.setObjectName("SpSave")
        self.save_btn.clicked.connect(self.save_requested.emit)
        for b in (self.dismiss_btn, self.save_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(30)
            btns.addWidget(b)
        lay.addLayout(btns)

        self._domain = self._username = self._password = self._url = ""
        self._restyle()
        self.hide()

    def _restyle(self) -> None:
        c = current_colors()
        self.icon_label.setPixmap(icon_from_svg(SVG_KEY, color=c["accent"], size=20).pixmap(20, 20))
        self.close_btn.setIcon(icon_from_svg(SVG_CLOSE, color=c["text_dim"], size=14))
        self.setStyleSheet(f"""
            QFrame#SavePasswordBar {{ background: {c["toolbar"]}; border: 1px solid {c["border_light"]};
                border-radius: 14px; }}
            QLabel#SpTitle {{ font-size: 13px; font-weight: 600; color: {c["text"]}; background: transparent; }}
            QLabel#SpText {{ font-size: 12px; color: {c["text_dim"]}; background: transparent; }}
            QToolButton#SpClose {{ border: none; border-radius: 6px; background: transparent; }}
            QToolButton#SpClose:hover {{ background: {c["bg_lighter"]}; }}
            QPushButton#SpSave {{ background: {c["accent"]}; color: {c["check_fg"]}; border: none;
                border-radius: 8px; padding: 0 16px; font-weight: 600; }}
            QPushButton#SpSave:hover {{ background: {c["accent_hover"]}; }}
            QPushButton#SpGhost {{ background: transparent; color: {c["text"]}; border: none;
                border-radius: 8px; padding: 0 12px; }}
            QPushButton#SpGhost:hover {{ background: {c["bg_lighter"]}; }}
        """)

    def present(self, view) -> None:
        """Tampilkan di pojok kanan atas `view` (kartu ini anak dari widget tab)."""
        host = self.parentWidget()
        if host is None or view is None:
            return
        self._restyle()
        self.adjustSize()
        tr = host.mapFromGlobal(view.mapToGlobal(view.rect().topRight()))
        self.move(max(0, tr.x() - self.width() - _MARGIN), tr.y() + _MARGIN)
        self.show()
        self.raise_()

    def set_credential(self, domain: str, username: str, password: str, url: str) -> None:
        self._domain, self._username, self._password, self._url = domain, username, password, url
        who = html.escape(domain) + (f" · {html.escape(username)}" if username else "")
        self.text_label.setText(f"<b>{who}</b><br>Password: ••••••••")

    def credential(self) -> tuple[str, str, str, str]:
        return (self._domain, self._username, self._password, self._url)

    def clear_credential(self) -> None:
        self._domain = self._username = self._password = self._url = ""
