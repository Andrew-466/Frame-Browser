from __future__ import annotations

from frame import memlog
from frame.memlog import MB, ProcInfo, Snapshot


def _snap():
    return Snapshot(procs=[
        ProcInfo(1, "browser", 100 * MB),
        ProcInfo(2, "renderer", 80 * MB),
        ProcInfo(3, "renderer", 60 * MB),
        ProcInfo(4, "gpu", 40 * MB),
    ], metric="uss")


def test_classify_cmdline():
    c = memlog.classify_cmdline
    assert c(["x", "--type=renderer"]) == "renderer"
    assert c(["x", "--type=gpu-process"]) == "gpu"
    assert c(["x", "--type=utility", "--utility-sub-type=network.mojom.NetworkService"]) == "network"
    assert c(["x", "--type=utility"]) == "utility"
    assert c(["x"]) == "browser-helper"


def test_snapshot_aggregates():
    s = _snap()
    assert s.total == 280 * MB
    assert s.by_kind()["renderer"] == (2, 140 * MB)
    assert s.mem_of(3) == 60 * MB
    assert s.mem_of(999) is None and s.mem_of(None) is None


def test_format_snapshot_line():
    line = memlog.format_snapshot(_snap(), {"google.com": 2, "x.id": None})
    assert "total=280MB" in line and "renderer=2x/140MB" in line
    assert "google.com:80MB" in line and "x.id:?]" in line


def test_format_delta():
    a = _snap()
    b = Snapshot(procs=[ProcInfo(1, "browser", 100 * MB),
                        ProcInfo(2, "renderer", 30 * MB)], metric="uss")
    line = memlog.format_delta("tab1", a, b, 80 * MB, 30 * MB, 5)
    assert "280MB -> 130MB (-150MB)" in line
    assert "renderer-tab 80MB -> 30MB" in line
    assert "renderer-proc 2 -> 1" in line


def test_take_snapshot_current_process():
    if not memlog.available():
        return
    s = memlog.take_snapshot()
    assert s is not None and s.procs[0].kind == "browser"
    assert s.total > 0
