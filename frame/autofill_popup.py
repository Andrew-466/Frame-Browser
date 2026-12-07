"""Kotak pilihan akun yang muncul di bawah kolom login (isi otomatis)."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .icons import SVG_KEY, icon_from_svg
from .theme import current_colors

_MAX_ROWS = 5
_MIN_W = 260


class AutofillPopup(QFrame):
    picked = pyqtSignal(object)        # Credential
    manage = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AutofillPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # klik tidak mencuri fokus dari halaman
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(6, 6, 6, 6)
        self._lay.setSpacing(2)
        self.hide()

    def show_for(self, view, creds, rect) -> None:
        """`rect` = (x, y, w, h) kolom login dalam piksel CSS pada `view`."""
        host = self.parentWidget()
        if host is None or not creds:
            self.hide()
            return
        c = current_colors()
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
                item.widget().deleteLater()
        self.setStyleSheet(f"""
            QFrame#AutofillPopup {{ background: {c["toolbar"]}; border: 1px solid {c["border_light"]}; border-radius: 12px; }}
            QPushButton#AfRow {{ border: none; border-radius: 8px; text-align: left; background: transparent; }}
            QPushButton#AfRow:hover {{ background: {c["accent_soft"]}; }}
            QLabel#AfUser {{ color: {c["text"]}; font-weight: 600; background: transparent; }}
            QLabel#AfDom {{ color: {c["text_dim"]}; font-size: 11px; background: transparent; }}
            QPushButton#AfManage {{ border: none; border-top: 1px solid {c["border"]}; border-radius: 0;
                color: {c["text_dim"]}; font-size: 11px; padding: 6px; background: transparent; }}
            QPushButton#AfManage:hover {{ color: {c["text"]}; }}
        """)
        pix = icon_from_svg(SVG_KEY, color=c["accent"], size=18).pixmap(18, 18)
        for cred in creds[:_MAX_ROWS]:
            row = QPushButton()
            row.setObjectName("AfRow")
            row.setFixedHeight(46)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 4, 10, 4)
            h.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(pix)
            col = QVBoxLayout()
            col.setSpacing(0)
            user = QLabel(cred.username or "(tanpa username)")
            user.setObjectName("AfUser")
            dom = QLabel(cred.title if cred.title and cred.title != cred.domain else cred.domain)
            dom.setObjectName("AfDom")
            col.addWidget(user)
            col.addWidget(dom)
            h.addWidget(ic)
            h.addLayout(col, 1)
            for w in (ic, user, dom):
                w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row.clicked.connect(lambda _=False, cr=cred: self._pick(cr))
            self._lay.addWidget(row)
        more = QPushButton("Kelola password…")
        more.setObjectName("AfManage")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        more.clicked.connect(lambda: (self.hide(), self.manage.emit()))
        self._lay.addWidget(more)

        x, y, w, h = rect
        z = view.zoomFactor() if hasattr(view, "zoomFactor") else 1.0
        width = int(max(_MIN_W, min(w * z, 420)))
        self.setFixedWidth(width)
        self.adjustSize()
        origin = host.mapFromGlobal(view.mapToGlobal(view.rect().topLeft()))
        px = origin.x() + int(x * z)
        py = origin.y() + int((y + h) * z) + 4
        px = max(origin.x(), min(px, origin.x() + view.width() - width))
        if py + self.height() > origin.y() + view.height():          # tak muat di bawah: taruh di atas
            py = max(origin.y(), origin.y() + int(y * z) - self.height() - 4)
        self.move(px, py)
        self.show()
        self.raise_()

    def _pick(self, cred) -> None:
        self.hide()
        self.picked.emit(cred)
