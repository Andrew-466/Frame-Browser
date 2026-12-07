"""WebView, BrowserTab, BrowserTabBar, FrameWebPage."""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import (
    QElapsedTimer, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPen, QRegion,
)
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
)
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication, QTabBar, QToolButton, QVBoxLayout, QWidget,
)

from .icons import SVG_CLOSE, icon_from_svg
from .password_bridge import PasswordBridge
from .theme import current_colors, newtab_colors

from .core import (
    GESTURE_WINDOW_S, GestureClock, ad_navigation_blocked, log, nav_decision,
    redact_url,
)

class BrowserTabBar(QTabBar):
    """Tab bar yang menggambar & menganimasikan tab sendiri.

    Qt hanya menganimasikan bentuk tab saat tab ditukar; teks dan tombol
    tutup lompat ke posisi akhir. Di sini bentuk, ikon, teks, dan × digambar
    bersama di posisi animasi yang sama, jadi semuanya bergeser mulus.
    Model tab (indeks, ikon, teks, tooltip, moveTab) tetap milik QTabBar.
    """

    middle_clicked = pyqtSignal(int)
    hovered = pyqtSignal(int)          # tab di bawah mouse (-1 = tidak ada)

    TAB_WIDTH = 200
    MIN_TAB_WIDTH = 80
    TAB_HEIGHT = 36       # termasuk TOP_GAP
    TOP_GAP = 3
    TAB_SPACING = 2
    RADIUS = 9
    CLOSE_SIZE = 18
    ICON_SIZE = 16
    SETTLE_MS = 45.0      # makin kecil makin cepat tab menempati posisinya

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMovable(False)            # seret-tukar ditangani di sini
        self.setMouseTracking(True)
        self._watching = False
        self._vis: list = []              # x tergambar tiap tab (None = snap)
        self._hover = -1
        self._hover_close = False
        self._press = -1
        self._press_close = -1
        self._press_x = 0.0
        self._drag = -1                   # tab yang sedang diseret
        self._drop = -1                   # slot tujuan (model baru ditukar saat dilepas)
        self._grab_dx = 0.0
        self._clock = QElapsedTimer()
        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._tick)
        self.tabMoved.connect(self._on_tab_moved)

    # ── Ukuran ─────────────────────────────────────────────────────
    def _row_width(self) -> int:
        """Lebar baris tab = lebar QTabWidget dikurangi tombol sudut (+)."""
        tw = self.parentWidget()
        if tw is None:
            return self.width()
        corner = tw.cornerWidget(Qt.Corner.TopRightCorner)
        return tw.width() - (corner.width() if corner is not None else 0)

    def tabSizeHint(self, index):
        # Tab menyusut agar semuanya muat (tanpa overflow/tombol scroll).
        fit = self._row_width() // max(1, self.count())
        width = max(self.MIN_TAB_WIDTH, min(self.TAB_WIDTH, fit))
        return QSize(width, self.TAB_HEIGHT)

    def sizeHint(self):
        # Selebar baris penuh, supaya tab yang diseret tidak terpotong.
        size = super().sizeHint()
        return QSize(max(size.width(), self._row_width()), self.TAB_HEIGHT)

    def tabInserted(self, index):
        super().tabInserted(index)
        self._vis.insert(index, None)
        tw = self.parentWidget()
        if tw is not None and not self._watching:
            tw.installEventFilter(self)   # hitung ulang lebar tab saat resize
            self._watching = True
        self._kick()

    def tabRemoved(self, index):
        super().tabRemoved(index)
        if 0 <= index < len(self._vis):
            del self._vis[index]
        self._hover = -1
        self._hover_close = False
        self._press = self._press_close = self._drag = self._drop = -1
        self._kick()

    def _on_tab_moved(self, src: int, dst: int) -> None:
        if 0 <= src < len(self._vis) and 0 <= dst < len(self._vis):
            self._vis.insert(dst, self._vis.pop(src))
        self._kick()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and obj is self.parentWidget():
            self._vis = [None] * self.count()   # ukuran berubah: snap, tanpa geser
            self.setElideMode(self.elideMode())   # paksa hitung ulang lebar
            self.updateGeometry()
        return False

    # ── Animasi ────────────────────────────────────────────────────
    def _target_x(self, i: int) -> float:
        """Posisi akhir tab i. Selama drag, tab lain sudah digeser ke posisi
        seolah-olah urutan sudah ditukar; model asli baru ditukar saat
        dilepas, karena QTabWidget menyembunyikan-menampilkan halaman web
        tiap kali urutan berubah (web berkedip)."""
        x = float(self.tabRect(i).x())
        d, drop = self._drag, self._drop
        if d >= 0 and i != d and drop != d:
            w = self.tabRect(d).width()
            if d < i <= drop:
                x -= w
            elif drop <= i < d:
                x += w
        return x

    def _sync_vis(self) -> None:
        n = self.count()
        while len(self._vis) < n:
            self._vis.append(None)
        del self._vis[n:]
        for i in range(n):
            if self._vis[i] is None:
                self._vis[i] = self._target_x(i)

    def _kick(self) -> None:
        if not self._anim.isActive():
            self._clock.start()
            self._anim.start()

    def _tick(self) -> None:
        self._sync_vis()
        k = 1.0 - math.exp(-self._clock.restart() / self.SETTLE_MS)
        moving = False
        for i in range(self.count()):
            if i == self._drag:
                continue            # tab yang diseret mengikuti mouse
            target = self._target_x(i)
            delta = target - self._vis[i]
            if abs(delta) < 0.5:
                self._vis[i] = target
            else:
                self._vis[i] += delta * k
                moving = True
        self.update()
        if not moving and self._drag < 0:
            self._anim.stop()

    # ── Geometri ───────────────────────────────────────────────────
    def _geom(self, i: int) -> QRectF:
        r = self.tabRect(i)
        x = self._vis[i] if i < len(self._vis) and self._vis[i] is not None else r.x()
        return QRectF(
            x, r.y() + self.TOP_GAP,
            r.width() - self.TAB_SPACING, r.height() - self.TOP_GAP,
        )

    def _close_rect(self, g: QRectF) -> QRectF:
        s = self.CLOSE_SIZE
        return QRectF(g.right() - s - 6, g.center().y() - s / 2, s, s)

    def _hit(self, pos: QPointF) -> int:
        for i in range(self.count()):
            if self._geom(i).contains(pos):
                return i
        return -1

    # ── Gambar ─────────────────────────────────────────────────────
    def paintEvent(self, event):
        c = current_colors()
        self._sync_vis()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(c["toolbar"]))

        # Jangan menggambar di bawah tombol scroll bawaan Qt.
        clip = QRegion(self.rect())
        for b in self.findChildren(QToolButton):
            if b.isVisible():
                clip = clip.subtracted(QRegion(b.geometry()))
        p.setClipRegion(clip)

        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)

        cur = self.currentIndex()
        order = [i for i in range(self.count()) if i not in (cur, self._drag)]
        order += [i for i in (cur, self._drag) if i >= 0]   # aktif & seretan di atas
        seen = set()
        for i in order:
            if i not in seen:
                seen.add(i)
                self._paint_tab(p, i, c, font)
        p.end()

    def _paint_tab(self, p: QPainter, i: int, c: dict, font: QFont) -> None:
        g = self._geom(i)
        selected = i == self.currentIndex()
        hovered = i == self._hover and not selected
        fill = c["tab_active"] if selected else (c["bg_lighter"] if hovered else c["bg_light"])
        rad = round(self.RADIUS * current_colors().get("shape", 1.0))

        # Bentuk: sudut atas membulat, bawah rata (bagian bawah terpotong).
        p.save()
        p.setClipRect(
            QRectF(g.x() - 1, g.y() - 1, g.width() + 2, g.height() + 1),
            Qt.ClipOperation.IntersectClip,
        )
        body = QRectF(g.x() + 0.5, g.y() + 0.5, g.width() - 1, g.height() + rad)
        p.setBrush(QColor(fill))
        p.setPen(QPen(QColor(c["border"]), 1) if selected else Qt.PenStyle.NoPen)
        p.drawRoundedRect(body, rad, rad)
        if selected:
            p.setClipRect(
                QRectF(g.x() - 1, g.y() - 1, g.width() + 2, rad),
                Qt.ClipOperation.IntersectClip,
            )
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(c["accent"]), 2))
            p.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, 0), rad, rad)
        p.restore()

        # Isi: ikon, teks, tombol ×.
        x = g.x() + 10
        cy = g.center().y()
        icon = self.tabIcon(i)
        if not icon.isNull():
            icon.paint(p, int(x), int(cy - self.ICON_SIZE / 2), self.ICON_SIZE, self.ICON_SIZE)
            x += self.ICON_SIZE + 6

        close = self._close_rect(g)
        text_w = close.left() - 4 - x
        if text_w > 8:
            color = c["accent"] if selected else (c["text"] if hovered else c["muted"])
            p.setPen(QColor(color))
            text = QFontMetrics(font).elidedText(
                self.tabText(i), Qt.TextElideMode.ElideRight, int(text_w)
            )
            p.drawText(
                QRectF(x, g.y(), text_w, g.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                text,
            )

        hot = i == self._hover and self._hover_close
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 80, 80, 77))
            p.drawRoundedRect(close, 4, 4)
        close_icon = icon_from_svg(
            SVG_CLOSE, color=c["text"] if (selected or hot) else c["muted"], size=14
        )
        close_icon.paint(p, int(close.x() + 2), int(close.y() + 2), 14, 14)

    # ── Mouse ──────────────────────────────────────────────────────
    def _set_hover(self, i: int, over_close: bool) -> None:
        if (i, over_close) != (self._hover, self._hover_close):
            changed = i != self._hover
            self._hover, self._hover_close = i, over_close
            self.update()
            if changed:
                self.hovered.emit(i)

    def leaveEvent(self, event):
        self._set_hover(-1, False)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            i = self._hit(pos)
            if i >= 0:
                if self._close_rect(self._geom(i)).contains(pos):
                    self._press_close = i
                else:
                    self._press = i
                    self._press_x = pos.x()
                    self.setCurrentIndex(i)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._press >= 0 and event.buttons() & Qt.MouseButton.LeftButton:
            if (self._drag < 0 and
                    abs(pos.x() - self._press_x) >= QApplication.startDragDistance()):
                self._drag = self._drop = self._press
                self._grab_dx = self._press_x - self._geom(self._drag).x()
                self._set_hover(-1, False)
                self._kick()
            if self._drag >= 0:
                self._drag_to(pos.x())
                return
        i = self._hit(pos)
        self._set_hover(i, i >= 0 and self._close_rect(self._geom(i)).contains(pos))
        super().mouseMoveEvent(event)

    def _drag_to(self, x: float) -> None:
        n = self.count()
        w = self.tabRect(self._drag).width()
        lo = self.tabRect(0).x()
        hi = self.tabRect(n - 1).right() + 1 - w
        left = min(max(lo, x - self._grab_dx), max(lo, hi))
        self._vis[self._drag] = left
        center = left + w / 2
        for j in range(n):
            r = self.tabRect(j)
            if r.x() <= center < r.right() + 1:
                self._drop = j
                break
        self.update()

    def mouseReleaseEvent(self, event):
        btn = event.button()
        if btn == Qt.MouseButton.MiddleButton:
            i = self.tabAt(event.position().toPoint())
            if i >= 0:
                self.middle_clicked.emit(i)
                return
        elif btn == Qt.MouseButton.LeftButton:
            if self._drag >= 0:
                src, dst = self._drag, self._drop
                self._drag = self._drop = self._press = -1
                if src != dst:
                    self.moveTab(src, dst)   # satu kali; tabMoved menata ulang _vis
                self._kick()          # seretan meluncur ke slot akhirnya
                self.mouseMoveEvent(event)   # segarkan status hover
                return
            if self._press_close >= 0:
                i, self._press_close = self._press_close, -1
                if i < self.count() and self._close_rect(self._geom(i)).contains(event.position()):
                    self.tabCloseRequested.emit(i)
                return
            self._press = -1
        super().mouseReleaseEvent(event)

_NAV_LINK = QWebEnginePage.NavigationType.NavigationTypeLinkClicked
_NAV_TYPED = QWebEnginePage.NavigationType.NavigationTypeTyped
_NAV_BACKFWD = QWebEnginePage.NavigationType.NavigationTypeBackForward
_NAV_RELOAD = QWebEnginePage.NavigationType.NavigationTypeReload

_GESTURE_EVENTS = frozenset({
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseButtonRelease,
    QEvent.Type.KeyPress,
    QEvent.Type.TouchBegin,
})


class _GestureFilter(QObject):
    """Event filter yang menandai input asli pengguna ke `GestureClock`."""

    def __init__(self, clock: GestureClock, parent: QObject) -> None:
        super().__init__(parent)
        self.clock = clock

    def eventFilter(self, obj, event):  # type: ignore[override]
        if event.type() in _GESTURE_EVENTS:
            self.clock.mark()
        return False  # jangan pernah menelan event


class FrameWebPage(QWebEnginePage):
    """Page dengan allowlist skema URL, certificate logging, dan
    delegasi skema OS-level.

    Penting: `acceptNavigationRequest` adalah method **QWebEnginePage**,
    bukan QWebEngineView — kebijakan navigasi harus hidup di sini agar
    benar-benar dipanggil.

    **Batasan penting**: `certificateError` hanya mencatat error ke
    stderr. Perilaku dialog & keputusan lanjut/tidak tetap milik
    Chromium. Ini **observability**, bukan enforcement.
    """

    def certificateError(self, error) -> bool:  # type: ignore[override]
        try:
            host = error.url().host()
        except (AttributeError, RuntimeError):
            host = "?"
        log.warning("Invalid certificate for %s: %s", host, error.description())
        return super().certificateError(error)

    def _is_user_initiated(self, nav_type) -> bool:
        """Typed = dari aplikasi (address bar/bookmark). Klik link hanya
        dipercaya bila ada input asli baru-baru ini pada view — klik
        sintetis dari JavaScript tidak lolos."""
        if nav_type == _NAV_TYPED:
            return True
        if nav_type != _NAV_LINK:
            return False
        view = self.parent()
        clock = getattr(view, "gesture_clock", None)
        if clock is None:
            return False
        # Tab popup: klik yang membuka popup (diwariskan) hanya berlaku
        # untuk muat pertamanya. Lompatan berikutnya di dalam popup wajib
        # didahului input asli di popup itu sendiri.
        if getattr(view, "is_popup", False) and not self._is_first_load():
            return clock.own_recent()
        return clock.recent()

    def _is_first_load(self) -> bool:
        return self.url().toString() in ("", "about:blank")

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # type: ignore[override]
        """Terapkan kebijakan navigasi main-frame (lihat `nav_decision`).

        - Skema di luar allowlist (javascript:, data:, vbscript:, ...) diblokir.
        - Skema OS-level (mailto:, tel:, dst.) diserahkan ke aplikasi
          default lewat QDesktopServices, tetapi HANYA bila dipicu
          pengguna (klik link / ketik). Redirect atau script otomatis
          diblokir agar halaman tidak bisa memicu handler OS sendiri.
        """
        decision = nav_decision(
            url.toString(),
            is_main_frame=is_main_frame,
            user_initiated=self._is_user_initiated(nav_type),
        )
        if decision == "os":
            log.info("Delegasi skema %s ke aplikasi OS: %s",
                     url.scheme().lower(), redact_url(url.toString()))
            QDesktopServices.openUrl(url)
            return False
        if decision == "block":
            log.warning("Navigation blocked: %s", redact_url(url.toString()))
            return False
        if is_main_frame and getattr(self.parent(), "is_popup", False):
            log.info(
                "Popup nav: %s type=%s user=%s first=%s",
                redact_url(url.toString()), nav_type.name,
                self._is_user_initiated(nav_type), self._is_first_load(),
            )
        if is_main_frame and self._block_ad_navigation(url, nav_type):
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def _block_ad_navigation(self, url, nav_type) -> bool:
        """Tahan redirect/popup main-frame ke host iklan (lihat
        `ad_navigation_blocked`). True = navigasi dibatalkan."""
        view = self.parent()
        window = getattr(view, "browser_window", None)
        blocker = getattr(window, "adblocker", None)
        if blocker is None or not getattr(blocker, "enabled", False):
            return False
        host = url.host().lower()
        if not host or not blocker.is_ad_host(host):
            return False
        popup_first = bool(getattr(view, "is_popup", False)) and (
            self._is_first_load()
        )
        spawned = time.monotonic() - getattr(
            view, "spawned_popup_at", float("-inf")
        ) <= GESTURE_WINDOW_S
        user = self._is_user_initiated(nav_type) or nav_type in (
            _NAV_BACKFWD, _NAV_RELOAD,
        )
        if not ad_navigation_blocked(
            host_is_ad=True, is_main_frame=True, user_initiated=user,
            is_popup_first_load=popup_first,
            spawned_popup_recently=spawned,
        ):
            return False
        log.info(
            "Ad redirect/popup blocked: %s (popup=%s, tab_under=%s)",
            host, popup_first, spawned and not popup_first,
        )
        blocker.blocked_count += 1
        handler = getattr(window, "on_ad_navigation_blocked", None)
        if handler is not None:
            handler(view, host, popup_first)
        return True


class WebView(QWebEngineView):
    def __init__(self, browser_window, parent=None) -> None:
        super().__init__(parent)
        self.browser_window = browser_window

        # Deteksi input asli pengguna. Widget render Chromium (focusProxy)
        # dibuat/diganti secara dinamis, jadi filter dipasang ulang saat
        # child baru muncul dan setiap load selesai.
        self.gesture_clock = GestureClock()
        self.is_popup = False
        self.spawned_popup_at = float("-inf")
        self._gesture_filter = _GestureFilter(self.gesture_clock, self)
        self._attach_gesture_filter()
        self.loadFinished.connect(lambda _ok: self._attach_gesture_filter())

    def _attach_gesture_filter(self) -> None:
        # installEventFilter idempoten: aman dipanggil berulang.
        self.installEventFilter(self._gesture_filter)
        proxy = self.focusProxy()
        if proxy is not None:
            proxy.installEventFilter(self._gesture_filter)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self._gesture_filter)

    def event(self, e):  # type: ignore[override]
        if e.type() == QEvent.Type.ChildAdded:
            child = e.child()
            if child is not None and child.isWidgetType():
                child.installEventFilter(self._gesture_filter)
        return super().event(e)

    def contextMenuEvent(self, event):  # type: ignore[override]
        """Menu standar Chromium + entri penerjemah."""
        page = self.page()
        try:
            menu = page.createStandardContextMenu()
            selected = (page.selectedText() or "").strip()
        except (AttributeError, RuntimeError):
            super().contextMenuEvent(event)
            return
        win = self.browser_window
        menu.addSeparator()
        if selected:
            act = menu.addAction("Translate selection")
            act.triggered.connect(
                lambda _=False, t=selected: win.translate_selection(t)
            )
        act = menu.addAction("Translate page")
        act.triggered.connect(lambda _=False: win.translate_page())
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())

    def createWindow(self, _type):
        opener = self.browser_window.tabs.currentWidget()
        tab = self.browser_window.add_new_tab(
            QUrl("about:blank"), "New Tab", switch=True
        )
        if tab is None:            # batas jumlah tab tercapai
            return None
        self.spawned_popup_at = time.monotonic()   # deteksi tab-under
        log.info("Popup opened (type=%s)", getattr(_type, "name", _type))
        tab.view.is_popup = True   # muat pertama ke host iklan -> diblokir
        tab.view.opener_tab = opener
        # Klik pengguna yang membuka tab baru berlaku juga di tab itu.
        tab.view.gesture_clock.inherit(self.gesture_clock)
        return tab.view


class BrowserTab(QWidget):
    def __init__(
        self,
        browser_window,
        profile: QWebEngineProfile | None = None,
    ) -> None:
        super().__init__()
        self.browser_window = browser_window

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.view = WebView(browser_window)
        # Selalu pakai FrameWebPage supaya kebijakan navigasi berlaku
        # (juga saat profile default dipakai).
        if profile is not None:
            self.view.setPage(FrameWebPage(profile, self.view))
        else:
            self.view.setPage(FrameWebPage(self.view))
        self._configure_settings()

        # ── Password bridge (QWebChannel) ──────────────────────────
        self.password_bridge = PasswordBridge(
            url_provider=lambda: self.view.url(), parent=self
        )
        self._web_channel = QWebChannel(self)
        self._web_channel.registerObject("frameBridge", self.password_bridge)

        page = self.view.page()
        if page is not None:
            self._match_page_background(page)
            try:
                # ApplicationWorld: JS halaman web tidak bisa melihat
                # `qt.webChannelTransport` maupun objek bridge.
                page.setWebChannel(
                    self._web_channel,
                    QWebEngineScript.ScriptWorldId.ApplicationWorld,
                )
            except (AttributeError, RuntimeError) as exc:
                from .core import log
                log.warning("setWebChannel gagal: %s", exc)

        layout.addWidget(self.view)

    @staticmethod
    def _match_page_background(page) -> None:
        """Halaman internal (frame://) memakai latar tema selagi dimuat, agar
        tidak berkedip putih; situs luar tetap putih seperti biasa."""
        def apply(url) -> None:
            internal = url.isEmpty() or url.scheme() == "frame"
            page.setBackgroundColor(
                QColor(newtab_colors()["bg"]) if internal else QColor("white")
            )
        apply(QUrl())
        page.urlChanged.connect(apply)

    def _configure_settings(self) -> None:
        s = self.view.settings()

        # Wajib untuk web modern
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

        # Dimatikan — permukaan serangan
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)

        if self.browser_window.store.settings.get("low_end_mode", False):
            s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
            s.setAttribute(
                QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False
            )
            s.setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, False)