"""Logika murni unduhan: antrean, retry, ETA, jenis file (tanpa Qt)."""
from __future__ import annotations

from frame.download_logic import (
    DownloadScheduler, SpeedMeter, file_kind, format_eta, retry_delay,
    should_retry,
)


class _Sim:
    """Simulasi kecil: menjalankan aksi plan() ke 'unduhan' palsu."""

    def __init__(self, sched: DownloadScheduler) -> None:
        self.s = sched
        self.paused: dict[object, bool] = {}

    def start(self, key) -> None:
        self.s.add(key)
        self.paused[key] = False          # baru di-accept: berjalan

    def reconcile(self) -> None:
        to_pause, to_resume = self.s.plan(
            {k: self.paused[k] for k in self.s.keys()
             if self.s.phase(k) == "normal"}
        )
        for k in to_pause:
            self.paused[k] = True
        for k in to_resume:
            self.paused[k] = False

    def running(self) -> list:
        return [k for k in self.s.keys()
                if self.s.phase(k) == "normal" and not self.paused[k]]

    def finish(self, key) -> None:
        self.s.set_phase(key, "finished")


def test_never_more_than_max_active_and_fifo_order():
    sim = _Sim(DownloadScheduler(max_active=3))
    for i in range(10):
        sim.start(i)
        sim.reconcile()
        assert len(sim.running()) <= 3
    assert sim.running() == [0, 1, 2]
    assert sim.s.queued_keys() == [3, 4, 5, 6, 7, 8, 9]

    sim.finish(1)
    sim.reconcile()
    assert sim.running() == [0, 2, 3]       # yang antre paling awal masuk

    # Semua selesai satu per satu: tidak pernah lebih dari 3.
    for k in (0, 2, 3, 4, 5, 6, 7, 8, 9):
        sim.finish(k)
        sim.reconcile()
        assert len(sim.running()) <= 3


def test_pause_is_retried_when_first_attempt_had_no_effect():
    sim = _Sim(DownloadScheduler(max_active=1))
    sim.start("a")
    sim.start("b")
    # Panggilan pause() pertama "gagal" (belum mulai): paused tetap False.
    to_pause, _ = sim.s.plan({"a": False, "b": False})
    assert to_pause == ["b"]
    to_pause, _ = sim.s.plan({"a": False, "b": False})
    assert to_pause == ["b"]                # diulang sampai berhasil
    sim.reconcile()
    assert sim.running() == ["a"]


def test_lowering_limit_pauses_newest_first():
    sim = _Sim(DownloadScheduler(max_active=4))
    for i in range(4):
        sim.start(i)
        sim.reconcile()
    sim.s.set_max_active(2)
    sim.reconcile()
    assert sim.running() == [0, 1]
    sim.s.set_max_active(4)
    sim.reconcile()
    assert sim.running() == [0, 1, 2, 3]


def test_user_pause_frees_slot_and_resume_goes_to_back():
    sim = _Sim(DownloadScheduler(max_active=2))
    for k in "abc":
        sim.start(k)
        sim.reconcile()
    assert sim.running() == ["a", "b"]

    sim.s.set_user_paused("a", True)
    sim.reconcile()
    assert sim.running() == ["b", "c"]      # c naik ke slot kosong
    assert sim.paused["a"] is True

    sim.s.set_user_paused("a", False)       # lanjutkan: antre di belakang
    sim.reconcile()
    assert sim.running() == ["b", "c"]
    assert sim.s.queued_keys() == ["a"]
    sim.finish("b")
    sim.reconcile()
    assert sorted(sim.running()) == ["a", "c"]
    assert sim.s.queued_keys() == []


def test_retrying_entry_keeps_its_slot():
    sim = _Sim(DownloadScheduler(max_active=2))
    for k in "abc":
        sim.start(k)
        sim.reconcile()
    sim.s.set_phase("a", "retrying")        # a gagal, menunggu retry
    sim.reconcile()
    assert sim.running() == ["b"]           # 1 slot dipakai a
    sim.s.set_phase("a", "finished")        # menyerah
    sim.reconcile()
    assert sim.running() == ["b", "c"]


def test_retry_policy():
    assert should_retry("NetworkTimeout", 0, 3)
    assert should_retry("DownloadInterruptReason.NetworkDisconnected", 2, 3)
    assert not should_retry("NetworkTimeout", 3, 3)
    assert not should_retry("FileNoSpace", 0, 3)
    assert not should_retry("ServerForbidden", 0, 3)

    class _R:                               # mirip anggota enum PyQt6
        name = "ServerFailed"
    assert should_retry(_R(), 0, 3)

    assert [retry_delay(i) for i in (1, 2, 3)] == [2.0, 4.0, 8.0]
    assert retry_delay(10) == 30.0


def test_format_eta():
    assert format_eta(0, 100) == ""
    assert format_eta(100, 0) == ""
    assert format_eta(450, 10) == "45s left"
    assert format_eta(1_200, 6) == "3m 20s left"
    assert format_eta(3_900 * 10, 10) == "1h 05m left"
    assert format_eta(10**9, 1) == ">1d left"


def test_speed_meter_smooths_and_ignores_short_intervals():
    m = SpeedMeter(alpha=0.5, min_dt=0.4)
    assert m.update(0, 0.0) == 0.0
    assert m.update(500, 0.1) == 0.0        # terlalu cepat -> abaikan
    assert m.update(1000, 1.0) == 1000.0    # sampel pertama apa adanya
    assert m.update(1000, 2.0) == 500.0     # berhenti -> turun bertahap
    m.reset(5000, 3.0)
    assert m.speed == 0.0


def test_file_kind():
    assert file_kind("a.ZIP") == "archive"
    assert file_kind("x.tar.gz") == "archive"
    assert file_kind("movie.mkv") == "video"
    assert file_kind("setup.exe.") == "exec"
    assert file_kind("report.pdf") == "doc"
    assert file_kind("noext") == "other"
    assert file_kind("") == "other"
