from __future__ import annotations

import json

from urllib.parse import quote

from frame.translate import (
    collapse, is_translatable_url, join_batch, make_batches,
    normalize_target, parse_selection_response, selection_request_url,
    split_batch_result,
)


def test_is_translatable_url():
    assert is_translatable_url("https://www.kompas.com/a?b=1")
    assert is_translatable_url("http://example.com/")
    for bad in ("frame://newtab", "file:///c:/a.html", "about:blank",
                "javascript:alert(1)", "", "https://"):
        assert not is_translatable_url(bad), bad


def test_collapse():
    assert collapse("  a \n\t b  ") == "a b"
    assert collapse("") == ""


def test_make_batches_respects_limits():
    items = [(i, "kata " * 10) for i in range(100)]
    batches = make_batches(items, max_items=40)
    assert sum(len(b) for b in batches) == 100          # tidak ada yang hilang
    assert all(len(b) <= 40 for b in batches)
    assert [i for b in batches for i, _ in b] == list(range(100))  # urutan tetap
    for b in batches:
        assert len(join_batch(b)) <= 3500
        assert len(quote(join_batch(b))) <= 6000 + 3 * len(b)


def test_make_batches_encoded_limit_non_latin():
    items = [(i, "привет мир " * 8) for i in range(30)]    # 1 huruf ~ 6 byte
    for b in make_batches(items):
        assert len(quote(join_batch(b))) <= 6000 + 3 * len(b)


def test_make_batches_truncates_giant_item():
    (b,) = make_batches([(1, "x" * 20000)])
    assert len(b[0][1]) == 3500


def test_split_batch_result():
    assert split_batch_result("Satu\nDua\nTiga", 3) == ["Satu", "Dua", "Tiga"]
    assert split_batch_result("Satu\nDua\n", 2) == ["Satu", "Dua"]   # \n penutup
    assert split_batch_result("Satu Dua", 2) is None                 # digabung
    assert split_batch_result("a\nb\nc", 2) is None


def test_target_normalized():
    assert normalize_target("xx") == "id"
    assert normalize_target(None) == "id"
    assert normalize_target("ja") == "ja"


def test_selection_url_encodes_and_truncates():
    u = selection_request_url("halo & dunia", "en")
    assert "q=halo%20%26%20dunia" in u and "tl=en" in u
    long = selection_request_url("a" * 10000)
    assert len(long) < 5000


def test_parse_response_ok_and_bad():
    raw = json.dumps([[["Hello ", "Halo ", None], ["world", "dunia", None]],
                      None, "id"])
    assert parse_selection_response(raw) == ("Hello world", "id")
    assert parse_selection_response(raw.encode()) == ("Hello world", "id")
    assert parse_selection_response("not json") is None
    assert parse_selection_response("[[]]") is None
    assert parse_selection_response("[]") is None
