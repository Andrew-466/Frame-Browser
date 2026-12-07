import datetime as dt

import pytest

pytest.importorskip("PyQt6")
from frame.chrome import clock_text


def test_clock_text():
    short, full = clock_text(dt.datetime(2026, 12, 5, 21, 50, 2))
    assert short == "5 Des 2026  ·  21:50"
    assert full == "Sabtu, 5 Desember 2026"
