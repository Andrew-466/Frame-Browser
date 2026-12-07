"""Uji PasswordBridge — domain & URL TIDAK boleh dipercaya dari JS."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QUrl

from frame.password_bridge import PasswordBridge


def _bridge(tab_url: str):
    b = PasswordBridge(url_provider=lambda: QUrl(tab_url))
    got: list[tuple] = []
    b.credentialSubmitted.connect(lambda *a: got.append(a))
    return b, got


def test_domain_and_url_come_from_tab_not_js():
    b, got = _bridge("https://accounts.example.com/login?next=/")
    b.reportLogin("example.com", "me@x.com", "pw", "https://evil.tld/phish")
    assert got == [(
        "accounts.example.com", "me@x.com", "pw",
        "https://accounts.example.com/login?next=/",
    )]


def test_forged_domain_is_dropped():
    b, got = _bridge("https://evil.tld/")
    b.reportLogin("bank.com", "victim", "pw", "https://bank.com/")
    assert got == []


@pytest.mark.parametrize("url", [
    "about:blank", "frame://newtab", "file:///C:/x.html",
    "data:text/html,hi", "javascript:alert(1)",
])
def test_non_http_tabs_are_ignored(url):
    b, got = _bridge(url)
    b.reportLogin("", "u", "pw", url)
    assert got == []


def test_empty_and_oversized_values_ignored():
    b, got = _bridge("https://example.com/")
    b.reportLogin("example.com", "u", "", "")
    b.reportLogin("example.com", "u", "x" * 513, "")
    b.reportLogin("example.com", "u" * 513, "pw", "")
    assert got == []


def test_without_url_provider_nothing_is_emitted():
    b = PasswordBridge()
    got: list = []
    b.credentialSubmitted.connect(lambda *a: got.append(a))
    b.reportLogin("example.com", "u", "pw", "https://example.com/")
    assert got == []
