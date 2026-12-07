"""Panel widget di sisi kanan: jam + kontrol media (dan layar mini)."""
from __future__ import annotations

import datetime as _dt
from urllib.parse import urlsplit

from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QSizeGrip, QToolButton,
    QVBoxLayout, QWidget,
)

from .core import log
from .icons import SVG_EXPAND, SVG_LINK_OUT, SVG_MINI, SVG_PAUSE, SVG_PLAY, icon_from_svg
from .theme import current_colors

_DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
           "Agustus", "September", "Oktober", "November", "Desember")


def format_date(d: _dt.date) -> str:
    return f"{_DAYS[d.weekday()]}, {d.day} {_MONTHS[d.month - 1]} {d.year}"


# Hanya membaca (judul, status, posisi); tidak mengubah apa pun di halaman.
_JS_INFO = r"""(function(){
 var m=[].slice.call(document.querySelectorAll('video,audio')).filter(function(e){return e.readyState>0&&isFinite(e.duration)&&e.duration>0;});
 var e=m.filter(function(x){return !x.paused;})[0]||m[0]; if(!e) return null;
 var md=navigator.mediaSession&&navigator.mediaSession.metadata;
 return {playing:!e.paused,title:String((md&&md.title)||document.title||'').slice(0,200),
         artist:String((md&&md.artist)||'').slice(0,100),pos:e.currentTime,dur:e.duration,video:e.tagName==='VIDEO'};})()"""

_JS_TOGGLE = r"""(function(){
 var m=[].slice.call(document.querySelectorAll('video,audio')).filter(function(e){return e.readyState>0;});
 var e=m.filter(function(x){return !x.paused;})[0]||m[0]; if(!e) return false;
 if(e.paused){var p=e.play(); if(p&&p.catch)p.catch(function(){});} else e.pause(); return true;})()"""

# Layar mini: video memenuhi jendela kecil. shortcut: situs yang membungkus <video> dengan
# transform bisa tidak penuh; tombol Kembali selalu memulihkan tampilan asli.
_JS_MINI_ON = r"""(function(){var s=document.getElementById('__frame_mini');if(s)return;
 s=document.createElement('style');s.id='__frame_mini';
 s.textContent='video{position:fixed!important;top:0!important;left:0!important;width:100vw!important;height:100vh!important;max-width:none!important;max-height:none!important;object-fit:contain!important;z-index:2147483647!important;background:#000!important}[data-fm]{transform:none!important;filter:none!important;perspective:none!important;contain:none!important;will-change:auto!important;overflow:visible!important}html,body{overflow:hidden!important}';
 document.documentElement.appendChild(s);
 [].slice.call(document.querySelectorAll('video')).forEach(function(v){for(var p=v.parentElement;p;p=p.parentElement)p.setAttribute('data-fm','');});})()"""
_JS_MINI_OFF = r"""(function(){var s=document.getElementById('__frame_mini');if(s)s.remove();
 [].slice.call(document.querySelectorAll('[data-fm]')).forEach(function(e){e.removeAttribute('data-fm');});})()"""


def _btn(svg: str, tip: str, size: int = 16, box: int = 32) -> QToolButton:
    b = QToolButton()
    b.setObjectName("WpBtn")
    b.setProperty("svg", svg)
    b.setToolTip(tip)
    b.setIconSize(QSize(size, size))
    b.setFixedSize(box, box)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def _paint_icons(root: QWidget) -> None:
    c = current_colors()
    for b in root.findChildren(QToolButton):
        svg = b.property("svg")
        if svg:
            b.setIcon(icon_from_svg(svg, color=c["text"], size=b.iconSize().width()))


class MiniPlayer(QWidget):
    """Jendela kecil yang selalu di atas; memuat sementara tampilan web milik satu tab."""
    closed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("MiniPlayer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumSize(240, 150)
        self.resize(400, 250)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("MiniBar")
        bar.setFixedHeight(30)
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 0, 4, 0)
        h.setSpacing(2)
        self.title = QLabel()
        self.title.setObjectName("MiniTitle")
        h.addWidget(self.title, 1)
        self.b_play = _btn(SVG_PAUSE, "Putar / jeda", 14, 26)
        self.b_back = _btn(SVG_EXPAND, "Kembali ke tab", 14, 26)
        for b in (self.b_play, self.b_back):
            h.addWidget(b)
        lay.addWidget(bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.body, 1)
        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        grip.setParent(self)
        self._grip = grip
        self._drag: QPoint | None = None
        self._bar = bar
        self._tab = None
        self._placeholder: QLabel | None = None
        self.b_play.clicked.connect(self._toggle)
        self.b_back.clicked.connect(self.release)

    @property
    def tab(self):
        return self._tab

    def _toggle(self) -> None:
        if self._tab is not None:
            self._tab.view.page().runJavaScript(_JS_TOGGLE)

    def attach(self, tab) -> None:
        if self._tab is not None:
            self.release()
        view, lay = tab.view, tab.layout()
        c = current_colors()
        self.setStyleSheet(f"""
            QWidget#MiniPlayer {{ background: #000; border: 1px solid {c["border_light"]}; }}
            QFrame#MiniBar {{ background: {c["toolbar"]}; }}
            QLabel#MiniTitle {{ color: {c["text"]}; font-size: 11px; }}
            QToolButton#WpBtn {{ border: none; border-radius: 6px; background: transparent; }}
            QToolButton#WpBtn:hover {{ background: {c["bg_lighter"]}; }}
        """)
        _paint_icons(self)
        self._tab = tab
        lay.removeWidget(view)
        self._placeholder = QLabel("Sedang diputar di layar mini.\nKlik tombol Kembali pada layar mini.")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._placeholder)
        view.setParent(self)
        self.body.addWidget(view)
        view.show()
        view.page().runJavaScript(_JS_MINI_ON)
        self.title.setText(view.title() or "")
        self.show()
        self.raise_()

    def release(self) -> None:
        """Kembalikan tampilan web ke tab asalnya (aman dipanggil berulang)."""
        tab, self._tab = self._tab, None
        if tab is None:
            return
        try:
            view = tab.view
            view.page().runJavaScript(_JS_MINI_OFF)
            self.body.removeWidget(view)
            lay = tab.layout()
            if self._placeholder is not None:
                lay.removeWidget(self._placeholder)
                self._placeholder.deleteLater()
            view.setParent(tab)
            lay.addWidget(view)
            view.show()
        except RuntimeError as exc:                   # tab sudah dihancurkan
            log.warning("Layar mini: gagal mengembalikan tampilan: %s", exc)
        self._placeholder = None
        self.hide()
        self.closed.emit()

    # geser jendela lewat bilah atas
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self._bar.geometry().contains(e.position().toPoint()):
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None

    def resizeEvent(self, e) -> None:
        self._grip.move(self.width() - 14, self.height() - 14)
        self._grip.raise_()
        super().resizeEvent(e)


class WidgetPanel(QFrame):
    """Jam + kontrol media. Polling 1 detik hanya saat panel terlihat."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self._win = window
        self.setObjectName("WidgetPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(250)
        self._media_tab = None
        self._busy = False
        self.mini = MiniPlayer(window)
        self.mini.closed.connect(self._refresh_buttons)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        clock = QFrame()
        clock.setObjectName("WpCard")
        cl = QVBoxLayout(clock)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(0)
        self.time = QLabel()
        self.time.setObjectName("WpTime")
        self.date = QLabel()
        self.date.setObjectName("WpDim")
        cl.addWidget(self.time)
        cl.addWidget(self.date)
        lay.addWidget(clock)

        media = QFrame()
        media.setObjectName("WpCard")
        ml = QVBoxLayout(media)
        ml.setContentsMargins(14, 10, 14, 10)
        ml.setSpacing(6)
        self.m_title = QLabel("Tidak ada media yang diputar")
        self.m_title.setObjectName("WpTitle")
        self.m_title.setWordWrap(True)
        self.m_sub = QLabel()
        self.m_sub.setObjectName("WpDim")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.setRange(0, 1000)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.b_play = _btn(SVG_PLAY, "Putar / jeda", 18, 36)
        self.b_mini = _btn(SVG_MINI, "Layar mini (selalu di atas)", 18, 36)
        self.b_go = _btn(SVG_LINK_OUT, "Buka tab ini", 18, 36)
        for b in (self.b_play, self.b_mini, self.b_go):
            row.addWidget(b)
        row.addStretch(1)
        for w in (self.m_title, self.m_sub, self.bar):
            ml.addWidget(w)
        ml.addLayout(row)
        lay.addWidget(media)
        lay.addStretch(1)

        self.b_play.clicked.connect(self._toggle)
        self.b_mini.clicked.connect(self._mini)
        self.b_go.clicked.connect(self._goto)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self.hide()

    # ── siklus ──
    def toggle(self) -> None:
        self.setVisible(not self.isVisible())

    def showEvent(self, e) -> None:
        self._restyle()
        self._tick()
        self._timer.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:
        self._timer.stop()
        super().hideEvent(e)

    def _restyle(self) -> None:
        c = current_colors()
        self.setStyleSheet(f"""
            QFrame#WidgetPanel {{ background: {c["toolbar"]}; border-left: 0; }}
            QFrame#WpCard {{ background: {c["bg_light"]}; border: 1px solid {c["border"]}; border-radius: 12px; }}
            QLabel#WpTime {{ font-size: 26px; font-weight: 600; color: {c["text"]}; background: transparent; }}
            QLabel#WpTitle {{ font-size: 12px; font-weight: 600; color: {c["text"]}; background: transparent; }}
            QLabel#WpDim {{ font-size: 11px; color: {c["text_dim"]}; background: transparent; }}
            QProgressBar {{ background: {c["bg_lighter"]}; border: none; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {c["accent"]}; border-radius: 2px; }}
            QToolButton#WpBtn {{ border: none; border-radius: 8px; background: transparent; }}
            QToolButton#WpBtn:hover {{ background: {c["bg_lighter"]}; }}
        """)
        _paint_icons(self)

    def _tick(self) -> None:
        now = _dt.datetime.now()
        self.time.setText(now.strftime("%H:%M:%S"))
        self.date.setText(format_date(now.date()))
        tab = self._pick_tab()
        if tab is None or self._busy:
            if tab is None:
                self._show_media(None)
            return
        self._busy = True
        tab.view.page().runJavaScript(_JS_INFO, lambda r, t=tab: self._on_info(t, r))

    def _pick_tab(self):
        """Tab yang sedang berbunyi; kalau tak ada, tab media terakhir (masih hidup)."""
        tabs = self._win.tabs
        alive = [tabs.widget(i) for i in range(tabs.count())]
        if self.mini.tab is not None:
            return self.mini.tab
        for t in alive:
            try:
                if t.view.page().recentlyAudible():
                    self._media_tab = t
                    return t
            except RuntimeError:
                continue
        return self._media_tab if self._media_tab in alive else None

    def _on_info(self, tab, info) -> None:
        self._busy = False
        if tab is not self._pick_tab():
            return
        self._show_media(info if isinstance(info, dict) else None, tab)

    def _show_media(self, info, tab=None) -> None:
        self._cur = tab if info else None
        if not info:
            self.m_title.setText("Tidak ada media yang diputar")
            self.m_sub.setText("")
            self.bar.setValue(0)
        else:
            self.m_title.setText(info.get("title") or "Media")
            host = urlsplit(tab.view.url().toString()).hostname or ""
            self.m_sub.setText(" · ".join(x for x in (info.get("artist"), host) if x))
            dur = float(info.get("dur") or 0)
            self.bar.setValue(int(1000 * float(info.get("pos") or 0) / dur) if dur else 0)
            c = current_colors()
            from .icons import icon_from_svg as ifs
            self.b_play.setIcon(ifs(SVG_PAUSE if info.get("playing") else SVG_PLAY, color=c["text"], size=18))
            self.mini.b_play.setIcon(ifs(SVG_PAUSE if info.get("playing") else SVG_PLAY, color=c["text"], size=14))
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        has = getattr(self, "_cur", None) is not None or self.mini.tab is not None
        for b in (self.b_play, self.b_mini, self.b_go):
            b.setEnabled(has)
        self.b_mini.setToolTip("Kembalikan dari layar mini" if self.mini.tab is not None
                               else "Layar mini (selalu di atas)")

    # ── aksi ──
    def _toggle(self) -> None:
        tab = getattr(self, "_cur", None)
        if tab is not None:
            tab.view.page().runJavaScript(_JS_TOGGLE)

    def _mini(self) -> None:
        if self.mini.tab is not None:
            self.mini.release()
            return
        tab = getattr(self, "_cur", None)
        if tab is not None:
            self.mini.attach(tab)
            self._refresh_buttons()

    def _goto(self) -> None:
        tab = getattr(self, "_cur", None) or self.mini.tab
        if tab is not None:
            self.mini.release()
            self._win.tabs.setCurrentWidget(tab)

    def forget_tab(self, tab) -> None:
        """Dipanggil sebelum tab ditutup."""
        if self.mini.tab is tab:
            self.mini.release()
        if self._media_tab is tab:
            self._media_tab = None
