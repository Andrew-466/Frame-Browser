"""Log ke file: redaksi URL (token tidak boleh bocor) dan handler."""
from __future__ import annotations

import logging

import pytest

from frame import core
from frame.core import log, redact_url, setup_file_logging, teardown_file_logging


@pytest.mark.parametrize("url,expected", [
    ("https://a.com/file.rar?token=SECRET&x=1", "https://a.com/file.rar?…"),
    ("https://u:pw@a.com:8443/p#frag", "https://a.com:8443/p"),
    ("https://a.com/x", "https://a.com/x"),
    ("javascript:alert(1)", "javascript:alert(1)"),
    ("", ""),
])
def test_redact_url(url, expected):
    assert redact_url(url) == expected


def test_redact_url_never_contains_secrets_and_is_bounded():
    out = redact_url("https://h.io/" + "p" * 500 + "?sig=TOPSECRET")
    assert "TOPSECRET" not in out and len(out) <= 160


def test_file_logging_writes_once_and_is_idempotent(tmp_path):
    target = tmp_path / "logs" / "frame.log"
    try:
        assert setup_file_logging(target) == target
        assert setup_file_logging(target) == target      # tak menggandakan
        n = sum(1 for h in log.handlers
                if getattr(h, core._FILE_HANDLER_TAG, False))
        assert n == 1
        log.info("halo %s", "dunia")
        for h in log.handlers:
            h.flush()
        text = target.read_text("utf-8")
        assert text.count("halo dunia") == 1
        assert "INFO" in text
    finally:
        teardown_file_logging()
    assert not any(getattr(h, core._FILE_HANDLER_TAG, False)
                   for h in log.handlers)


def test_file_logging_failure_returns_none(tmp_path):
    blocker = tmp_path / "notadir"
    blocker.write_text("x")
    assert setup_file_logging(blocker / "sub" / "frame.log") is None
    assert logging.getLogger("frame") is log
