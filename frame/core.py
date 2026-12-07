"""Paths, logging, i18n, search engines, URL safety, RAM detection."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

APP_NAME = "Frame"
DEFAULT_HOME = "frame://newtab"
SCHEME = b"frame"

# ── Logging ──────────────────────────────────────────────────────────
log = logging.getLogger("frame")
if not log.handlers:
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("[Frame] %(levelname)s: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)


def redact_url(url: str, max_len: int = 160) -> str:
    """URL aman untuk log: buang userinfo, query, dan fragment (sering
    berisi token unduhan / sesi). Query yang dibuang ditandai `?…`."""
    try:
        parts = urlparse((url or "").strip())
    except ValueError:
        return "<invalid-url>"
    if not parts.scheme:
        return (url or "")[:max_len]
    host = parts.hostname or ""
    if parts.port:
        host += f":{parts.port}"
    out = f"{parts.scheme}://{host}{parts.path}" if host else (
        f"{parts.scheme}:{parts.path[:40]}"
    )
    if parts.query:
        out += "?…"
    return out if len(out) <= max_len else out[:max_len - 1] + "…"


_FILE_HANDLER_TAG = "_frame_file_handler"


def log_dir() -> Path:
    return data_dir() / "logs"


def log_path() -> Path:
    return log_dir() / "frame.log"


def setup_file_logging(
    path: Path | None = None, max_bytes: int = 512 * 1024, backups: int = 2,
) -> Path | None:
    """Tulis log ke file (rotasi: frame.log, frame.log.1, ...). Aman
    dipanggil berulang. Mengembalikan path file, atau None bila gagal."""
    from logging.handlers import RotatingFileHandler
    target = Path(path) if path is not None else log_path()
    for h in log.handlers:
        if getattr(h, _FILE_HANDLER_TAG, False):
            return Path(h.baseFilename)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            target, maxBytes=max_bytes, backupCount=backups, encoding="utf-8",
        )
    except OSError as exc:
        log.warning("Tidak bisa membuat file log (%s): %s", target, exc)
        return None
    fh.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S",
    ))
    setattr(fh, _FILE_HANDLER_TAG, True)
    log.addHandler(fh)
    return target


def teardown_file_logging() -> None:
    for h in list(log.handlers):
        if getattr(h, _FILE_HANDLER_TAG, False):
            log.removeHandler(h)
            h.close()


# ── i18n ─────────────────────────────────────────────────────────────
_FALLBACK: dict[str, str] = {
    "app.name": "Frame",
    "tab.new": "New Tab",
    "private.title": "Frame — Incognito",
    "menu.settings": "Settings",
    "url.blocked": "Blocked URL: {url}",
    "nav.blocked": "Navigation blocked: {url}",
    "tab.limit.title": "Tab limit reached",
    "tab.limit.body": (
        "You already have {count} tabs (limit: {max}).\n\n"
        "Close some tabs, or change the limit in "
        "Settings → Performance & Resources."
    ),
    "low_end.title": "Low Power Mode Enabled",
    "low_end.body": (
        "Frame detected around <b>{ram:.1f} GB</b> of RAM.<br><br>"
        "<b>Low Power Mode</b> has been enabled automatically:<br>"
        "• Max tabs: 8<br>"
        "• Idle tabs sleep after 2 minutes<br>"
        "• WebGL & PDF viewer disabled<br>"
        "• Chromium renderer processes limited<br><br>"
        "You can change all of this in <b>Settings → "
        "Performance & Resources</b>."
    ),
}


class Translator:
    """Translator with fallback to the default language.

    No global mutable state — an instance can be recreated per test.
    """

    def __init__(self, fallback: dict[str, str]) -> None:
        self._strings: dict[str, str] = {}
        self._fallback: dict[str, str] = fallback

    def load(self, lang: str, locale_dir: Path) -> None:
        p = locale_dir / f"{lang}.json"
        if not p.exists():
            return
        try:
            self._strings = json.loads(p.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Failed to load locale %s: %s", p, exc)

    def tr(self, key: str, **kw) -> str:
        s = self._strings.get(key) or self._fallback.get(key) or key
        return s.format(**kw) if kw else s


translator = Translator(_FALLBACK)


def i18n_load(lang: str, locale_dir: Path) -> None:
    translator.load(lang, locale_dir)


# Compatible with old callers: `from .core import tr`
tr = translator.tr


# ── Paths ────────────────────────────────────────────────────────────
def _compute_data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        p = Path(base) / APP_NAME / APP_NAME
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / APP_NAME / APP_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        p = Path(base) / APP_NAME / APP_NAME
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("Cannot create data directory %s: %s", p, exc)
    return p


def data_dir() -> Path:
    return _compute_data_dir()


# ── RAM detection ────────────────────────────────────────────────────
def detect_total_ram_gb() -> float | None:
    try:
        import psutil
        return psutil.virtual_memory().total / (1024 ** 3)
    except ImportError:
        pass
    except (OSError, AttributeError) as exc:
        log.debug("psutil failed: %s", exc)

    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return stat.ullTotalPhys / (1024 ** 3)

        if sys.platform == "darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"])
            return int(out.strip()) / (1024 ** 3)

        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / (1024 ** 2)
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError) as exc:
        log.debug("RAM detection failed: %s", exc)
    return None


def _read_settings_raw() -> dict:
    """Read frame_data.json's `settings` block without instantiating Store."""
    path = _compute_data_dir() / "frame_data.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("frame_data.json corrupt/unreadable: %s", exc)
        return {}
    return raw.get("settings", {}) or {}


def pre_init_should_use_low_end() -> bool:
    settings = _read_settings_raw()
    if "low_end_mode" in settings:
        return bool(settings["low_end_mode"])
    if not settings.get("first_run_done"):
        ram = detect_total_ram_gb()
        return ram is not None and ram < 4.0
    return False


# ── Search engines ───────────────────────────────────────────────────
SEARCH_ENGINES = {
    "Google":     {"action": "https://www.google.com/search",   "param": "q"},
    "DuckDuckGo": {"action": "https://duckduckgo.com/",         "param": "q"},
    "Bing":       {"action": "https://www.bing.com/search",     "param": "q"},
    "Brave":      {"action": "https://search.brave.com/search", "param": "q"},
    "Ecosia":     {"action": "https://www.ecosia.org/search",   "param": "q"},
    "Yahoo":      {"action": "https://search.yahoo.com/search", "param": "p"},
}


# ── URL safety ───────────────────────────────────────────────────────
SAFE_SCHEMES = {"http", "https", "file", "frame", "about", "view-source"}


def is_safe_url(url: str) -> bool:
    """True if the URL scheme is on the allowlist.

    Prevents `javascript:`, `data:`, `vbscript:`, etc. from executing
    via the address bar, bookmarks, history, or page links.
    """
    if not url:
        return False
    try:
        scheme = urlparse(url).scheme.lower()
    except ValueError:
        return False
    return scheme in SAFE_SCHEMES


# ── Navigation policy ────────────────────────────────────────────────
# Skema yang dibuka lewat aplikasi OS (mail client, dialer, dll.).
OS_SCHEMES = frozenset({"mailto", "tel", "sms", "magnet", "bitcoin"})

# Skema tambahan yang hanya diizinkan di level halaman (bukan address
# bar): `blob:` dibatasi Chromium ke origin pembuatnya, `chrome-error`
# dipakai halaman error internal Chromium.
_PAGE_EXTRA_SCHEMES = frozenset({"blob", "chrome-error"})


def nav_decision(url: str, *, is_main_frame: bool, user_initiated: bool) -> str:
    """Putuskan nasib navigasi: "allow", "block", atau "os".

    - Sub-frame: selalu "allow" (dibatasi Chromium sendiri).
    - Main-frame dengan skema OS (mailto:, tel:, ...): "os" hanya kalau
      dipicu pengguna (klik/ketik); selain itu "block" supaya halaman
      tidak bisa membuka handler OS lewat redirect/script.
    - Main-frame lain: "allow" hanya kalau skema di allowlist.
    """
    if not is_main_frame:
        return "allow"
    try:
        scheme = urlparse(url.strip()).scheme.lower()
    except ValueError:
        return "block"
    if scheme in OS_SCHEMES:
        return "os" if user_initiated else "block"
    if is_safe_url(url) or scheme in _PAGE_EXTRA_SCHEMES:
        return "allow"
    return "block"


def ad_navigation_blocked(
    *, host_is_ad: bool, is_main_frame: bool, user_initiated: bool,
    is_popup_first_load: bool, spawned_popup_recently: bool = False,
) -> bool:
    """Blokir navigasi main-frame ke host iklan bila:
    - tidak dipicu pengguna (redirect/script otomatis), ATAU
    - ini muat pertama sebuah popup/tab baru yang dibuka halaman
      (pengguna tidak mungkin "sengaja" membuka jaringan iklan lewat
      popup; ini menangkap klik yang dibajak overlay iklan).
    - tab ini baru saja membuka popup (tab-under): satu klik dibajak untuk
      membuka konten di tab baru sambil mengalihkan tab asal ke iklan,
      jadi klik itu tidak lagi dianggap "dipicu pengguna".
    Ketik URL / klik link di tab biasa ke host iklan tetap diizinkan.
    """
    if not (is_main_frame and host_is_ad):
        return False
    return (
        is_popup_first_load or spawned_popup_recently or not user_initiated
    )


# Berapa lama setelah input asli (mouse/keyboard/sentuh) sebuah navigasi
# masih dianggap "dipicu pengguna".
GESTURE_WINDOW_S = 1.5


class GestureClock:
    """Mencatat waktu input pengguna ASLI terakhir pada sebuah view.

    Klik sintetis dari JavaScript (`link.click()`) tidak menghasilkan
    event mouse/keyboard di sisi Qt, sedangkan klik sungguhan ya. Jadi
    navigasi bertipe "klik link" hanya dipercaya kalau ada input asli
    dalam `window` detik terakhir.
    """

    def __init__(self) -> None:
        self._last: float | None = None
        # Input asli yang benar-benar terjadi di view INI (tidak termasuk
        # yang diwariskan dari tab asal lewat `inherit`).
        self._own: float | None = None

    def mark(self, now: float | None = None) -> None:
        self._last = self._own = time.monotonic() if now is None else now

    def own_recent(
        self, window: float = GESTURE_WINDOW_S, now: float | None = None
    ) -> bool:
        """Seperti `recent`, tapi hanya menghitung input di view ini sendiri.

        Dipakai untuk tab popup: klik yang membuka popup tidak boleh ikut
        "membenarkan" lompatan berikutnya di dalam popup itu.
        """
        if self._own is None:
            return False
        now = time.monotonic() if now is None else now
        return 0 <= now - self._own <= window

    def recent(
        self, window: float = GESTURE_WINDOW_S, now: float | None = None
    ) -> bool:
        if self._last is None:
            return False
        now = time.monotonic() if now is None else now
        return 0 <= now - self._last <= window

    def inherit(self, other: "GestureClock") -> None:
        """Ambil catatan dari clock lain (mis. tab baru dari klik di tab asal)."""
        if other._last is not None and (
            self._last is None or other._last > self._last
        ):
            self._last = other._last


# ── Download safety ──────────────────────────────────────────────────
_RISKY_EXTENSIONS = frozenset({
    ".exe", ".msi", ".msix", ".msixbundle", ".appx", ".bat", ".cmd", ".com",
    ".scr", ".pif", ".cpl", ".lnk", ".reg", ".ps1", ".psm1", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".wsh", ".hta", ".jar", ".dll", ".sys", ".gadget",
    ".sh", ".run", ".appimage", ".deb", ".rpm", ".dmg", ".pkg", ".app",
    ".command", ".apk",
})


def is_risky_download(filename: str) -> bool:
    """True kalau ekstensi file bisa dieksekusi langsung oleh OS.

    Spasi/titik di akhir nama dibuang dulu (Windows mengabaikannya, jadi
    `evil.exe.` atau `evil.exe ` tetap berbahaya).
    """
    name = (filename or "").strip().rstrip(". ").lower()
    dot = name.rfind(".")
    return dot != -1 and name[dot:] in _RISKY_EXTENSIONS


# ── CLI arguments ────────────────────────────────────────────────────
_LOCAL_VIEWABLE = frozenset({
    ".html", ".htm", ".xhtml", ".shtml", ".mht", ".mhtml", ".pdf", ".svg",
    ".xml", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".webp",
})


def normalize_cli_url(arg: str) -> str:
    """Ubah argumen CLI berupa path file lokal menjadi URL `file://`.

    Dipanggil di proses PENGIRIM (cwd-nya yang benar untuk path relatif).
    Argumen lain dikembalikan apa adanya.
    """
    try:
        p = Path(arg)
        if p.suffix.lower() in _LOCAL_VIEWABLE and p.is_file():
            return p.resolve().as_uri()
    except (OSError, ValueError):
        pass
    return arg


# ── Helpers ──────────────────────────────────────────────────────────
def human_size(n: int) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_speed(bps: float) -> str:
    if bps <= 0:
        return "—"
    return human_size(int(bps)) + "/s"


def fmt_time(ts: float) -> str:
    return time.strftime("%d %b %Y · %H:%M", time.localtime(ts))

# ── Chromium flags ───────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════
#  Chromium flags — tiered
# ══════════════════════════════════════════════════════════════════════
# Base flags — always on. Currently just GPU shader disk cache.
# `ParallelDownloading`: satu file besar dipecah ke beberapa koneksi Range
# bila server mendukung. Di Chromium baru ini sudah aktif default; flag
# eksplisit hanya jaga-jaga. CATATAN: Chromium hanya membaca SATU
# `--enable-features`; kalau menambah feature lain, gabung di flag ini
# (pisahkan dengan koma), jangan menambah `--enable-features` kedua.
_BASE_FLAGS = [
    "--disable-gpu-shader-disk-cache",
    "--enable-features=ParallelDownloading",
]

# WebRTC leak protection — stop WebRTC from leaking local IPs.
_WEBRTC_FLAG = (
    "--force-webrtc-ip-handling-policy=default_public_interface_only"
)

# Safe process flags — reduce Chromium's per-tab process overhead.
# NO visible feature loss. Real trade-off: a crash in one renderer
# takes down all tabs sharing that process (weaker isolation).
# Default ON; users can disable via `aggressive_process_mode` in Settings.
_SAFE_PROCESS_FLAGS = [
    "--renderer-process-limit=2",
    "--process-per-site",
    "--disk-cache-size=52428800",       # 50 MB
    "--media-cache-size=10485760",      # 10 MB
]

# V8 heap cap per renderer — keeps JS-heavy tabs (YouTube, Figma, Sheets)
# from eating all RAM.
_V8_HEAP_FLAGS = [
    "--js-flags=--max-old-space-size=256",
]

# Low-end mode — feature trade-offs (WebGL, PDF viewer, etc. disabled).
# Only active when the user enables Low Power Mode or RAM < 4 GB.
_LOW_END_EXTRA_FLAGS = [
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-domain-reliability",
    "--disable-sync",
    "--disable-extensions",
    "--disable-client-side-phishing-detection",
    "--disable-breakpad",
    "--disable-dev-shm-usage",
    "--enable-low-end-device-mode",
]

def build_chromium_flags(
    *,
    low_end: bool,
    webrtc_protection: bool = True,
    aggressive_process: bool = True,
    disable_gpu: bool = False,
) -> str:
    """Build QTWEBENGINE_CHROMIUM_FLAGS in tiers.

    Tiers:
      1. Base flags — always
      2. WebRTC protection — default on
      3. Safe process flags + V8 heap cap — default on, opt-out possible
      4. Low-end feature trade-offs — only when `low_end=True`
    """
    flags = list(_BASE_FLAGS)
    if webrtc_protection:
        flags.append(_WEBRTC_FLAG)
    if aggressive_process:
        flags.extend(_SAFE_PROCESS_FLAGS)
        flags.extend(_V8_HEAP_FLAGS)
    if disable_gpu:
        flags.append("--disable-gpu")      # driver/Qt bermasalah: render lewat CPU
    if low_end:
        flags.extend(_LOW_END_EXTRA_FLAGS)
    return " ".join(flags)