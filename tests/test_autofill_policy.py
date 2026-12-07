"""Autofill hanya boleh di HTTPS (atau loopback)."""
from __future__ import annotations

import pytest

from frame.passwords import autofill_allowed


@pytest.mark.parametrize("scheme,host,expected", [
    ("https", "example.com", True),
    ("HTTPS", "example.com", True),
    ("http", "example.com", False),
    ("http", "localhost", True),
    ("http", "127.0.0.1", True),
    ("http", "app.localhost", True),
    ("http", "[::1]", True),
    ("http", "localhost.evil.com", False),
    ("ftp", "example.com", False),
    ("file", "", False),
    ("", "example.com", False),
])
def test_autofill_allowed(scheme, host, expected):
    assert autofill_allowed(scheme, host) is expected
