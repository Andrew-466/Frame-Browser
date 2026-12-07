"""Kontrol media di atas tab (kartu saat mouse di atas tab) + layar mini."""
from __future__ import annotations

from urllib.parse import urlsplit

from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QSizeGrip, QToolButton,
    QVBoxLayout, QWidget,
)

from .core import log
from .icons import SVG_EXPAND, SVG_MINI, SVG_PAUSE, SVG_PLAY, icon_from_svg
from .theme import current_colors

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

# Layar mini: semua yang bukan video disembunyikan (saudara dari tiap leluhur video), lalu rantai
# leluhur dibuat 100% x 100%. shortcut: video yang diganti situs (mis. iklan -> video baru) tidak
# ikut; tutup lalu buka layar mini lagi. Tombol Kembali selalu memulihkan tampilan asli.
_JS_MINI_ON = r"""(function(){if(document.getElementById('__frame_mini'))return;
 var vs=[].slice.call(document.querySelectorAll('video'));
 var v=vs.filter(function(x){return !x.paused;})[0]||vs.sort(function(a,b){return b.videoWidth-a.videoWidth;})[0]; if(!v)return;
 var s=document.createElement('style');s.id='__frame_mini';
 s.textContent='[data-fmh]{display:none!important}[data-fmv]{position:fixed!important;top:0!important;left:0!important;right:auto!important;bottom:auto!important;width:100vw!important;height:100vh!important;max-width:none!important;max-height:none!important;margin:0!important;transform:none!important;object-fit:contain!important;z-index:2147483647!important;background:#000!important;visibility:visible!important;opacity:1!important}[data-fm]{display:block!important;visibility:visible!important;opacity:1!important;content-visibility:visible!important;transform:none!important;filter:none!important;perspective:none!important;contain:none!important;will-change:auto!important;overflow:visible!important}html,body{overflow:hidden!important;background:#000!important}';
 document.documentElement.appendChild(s);
 v.setAttribute('data-fmv','');
 for(var p=v.parentElement;p&&p!==document.documentElement;p=p.parentElement){
  p.setAttribute('data-fm','');p.removeAttribute('hidden');
  [].slice.call(p.children).forEach(function(c){if(!c.contains(v)&&c!==v&&c.id!=='__frame_mini')c.setAttribute('data-fmh','');});}
 window.scrollTo(0,0);})()"""
# Diagnosis layar mini (ditulis ke frame.log): video yang dipilih, ukuran, dan elemen yang menutupinya.
_JS_MINI_PROBE = r"""(function(){var v=document.querySelector('[data-fmv]');if(!v)return 'no video marked; videos='+document.querySelectorAll('video').length;
 var r=v.getBoundingClientRect(),c=getComputedStyle(v),q=v.getVideoPlaybackQuality?v.getVideoPlaybackQuality():{},
 e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2),z=null,fb=false;
 for(var p=v.parentElement;p;p=p.parentElement){var b=p.getBoundingClientRect();if(!b.width||!b.height){var cs=getComputedStyle(p);z=p.tagName+'#'+p.id+'.'+String(p.className).slice(0,40)+' disp='+cs.display+' cv='+cs.contentVisibility+' hid='+p.hasAttribute('data-fmh');}}
 if(!r.width||!r.height){fb=true;[].slice.call(document.querySelectorAll('[data-fmh]')).forEach(function(x){x.removeAttribute('data-fmh');});}
 return JSON.stringify({n:document.querySelectorAll('video').length,rect:[r.x,r.y,r.width,r.height|0],vw:v.videoWidth,vh:v.videoHeight,paused:v.paused,rs:v.readyState,
  frames:q.totalVideoFrames,vis:c.visibility,disp:c.display,op:c.opacity,top:e?(e.tagName+'.'+String(e.className).slice(0,60)):null,win:[innerWidth,innerHeight],zero:z,fallback:fb});})()"""
_JS_MINI_OFF = r"""(function(){var s=document.getElementById('__frame_mini');if(s)s.remove();
 ['data-fm','data-fmh','data-fmv'].forEach(function(a){[].slice.call(document.querySelectorAll('['+a+']')).forEach(function(e){e.removeAttribute(a);});});})()"""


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
        self._poll = QTimer(self)
        self._poll.setInterval(1000)
        self._poll.timeout.connect(self._sync_icon)

    def _probe(self) -> None:
        if self._tab is not None:
            self._tab.view.page().runJavaScript(_JS_MINI_PROBE, lambda r: log.info("Layar mini: %s", r))

    def _sync_icon(self) -> None:
        if self._tab is not None:
            self._tab.view.page().runJavaScript(_JS_INFO, self._set_icon)

    def _set_icon(self, info) -> None:
        if info and self._tab is not None:
            svg = SVG_PAUSE if info.get("playing") else SVG_PLAY
            self.b_play.setIcon(icon_from_svg(svg, color=current_colors()["text"], size=14))

    @property
    def tab(self):
        return self._tab

    def _toggle(self) -> None:
        if self._tab is not None:
            self._tab.view.page().runJavaScript(_JS_TOGGLE)
            QTimer.singleShot(200, self._sync_icon)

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
        self._poll.start()
        QTimer.singleShot(1200, self._probe)
        self.title.setText(view.title() or "")
        self.show()
        self.raise_()

    def release(self) -> None:
        """Kembalikan tampilan web ke tab asalnya (aman dipanggil berulang)."""
        tab, self._tab = self._tab, None
        self._poll.stop()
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


class MediaHover(QFrame):
    """Kartu kontrol media yang muncul di bawah tab saat mouse diarahkan ke tab itu
    (hanya bila halaman di tab punya video/audio)."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self._win = window
        self.setObjectName("MediaHover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(260)
        self._tab = None
        self._idx = -1
        self._busy = False
        self.mini = MiniPlayer(window)
        self.mini.closed.connect(self._sync_mini_btn)

        ml = QVBoxLayout(self)
        ml.setContentsMargins(14, 10, 14, 10)
        ml.setSpacing(6)
        self.m_title = QLabel()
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
        row.addWidget(self.b_play)
        row.addWidget(self.b_mini)
        row.addStretch(1)
        for wd in (self.m_title, self.m_sub, self.bar):
            ml.addWidget(wd)
        ml.addLayout(row)
        self.b_play.clicked.connect(self._toggle)
        self.b_mini.clicked.connect(self._mini)

        self._show_t = QTimer(self)
        self._show_t.setSingleShot(True)
        self._show_t.setInterval(400)
        self._show_t.timeout.connect(self._open)
        self._hide_t = QTimer(self)
        self._hide_t.setSingleShot(True)
        self._hide_t.setInterval(300)
        self._hide_t.timeout.connect(self.hide)
        self._poll = QTimer(self)
        self._poll.setInterval(1000)
        self._poll.timeout.connect(self._query)
        self.hide()

    # ── dari tab bar ──
    def on_hover(self, idx: int) -> None:
        if idx < 0:
            self._show_t.stop()
            self._hide_t.start()
            return
        self._hide_t.stop()
        if self.isVisible() and idx == self._idx:
            return
        self._idx = idx
        self._show_t.start()

    def enterEvent(self, e) -> None:
        self._hide_t.stop()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hide_t.start()
        super().leaveEvent(e)

    def showEvent(self, e) -> None:
        self._poll.start()
        super().showEvent(e)

    def hideEvent(self, e) -> None:
        self._poll.stop()
        super().hideEvent(e)

    # ── isi ──
    def _open(self) -> None:
        tab = self._win.tabs.widget(self._idx)
        if tab is None or tab.view.url().scheme() not in ("http", "https"):
            self.hide()
            return
        self._tab = tab
        self._query(first=True)

    def _query(self, first: bool = False) -> None:
        tab = self._tab
        if tab is None or self._busy:
            return
        self._busy = True
        try:
            tab.view.page().runJavaScript(_JS_INFO, lambda r, t=tab, f=first: self._on_info(t, r, f))
        except RuntimeError:
            self._busy = False
            self.hide()

    def _on_info(self, tab, info, first: bool) -> None:
        self._busy = False
        if tab is not self._tab:
            return
        if not isinstance(info, dict):
            self.hide()                       # tab ini tidak punya media
            return
        if first:
            self._restyle()                   # mengatur ulang ikon, jadi sebelum ikon play/jeda dipasang
        self.m_title.setText(info.get("title") or "Media")
        host = urlsplit(tab.view.url().toString()).hostname or ""
        self.m_sub.setText(" · ".join(x for x in (info.get("artist"), host) if x))
        dur = float(info.get("dur") or 0)
        self.bar.setValue(int(1000 * float(info.get("pos") or 0) / dur) if dur else 0)
        c = current_colors()
        for b, pl in ((self.b_play, info.get("playing")), (self.mini.b_play, info.get("playing"))):
            b.setIcon(icon_from_svg(SVG_PAUSE if pl else SVG_PLAY, color=c["text"], size=b.iconSize().width()))
        self._sync_mini_btn()
        if first:
            self.adjustSize()
            self._place()
            self.show()
            self.raise_()

    def _place(self) -> None:
        bar = self._win.tabs.tabBar()
        r = bar.tabRect(self._idx)
        p = bar.mapTo(self._win, r.bottomLeft())
        x = max(4, min(p.x(), self._win.width() - self.width() - 4))
        self.move(x, p.y() + 2)

    def _restyle(self) -> None:
        c = current_colors()
        self.setStyleSheet(f"""
            QFrame#MediaHover {{ background: {c["toolbar"]}; border: 1px solid {c["border_light"]}; border-radius: 12px; }}
            QLabel#WpTitle {{ font-size: 12px; font-weight: 600; color: {c["text"]}; background: transparent; }}
            QLabel#WpDim {{ font-size: 11px; color: {c["text_dim"]}; background: transparent; }}
            QProgressBar {{ background: {c["bg_lighter"]}; border: none; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {c["accent"]}; border-radius: 2px; }}
            QToolButton#WpBtn {{ border: none; border-radius: 8px; background: transparent; }}
            QToolButton#WpBtn:hover {{ background: {c["bg_lighter"]}; }}
        """)
        _paint_icons(self)

    # ── aksi ──
    def _toggle(self) -> None:
        if self._tab is not None:
            self._tab.view.page().runJavaScript(_JS_TOGGLE)

    def _mini(self) -> None:
        if self.mini.tab is not None:
            self.mini.release()
        elif self._tab is not None:
            self.mini.attach(self._tab)
        self._sync_mini_btn()

    def _sync_mini_btn(self) -> None:
        self.b_mini.setToolTip("Kembalikan dari layar mini" if self.mini.tab is not None
                               else "Layar mini (selalu di atas)")

    def forget_tab(self, tab) -> None:
        """Dipanggil sebelum tab ditutup."""
        if self.mini.tab is tab:
            self.mini.release()
        if self._tab is tab:
            self._tab = None
            self.hide()
