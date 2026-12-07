"""Skrip cosmetic filter tidak boleh menyembunyikan player video."""
from __future__ import annotations

import frame.adblock as ab


class _FakeScript:
    class InjectionPoint:
        DocumentReady = 1

    class ScriptWorldId:
        MainWorld = 1

    captured = ""

    def setName(self, _): pass
    def setInjectionPoint(self, _): pass
    def setWorldId(self, _): pass
    def setRunsOnSubFrames(self, _): pass

    def setSourceCode(self, src):
        _FakeScript.captured = src


class _Scripts:
    def findScripts(self, _): return []
    def insert(self, _): pass


class _Profile:
    def scripts(self): return _Scripts()


def _source(monkeypatch) -> str:
    monkeypatch.setattr(ab, "QWebEngineScript", _FakeScript)
    b = ab.AdBlocker.__new__(ab.AdBlocker)
    b._cosmetic, b._cosmetic_enabled = {}, True
    b._whitelist, b._hosts = set(), set()
    b._skipped_cosmetic_exceptions = 0
    b._skipped_cosmetic_scriptlets = 0
    b._skipped_cosmetic_procedural = 0
    b._load_generic_cosmetic()
    b.install_cosmetic_script(_Profile())
    return _FakeScript.captured


def test_cosmetic_css_guards_video_player(monkeypatch):
    src = _source(monkeypatch)
    # Selector generik `[class*=" ad-"]` cocok dengan "ad-showing" pada
    # #movie_player YouTube; harus dikecualikan.
    assert ":not(#movie_player)" in src
    assert ":not(.html5-video-player)" in src
    assert ":not(video)" in src


def test_placeholder_hiding_skips_video_containers(monkeypatch):
    src = _source(monkeypatch)
    assert "function holdsVideo" in src
    assert "if (holdsVideo(el)) continue;" in src
