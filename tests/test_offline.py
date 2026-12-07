from __future__ import annotations

import io
import json
import urllib.request
import zipfile

import pytest

from frame import offline
from frame.translate import build_request, normalize_server, parse_response


def _model_zip(path, src="id", tgt="en", prefix=""):
    with zipfile.ZipFile(path, "w") as z:
        top = f"translate-{src}_{tgt}/"
        z.writestr(top + "metadata.json", json.dumps(
            {"from_code": src, "to_code": tgt, "target_prefix": prefix}))
        z.writestr(top + "model/model.bin", b"x")
        z.writestr(top + "sentencepiece.model", b"x")


def test_detect_script():
    assert offline.detect_script("これは日本語です") == "ja"
    assert offline.detect_script("这是中文") == "zh"
    assert offline.detect_script("Привет, мир") == "ru"
    assert offline.detect_script("한국어 문장") == "ko"
    assert offline.detect_script("Hello world") is None
    assert offline.detect_script("") is None


def test_split_sentences():
    assert offline.split_sentences("Satu. Dua! Tiga?") == ["Satu.", "Dua!", "Tiga?"]
    long = "kata " * 200
    assert all(len(p) <= offline.MAX_SENTENCE for p in offline.split_sentences(long))


def test_install_list_remove(tmp_path):
    store = offline.ModelStore(tmp_path / "m")
    _model_zip(tmp_path / "p.zip")
    store._unpack(tmp_path / "p.zip", tmp_path)
    assert list(store.installed()) == [("id", "en")]
    store.remove("id", "en")
    assert store.installed() == {}


def test_install_rejects_zip_slip(tmp_path):
    store = offline.ModelStore(tmp_path / "m")
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        store._unpack(tmp_path / "bad.zip", tmp_path)
    with pytest.raises(ValueError):
        store.install("http://insecure/x.argosmodel")


def test_route_and_pivot(tmp_path):
    store = offline.ModelStore(tmp_path)
    for s, t in (("ja", "en"), ("en", "id")):
        _model_zip(tmp_path / "p.zip", s, t)
        store._unpack(tmp_path / "p.zip", tmp_path)
    eng = offline.Engine(store)
    assert eng.route("ja", "id") == [("ja", "en"), ("en", "id")]
    assert eng.route("id", "ja") is None
    assert eng.guess_source("これは日本語です", "id") == "ja"
    assert eng.guess_source("Hello", "id") == "en"        # satu-satunya sumber Latin
    eng.hint = "ja-JP"
    assert eng.guess_source("Hello", "id") == "ja"


def test_translate_lines_and_server(tmp_path, monkeypatch):
    store = offline.ModelStore(tmp_path)
    _model_zip(tmp_path / "p.zip", "en", "id")
    store._unpack(tmp_path / "p.zip", tmp_path)
    eng = offline.Engine(store)
    monkeypatch.setattr(eng, "_run", lambda pair, ss: [s.upper() for s in ss])
    assert eng.translate("a b. c d\n\nlast", "en", "id") == "A B. C D\n\nLAST"

    srv = offline.LocalServer(eng)
    try:
        url, body = build_request("hello\nworld", "id", normalize_server(srv.url))
        req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        raw = urllib.request.urlopen(req, timeout=5).read()
        assert parse_response(raw, srv.url) == ("HELLO\nWORLD", "en")
        bad = urllib.request.Request(url, body, {"Origin": "https://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad, timeout=5)
        assert e.value.code == 403
    finally:
        srv.stop()


def test_notes_helpers(tmp_path):
    from frame import noteio
    assert noteio.note_title("\n## **Halo**\nx") == "Halo"
    assert noteio.note_title("") == "Untitled"
    d = tmp_path / "notes"
    (tmp_path / "old.txt").write_text("catatan lama")
    noteio.import_legacy(d, tmp_path / "old.txt")
    noteio.import_legacy(d, tmp_path / "old.txt")          # tidak dobel
    assert [t for _p, t in noteio.list_notes(d)] == ["catatan lama"]
    a = noteio.new_note_path(d)
    noteio.write_note(a, "x")
    assert noteio.new_note_path(d) != a
