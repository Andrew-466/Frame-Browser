"""GestureClock: navigasi klik-link hanya dipercaya bila ada input asli baru."""
from __future__ import annotations

from frame.core import GESTURE_WINDOW_S, GestureClock


def test_no_gesture_means_not_recent():
    assert GestureClock().recent(now=100.0) is False


def test_recent_within_window_only():
    c = GestureClock()
    c.mark(now=100.0)
    assert c.recent(now=100.0) is True
    assert c.recent(now=100.0 + GESTURE_WINDOW_S) is True
    assert c.recent(now=100.0 + GESTURE_WINDOW_S + 0.01) is False


def test_clock_going_backwards_is_not_recent():
    c = GestureClock()
    c.mark(now=100.0)
    assert c.recent(now=99.0) is False


def test_inherit_takes_newer_only():
    a, b = GestureClock(), GestureClock()
    a.mark(now=100.0)
    b.inherit(a)
    assert b.recent(now=100.5) is True
    b.mark(now=200.0)
    b.inherit(a)                       # yang lebih lama tidak menimpa
    assert b.recent(now=200.5) is True
    c = GestureClock()
    c.inherit(GestureClock())          # sumber kosong: tetap kosong
    assert c.recent(now=1.0) is False


def test_own_recent_ignores_inherited_clicks():
    opener, popup = GestureClock(), GestureClock()
    opener.mark(now=100.0)
    popup.inherit(opener)
    assert popup.recent(now=100.5) is True        # warisan: muat pertama
    assert popup.own_recent(now=100.5) is False   # tapi bukan input sendiri
    popup.mark(now=101.0)
    assert popup.own_recent(now=101.5) is True
    assert popup.own_recent(now=101.0 + GESTURE_WINDOW_S + 0.01) is False
