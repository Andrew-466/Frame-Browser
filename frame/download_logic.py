"""Logika murni (tanpa Qt) untuk unduhan: antrean, retry, ETA, jenis file.

Dipisah dari `downloads.py` supaya bisa diuji tanpa QApplication.
"""
from __future__ import annotations

from dataclasses import dataclass

# ── Jenis file (untuk ikon) ──────────────────────────────────────────
_KINDS: dict[str, frozenset[str]] = {
    "archive": frozenset({
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz", ".iso",
        ".zst",
    }),
    "image": frozenset({
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico",
        ".tif", ".tiff", ".heic", ".avif",
    }),
    "video": frozenset({
        ".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v",
    }),
    "audio": frozenset({
        ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".wma",
    }),
    "doc": frozenset({
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt",
        ".rtf", ".odt", ".ods", ".csv", ".epub", ".md",
    }),
    "exec": frozenset({
        ".exe", ".msi", ".msix", ".appx", ".apk", ".dmg", ".pkg", ".deb",
        ".rpm", ".appimage", ".bat", ".cmd", ".sh", ".jar", ".ps1",
    }),
}
_EXT_TO_KIND = {ext: kind for kind, exts in _KINDS.items() for ext in exts}


def file_kind(filename: str) -> str:
    """'archive' | 'image' | 'video' | 'audio' | 'doc' | 'exec' | 'other'."""
    name = (filename or "").strip().rstrip(". ").lower()
    dot = name.rfind(".")
    if dot == -1:
        return "other"
    return _EXT_TO_KIND.get(name[dot:], "other")


# ── Format teks ──────────────────────────────────────────────────────
def format_eta(remaining_bytes: int, speed_bps: float) -> str:
    """'45s left', '3m 20s left', '1h 05m left'. Kosong kalau tak diketahui."""
    if remaining_bytes <= 0 or speed_bps <= 0:
        return ""
    secs = int(remaining_bytes / speed_bps)
    if secs < 1:
        secs = 1
    if secs < 60:
        return f"{secs}s left"
    if secs < 3600:
        return f"{secs // 60}m {secs % 60:02d}s left"
    if secs < 86400:
        return f"{secs // 3600}h {(secs % 3600) // 60:02d}m left"
    return ">1d left"


class SpeedMeter:
    """Kecepatan dihaluskan (EMA) dari sampel (byte, waktu)."""

    def __init__(self, alpha: float = 0.35, min_dt: float = 0.4) -> None:
        self.alpha = alpha
        self.min_dt = min_dt
        self.speed = 0.0
        self._bytes: int | None = None
        self._t = 0.0

    def reset(self, received: int, now: float) -> None:
        self.speed = 0.0
        self._bytes = received
        self._t = now

    def update(self, received: int, now: float) -> float:
        if self._bytes is None:
            self.reset(received, now)
            return 0.0
        dt = now - self._t
        if dt < self.min_dt:
            return self.speed
        inst = max(0.0, (received - self._bytes) / dt)
        if self.speed <= 0:
            self.speed = inst
        else:
            self.speed = self.speed * (1 - self.alpha) + inst * self.alpha
        self._bytes = received
        self._t = now
        return self.speed


# ── Retry ────────────────────────────────────────────────────────────
# Nama anggota QWebEngineDownloadRequest.DownloadInterruptReason yang
# layak dicoba ulang (gangguan jaringan/sementara). Sisanya (disk penuh,
# 403, sertifikat, dll.) tidak akan sembuh dengan mengulang.
RETRYABLE_REASONS = frozenset({
    "NetworkFailed", "NetworkTimeout", "NetworkDisconnected",
    "NetworkServerDown", "ServerFailed", "ServerUnreachable",
    "FileTransientError",
})


def should_retry(reason: object, attempts_made: int, max_attempts: int) -> bool:
    name = str(getattr(reason, "name", reason)).rsplit(".", 1)[-1]
    return name in RETRYABLE_REASONS and attempts_made < max_attempts


def retry_delay(attempt: int) -> float:
    """Detik tunggu sebelum percobaan ke-`attempt` (1, 2, 3, ...)."""
    return float(min(30, 2 ** max(1, attempt)))


# ── Antrean ──────────────────────────────────────────────────────────
@dataclass
class _Entry:
    order: int
    user_paused: bool = False
    # normal   : ikut antrean biasa
    # retrying : sedang menunggu/menjalankan percobaan ulang (memakai slot)
    # finished : selesai / dibatalkan / gagal permanen (tidak diatur)
    phase: str = "normal"


class DownloadScheduler:
    """Batasi jumlah unduhan aktif; sisanya di-pause (antre) berurutan.

    Tidak menyentuh Qt. Pemanggil memberi tahu status `isPaused()` tiap
    unduhan lewat `plan()`, lalu menjalankan aksi yang dikembalikan.
    `plan()` idempoten, jadi aman dipanggil berulang (mis. tiap detik)
    sebagai "reconcile loop": kalau `pause()` pertama gagal karena
    unduhan belum benar-benar mulai, panggilan berikutnya mengulanginya.
    """

    def __init__(self, max_active: int = 3) -> None:
        self.max_active = max(1, int(max_active))
        self._entries: dict[object, _Entry] = {}
        self._counter = 0

    # -- pengelolaan entri
    def add(self, key: object) -> None:
        self._counter += 1
        self._entries[key] = _Entry(order=self._counter)

    def remove(self, key: object) -> None:
        self._entries.pop(key, None)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def keys(self) -> list[object]:
        return list(self._entries)

    def set_max_active(self, n: int) -> None:
        self.max_active = max(1, int(n))

    def phase(self, key: object) -> str:
        e = self._entries.get(key)
        return e.phase if e else "finished"

    def set_phase(self, key: object, phase: str) -> None:
        e = self._entries.get(key)
        if e is not None:
            e.phase = phase

    def is_user_paused(self, key: object) -> bool:
        e = self._entries.get(key)
        return bool(e and e.user_paused)

    def set_user_paused(self, key: object, paused: bool) -> None:
        e = self._entries.get(key)
        if e is None:
            return
        if e.user_paused and not paused:
            # Dilanjutkan manual -> antre di belakang, bukan menyerobot.
            self._counter += 1
            e.order = self._counter
        e.user_paused = paused

    # -- perencanaan
    def _allowed(self) -> tuple[list[object], set[object]]:
        retrying = sum(
            1 for e in self._entries.values() if e.phase == "retrying"
        )
        free = max(0, self.max_active - retrying)
        candidates = sorted(
            (k for k, e in self._entries.items()
             if e.phase == "normal" and not e.user_paused),
            key=lambda k: self._entries[k].order,
        )
        return candidates, set(candidates[:free])

    def queued_keys(self) -> list[object]:
        candidates, allowed = self._allowed()
        return [k for k in candidates if k not in allowed]

    def plan(self, paused_now: dict[object, bool]) -> tuple[list, list]:
        """Kembalikan (harus_di_pause, harus_dilanjutkan)."""
        candidates, allowed = self._allowed()
        to_resume = [
            k for k in candidates
            if k in allowed and paused_now.get(k, False)
        ]
        to_pause = [
            k for k in candidates
            if k not in allowed and not paused_now.get(k, False)
        ]
        to_pause += [
            k for k, e in self._entries.items()
            if e.phase == "normal" and e.user_paused
            and not paused_now.get(k, False)
        ]
        return to_pause, to_resume
