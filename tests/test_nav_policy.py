"""Uji kebijakan navigasi, unduhan berisiko, dan normalisasi argumen CLI."""
from __future__ import annotations

import pytest

from frame.core import is_risky_download, nav_decision, normalize_cli_url


@pytest.mark.parametrize("url", [
    "https://example.com", "http://example.com", "frame://newtab",
    "about:blank", "file:///tmp/a.html", "view-source:https://a.com",
    "blob:https://example.com/uuid", "chrome-error://chromewebdata/",
])
def test_main_frame_allowed(url):
    assert nav_decision(url, is_main_frame=True, user_initiated=False) == "allow"


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JAVASCRIPT:alert(1)", "  javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>", "vbscript:msgbox(1)",
    "chrome://settings", "ftp://example.com/x",
])
@pytest.mark.parametrize("user_initiated", [True, False])
def test_main_frame_blocked(url, user_initiated):
    assert nav_decision(
        url, is_main_frame=True, user_initiated=user_initiated
    ) == "block"


@pytest.mark.parametrize("url", [
    "mailto:a@b.com", "tel:+62123", "sms:+62123", "magnet:?xt=urn:btih:1",
    "bitcoin:abc",
])
def test_os_schemes_need_user_gesture(url):
    assert nav_decision(url, is_main_frame=True, user_initiated=True) == "os"
    assert nav_decision(url, is_main_frame=True, user_initiated=False) == "block"


def test_subframes_are_not_interfered_with():
    assert nav_decision(
        "data:text/html,x", is_main_frame=False, user_initiated=False
    ) == "allow"


@pytest.mark.parametrize("name,expected", [
    ("setup.exe", True), ("SETUP.EXE", True), ("a.pdf.exe", True),
    ("evil.exe.", True), ("evil.exe ", True), ("run.ps1", True),
    ("x.lnk", True), ("app.AppImage", True),
    ("report.pdf", False), ("photo.jpg", False), ("archive.zip", False),
    ("noext", False), ("", False), (".exe.txt", False),
])
def test_is_risky_download(name, expected):
    assert is_risky_download(name) is expected


def test_normalize_cli_url_local_file(tmp_path):
    f = tmp_path / "page.html"
    f.write_text("<p>x</p>")
    out = normalize_cli_url(str(f))
    assert out.startswith("file://") and out.endswith("page.html")


def test_normalize_cli_url_leaves_others_alone(tmp_path):
    assert normalize_cli_url("https://example.com") == "https://example.com"
    assert normalize_cli_url("javascript:alert(1)") == "javascript:alert(1)"
    exe = tmp_path / "x.exe"
    exe.write_text("MZ")
    assert normalize_cli_url(str(exe)) == str(exe)      # bukan tipe viewable
    assert normalize_cli_url(str(tmp_path / "missing.html")) == str(
        tmp_path / "missing.html"
    )
