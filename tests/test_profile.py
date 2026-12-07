"""Profil browser utama harus persisten (login bertahan setelah restart).

Dijalankan di subproses: QtWebEngine butuh QApplication yang dibuat
setelah QtWebEngineWidgets di-import dan dengan argv terisi, sedangkan
QApplication bersama di conftest.py tidak memenuhi syarat itu.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PyQt6.QtWebEngineCore")

ROOT = Path(__file__).resolve().parents[1]

_SCRIPT = """
import sys
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
from PyQt6.QtWebEngineCore import QWebEngineProfile
from PyQt6.QtWidgets import QApplication
app = QApplication(["frame"])
from frame.main_window import _persistent_profile
p = _persistent_profile(__import__("pathlib").Path(sys.argv[1]))
assert _persistent_profile(__import__("pathlib").Path(sys.argv[1])) is p
print("OTR", p.isOffTheRecord())
print("NAME", p.storageName())
print("POLICY", p.persistentCookiesPolicy().name)
"""


def test_main_profile_is_persistent(tmp_path):
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu",
    )
    r = subprocess.run(
        [sys.executable, "-c", _SCRIPT, str(tmp_path)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr[-800:]
    # Regresi: QWebEngineProfile.defaultProfile() off-the-record di Qt 6
    # baru -> cookie tidak pernah ditulis ke disk, login hilang tiap restart.
    assert "OTR False" in r.stdout
    assert "NAME frame" in r.stdout
    assert "POLICY ForcePersistentCookies" in r.stdout
