"""Snap ke tepi layar, penjepit ukuran window, dan grip resize."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QGuiApplication, QMouseEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from frame.chrome import (
    CustomTitleBar, FramelessHelper, clamp_rect_to_screen, snap_rect,
    snap_zone,
)

SCREEN = QRect(0, 0, 1920, 1080)
AVAIL = QRect(0, 0, 1920, 1040)       # taskbar 40 px


@pytest.mark.parametrize("pos,expected", [
    ((960, 0), "max"),
    ((960, 8), "max"),
    ((960, 9), None),
    ((960, 500), None),
    ((0, 500), "left"),
    ((1919, 500), "right"),
    ((0, 0), "left-top"),
    ((1919, 0), "right-top"),
    ((0, 40), "left-top"),
    ((0, 1079), "left-bottom"),
    ((1919, 1079), "right-bottom"),
    ((8, 500), "left"),
    ((9, 500), None),
])
def test_snap_zone(pos, expected):
    assert snap_zone(QPoint(*pos), SCREEN) == expected


def test_snap_zone_ignores_edges_shared_with_other_monitor():
    assert snap_zone(QPoint(0, 500), SCREEN, outer_left=False) is None
    assert snap_zone(QPoint(960, 0), SCREEN, outer_top=False) is None
    assert snap_zone(QPoint(1919, 500), SCREEN, outer_right=False) is None


def test_snap_rects_tile_the_work_area():
    assert snap_rect("max", AVAIL) == AVAIL
    left, right = snap_rect("left", AVAIL), snap_rect("right", AVAIL)
    assert left.width() + right.width() == AVAIL.width()
    assert left.right() + 1 == right.left()
    assert left.height() == right.height() == AVAIL.height()
    quarters = [snap_rect(z, AVAIL) for z in (
        "left-top", "right-top", "left-bottom", "right-bottom")]
    assert sum(q.width() * q.height() for q in quarters) == (
        AVAIL.width() * AVAIL.height())
    for q in quarters:
        assert AVAIL.contains(q)
    # Hasil tidak boleh melewati area kerja (taskbar tidak tertimpa).
    assert snap_rect("left-bottom", AVAIL).bottom() == AVAIL.bottom()


def test_clamp_strict_shrinks_and_moves_inside():
    # Window lebih tinggi dari layar dan menjorok keluar bawah.
    r = clamp_rect_to_screen(QRect(10, 0, 1500, 1200), AVAIL)
    assert AVAIL.contains(r)
    assert r.height() == AVAIL.height()
    # Sudah di dalam: tidak berubah.
    inside = QRect(100, 100, 800, 600)
    assert clamp_rect_to_screen(inside, AVAIL) == inside
    # Menjorok keluar kanan-bawah: digeser masuk, ukuran tetap.
    r = clamp_rect_to_screen(QRect(1500, 800, 800, 600), AVAIL)
    assert AVAIL.contains(r) and r.size() == QRect(0, 0, 800, 600).size()


def test_clamp_loose_keeps_titlebar_reachable():
    # Boleh sebagian keluar kiri, tapi >=120 px tetap terlihat.
    r = clamp_rect_to_screen(QRect(-1000, 100, 800, 600), AVAIL, strict=False)
    assert r.right() + 1 >= AVAIL.left() + 120
    # Title bar tidak boleh naik melewati tepi atas.
    r = clamp_rect_to_screen(QRect(100, -300, 800, 600), AVAIL, strict=False)
    assert r.top() == AVAIL.top()
    # Tidak boleh tenggelam di bawah layar.
    r = clamp_rect_to_screen(QRect(100, 5000, 800, 600), AVAIL, strict=False)
    assert r.top() <= AVAIL.bottom() + 1 - 36


# ── Widget: grip & drag ──────────────────────────────────────────────
class _Win(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("T")
        self.setGeometry(100, 100, 800, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.title_bar = CustomTitleBar(self)
        lay.addWidget(self.title_bar)
        lay.addStretch(1)


def test_grips_cover_all_edges_including_bottom_and_corners():
    w = _Win()
    helper = FramelessHelper(w, w)
    w.show()
    helper.layout_grips()
    g = helper._grips
    assert g["b"].geometry().bottom() == w.height() - 1      # sisi bawah ada
    assert g["br"].geometry().right() == w.width() - 1
    assert g["br"].geometry().bottom() == w.height() - 1
    assert g["l"].geometry().left() == 0 and g["r"].geometry().right() == w.width() - 1
    assert all(x.isVisible() for x in g.values())
    w.showMaximized()
    helper.layout_grips()
    assert not any(x.isVisible() for x in g.values())      # maximize: tanpa grip
    w.close()


def _mouse(tb, kind, local, button, buttons):
    gp = tb.mapToGlobal(QPointF(local))
    ev = QMouseEvent(kind, QPointF(local), gp, button, buttons,
                     Qt.KeyboardModifier.NoModifier)
    return ev


def test_titlebar_click_without_move_does_not_move_window():
    w = _Win()
    w.show()
    before = w.geometry()
    tb = w.title_bar
    p = QPointF(50, 10)
    tb.mousePressEvent(_mouse(tb, QMouseEvent.Type.MouseButtonPress, p,
                              Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    tb.mouseReleaseEvent(_mouse(tb, QMouseEvent.Type.MouseButtonRelease, p,
                                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    assert w.geometry() == before
    w.close()


def test_titlebar_drag_moves_window_and_snaps_left_on_release():
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        pytest.skip("no screen")
    g = screen.geometry()
    w = _Win()
    w.show()
    tb = w.title_bar
    start = QPointF(200, 10)
    L, N = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    tb.mousePressEvent(_mouse(tb, QMouseEvent.Type.MouseButtonPress, start, L, L))
    origin = tb.mapToGlobal(start).toPoint()

    def move_to(gp):
        local = tb.mapFromGlobal(QPointF(gp))
        ev = QMouseEvent(QMouseEvent.Type.MouseMove, local, QPointF(gp),
                         N, L, Qt.KeyboardModifier.NoModifier)
        tb.mouseMoveEvent(ev)

    move_to(origin + QPoint(60, 40))
    assert w.pos() == QPoint(100, 100) + QPoint(60, 40)       # ikut kursor
    # Seret ke tepi kiri-tengah layar → zona "left".
    target = QPoint(g.left(), g.center().y())
    move_to(target)
    assert tb._zone == "left"
    assert tb._preview is not None and tb._preview.isVisible()
    gp = QPointF(target)
    tb.mouseReleaseEvent(QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease, tb.mapFromGlobal(gp), gp, L, N,
        Qt.KeyboardModifier.NoModifier))
    avail = screen.availableGeometry()
    assert w.geometry().left() == avail.left()
    assert w.geometry().height() >= min(avail.height(), w.minimumHeight())
    assert not tb._preview.isVisible()
    assert w._snap_state is not None
    w.close()
