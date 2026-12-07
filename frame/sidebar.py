"""Bilah utilitas di sisi kanan: maksimal 6 ikon tersemat, bisa diganti."""
from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QPoint, QSize, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QFrame, QMenu, QToolButton, QVBoxLayout

from .icons import SVG_SLIDERS, icon_from_svg
from .theme import current_colors

MAX_PINNED = 6
WIDTH = 46


class UtilityBar(QFrame):
    """`catalog`: id -> (svg, label, target); target = fungsi atau QMenu (muncul di kiri tombol).
    `pinned`: id yang tampil berurutan; `on_change(ids)` dipanggil saat pilihan berubah."""

    def __init__(self, catalog: dict, pinned: list[str],
                 on_change: Callable[[list[str]], None], parent=None) -> None:
        super().__init__(parent)
        self._catalog = catalog
        self._pinned = [i for i in dict.fromkeys(pinned) if i in catalog][:MAX_PINNED]
        self._on_change = on_change
        self.setObjectName("UtilityBar")
        self.setFixedWidth(WIDTH)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(6, 8, 6, 8)
        self._lay.setSpacing(4)
        self.refresh()

    def pinned(self) -> list[str]:
        return list(self._pinned)

    def _button(self, svg: str, tip: str, color: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("UtilityButton")
        b.setIcon(icon_from_svg(svg, color=color, size=18))
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(36, 36)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def refresh(self) -> None:
        """Bangun ulang tombol (setelah ganti pilihan atau tema)."""
        c = current_colors()
        self.setStyleSheet(f"""
            QFrame#UtilityBar {{ background: {c["toolbar"]}; }}
            QToolButton#UtilityButton {{ border: none; border-radius: 10px; background: transparent; }}
            QToolButton#UtilityButton:hover {{ background: {c["bg_lighter"]}; }}
            QToolButton#UtilityButton:pressed {{ background: {c["accent_soft"]}; }}
        """)
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)      # hilang seketika, tanpa bayangan tombol lama
                item.widget().deleteLater()
        for uid in self._pinned:
            svg, label, target = self._catalog[uid]
            b = self._button(svg, label, c["text"])
            b.clicked.connect(lambda _=False, btn=b, t=target: self._run(btn, t))
            self._lay.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        self._lay.addStretch(1)
        more = self._button(SVG_SLIDERS, "Choose utilities", c["text_dim"])
        more.clicked.connect(lambda: self._choose(more))
        self._lay.addWidget(more, 0, Qt.AlignmentFlag.AlignHCenter)

    def _run(self, btn: QToolButton, target) -> None:
        if isinstance(target, QMenu):
            target.exec(btn.mapToGlobal(QPoint(-target.sizeHint().width(), 0)))
        else:
            target()

    def _choose(self, btn: QToolButton) -> None:
        """Daftar semua utilitas; centang = tersemat. Penuh (6) -> sisanya dinonaktifkan."""
        menu = QMenu(self)
        head = QAction(f"Pin up to {MAX_PINNED} utilities", menu)
        head.setEnabled(False)
        menu.addAction(head)
        menu.addSeparator()
        full = len(self._pinned) >= MAX_PINNED
        c = current_colors()
        for uid, (svg, label, _t) in self._catalog.items():
            act = QAction(icon_from_svg(svg, color=c["text"], size=20), label, menu)
            act.setCheckable(True)
            act.setChecked(uid in self._pinned)
            act.setEnabled(uid in self._pinned or not full)
            act.toggled.connect(lambda on, u=uid: self._toggle(u, on))
            menu.addAction(act)
        menu.exec(btn.mapToGlobal(QPoint(-menu.sizeHint().width(), -menu.sizeHint().height() + btn.height())))

    def _toggle(self, uid: str, on: bool) -> None:
        if on and uid not in self._pinned and len(self._pinned) < MAX_PINNED:
            self._pinned.append(uid)
        elif not on and uid in self._pinned:
            self._pinned.remove(uid)
        else:
            return
        self.refresh()
        self._on_change(self.pinned())
