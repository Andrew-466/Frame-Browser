"""AdBlocker — host-based + EasyList format parser + cosmetic filter.

Tiga lapis filtering:

  1. **Bundled host list** (frame/data/adblock_hosts.txt) — ringkas, offline
  2. **EasyList** (user data dir / easylist.txt) — opsional, download
     dari internet. Format ABP (Adblock Plus).
  3. **Cosmetic filter** — inject CSS `display:none` untuk elemen
     yang match rule `##selector` di EasyList + built-in generic.

Network blocking menjangkau:
  - Script / image / XHR dari host blacklist
  - **Sub-frame (iframe) dari host blacklist** — fix 2024: sebelumnya
    di-skip, sehingga iklan iframe (AdSense, DoubleClick) tetap load
  - Main-frame navigation SELALU diizinkan (user pilih untuk ke sana)

EasyList format yang didukung:
  - `||example.com^`                   → block host
  - `||example.com^$third-party`       → block jika third-party
  - `@@||example.com^`                 → whitelist network (block exception)
  - `##.ad-banner`                     → hide global
  - `example.com##.promoted`           → hide domain-specific
  - `a.com,b.com##.sponsor`            → multi-domain

EasyList format yang di-skip (dengan counter di stats()):
  - Multiple options (`$script,image`) — `skipped_multi_options`
  - Unknown options (`$domain=`, `$popup`) — `skipped_unknown_options`
  - Regex (`/pattern/`)                 — `skipped_regex`
  - `#@#` cosmetic exception            — `skipped_cosmetic_exceptions`
  - `##+js(...)` script injection       — `skipped_cosmetic_scriptlets`
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtWebEngineCore import (
    QWebEngineScript,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)

from .core import log


# Maksimum ukuran download — proteksi kalau URL yang dimasukkan user
# bukan file EasyList valid.
_MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

# Auto-update interval
_AUTO_UPDATE_INTERVAL_MS = 6 * 60 * 60 * 1000   # 6 jam
_AUTO_UPDATE_INITIAL_DELAY_MS = 30_000          # 30 detik setelah start
_AUTO_UPDATE_MAX_AGE_DAYS = 7                   # trigger download kalau lebih tua


# ══════════════════════════════════════════════════════════════════════
#  Generic cosmetic selectors (fix #2: false-positive safe)
# ══════════════════════════════════════════════════════════════════════
# Catatan: HINDARI selector substring lebar seperti `[class*="ad-container"]`
# karena match "thread-container" (thre + ad + -container). Gunakan
# prefix-based (`^=`) atau word-boundary (`=" ad-"]`) untuk keamanan.
_GENERIC_COSMETIC_SELECTORS = (
    # ── Google Ad Manager (GPT) ────────────────────────────────
    '[id^="div-gpt-ad"]',
    '[id^="google_ads"]',
    '[id*="google_ads_iframe"]',
    '[id*="aswift_"]',

    # ── Ad classes (fix #2: aman dari false-positive) ──────────
    # Prefix-based (starts-with)
    '[class^="ad-"]',
    '[class*=" ad-"]',
    '[class^="ads-"]',
    '[class*=" ads-"]',
    '[id^="ad-"]',
    '[id*=" ad-"]',
    '[id^="ads-"]',
    '[id*=" ads-"]',
    # Specific patterns (tidak ambigu)
    '[class*="advertisement"]',
    '[class*="adsbygoogle"]',
    '[class*="google-ad"]',
    '[class*="sponsored-content"]',
    '[id*="adsense"]',
    '[id*="advert"]',

    # ── Iframe ads ─────────────────────────────────────────────
    'iframe[src*="googlesyndication.com"]',
    'iframe[src*="doubleclick.net"]',
    'iframe[src*="googleadservices.com"]',
    'iframe[id*="google_ads_iframe"]',
    'iframe[id*="aswift_"]',

    # ── Site-specific: Kompas.com ──────────────────────────────
    '.kcm__top',
    '.kcm__big',
    '.kcm__horizontal',
    '.kcm__superbig',
    '.kcm__stick',
    '.kcm__sticky',
    '.kcm__track',
    '.kcm__fluid',
    '.kcm__billboard',
    '.kcm__label',
    '.gate-kgplus',

    # ── Site-specific: Detik.com ───────────────────────────────
    '.detail__billboard',
    '.staticdetail__billboard',
    '.ads-middle',

    # ── Site-specific: Tribunnews.com ──────────────────────────
    '.tribun-ads',
    '.widget-ads',
    '[class*="tribunads"]',

    # ── Site-specific: BBC (stable data-* attributes) ──────────
    '[data-component="ad-slot"]',
    '[data-component="ad"]',
    '[data-component*="advert"]',
    '[data-testid="ad-unit"]',

    # ── Universal data-attribute patterns ──────────────────────
    '[data-ad-slot]',
    '[data-ad-unit]',
    '[data-advertisement]',
    '[data-ad]',
    '[data-ads]',
    '[data-google-query-id]',
    '[data-ad-client]',
    '[data-ad-slot-id]',

    # ── Ad labels (biasanya elemen kecil dengan text "Advertisement") ──
    '[class*="ad-label"]',
    '[class*="ads-label"]',
    '[class*="ad-placeholder"]',
    '[class*="advertisement-label"]',

    # ── Anti-adblock warnings generik ──────────────────────────
    '[class*="adblock-warning"]',
    '[class*="adblock-notice"]',
    '[class*="adblock-detected"]',
    '[id*="adblock-warning"]',
    '[class*="anti-adblock"]',
)


# ══════════════════════════════════════════════════════════════════════
#  Host validation (fix #6)
# ══════════════════════════════════════════════════════════════════════
# Regex sederhana untuk validasi format domain. Tidak seketat RFC 1035
# (yang mengizinkan trailing dot, unicode, dsb), tapi cukup untuk
# menolak "catatan.txt", "e.g.", "file.py" yang sering typo di filter.
_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)"
    r"([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,}$"
)

# TLD yang jelas bukan domain internet — tolak kalau muncul sebagai
# TLD di filter user (kemungkinan typo filename).
_FILE_TLD_BLACKLIST = frozenset({
    "txt", "json", "md", "markdown", "py", "pyc", "js", "ts", "html",
    "htm", "css", "scss", "less", "png", "jpg", "jpeg", "gif", "svg",
    "webp", "ico", "bmp", "tiff", "log", "csv", "tsv", "xml", "yaml",
    "yml", "toml", "ini", "cfg", "conf", "exe", "dll", "so", "dylib",
    "bin", "zip", "tar", "gz", "bz2", "xz", "rar", "7z", "pdf", "doc",
    "docx", "xls", "xlsx", "ppt", "pptx", "mp3", "mp4", "wav", "avi",
    "mkv", "mov", "bak", "tmp", "swp", "orig", "rej",
})


def _is_valid_domain(host: str) -> bool:
    """Validasi format host — return True kalau layak diblokir."""
    if not host or len(host) > 253 or len(host) < 4:
        return False
    if not _DOMAIN_RE.match(host):
        return False
    tld = host.rsplit(".", 1)[-1]
    if tld in _FILE_TLD_BLACKLIST:
        return False
    return True


def _builtin_hosts_path() -> Path:
    return Path(__file__).parent / "data" / "adblock_hosts.txt"


def _easylist_path(data_dir: Path) -> Path:
    return data_dir / "easylist.txt"


# ══════════════════════════════════════════════════════════════════════
#  AdBlocker
# ══════════════════════════════════════════════════════════════════════
class AdBlocker(QWebEngineUrlRequestInterceptor):
    """Block request dari host blacklist + hide elemen iklan via CSS."""

    def __init__(self, data_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self.enabled: bool = True
        self.blocked_count: int = 0
        self._data_dir = data_dir

        # Network rules
        self._hosts: set[str] = set()
        self._hosts_third_party: set[str] = set()
        # Host dari aturan `$popup` (EasyList): dipakai khusus untuk
        # menahan popup/redirect main-frame, bukan memblokir sub-resource.
        self._hosts_popup: set[str] = set()
        self._whitelist: set[str] = set()

        # Cosmetic rules: domain -> set(selectors). "" = global.
        self._cosmetic: dict[str, set[str]] = {}
        self._cosmetic_enabled: bool = True

        # Skip counters (fix #4)
        self._skipped_multi_options: int = 0
        self._skipped_unknown_options: int = 0
        self._skipped_regex: int = 0
        self._skipped_cosmetic_exceptions: int = 0
        self._skipped_cosmetic_scriptlets: int = 0
        self._skipped_cosmetic_procedural: int = 0
        self._skipped_invalid_hosts: int = 0

        self._load_builtin()
        self._load_external(data_dir / "filters.txt")
        self._load_easylist()
        self._load_generic_cosmetic()

    # ── Loading ────────────────────────────────────────────────────
    def _load_builtin(self) -> None:
        p = _builtin_hosts_path()
        if not p.exists():
            log.warning("Built-in host list not found: %s", p)
            return
        try:
            text = p.read_text("utf-8")
        except OSError as exc:
            log.warning("Failed to read %s: %s", p, exc)
            return

        added = 0
        for raw in text.splitlines():
            line = raw.strip().lower()
            if not line or line.startswith("#"):
                continue
            self._hosts.add(line)
            added += 1
        log.debug("AdBlock: %d built-in hosts loaded", added)

    def _load_external(self, path: Path) -> None:
        """User filter file — host per baris atau format ABP minimal."""
        if not path.exists():
            return
        try:
            text = path.read_text("utf-8", errors="ignore")
        except OSError as exc:
            log.warning("Failed to read %s: %s", path, exc)
            return

        added = 0
        invalid = 0
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", "!", "[")):
                continue
            # ABP network rule
            if line.startswith("@@||") or line.startswith("||"):
                if self._parse_abp_rule(line):
                    added += 1
                continue
            # Cosmetic rule
            if "##" in line or "#@#" in line:
                if self._parse_cosmetic_rule(line):
                    added += 1
                continue
            # Fallback: plain host
            host = line.lower()
            if _is_valid_domain(host):
                self._hosts.add(host)
                added += 1
            else:
                invalid += 1
                log.debug("AdBlock: invalid host in %s: %r", path.name, line)
        if added:
            log.debug("AdBlock: %d rules from %s", added, path.name)
        if invalid:
            log.info(
                "AdBlock: %d invalid entries skipped in %s",
                invalid, path.name,
            )

    def _load_easylist(self) -> None:
        """Load EasyList file jika ada di user data dir."""
        p = _easylist_path(self._data_dir)
        if not p.exists():
            return
        try:
            text = p.read_text("utf-8", errors="ignore")
        except OSError as exc:
            log.warning("Failed to read EasyList: %s", exc)
            return

        net_added = 0
        cosmetic_added = 0
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith(("!", "[", "#")):
                continue
            if "##" in line or "#@#" in line:
                if self._parse_cosmetic_rule(line):
                    cosmetic_added += 1
                continue
            if self._parse_abp_rule(line):
                net_added += 1

        log.info(
            "EasyList loaded — network: %d (block=%d, 3rd=%d, allow=%d), "
            "cosmetic: %d rules across %d domains",
            net_added, len(self._hosts), len(self._hosts_third_party),
            len(self._whitelist), cosmetic_added, len(self._cosmetic),
        )
        if any((
            self._skipped_multi_options,
            self._skipped_unknown_options,
            self._skipped_regex,
            self._skipped_cosmetic_exceptions,
            self._skipped_cosmetic_scriptlets,
            self._skipped_cosmetic_procedural,
        )):
            log.info(
                "EasyList skipped — multi-opts:%d, unknown-opts:%d, "
                "regex:%d, cosmetic-#@#:%d, scriptlets:%d, procedural:%d",
                self._skipped_multi_options,
                self._skipped_unknown_options,
                self._skipped_regex,
                self._skipped_cosmetic_exceptions,
                self._skipped_cosmetic_scriptlets,
                self._skipped_cosmetic_procedural,
            )

    # ── Parser: network rules (ABP format) ─────────────────────────
    def _parse_abp_rule(self, line: str) -> bool:
        """Parse satu baris ABP network rule. Return True kalau valid."""
        line = line.strip()
        if not line or line.startswith(("!", "[", "#")):
            return False

        popup_rule = False
        if "$" in line:
            pattern, _, options = line.partition("$")
            options = options.lower().strip()
            opts = {o.strip() for o in options.split(",") if o.strip()}
            if "popup" in opts and opts <= {"popup", "third-party", "3p"}:
                popup_rule = True
            elif "," in options:
                self._skipped_multi_options += 1
                return False
            elif options not in ("third-party", "3p"):
                self._skipped_unknown_options += 1
                return False
            third_party_only = not popup_rule
        else:
            pattern = line
            third_party_only = False

        exception = False
        if pattern.startswith("@@"):
            exception = True
            pattern = pattern[2:]

        if not pattern.startswith("||"):
            return False
        pattern = pattern[2:]

        if pattern.endswith("^"):
            pattern = pattern[:-1]

        # Skip regex / wildcard / path-based
        if any(c in pattern for c in ("*", "/", "?", ":", "|")):
            if pattern.startswith("/") and pattern.endswith("/"):
                self._skipped_regex += 1
            return False

        if not _is_valid_domain(pattern):
            return False

        host = pattern.lower()

        if exception:
            if not popup_rule:
                self._whitelist.add(host)
        elif popup_rule:
            self._hosts_popup.add(host)
        elif third_party_only:
            self._hosts_third_party.add(host)
        else:
            self._hosts.add(host)
        return True

    # ── Parser: cosmetic rules ─────────────────────────────────────
    def _parse_cosmetic_rule(self, line: str) -> bool:
        """Parse rule EasyList cosmetic format."""
        if "#@#" in line:
            self._skipped_cosmetic_exceptions += 1
            return False

        idx = line.find("##")
        if idx < 0:
            return False

        domains_part = line[:idx].strip()
        selector = line[idx + 2:].strip()

        if not selector:
            return False

        if selector.startswith("+js("):
            self._skipped_cosmetic_scriptlets += 1
            return False

        procedural = (
            ":has(", ":has-text(", ":matches-css(", ":matches-attr(",
            ":min-text-length(", ":watch-attr(", ":xpath(", ":remove(",
            ":style(", ":upward(", ":others(", ":if(", ":if-not(",
            ":contains(", ":-abp-",
        )
        if any(m in selector for m in procedural):
            self._skipped_cosmetic_procedural += 1
            return False

        if len(selector) < 2:
            return False

        if not domains_part:
            self._cosmetic.setdefault("", set()).add(selector)
            return True

        added = False
        for d in domains_part.split(","):
            d = d.strip().lower()
            if not d or d.startswith("~"):
                continue
            if d.startswith("www."):
                d = d[4:]
            self._cosmetic.setdefault(d, set()).add(selector)
            added = True
        return added

    def _load_generic_cosmetic(self) -> None:
        """Inject generic ad-slot selectors ke domain global (`""`)."""
        for sel in _GENERIC_COSMETIC_SELECTORS:
            self._cosmetic.setdefault("", set()).add(sel)
        log.debug(
            "AdBlock: %d generic cosmetic selectors added",
            len(_GENERIC_COSMETIC_SELECTORS),
        )

    # ── Matching ───────────────────────────────────────────────────
    def _matches_any(self, host: str, patterns: set[str]) -> bool:
        """Return True kalau host == pattern atau subdomain-nya."""
        if not host:
            return False
        parts = host.split(".")
        for i in range(len(parts) - 1):
            if ".".join(parts[i:]) in patterns:
                return True
        return host in patterns

    def is_ad_host(self, host: str) -> bool:
        """True kalau `host` ada di daftar iklan (untuk menahan redirect /
        popup main-frame). Tidak memengaruhi `interceptRequest`."""
        if not getattr(self, "enabled", True) or not host:
            return False
        host = host.lower()
        if self._is_whitelisted(host):
            return False
        for name in ("_hosts", "_hosts_popup", "_hosts_third_party"):
            pats = getattr(self, name, None)
            if pats and self._matches_any(host, pats):
                return True
        return False

    def _is_whitelisted(self, host: str) -> bool:
        wl = getattr(self, "_whitelist", None)
        if not wl:
            return False
        return self._matches_any(host, wl)

    # ── Interception (fix #1: iframe sekarang diblokir) ────────────
    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        """Block request dari host blacklist.

        Perubahan penting (2024-09):
          - **Sub-frame (iframe) tidak lagi di-skip.** Sebelumnya semua
            iframe lolos (network request tetap jalan), padahal mayoritas
            iklan display modern disajikan sebagai iframe. Sekarang iframe
            dari host blacklist diblokir.
          - **Main-frame tetap diizinkan** — user yang sengaja navigasi
            ke domain iklan (klik link, ketik URL) tetap bisa masuk.
            Network block untuk main-frame akan sangat mengganggu UX
            dan bukan tujuan adblock (block resource embedded, bukan
            navigation user).
        """
        if not self.enabled:
            return

        rtype = info.resourceType()

        # Main-frame navigation selalu diizinkan (user intent)
        if rtype == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame:
            return

        url = info.requestUrl()
        host = url.host().lower()
        if not host:
            return

        # Whitelist — selalu allow
        if self._is_whitelisted(host):
            return

        # Third-party check
        first_party = info.firstPartyUrl().host().lower()
        is_third_party = bool(first_party) and not (
            host == first_party or host.endswith("." + first_party)
        )

        # Third-party only rules
        if (is_third_party and self._hosts_third_party
                and self._matches_any(host, self._hosts_third_party)):
            info.block(True)
            self.blocked_count += 1
            return

        # Plain block rules (berlaku untuk semua resource termasuk iframe)
        if self._hosts and self._matches_any(host, self._hosts):
            info.block(True)
            self.blocked_count += 1

    # ── Cosmetic filter ────────────────────────────────────────────
    def set_cosmetic_enabled(self, enabled: bool) -> None:
        self._cosmetic_enabled = enabled

    def get_cosmetic_json(self) -> str:
        """JSON ringkas: {domain: [selector, ...]}. Domain "" = global."""
        data = {k: sorted(v) for k, v in self._cosmetic.items() if v}
        return json.dumps(data, separators=(",", ":"))

    def install_cosmetic_script(self, profile) -> None:
        """Install QWebEngineScript untuk inject CSS cosmetic filter."""
        try:
            scripts = profile.scripts()
            for s in scripts.findScripts("frame-cosmetic-filter"):
                scripts.remove(s)
        except (AttributeError, RuntimeError):
            pass

        if not self._cosmetic_enabled or not self._cosmetic:
            return

        rules_json = self.get_cosmetic_json()
        # Fix #3: whitelist juga di-inject ke JS supaya domain yang
        # di-exception EasyList (@@||host^) tidak di-cosmetic-hide.
        whitelist_json = json.dumps(sorted(self._whitelist))

        if len(rules_json) > 5 * 1024 * 1024:
            log.warning(
                "Cosmetic rules too large (%d bytes), skipping inject",
                len(rules_json),
            )
            return

        source = f"""
(function() {{
    try {{
        var rules = {rules_json};
        var whitelist = {whitelist_json};

        var host = (location.hostname || "").toLowerCase();
        if (host.indexOf("www.") === 0) host = host.substring(4);
        if (!host) return;

        // Fix #3: skip seluruh cosmetic filter kalau domain di-whitelist
        // oleh EasyList (@@||host^) — supaya kita tidak lebih agresif
        // dari yang dimaksud pembuat list.
        for (var w = 0; w < whitelist.length; w++) {{
            var wl = whitelist[w];
            if (host === wl || host.endsWith("." + wl)) {{
                return;
            }}
        }}

        var sels = [];
        if (rules[""]) sels = sels.concat(rules[""]);
        var parts = host.split(".");
        for (var i = 0; i < parts.length - 1; i++) {{
            var parent = parts.slice(i).join(".");
            if (rules[parent]) sels = sels.concat(rules[parent]);
        }}
        if (!sels.length) return;

        var seen = {{}};
        var unique = [];
        for (var j = 0; j < sels.length; j++) {{
            if (!seen[sels[j]]) {{
                seen[sels[j]] = 1;
                unique.push(sels[j]);
            }}
        }}

        // CSS rules
        // Jangan pernah menyembunyikan player video. YouTube memberi class
        // "ad-showing"/"ad-interrupting" pada #movie_player saat iklan
        // diputar; selector generik `[class*=" ad-"]` akan menyembunyikan
        // seluruh player (gambar hilang, suara tetap jalan).
        var GUARD = ":not(#movie_player):not(.html5-video-player)" +
            ":not(ytd-player):not(#player):not(#player-container)" +
            ":not(#player-container-inner):not(#player-container-outer)" +
            ":not(#player-theater-container):not(#ytd-player)" +
            ":not(ytd-reel-video-renderer):not(.html5-video-container)" +
            ":not(video):not(html):not(body)";
        var css = unique.map(function(s) {{ return s + GUARD; }})
            .join(", ") + " {{ display: none !important; }}";

        function holdsVideo(el) {{
            try {{
                return !!(el.matches && el.matches("video")) ||
                    !!(el.querySelector && el.querySelector("video")) ||
                    !!(el.closest && el.closest("video, .html5-video-player"));
            }} catch (e) {{ return false; }}
        }}

        var PLACEHOLDER_TEXTS = [
            "advertisement", "iklan", "ad",
            "sponsored", "sponsored content"
        ];

        function hidePlaceholders() {{
            try {{
                var walker = document.createTreeWalker(
                    document.body || document.documentElement,
                    NodeFilter.SHOW_ELEMENT, null
                );
                var toHide = [];
                while (walker.nextNode()) {{
                    var el = walker.currentNode;
                    if (el.children.length > 0) continue;
                    var txt = (el.textContent || "").trim().toLowerCase();
                    if (!txt || txt.length > 50) continue;
                    if (PLACEHOLDER_TEXTS.indexOf(txt) !== -1) {{
                        var parent = el.parentElement;
                        if (holdsVideo(el)) continue;
                        if (parent && parent.children.length <= 2) {{
                            if (holdsVideo(parent)) {{
                                toHide.push(el);
                                continue;
                            }}
                            toHide.push(parent);
                        }} else {{
                            toHide.push(el);
                        }}
                    }}
                }}
                for (var k = 0; k < toHide.length; k++) {{
                    toHide[k].style.display = "none";
                }}
            }} catch (e) {{}}
        }}

        function applyHide() {{
            try {{
                var style = document.getElementById("__frame_cosmetic__");
                if (!style) {{
                    style = document.createElement("style");
                    style.id = "__frame_cosmetic__";
                    style.textContent = css;
                    (document.head || document.documentElement)
                        .appendChild(style);
                }}
                hidePlaceholders();
            }} catch (e) {{}}
        }}

        if (document.readyState === "loading") {{
            document.addEventListener("DOMContentLoaded", applyHide);
        }} else {{
            applyHide();
        }}

        [50, 200, 500, 1000, 2000, 4000].forEach(function(d) {{
            setTimeout(applyHide, d);
        }});

        var _pending = false;
        function scheduleApply() {{
            if (_pending) return;
            _pending = true;
            setTimeout(function() {{
                _pending = false;
                applyHide();
            }}, 150);
        }}
        if (window.MutationObserver) {{
            var observer = new MutationObserver(scheduleApply);
            observer.observe(document.documentElement, {{
                childList: true, subtree: true
            }});
        }}
    }} catch (e) {{}}
}})();
"""

        script = QWebEngineScript()
        script.setName("frame-cosmetic-filter")
        script.setInjectionPoint(
            QWebEngineScript.InjectionPoint.DocumentReady
        )
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)   # cosmetic di main-frame saja
        script.setSourceCode(source)
        profile.scripts().insert(script)

        domains = len(self._cosmetic)
        rules = sum(len(v) for v in self._cosmetic.values())
        log.info(
            "Cosmetic filter installed — %d rules across %d domains",
            rules, domains,
        )

    # ── Stats (fix #4: skipped counters + fix #5: age) ────────────
    def stats(self) -> dict:
        easylist_path = _easylist_path(self._data_dir)
        cosmetic_rules = sum(len(v) for v in self._cosmetic.values())

        easylist_age_days: float | None = None
        easylist_mtime: float | None = None
        if easylist_path.exists():
            try:
                st = easylist_path.stat()
                easylist_mtime = st.st_mtime
                easylist_age_days = (time.time() - st.st_mtime) / 86400.0
            except OSError:
                pass

        return {
            "hosts": len(self._hosts),
            "third_party": len(self._hosts_third_party),
            "popup": len(self._hosts_popup),
            "whitelist": len(self._whitelist),
            "cosmetic_rules": cosmetic_rules,
            "cosmetic_domains": len(self._cosmetic),
            "cosmetic_enabled": self._cosmetic_enabled,
            "easylist_installed": easylist_path.exists(),
            "easylist_size": (
                easylist_path.stat().st_size
                if easylist_path.exists() else 0
            ),
            "easylist_age_days": easylist_age_days,
            "easylist_mtime": easylist_mtime,
            "skipped_multi_options": self._skipped_multi_options,
            "skipped_unknown_options": self._skipped_unknown_options,
            "skipped_regex": self._skipped_regex,
            "skipped_cosmetic_exceptions": self._skipped_cosmetic_exceptions,
            "skipped_cosmetic_scriptlets": self._skipped_cosmetic_scriptlets,
            "skipped_cosmetic_procedural": self._skipped_cosmetic_procedural,
            "skipped_invalid_hosts": self._skipped_invalid_hosts,
        }


# ══════════════════════════════════════════════════════════════════════
#  Downloader
# ══════════════════════════════════════════════════════════════════════
class EasyListDownloader(QThread):
    """Download EasyList di background thread."""

    finished_ok = pyqtSignal(int)
    finished_err = pyqtSignal(str)

    def __init__(
        self, url: str, target: Path, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._url = url
        self._target = target

    def run(self) -> None:
        try:
            req = urllib.request.Request(
                self._url,
                headers={
                    "User-Agent": "Frame-Browser/0.2 (+adblock-updater)",
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read(_MAX_DOWNLOAD_BYTES + 1)
                if len(data) > _MAX_DOWNLOAD_BYTES:
                    self.finished_err.emit(
                        f"File terlalu besar "
                        f"(>{_MAX_DOWNLOAD_BYTES // 1024 // 1024} MB)"
                    )
                    return

            tmp = self._target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(self._target)

            text = data.decode("utf-8", errors="ignore")
            count = sum(
                1 for line in text.splitlines()
                if line.strip() and not line.startswith(("!", "[", "#"))
            )
            self.finished_ok.emit(count)
        except urllib.error.HTTPError as exc:
            self.finished_err.emit(f"HTTP {exc.code}: {exc.reason}")
        except urllib.error.URLError as exc:
            self.finished_err.emit(f"Network error: {exc.reason}")
        except OSError as exc:
            self.finished_err.emit(f"File error: {exc}")
        except Exception as exc:
            self.finished_err.emit(f"Unexpected: {exc}")


# ══════════════════════════════════════════════════════════════════════
#  Auto-updater (fix #5)
# ══════════════════════════════════════════════════════════════════════
class EasyListAutoUpdater(QObject):
    """Cek umur file EasyList, trigger download kalau basi.

    Signals:
      - `update_started()`
      - `update_finished(bool success, str message)`
    """

    update_started = pyqtSignal()
    update_finished = pyqtSignal(bool, str)

    def __init__(
        self,
        data_dir: Path,
        url: str,
        max_age_days: int = _AUTO_UPDATE_MAX_AGE_DAYS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._data_dir = data_dir
        self._url = url
        self._max_age_days = max_age_days
        self._downloading = False
        self._download_failed_recently = False

        self._timer = QTimer(self)
        self._timer.setInterval(_AUTO_UPDATE_INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    def start(self) -> None:
        self._timer.start()
        # Cek awal setelah delay singkat (biar app siap dulu)
        QTimer.singleShot(_AUTO_UPDATE_INITIAL_DELAY_MS, self.check)

    def stop(self) -> None:
        self._timer.stop()

    def set_url(self, url: str) -> None:
        self._url = url

    def check(self) -> None:
        if self._downloading:
            return
        path = _easylist_path(self._data_dir)
        if not path.exists():
            self._download("not_installed")
            return
        try:
            age_days = (time.time() - path.stat().st_mtime) / 86400.0
        except OSError:
            return
        if age_days > self._max_age_days:
            self._download("stale")

    def _download(self, reason: str) -> None:
        if self._downloading:
            return
        # Cegah retry loop kalau download gagal berulang
        if self._download_failed_recently:
            return
        self._downloading = True
        self.update_started.emit()
        log.info("EasyList auto-update triggered (%s)", reason)

        self._downloader = EasyListDownloader(
            self._url, _easylist_path(self._data_dir), self
        )
        self._downloader.finished_ok.connect(self._on_ok)
        self._downloader.finished_err.connect(self._on_err)
        self._downloader.start()

    def _on_ok(self, rule_count: int) -> None:
        self._downloading = False
        self._download_failed_recently = False
        msg = f"EasyList updated — {rule_count} rules"
        log.info(msg)
        self.update_finished.emit(True, msg)

    def _on_err(self, message: str) -> None:
        self._downloading = False
        self._download_failed_recently = True
        # Reset flag setelah 1 jam supaya bisa retry
        QTimer.singleShot(60 * 60 * 1000, self._reset_failure_flag)
        log.warning("EasyList auto-update failed: %s", message)
        self.update_finished.emit(False, message)

    def _reset_failure_flag(self) -> None:
        self._download_failed_recently = False