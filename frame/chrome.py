"""Frameless window chrome: custom title bar + tapered glow border."""
from __future__ import annotations

import colorsys
import datetime as _dt
from typing import Callable, Literal

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QBrush, QColor, QGuiApplication, QLinearGradient, QPainter, QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from .icons import SVG_CLOSE, icon_from_svg
from .theme import THEMES, is_light as _is_light


GlowMode = Literal["off", "static", "rgb"]
# ══════════════════════════════════════════════════════════════════════
#  Snap & clamp (fungsi murni, mudah diuji)
# ══════════════════════════════════════════════════════════════════════
SNAP_EDGE_PX = 8        # jarak kursor dari tepi layar yang memicu snap
SNAP_CORNER_PX = 64     # jarak dari sudut atas/bawah → snap seperempat layar


def snap_zone(
    cursor: QPoint,
    screen: QRect,
    edge: int = SNAP_EDGE_PX,
    corner: int = SNAP_CORNER_PX,
    *,
    outer_left: bool = True,
    outer_right: bool = True,
    outer_top: bool = True,
) -> str | None:
    """Zona snap untuk posisi kursor saat menyeret window.

    Hasil: "max", "left", "right", "left-top", "left-bottom", "right-top",
    "right-bottom", atau None. Tepi yang berbatasan dengan monitor lain
    (`outer_* = False`) tidak memicu snap.
    """
    x, y = cursor.x(), cursor.y()
    left = outer_left and x <= screen.left() + edge
    right = outer_right and x >= screen.right() - edge
    if left or right:
        side = "left" if left else "right"
        if y <= screen.top() + corner:
            return f"{side}-top"
        if y >= screen.bottom() - corner:
            return f"{side}-bottom"
        return side
    if outer_top and y <= screen.top() + edge:
        return "max"
    return None


def snap_rect(zone: str, avail: QRect) -> QRect:
    """Persegi tujuan untuk `zone` di dalam area kerja `avail`."""
    hw = avail.width() // 2
    hh = avail.height() // 2
    x0, y0 = avail.left(), avail.top()
    x1 = x0 + hw
    y1 = y0 + hh
    w_r = avail.width() - hw
    h_b = avail.height() - hh
    return {
        "max": QRect(avail),
        "left": QRect(x0, y0, hw, avail.height()),
        "right": QRect(x1, y0, w_r, avail.height()),
        "left-top": QRect(x0, y0, hw, hh),
        "left-bottom": QRect(x0, y1, hw, h_b),
        "right-top": QRect(x1, y0, w_r, hh),
        "right-bottom": QRect(x1, y1, w_r, h_b),
    }[zone]


def clamp_rect_to_screen(
    rect: QRect,
    avail: QRect,
    *,
    strict: bool = True,
    title_h: int = 36,
    keep_visible: int = 120,
) -> QRect:
    """Jaga window tetap terjangkau di dalam area kerja layar.

    strict=True  : seluruh window harus muat di dalam `avail` (dipakai saat
                   pertama tampil / kembali dari maximize).
    strict=False : window boleh sebagian keluar layar, tapi title bar tidak
                   boleh hilang dan minimal `keep_visible` px tetap terlihat
                   (dipakai setelah selesai menyeret).
    """
    w = min(rect.width(), avail.width())
    h = min(rect.height(), avail.height())
    x, y = rect.x(), rect.y()
    if strict:
        x = max(avail.left(), min(x, avail.right() + 1 - w))
        y = max(avail.top(), min(y, avail.bottom() + 1 - h))
    else:
        x = max(avail.left() - w + keep_visible,
                min(x, avail.right() + 1 - keep_visible))
        y = max(avail.top(), min(y, avail.bottom() + 1 - title_h))
    return QRect(x, y, w, h)


class _SnapPreview(QWidget):
    """Persegi tembus pandang yang menunjukkan hasil snap."""

    def __init__(self, color: str = "#7ea6ff") -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._color = QColor(color)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)

    def show_rect(self, rect: QRect) -> None:
        if self.geometry() != rect:
            self.setGeometry(rect)
        if not self.isVisible():
            self.show()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill = QColor(self._color)
        fill.setAlpha(50)
        edge = QColor(self._color)
        edge.setAlpha(190)
        p.setBrush(fill)
        p.setPen(QPen(edge, 2))
        p.drawRoundedRect(self.rect().adjusted(8, 8, -8, -8), 10, 10)
        p.end()


# ══════════════════════════════════════════════════════════════════════
#  GlowBorder
# ══════════════════════════════════════════════════════════════════════
class GlowBorder(QWidget):
    """Container dengan tapered glow border (atas tebal → memudar ke bawah)."""

    def __init__(
        self,
        theme_getter: Callable[[], str],
        mode: GlowMode = "rgb",
        glow_width: int = 3,
        radius: int = 8,
        taper_ratio: float = 0.5,
        light_style: str = "solid",
        light_sat: float = 0.95,
        light_lightness: float = 0.32,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme_getter = theme_getter
        self._mode = mode
        self._glow_width = glow_width
        self._radius = radius
        self._taper_ratio = max(0.05, min(1.0, taper_ratio))
        self._light_style = (
            light_style if light_style in ("rgb", "solid") else "solid"
        )
        self._light_sat = max(0.0, min(1.0, light_sat))
        self._light_lightness = max(0.0, min(1.0, light_lightness))
        self._phase = 0.0
        self._static_color = QColor("#7ea6ff")

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(False)

        self._content_layout = QVBoxLayout(self)
        self._content_layout.setSpacing(0)
        self._apply_margins()

        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

        self.refresh_theme()
        self._sync_timer()

    # ── Public API ─────────────────────────────────────────────────
    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    def glow_width(self) -> int:
        return self._glow_width

    def taper_ratio(self) -> float:
        return self._taper_ratio

    def set_taper_ratio(self, ratio: float) -> None:
        self._taper_ratio = max(0.05, min(1.0, ratio))
        self._apply_margins()
        self.update()

    def set_glow_width(self, width: int) -> None:
        """Ubah ketebalan glow (1-6 px)."""
        self._glow_width = max(0, min(8, int(width)))
        self._apply_margins()
        self.update()

    def set_light_style(self, style: str) -> None:
        """Ubah gaya glow light mode: 'rgb' atau 'solid'."""
        if style not in ("rgb", "solid"):
            return
        self._light_style = style
        self.update()

    def set_light_rgb_params(self, sat: float, lightness: float) -> None:
        """Ubah saturation/lightness RGB glow untuk light mode."""
        self._light_sat = max(0.0, min(1.0, sat))
        self._light_lightness = max(0.0, min(1.0, lightness))
        self.update()

    def refresh_theme(self) -> None:
        c = THEMES.get(self._theme_getter(), THEMES["dark"])
        self._static_color = QColor(c["accent"])
        self.update()

    def set_mode(self, mode: GlowMode) -> None:
        self._mode = mode
        self._apply_margins()
        self._sync_timer()
        self.update()

    # ── Internal ───────────────────────────────────────────────────
    def _apply_margins(self) -> None:
        """Inset konten dari border."""
        if self._mode == "off":
            self._content_layout.setContentsMargins(0, 0, 0, 0)
            return
        top_glow = self._glow_width
        side = top_glow + 1
        self._content_layout.setContentsMargins(side, top_glow + 1, side, 0)

    def _sync_timer(self) -> None:
        if self._mode == "rgb" and self.isVisible():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            if self._mode != "rgb":
                self._phase = 0.0

    def _tick(self) -> None:
        self._phase = (self._phase + 0.003) % 1.0
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        theme = self._theme_getter()
        c = THEMES.get(theme, THEMES["dark"])
        is_light = _is_light(theme)

        p.fillRect(self.rect(), QColor(c["bg"]))

        if self._mode == "off":
            p.end()
            return

        W = self.width()
        H = self.height()
        if W <= 0 or H <= 0:
            p.end()
            return

        top_glow = self._glow_width
        taper_end_y = max(top_glow + 2, int(H * self._taper_ratio))
        side_end = 0

        # ── Brush: solid atau gradient RGB ─────────────────────────
        if self._mode == "static":
            brush = QBrush(self._static_color)
        elif is_light and self._light_style == "solid":
            # Light mode + solid: warna accent tema (biru navy).
            brush = QBrush(self._static_color)
        else:
            grad = QLinearGradient(QPointF(0, 0), QPointF(W, H))
            if is_light:
                sat = self._light_sat
                lightness = self._light_lightness
            else:
                sat = 0.70
                lightness = 0.62
            base = self._phase
            for i, stop in enumerate((0.0, 0.25, 0.5, 0.75, 1.0)):
                hue = (base + i * 0.25) % 1.0
                r, g, b = colorsys.hls_to_rgb(hue, lightness, sat)
                grad.setColorAt(
                    stop, QColor(int(r * 255), int(g * 255), int(b * 255))
                )
            brush = QBrush(grad)

        p.setBrush(brush)
        p.setPen(Qt.PenStyle.NoPen)

        p.drawRect(0, 0, W, top_glow)

        left_poly = QPolygonF([
            QPointF(0, 0),
            QPointF(top_glow, 0),
            QPointF(side_end, taper_end_y),
            QPointF(0, taper_end_y),
        ])
        p.drawPolygon(left_poly)

        right_poly = QPolygonF([
            QPointF(W, 0),
            QPointF(W - top_glow, 0),
            QPointF(W - side_end, taper_end_y),
            QPointF(W, taper_end_y),
        ])
        p.drawPolygon(right_poly)

        p.end()


# ══════════════════════════════════════════════════════════════════════
#  CustomTitleBar
# ══════════════════════════════════════════════════════════════════════
_DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
           "Agustus", "September", "Oktober", "November", "Desember")


def clock_text(now: _dt.datetime) -> tuple[str, str]:
    """-> (teks singkat untuk bilah judul, tanggal lengkap untuk tooltip)."""
    short = f"{now.day} {_MONTHS[now.month - 1][:3]} {now.year}  ·  {now:%H:%M}"
    full = f"{_DAYS[now.weekday()]}, {now.day} {_MONTHS[now.month - 1]} {now.year}"
    return short, full


class CustomTitleBar(QWidget):
    """Title bar minimal untuk window frameless.

    Progress bar kecil di sebelah kiri tombol minimize — pengganti
    status bar yang dihapus.
    """

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._preview: _SnapPreview | None = None
        self._reset_drag()
        self.setObjectName("CustomTitleBar")
        self.setFixedHeight(36)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 8, 0)
        lay.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("CustomTitleBarIcon")
        self.icon_label.setFixedSize(22, 22)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._refresh_icon()
        lay.addWidget(self.icon_label)

        self.title_label = QLabel(window.windowTitle() or "Frame")
        self.title_label.setObjectName("CustomTitleBarTitle")
        lay.addWidget(self.title_label)

        lay.addStretch(1)

        self.clock = QLabel()
        self.clock.setObjectName("CustomTitleBarClock")
        lay.addWidget(self.clock)
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)
        self._tick_clock()

        self.btn_min = self._make_btn("—", self._window.showMinimized, "Minimize")
        self.btn_max = self._make_btn("☐", self._toggle_max, "Maximize")
        self.btn_close = QToolButton()
        self.btn_close.setIcon(icon_from_svg(SVG_CLOSE, color="#8c95a3", size=14))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setToolTip("Close")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setAutoRaise(True)
        self.btn_close.setFixedSize(32, 24)
        self.btn_close.setObjectName("CustomTitleBarClose")
        self.btn_close.clicked.connect(self._window.close)
        lay.addWidget(self.btn_min)
        lay.addWidget(self.btn_max)
        lay.addWidget(self.btn_close)

    def _tick_clock(self) -> None:
        short, full = clock_text(_dt.datetime.now())
        if self.clock.text() != short:           # label baru digambar ulang saat menitnya berganti
            self.clock.setText(short)
            self.clock.setToolTip(full)

    def _make_btn(self, text: str, slot, tooltip: str) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setAutoRaise(True)
        btn.setFixedSize(32, 24)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setObjectName("CustomTitleBarButton")
        btn.clicked.connect(slot)
        return btn

    def _refresh_icon(self) -> None:
        icon = self._window.windowIcon()
        if icon.isNull():
            return
        logical = self.icon_label.width() or 22
        screen = self._window.screen() or QApplication.primaryScreen()
        dpr = 1.0
        if screen is not None:
            try:
                dpr = max(1.0, float(screen.devicePixelRatio()))
            except (AttributeError, RuntimeError):
                dpr = 1.0
        physical = max(1, int(round(logical * dpr)))
        pm = icon.pixmap(physical, physical)
        if pm.isNull():
            return
        pm.setDevicePixelRatio(dpr)
        self.icon_label.setPixmap(pm)

    def _toggle_max(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()
        self.sync_max_button()

    def sync_max_button(self) -> None:
        self.btn_max.setText("❐" if self._window.isMaximized() else "☐")

    def refresh_icon(self) -> None:
        self._refresh_icon()

    # ── Drag, snap & double-click ──────────────────────────────────
    _DRAG_THRESHOLD = 4

    def _reset_drag(self) -> None:
        self._drag_origin: QPoint | None = None
        self._drag_moved = False
        self._grab_offset = QPoint(0, 0)
        self._grab_ratio = 0.0
        self._grab_y = 0
        self._zone: str | None = None
        self._zone_avail: QRect | None = None
        if self._preview is not None:
            self._preview.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if QGuiApplication.platformName().lower().startswith("wayland"):
                # Wayland tidak mengizinkan window memindah dirinya sendiri.
                handle = self._window.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
                    event.accept()
                    return
            self._reset_drag()
            self._drag_origin = event.globalPosition().toPoint()
            self._grab_ratio = event.position().x() / max(1, self.width())
            self._grab_y = int(event.position().y())
            self._grab_offset = (
                self._drag_origin - self._window.geometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def _begin_move(self) -> None:
        """Mulai menyeret sungguhan: lepas maximize / snap dulu."""
        w = self._window
        restore_w: int | None = None
        if w.isMaximized():
            restore_w = w.normalGeometry().width()
            w.showNormal()
        else:
            state = getattr(w, "_snap_state", None)
            if state is not None and w.geometry() == state[1]:
                restore_w = state[0].width()
                w.resize(state[0].size())
        w._snap_state = None
        if restore_w is not None:
            new_w = w.width()
            self._grab_offset = QPoint(
                int(self._grab_ratio * new_w), self._grab_y
            )
            self.sync_max_button()

    def _theme_color(self) -> str:
        try:
            theme = self._window.store.settings.get("theme", "dark")
            return THEMES.get(theme, THEMES["dark"])["accent"]
        except (AttributeError, KeyError, RuntimeError):
            return "#7ea6ff"

    def _zone_for(self, gp: QPoint):
        screen = QGuiApplication.screenAt(gp)
        if screen is None:
            return None, None
        g = screen.geometry()
        zone = snap_zone(
            gp, g,
            outer_left=QGuiApplication.screenAt(QPoint(g.left() - 1, gp.y())) is None,
            outer_right=QGuiApplication.screenAt(QPoint(g.right() + 1, gp.y())) is None,
            outer_top=QGuiApplication.screenAt(QPoint(gp.x(), g.top() - 1)) is None,
        )
        return zone, screen.availableGeometry()

    def _update_snap(self, gp: QPoint) -> None:
        zone, avail = self._zone_for(gp)
        if zone == self._zone and avail == self._zone_avail:
            return
        self._zone, self._zone_avail = zone, avail
        if zone is None or avail is None:
            if self._preview is not None:
                self._preview.hide()
            return
        if self._preview is None:
            self._preview = _SnapPreview(self._theme_color())
        else:
            self._preview.set_color(self._theme_color())
        self._preview.show_rect(snap_rect(zone, avail))

    def mouseMoveEvent(self, event):
        if self._drag_origin is None or not (
            event.buttons() & Qt.MouseButton.LeftButton
        ):
            super().mouseMoveEvent(event)
            return
        gp = event.globalPosition().toPoint()
        if not self._drag_moved:
            if (gp - self._drag_origin).manhattanLength() < self._DRAG_THRESHOLD:
                return
            self._drag_moved = True
            self._begin_move()
        self._window.move(gp - self._grab_offset)
        self._update_snap(gp)
        event.accept()

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_origin is not None
        ):
            moved, zone, avail = self._drag_moved, self._zone, self._zone_avail
            self._reset_drag()
            if moved:
                if zone is not None and avail is not None:
                    self._apply_snap(zone, avail)
                else:
                    ensure = getattr(self._window, "ensure_on_screen", None)
                    if ensure is not None:
                        ensure(strict=False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _apply_snap(self, zone: str, avail: QRect) -> None:
        w = self._window
        before = w.geometry()
        if zone == "max":
            w._snap_state = None
            w.showMaximized()
        else:
            rect = snap_rect(zone, avail)
            if w.isMaximized():
                w.showNormal()
            w.setGeometry(rect)
            # Qt bisa membulatkan / menegakkan ukuran minimum.
            w._snap_state = (before, w.geometry())
        self.sync_max_button()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._reset_drag()
            self._toggle_max()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _EdgeGrip(QWidget):
    """Pegangan resize transparan di tepi/sudut window.

    Tepi lama hanya hidup di margin glow (±4 px di sisi/atas, 0 px di
    bawah) dan tertutup anak-anak widget, sehingga sisi bawah dan sudut
    hampir mustahil dipegang. Grip ini duduk di atas semuanya.
    """

    def __init__(self, window: QWidget, edges: Qt.Edge) -> None:
        super().__init__(window)
        self._window = window
        self._edges = edges
        self.setObjectName("EdgeGrip")
        self.setStyleSheet("background: transparent;")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        horiz = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vert = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horiz and vert:
            diag_main = (
                (edges & Qt.Edge.LeftEdge and edges & Qt.Edge.TopEdge)
                or (edges & Qt.Edge.RightEdge and edges & Qt.Edge.BottomEdge)
            )
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor if diag_main
                else Qt.CursorShape.SizeBDiagCursor
            )
        elif horiz:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeVerCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None:
                handle.startSystemResize(self._edges)
                event.accept()
                return
        super().mousePressEvent(event)


# ══════════════════════════════════════════════════════════════════════
#  FramelessHelper
# ══════════════════════════════════════════════════════════════════════
class FramelessHelper(QObject):
    """Detect mouse di tepi window → `startSystemResize`."""

    def __init__(
        self,
        window: QWidget,
        source_widget: QWidget,
        border: int = 6,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._source = source_widget
        self._border = border
        source_widget.setMouseTracking(True)
        source_widget.installEventFilter(self)

        L, R = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
        T, B = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        self._grips = {
            name: _EdgeGrip(window, edges)
            for name, edges in (
                ("l", L), ("r", R), ("t", T), ("b", B),
                ("tl", T | L), ("tr", T | R), ("bl", B | L), ("br", B | R),
            )
        }
        window.installEventFilter(self)
        self.layout_grips()

    # Ketebalan pegangan: sisi/atas/bawah dan zona sudut.
    GRIP_THICKNESS = 5
    GRIP_CORNER = 14

    def layout_grips(self) -> None:
        w = self._window
        hidden = w.isMaximized() or w.isFullScreen()
        W, H = w.width(), w.height()
        t, c = self.GRIP_THICKNESS, self.GRIP_CORNER
        rects = {
            "l": (0, c, t, H - 2 * c),
            "r": (W - t, c, t, H - 2 * c),
            "t": (c, 0, W - 2 * c, t),
            "b": (c, H - t, W - 2 * c, t),
            "tl": (0, 0, c, c),
            "tr": (W - c, 0, c, c),
            "bl": (0, H - c, c, c),
            "br": (W - c, H - c, c, c),
        }
        for name, grip in self._grips.items():
            x, y, gw, gh = rects[name]
            grip.setGeometry(x, y, max(0, gw), max(0, gh))
            grip.setVisible(not hidden)
            if not hidden:
                grip.raise_()

    def eventFilter(self, obj, event):
        if obj is self._window:
            if event.type() in (
                QEvent.Type.Resize, QEvent.Type.Show,
                QEvent.Type.WindowStateChange, QEvent.Type.LayoutRequest,
            ):
                self.layout_grips()
            return False
        if obj is not self._source:
            return False

        et = event.type()
        if et == QEvent.Type.MouseMove:
            edge = self._edge_at(event.position().toPoint())
            self._set_cursor(edge)
        elif et == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                edge = self._edge_at(event.position().toPoint())
                if edge:
                    handle = self._window.windowHandle()
                    if handle is not None:
                        handle.startSystemResize(edge)
                        return True
        return False

    def _edge_at(self, pos: QPoint):
        if self._window.isMaximized() or self._window.isFullScreen():
            return Qt.Edge(0)
        w = self._window.width()
        h = self._window.height()
        x, y = pos.x(), pos.y()
        b = self._border
        edge = Qt.Edge(0)
        if x < b:
            edge |= Qt.Edge.LeftEdge
        if x > w - b:
            edge |= Qt.Edge.RightEdge
        if y < b:
            edge |= Qt.Edge.TopEdge
        if y > h - b:
            edge |= Qt.Edge.BottomEdge
        return edge

    def _set_cursor(self, edge) -> None:
        try:
            e = int(edge.value)
        except AttributeError:
            e = int(edge)
        L, R, T, B = 1, 2, 4, 8
        if (e & L) and (e & T):
            c = Qt.CursorShape.SizeFDiagCursor
        elif (e & R) and (e & B):
            c = Qt.CursorShape.SizeFDiagCursor
        elif (e & R) and (e & T):
            c = Qt.CursorShape.SizeBDiagCursor
        elif (e & L) and (e & B):
            c = Qt.CursorShape.SizeBDiagCursor
        elif e & (L | R):
            c = Qt.CursorShape.SizeHorCursor
        elif e & (T | B):
            c = Qt.CursorShape.SizeVerCursor
        else:
            self._source.unsetCursor()
            return
        self._source.setCursor(c)