"""Parsing payload IPC single-instance."""
from __future__ import annotations

from frame.singleton import (
    MAX_PAYLOAD_BYTES, MAX_URL_LEN, MAX_URLS, RAISE_MARKER, parse_payload,
    wants_raise,
)


def test_parse_payload_keeps_safe_urls():
    data = b"https://a.com\nhttp://b.com/x\n\n  frame://newtab  \n"
    assert parse_payload(data) == [
        "https://a.com", "http://b.com/x", "frame://newtab",
    ]


def test_parse_payload_drops_dangerous_and_garbage():
    data = b"javascript:alert(1)\ndata:text/html,x\nnotaurl\nhttps://ok.com"
    assert parse_payload(data) == ["https://ok.com"]


def test_parse_payload_limits():
    many = "\n".join(f"https://a{i}.com" for i in range(MAX_URLS + 10))
    assert len(parse_payload(many.encode())) == MAX_URLS
    long_url = "https://x.com/" + "a" * MAX_URL_LEN
    assert parse_payload(long_url.encode()) == []
    assert parse_payload(b"\xff\xfe\x00garbage") == []
    big = b"https://a.com\n" * (MAX_PAYLOAD_BYTES // 5)
    assert len(parse_payload(big)) <= MAX_URLS


def test_raise_marker_is_not_a_url_and_is_detected():
    data = (RAISE_MARKER + "\n").encode()
    assert parse_payload(data) == []
    assert wants_raise(data) is True
    assert wants_raise(f"{RAISE_MARKER}\nhttps://a.com".encode()) is True
    assert parse_payload(f"{RAISE_MARKER}\nhttps://a.com".encode()) == ["https://a.com"]


def test_wants_raise_false_without_marker():
    assert wants_raise(b"https://a.com") is False
    assert wants_raise(b"") is False
