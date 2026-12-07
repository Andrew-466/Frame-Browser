from __future__ import annotations

import ipaddress
from dataclasses import dataclass

import tldextract

from .core import log
from .vault import Credential, Vault


# tldextract dengan snapshot suffix list bundled — tidak download.
# Snapshot ini di-update manual saat Frame rilis baru.
# Kelemahan: private suffix baru (mis. TLD baru) tidak terdeteksi
# sampai user update Frame. Trade-off diterima: offline-first.
_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=None,  # pakai snapshot bundled
    cache_dir=None,
)


def effective_domain(host: str) -> str:
    """Return registrable domain (eTLD+1) dari host.

    Contoh:
      accounts.google.com  → google.com
      user1.github.io      → user1.github.io   ← PSL aware
      www.bbc.co.uk        → bbc.co.uk
      example.com          → example.com
      192.168.1.1          → 192.168.1.1

    Kalau parsing gagal, return host apa adanya — fail-safe:
    lebih baik tidak autofill daripada autofill ke domain salah.
    """
    if not host:
        return ""
    host = host.lower().strip()
    if ":" in host:
        host = host.split(":", 1)[0]

    # IP address — PSL tidak berlaku, treat as-is
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass

    try:
        ext = _EXTRACTOR(host)
    except Exception as exc:
        log.warning("tldextract gagal parse %s: %s", host, exc)
        return host

    if not ext.domain or not ext.suffix:
        return host
    return f"{ext.domain}.{ext.suffix}"


def autofill_allowed(scheme: str, host: str) -> bool:
    """True kalau halaman boleh menerima autofill.

    Wajib HTTPS — di HTTP, password yang terisi bisa disadap/diambil
    penyerang di jaringan. Pengecualian: loopback/localhost untuk dev.
    """
    scheme = (scheme or "").lower()
    if scheme == "https":
        return True
    if scheme != "http":
        return False
    h = (host or "").lower().strip("[]")
    return h in ("localhost", "127.0.0.1", "::1") or h.endswith(".localhost")


def domain_matches(saved: str, current: str) -> bool:
    """True jika current == saved atau subdomain dari saved."""
    if not saved or not current:
        return False
    saved = saved.lower().strip()
    current = current.lower().strip()
    if saved == current:
        return True
    return current.endswith("." + saved)


@dataclass
class Match:
    credential: Credential
    exact: bool


def find_matches(vault: Vault, host: str) -> list[Match]:
    """Cari credential yang cocok untuk host (by effective domain)."""
    if not vault.is_unlocked:
        return []
    eff = effective_domain(host)
    if not eff:
        return []
    out: list[Match] = []
    for c in vault.all_credentials():
        if domain_matches(c.domain, eff):
            out.append(Match(credential=c, exact=(c.domain.lower() == eff)))
    out.sort(key=lambda m: (not m.exact, m.credential.username.lower()))
    return out


# ── Homograph detection ─────────────────────────────────────────────
def _decode_punycode_label(label: str) -> str | None:
    """Decode label 'xn--...' ke unicode. Return None kalau bukan punycode."""
    if not label.lower().startswith("xn--"):
        return None
    try:
        return label.encode("ascii").decode("idna")
    except (UnicodeError, ValueError):
        return None


def _script_of(ch: str) -> str:
    """Klasifikasi kasar script dari karakter unicode."""
    o = ord(ch)
    # Latin + Latin-1 Supplement + Latin Extended
    if 0x0041 <= o <= 0x024F:
        return "latin"
    # Cyrillic
    if 0x0400 <= o <= 0x04FF:
        return "cyrillic"
    # Greek
    if 0x0370 <= o <= 0x03FF:
        return "greek"
    # Arabic
    if 0x0600 <= o <= 0x06FF:
        return "arabic"
    # Hebrew
    if 0x0590 <= o <= 0x05FF:
        return "hebrew"
    # CJK
    if 0x4E00 <= o <= 0x9FFF:
        return "cjk"
    # Default: unknown
    return "other"


def is_homograph(host: str) -> bool:
    """Deteksi homograph attack via mixed-script dalam satu label.

    Heuristik sama dengan Chrome: kalau satu label berisi campuran
    script (mis. Latin + Cyrillic), itu suspicious.

    Contoh: 'аpple.com' (а = Cyrillic а, U+0430) → mixed-script → True
    """
    if not host:
        return False
    # Strip port
    if ":" in host:
        host = host.split(":", 1)[0]
    for label in host.lower().split("."):
        if not label:
            continue
        unicode_label = _decode_punycode_label(label) or label
        scripts = set()
        for ch in unicode_label:
            if ch in ("-", ".", "_"):
                continue
            s = _script_of(ch)
            if s != "other":
                scripts.add(s)
        if len(scripts) > 1:
            return True
    return False