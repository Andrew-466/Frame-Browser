"""FindBar, BookmarkBar (dengan overflow chevron), DownloadShelf."""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, pyqtSignal, QTimer, QEvent
from PyQt6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .core import human_size
from .download_logic import SpeedMeter, file_kind
from .downloads import request_status, set_dl_state, status_text
from .icons import (
    SVG_ARROW_DOWN, SVG_ARROW_UP, SVG_CHEVRON_RIGHT, SVG_CLOSE, SVG_FOLDER,
    file_icon, icon_from_svg,
)
from .theme import THEMES


def _theme_colors(store):
    name = store.settings.get("theme", "dark")
    return THEMES.get(name, THEMES["dark"])


class FindBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 0)
        lay.setSpacing(6)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find in this page…")
        self.edit.setMaximumWidth(340)
        self.edit.textChanged.connect(lambda _: self._find(False))
        self.edit.returnPressed.connect(lambda: self._find(False))

        prev_btn = QToolButton()
        prev_btn.setToolTip("Previous")
        prev_btn.setAutoRaise(True)
        prev_btn.setFixedSize(28, 28)
        prev_btn.setIcon(icon_from_svg(SVG_ARROW_UP, color="#888888", size=18))
        prev_btn.clicked.connect(lambda: self._find(True))

        next_btn = QToolButton()
        next_btn.setToolTip("Next")
        next_btn.setAutoRaise(True)
        next_btn.setFixedSize(28, 28)
        next_btn.setIcon(icon_from_svg(SVG_ARROW_DOWN, color="#888888", size=18))
        next_btn.clicked.connect(lambda: self._find(False))

        close_btn = QToolButton()
        close_btn.setToolTip("Close")
        close_btn.setAutoRaise(True)
        close_btn.setFixedSize(28, 28)
        close_btn.setIcon(icon_from_svg(SVG_CLOSE, color="#888888", size=16))
        close_btn.clicked.connect(self.hide_bar)

        lay.addWidget(self.edit)
        lay.addWidget(prev_btn)
        lay.addWidget(next_btn)
        lay.addWidget(close_btn)
        lay.addStretch(1)

        self._view = None
        sc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(self.hide_bar)

    def set_view(self, view) -> None:
        self._view = view

    def open_bar(self, view) -> None:
        self.set_view(view)
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()
        if self.edit.text():
            self._find(False)

    def hide_bar(self) -> None:
        if self._view is not None:
            self._view.page().findText("")
        self.hide()

    def _find(self, backward: bool) -> None:
        if self._view is None:
            return
        text = self.edit.text()
        if not text:
            self._view.page().findText("")
            return
        from PyQt6.QtWebEngineCore import QWebEnginePage
        f = QWebEnginePage.FindFlag(0)
        if backward:
            f |= QWebEnginePage.FindFlag.FindBackward
        self._view.page().findText(text, f)


class BookmarkBar(QFrame):
    open_requested = pyqtSignal(QUrl)

    def __init__(self, store, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("BookmarkBar")
        self.store = store
        self._user_wants_visible = True
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

        self.setMinimumHeight(28)
        self.setMaximumHeight(48)
        self.setFixedHeight(36)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 2, 6, 2)
        outer.setSpacing(2)

        self._buttons_wrap = QWidget()
        self._buttons_layout = QHBoxLayout(self._buttons_wrap)
        self._buttons_layout.setContentsMargins(0, 0, 0, 0)
        self._buttons_layout.setSpacing(2)
        outer.addWidget(self._buttons_wrap, 1)

        self._overflow_btn = QToolButton()
        self._overflow_btn.setAutoRaise(True)
        self._overflow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overflow_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._overflow_btn.setToolTip("More bookmarks")
        self._overflow_btn.hide()
        outer.addWidget(self._overflow_btn, 0)

        self._overflow_menu = QMenu(self._overflow_btn)
        self._overflow_btn.setMenu(self._overflow_menu)

        self._all_buttons: list[QToolButton] = []
        self.store.bookmarks_changed.connect(self.refresh)
        self.installEventFilter(self)
        self._apply_icon_colors()
        self.refresh()

    def set_user_visible(self, visible: bool) -> None:
        self._user_wants_visible = visible
        self._update_visibility()

    def _update_visibility(self) -> None:
        self.setVisible(self._user_wants_visible and len(self.store.bookmarks) > 0)

    def _apply_icon_colors(self) -> None:
        c = _theme_colors(self.store)
        self._overflow_btn.setIcon(
            icon_from_svg(SVG_CHEVRON_RIGHT, color=c["text"], size=18)
        )

    def eventFilter(self, obj, event):
        if obj is self and event.type() == QEvent.Type.Resize:
            self._reflow()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def refresh(self) -> None:
        while self._buttons_layout.count():
            item = self._buttons_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        self._all_buttons = []
        for bm in self.store.bookmarks:
            btn = QToolButton()
            btn.setText(bm["title"][:24] + ("…" if len(bm["title"]) > 24 else ""))
            btn.setToolTip(f"{bm['title']}\n{bm['url']}")
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            url_str = bm["url"]
            btn.clicked.connect(
                lambda _, u=url_str: self.open_requested.emit(QUrl(u))
            )
            btn.customContextMenuRequested.connect(
                lambda pos, u=url_str, b=btn: self._context_menu(b, pos, u)
            )
            self._buttons_layout.addWidget(btn)
            self._all_buttons.append(btn)

        self._apply_icon_colors()
        self._update_visibility()
        QTimer.singleShot(0, self._reflow)

    def _reflow(self) -> None:
        if not getattr(self, "_all_buttons", None):
            self._overflow_btn.hide()
            return

        total = self.width() - 12
        overflow_w = self._overflow_btn.sizeHint().width() + 4
        avail = total

        used = 0
        fit_count = 0
        for btn in self._all_buttons:
            w = btn.sizeHint().width() + 2
            if used + w > avail:
                break
            used += w
            fit_count += 1

        if fit_count < len(self._all_buttons):
            avail -= overflow_w
            used = 0
            fit_count = 0
            for btn in self._all_buttons:
                w = btn.sizeHint().width() + 2
                if used + w > avail:
                    break
                used += w
                fit_count += 1

        for i, btn in enumerate(self._all_buttons):
            btn.setVisible(i < fit_count)

        overflow = self._all_buttons[fit_count:]
        if overflow:
            self._overflow_menu.clear()
            for btn in overflow:
                url_str = None
                label = ""
                for bm in self.store.bookmarks:
                    tip = bm["title"] + "\n" + bm["url"]
                    if btn.toolTip() == tip:
                        url_str = bm["url"]
                        label = bm["title"]
                        break
                if url_str is None:
                    continue
                act = self._overflow_menu.addAction(label or url_str)
                act.triggered.connect(
                    lambda _, u=url_str: self.open_requested.emit(QUrl(u))
                )
            self._overflow_btn.show()
        else:
            self._overflow_btn.hide()

    def _context_menu(self, btn: QToolButton, pos, url: str) -> None:
        m = QMenu(self)
        act_open = m.addAction("Open")
        act_open_new = m.addAction("Open in new tab")
        m.addSeparator()
        act_edit = m.addAction("Edit…")
        act_del = m.addAction("Delete")

        chosen = m.exec(btn.mapToGlobal(pos))
        if chosen is act_del:
            self.store.remove_bookmark(url)
        elif chosen is act_open:
            self.open_requested.emit(QUrl(url))
        elif chosen is act_open_new:
            win = self.window()
            if hasattr(win, "add_new_tab"):
                win.add_new_tab(QUrl(url), "New Tab")
        elif chosen is act_edit:
            self._edit(url)

    def _edit(self, url: str) -> None:
        bm = next((b for b in self.store.bookmarks if b["url"] == url), None)
        if not bm:
            return
        nt, ok = QInputDialog.getText(self, "Edit bookmark", "Title:", text=bm["title"])
        if not ok:
            return
        nu, ok = QInputDialog.getText(self, "Edit bookmark", "URL:", text=bm["url"])
        if not ok:
            return
        bm["title"] = nt.strip() or bm["url"]
        bm["url"] = nu.strip() or bm["url"]
        self.store.save()
        self.store.bookmarks_changed.emit()


class _ElidedLabel(QLabel):
    """QLabel yang memotong teks di tengah ("abc…xyz.rar") sesuai lebar."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self._full = ""
        # Ignored: lebar ditentukan layout, bukan panjang teks
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def _elide(self) -> None:
        w = max(self.width(), 40)
        self.setText(
            self.fontMetrics().elidedText(
                self._full, Qt.TextElideMode.ElideMiddle, w
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()


class ShelfItem(QFrame):
    _TERMINAL = ("done", "failed", "cancelled")

    def __init__(self, req: QWebEngineDownloadRequest, manager=None,
                 parent=None) -> None:
        super().__init__(parent)
        self.req = req
        self._manager = manager
        self._meter = SpeedMeter()
        self._status = ""
        self.setFrameShape(QFrame.Shape.NoFrame)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(8)

        self.kind_icon = QLabel()
        self.kind_icon.setFixedSize(20, 20)
        self.kind_icon.setPixmap(
            file_icon(file_kind(req.downloadFileName()), 20).pixmap(20, 20)
        )
        top.addWidget(self.kind_icon)

        self.name = _ElidedLabel(req.downloadFileName())
        self.name.setStyleSheet("font-size: 12px; font-weight: 600;")
        top.addWidget(self.name, 1)

        self.info = QLabel("")
        self.info.setStyleSheet("font-size: 11px; color: #888888;")
        self.info.setMinimumWidth(0)
        self.info.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
        )
        top.addWidget(self.info)

        self.folder = QToolButton()
        self.folder.setToolTip("Show in folder")
        self.folder.setAutoRaise(True)
        self.folder.setFixedSize(22, 22)
        self.folder.setIcon(icon_from_svg(SVG_FOLDER, color="#888888", size=14))
        self.folder.clicked.connect(self._open_folder)
        self.folder.hide()
        top.addWidget(self.folder)

        self.cancel = QToolButton()
        self.cancel.setToolTip("Cancel")
        self.cancel.setAutoRaise(True)
        self.cancel.setFixedSize(22, 22)
        self.cancel.setIcon(icon_from_svg(SVG_CLOSE, color="#888888", size=14))
        self.cancel.clicked.connect(self._cancel)
        top.addWidget(self.cancel)

        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(4)
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        lay.addWidget(self.bar)

        # receivedBytesChanged sengaja TIDAK dipakai: terlalu sering.
        # Progres/kecepatan diperbarui oleh `tick()` (dipanggil shelf).
        req.totalBytesChanged.connect(self._upd)
        req.stateChanged.connect(self._upd)
        paused_sig = getattr(req, "isPausedChanged", None)
        if paused_sig is not None:
            paused_sig.connect(self._upd)
        self._upd()

    @property
    def status(self) -> str:
        return self._status

    def is_finished(self) -> bool:
        return self._status in self._TERMINAL

    def tick(self) -> None:
        if not self.is_finished():
            self._upd()

    def _cancel(self, *_):
        if self._manager is not None:
            self._manager.user_cancel(self.req)
        else:
            self.req.cancel()

    def _open_folder(self, *_):
        try:
            d = self.req.downloadDirectory()
        except (AttributeError, RuntimeError):
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(d))))

    def _upd(self, *_):
        req = self.req
        status = request_status(req, self._manager)
        total = req.totalBytes()
        got = req.receivedBytes()
        now = time.monotonic()
        if status == "downloading":
            speed = self._meter.update(got, now)
        else:
            self._meter.reset(got, now)
            speed = 0.0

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

        self.info.setText(
            status_text(req, status, speed, self._manager, compact=True)
        )
        self.info.setToolTip(
            f"{human_size(got)} / {human_size(total)}" if total > 0 else ""
        )
        set_dl_state(self.bar, status)
        self._status = status
        self.cancel.setEnabled(status not in self._TERMINAL)
        self.folder.setVisible(status == "done")


class DownloadShelf(QFrame):
    show_all_requested = pyqtSignal()

    _MAX_VISIBLE_ROWS = 3
    _MIN_HEIGHT = 60
    _MARGIN_V = 6

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFixedHeight(self._MIN_HEIGHT)
        self.items: list[ShelfItem] = []
        self._manager = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)

        left = QVBoxLayout(); left.setSpacing(2)
        self.title = QLabel("Downloads")
        self.title.setStyleSheet("font-size: 12px; font-weight: 600;")
        left.addWidget(self.title)
        self.show_all = QPushButton("Show all")
        self.show_all.setFixedHeight(22)
        self.show_all.setStyleSheet("font-size: 11px; padding: 2px 10px;")
        self.show_all.clicked.connect(self.show_all_requested.emit)
        left.addWidget(self.show_all)
        left.addStretch(1)
        left_wrap = QWidget(); left_wrap.setLayout(left)
        left_wrap.setFixedWidth(150)
        lay.addWidget(left_wrap)

        self.inner = QVBoxLayout()
        self.inner.setSpacing(2)
        self.inner.setContentsMargins(0, 0, 0, 0)
        self.inner.addStretch(1)
        inner_wrap = QWidget()
        inner_wrap.setLayout(self.inner)
        inner_wrap.setStyleSheet("background: transparent;")
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.setWidget(inner_wrap)
        lay.addWidget(self._scroll, 1)

        close_btn = QToolButton()
        close_btn.setToolTip("Hide")
        close_btn.setAutoRaise(True)
        close_btn.setFixedSize(22, 22)
        close_btn.setIcon(icon_from_svg(SVG_CLOSE, color="#888888", size=14))
        close_btn.clicked.connect(self.hide_shelf)
        lay.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignTop)

        self._auto_hide = QTimer(self)
        self._auto_hide.setSingleShot(True)
        self._auto_hide.setInterval(3500)
        self._auto_hide.timeout.connect(self._maybe_hide)

        # Satu timer untuk semua baris: progres/kecepatan/ETA.
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(500)
        self._tick_timer.timeout.connect(self._tick)

    def set_manager(self, manager) -> None:
        self._manager = manager
        manager.changed.connect(self._refresh)

    def add_download(self, req: QWebEngineDownloadRequest) -> None:
        item = ShelfItem(req, self._manager)
        self.inner.insertWidget(self.inner.count() - 1, item)
        self.items.append(item)
        self._fit_height()
        self.show()
        self._auto_hide.stop()
        if not self._tick_timer.isActive():
            self._tick_timer.start()
        self._refresh()

        def _cleanup(*_):
            QTimer.singleShot(2000, self._maybe_hide)

        req.stateChanged.connect(_cleanup)

    def _tick(self) -> None:
        for it in self.items:
            it.tick()
        self._refresh_title()

    def _refresh(self, *_) -> None:
        for it in self.items:
            it._upd()
        self._refresh_title()

    def _refresh_title(self) -> None:
        queued = (
            self._manager.counts()["queued"] if self._manager is not None
            else sum(1 for it in self.items if it.status == "queued")
        )
        self.title.setText(
            f"Downloads · {queued} queued" if queued else "Downloads"
        )

    def _fit_height(self) -> None:
        """Tinggi shelf mengikuti jumlah unduhan; lebih dari
        `_MAX_VISIBLE_ROWS` baris -> area unduhan bisa di-scroll."""
        if not self.items:
            self.setFixedHeight(self._MIN_HEIGHT)
            return
        row = max(it.sizeHint().height() for it in self.items)
        rows = min(len(self.items), self._MAX_VISIBLE_ROWS)
        content = rows * row + (rows - 1) * self.inner.spacing()
        frame = 2 * self.frameWidth()
        self.setFixedHeight(
            max(self._MIN_HEIGHT, content + 2 * self._MARGIN_V + frame)
        )

    def _maybe_hide(self) -> None:
        # Antre / menyambung ulang / dijeda BUKAN selesai: jangan disembunyikan.
        if all(it.is_finished() for it in self.items):
            self.hide_shelf()

    def hide_shelf(self) -> None:
        self.hide()
        self._tick_timer.stop()
        for it in list(self.items):
            self.inner.removeWidget(it)
            it.setParent(None)
            it.deleteLater()
        self.items.clear()
        self._fit_height()