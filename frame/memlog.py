"""Pencatatan memori riil ke frame.log (tanpa dependensi Qt).

Mengukur proses Python utama + seluruh proses anak QtWebEngineProcess
(renderer / gpu / utility / network), lalu memetakan renderer ke tab
bila PID renderer tab diketahui.

Metrik: `uss` (memori unik proses) bila bisa dibaca, jika tidak `rss`.
Pada Windows, RSS = working set yang ikut menghitung halaman bersama,
sehingga USS lebih jujur untuk membandingkan sebelum/sesudah suspend.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # psutil opsional: tanpa itu pencatatan dimatikan dengan sopan.
    import psutil
except ImportError:  # pragma: no cover - tergantung lingkungan
    psutil = None  # type: ignore[assignment]

MB = 1024 * 1024


@dataclass
class ProcInfo:
    pid: int
    kind: str          # "browser" | "renderer" | "gpu" | "utility" | ...
    mem: int           # byte (USS bila ada, jika tidak RSS)


@dataclass
class Snapshot:
    procs: list[ProcInfo] = field(default_factory=list)
    metric: str = "rss"

    @property
    def total(self) -> int:
        return sum(p.mem for p in self.procs)

    def by_kind(self) -> dict[str, tuple[int, int]]:
        """kind -> (jumlah proses, total byte)."""
        out: dict[str, tuple[int, int]] = {}
        for p in self.procs:
            n, b = out.get(p.kind, (0, 0))
            out[p.kind] = (n + 1, b + p.mem)
        return out

    def mem_of(self, pid: int | None) -> int | None:
        if pid is None:
            return None
        for p in self.procs:
            if p.pid == pid:
                return p.mem
        return None


def available() -> bool:
    return psutil is not None


def classify_cmdline(cmdline: list[str]) -> str:
    """Jenis proses Chromium dari argumen `--type=...`."""
    for arg in cmdline:
        if arg.startswith("--type="):
            kind = arg.split("=", 1)[1].strip().lower()
            if kind == "gpu-process":
                return "gpu"
            if kind == "utility":
                for a in cmdline:
                    if a.startswith("--utility-sub-type="):
                        sub = a.split("=", 1)[1]
                        if "network" in sub.lower():
                            return "network"
                return "utility"
            return kind or "other"
    return "browser-helper"


def _mem_bytes(proc) -> tuple[int, str]:
    try:
        return int(proc.memory_full_info().uss), "uss"
    except Exception:  # AccessDenied, AttributeError, dll.
        pass
    try:
        return int(proc.memory_info().rss), "rss"
    except Exception:
        return 0, "rss"


def take_snapshot(root_pid: int | None = None) -> Snapshot | None:
    """Ukur proses root + anak-anaknya. None bila psutil tidak ada."""
    if psutil is None:
        return None
    root_pid = root_pid or os.getpid()
    try:
        root = psutil.Process(root_pid)
        children = root.children(recursive=True)
    except Exception:
        return None

    snap = Snapshot()
    metrics: set[str] = set()
    mem, m = _mem_bytes(root)
    metrics.add(m)
    snap.procs.append(ProcInfo(root.pid, "browser", mem))
    for ch in children:
        try:
            name = (ch.name() or "").lower()
            if "qtwebengineprocess" not in name and "chrom" not in name:
                continue
            kind = classify_cmdline(ch.cmdline())
            mem, m = _mem_bytes(ch)
        except Exception:
            continue  # proses keburu mati
        metrics.add(m)
        snap.procs.append(ProcInfo(ch.pid, kind, mem))
    # Bila metrik campur, laporkan yang paling konservatif.
    snap.metric = "uss" if metrics == {"uss"} else "rss"
    return snap


def mb(n: int | None) -> str:
    return "?" if n is None else f"{n / MB:.0f}MB"


def format_snapshot(
    snap: Snapshot,
    tab_pids: dict[str, int | None] | None = None,
) -> str:
    """Satu baris ringkas untuk frame.log."""
    kinds = snap.by_kind()
    parts = [f"total={mb(snap.total)}", f"metric={snap.metric}"]
    for kind in sorted(kinds):
        n, b = kinds[kind]
        parts.append(f"{kind}={n}x/{mb(b)}")
    if tab_pids:
        tabs = ", ".join(
            f"{label}:{mb(snap.mem_of(pid))}" for label, pid in tab_pids.items()
        )
        parts.append(f"tabs=[{tabs}]")
    return " ".join(parts)


def format_delta(label: str, before: Snapshot, after: Snapshot,
                 tab_before: int | None, tab_after: int | None,
                 elapsed_s: float) -> str:
    """Baris perbandingan sebelum/sesudah suspend satu tab."""
    d_total = after.total - before.total
    sign = "+" if d_total >= 0 else "-"
    line = (
        f"suspend-check {label} t+{elapsed_s:.0f}s: "
        f"total {mb(before.total)} -> {mb(after.total)} "
        f"({sign}{abs(d_total) / MB:.0f}MB)"
    )
    if tab_before is not None or tab_after is not None:
        line += f"; renderer-tab {mb(tab_before)} -> {mb(tab_after)}"
    rb = before.by_kind().get("renderer", (0, 0))[0]
    ra = after.by_kind().get("renderer", (0, 0))[0]
    line += f"; renderer-proc {rb} -> {ra}"
    return line
