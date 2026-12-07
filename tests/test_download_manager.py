"""DownloadManager: antrean, retry otomatis, jeda manual (unduhan palsu)."""
from __future__ import annotations

import enum

import pytest

pytest.importorskip("PyQt6.QtWebEngineCore")

from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest as R  # noqa: E402

import frame.downloads as D  # noqa: E402

S = R.DownloadState


class Reason(enum.Enum):
    NetworkTimeout = 1
    FileNoSpace = 2


class Fake(QObject):
    stateChanged = pyqtSignal(object)

    def __init__(self, name, ignore_first_pause=False):
        super().__init__()
        self.name = name
        self._state = S.DownloadInProgress
        self._paused = False
        self._reason = None
        self._ignore = ignore_first_pause
        self.resume_calls = 0

    def state(self): return self._state
    def isPaused(self): return self._paused
    def interruptReason(self): return self._reason
    def downloadFileName(self): return self.name
    def receivedBytes(self): return 0
    def totalBytes(self): return 0

    def pause(self):
        if self._ignore:          # "belum benar-benar mulai": tak berefek
            self._ignore = False
            return
        if self._state == S.DownloadInProgress:
            self._paused = True

    def resume(self):
        self.resume_calls += 1
        if self._state == S.DownloadInterrupted:
            self._state = S.DownloadInProgress
            self._paused = False
            self.stateChanged.emit(self._state)
        else:
            self._paused = False

    def fail(self, reason):
        self._state = S.DownloadInterrupted
        self._reason = reason
        self.stateChanged.emit(self._state)

    def complete(self):
        self._state = S.DownloadCompleted
        self.stateChanged.emit(self._state)


def _running(reqs):
    return [r for r in reqs
            if r.state() == S.DownloadInProgress and not r.isPaused()]


@pytest.fixture
def clock(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(D.time, "monotonic", lambda: t[0])
    return t


def test_ten_downloads_never_exceed_limit_and_finish_fifo(clock):
    m = D.DownloadManager(max_active=3)
    finished = []
    m.download_finished.connect(finished.append)
    reqs = [Fake(f"f{i}", ignore_first_pause=(i in (4, 7))) for i in range(10)]
    for r in reqs:
        m.add(r)
    m._tick(); m._tick()          # reconcile loop memperbaiki pause yang tak kena
    assert [r.name for r in _running(reqs)] == ["f0", "f1", "f2"]
    assert m.counts()["queued"] == 7

    order = []
    for _ in range(30):
        for r in _running(reqs):
            r.complete()
            order.append(r.name)
            assert len(_running(reqs)) <= 3
        m._tick()
        if len(finished) == 10:
            break
    assert order == [f"f{i}" for i in range(10)]


def test_auto_retry_on_network_error(clock):
    m = D.DownloadManager(max_active=3)
    a = Fake("a")
    m.add(a)
    a.fail(Reason.NetworkTimeout)
    assert m.status(a) == "retrying" and m.retry_info(a) == (1, 3)
    m._tick()
    assert a.resume_calls == 0    # belum jatuh tempo
    clock[0] += 2.5
    m._tick()
    assert a.resume_calls == 1 and m.status(a) == "downloading"


def test_gives_up_when_resume_has_no_effect(clock):
    m = D.DownloadManager(max_active=3)
    failed = []
    m.download_failed.connect(failed.append)
    b = Fake("b")
    m.add(b)
    b.fail(Reason.NetworkTimeout)
    b.resume = lambda: None
    for _ in range(60):
        clock[0] += 3.0
        m._tick()
        if m.status(b) == "failed":
            break
    assert m.status(b) == "failed" and failed == [b]


def test_non_retryable_error_fails_immediately(clock):
    m = D.DownloadManager(max_active=3)
    c = Fake("c")
    m.add(c)
    c.fail(Reason.FileNoSpace)
    assert m.status(c) == "failed" and m.retry_info(c)[0] == 0


def test_manual_pause_frees_slot_and_resume_queues_at_back(clock):
    m = D.DownloadManager(max_active=2)
    x = [Fake(n) for n in "xyz"]
    for r in x:
        m.add(r)
    m._tick()
    assert [r.name for r in _running(x)] == ["x", "y"]
    m.user_pause(x[0])
    assert m.status(x[0]) == "paused"
    assert [r.name for r in _running(x)] == ["y", "z"]
    m.user_resume(x[0])
    assert m.status(x[0]) == "queued"
    x[1].complete()
    m._tick()
    assert m.status(x[0]) == "downloading"


def test_changing_limit_live(clock):
    m = D.DownloadManager(max_active=4)
    y = [Fake(str(i)) for i in range(4)]
    for r in y:
        m.add(r)
    m.set_max_active(1)
    m._tick()
    assert [r.name for r in _running(y)] == ["0"]
    m.set_max_active(4)
    m._tick()
    assert len(_running(y)) == 4
