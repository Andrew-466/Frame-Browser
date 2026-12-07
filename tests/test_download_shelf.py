"""DownloadShelf: tinggi mengikuti jumlah unduhan, nama panjang di-elide."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PyQt6.QtWebEngineCore")

ROOT = Path(__file__).resolve().parents[1]

# Subproses: QtWebEngine butuh QApplication dengan argv terisi (lihat
# test_profile.py).
_SCRIPT = """
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest as R
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout
app = QApplication(["frame"])
from frame.ui_bars import DownloadShelf


class Fake(QObject):
    receivedBytesChanged = pyqtSignal()
    totalBytesChanged = pyqtSignal()
    stateChanged = pyqtSignal(object)
    def __init__(self, name):
        super().__init__(); self.n = name
    def downloadFileName(self): return self.n
    def totalBytes(self): return 700_000_000
    def receivedBytes(self): return 100_000_000
    def state(self): return R.DownloadState.DownloadInProgress
    def cancel(self): pass


host = QWidget(); host.resize(700, 300)
vl = QVBoxLayout(host); vl.addStretch(1)
sh = DownloadShelf(host); vl.addWidget(sh)
long_name = "TEKKEN 8 -- [ElAmigos-repacks.site] -- " + "x" * 80 + ".rar"
fakes = []
heights = []
for i in range(5):
    f = Fake(long_name); fakes.append(f); sh.add_download(f)
    host.show(); app.processEvents(); app.processEvents()
    heights.append(sh.height())
print("HEIGHTS", heights)
row = sh.items[0]
print("ELIDED", "…" in row.name.text(), "FULL_TOOLTIP", row.name.toolTip() == long_name)
print("ROW_H", row.height(), "SIZEHINT", row.sizeHint().height())
"""


def test_shelf_grows_with_downloads_and_caps_at_three_rows():
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu",
    )
    r = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr[-800:]
    out = dict(
        line.split(" ", 1) for line in r.stdout.splitlines() if " " in line
    )
    h = eval(out["HEIGHTS"])
    # Regresi: dulu tinggi dikunci 70px sehingga 2 unduhan saling menimpa.
    assert h[0] < h[1] < h[2], h            # tumbuh per unduhan
    assert h[2] == h[3] == h[4], h          # maks 3 baris, sisanya scroll
    assert "ELIDED True FULL_TOOLTIP True" in r.stdout
    row_h, hint = (int(x) for x in out["ROW_H"].replace("SIZEHINT", "").split())
    assert row_h >= hint, "baris unduhan terpotong"
