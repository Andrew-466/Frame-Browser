"""Helper terjemahan (tanpa dependensi Qt).

Dua pemakaian, satu mesin:
- **Halaman**: teks di halaman diganti langsung di tempat (DOM text
  node), sehingga font, CSS, dan layout asli tetap dipakai. Teks dikirim
  berkelompok (batch) ke endpoint terjemahan; tidak ada pengalihan ke
  situs lain.
- **Teks terpilih**: dialog kecil dengan mesin yang sama.

Mesin bawaan: endpoint web `translate.googleapis.com` (tanpa API key,
tidak resmi — bisa berubah/dibatasi sewaktu-waktu). Teks yang
diterjemahkan dikirim ke Google; UI harus menyampaikan hal itu.
Alternatif: server LibreTranslate (setting `translate_server`), mis.
yang dijalankan sendiri di komputer ini, sehingga teks tidak ke Google.
"""
from __future__ import annotations

import json
from urllib.parse import quote, urlencode, urlsplit

LANGUAGES: dict[str, str] = {
    "id": "Indonesia",
    "en": "English",
    "ms": "Melayu",
    "jv": "Jawa",
    "su": "Sunda",
    "zh-CN": "中文 (简体)",
    "ja": "日本語",
    "ko": "한국어",
    "ar": "العربية",
    "hi": "हिन्दी",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "pt": "Português",
    "ru": "Русский",
    "nl": "Nederlands",
    "it": "Italiano",
    "tr": "Türkçe",
    "th": "ไทย",
    "vi": "Tiếng Việt",
}

MAX_SELECTION_CHARS = 4500   # batas aman untuk satu request GET
DEFAULT_TARGET = "id"


def language_name(code: str) -> str:
    return LANGUAGES.get(code, code)


def normalize_target(code: str | None) -> str:
    return code if code in LANGUAGES else DEFAULT_TARGET


def is_translatable_url(url: str) -> bool:
    """Halaman web biasa (http/https), bukan frame://, file://, dll."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def collapse(text: str) -> str:
    """Rapikan spasi/baris baru jadi satu baris tanpa spasi tepi."""
    return " ".join((text or "").split())


def make_batches(
    items: list[tuple[int, str]],
    max_raw: int = 3500,
    max_encoded: int = 6000,
    max_items: int = 40,
) -> list[list[tuple[int, str]]]:
    """Kelompokkan (id, teks) agar tiap request aman untuk URL GET.

    Teks harus sudah `collapse`d (satu baris). Satu item yang melebihi
    batas dipotong agar tetap terkirim.
    """
    batches: list[list[tuple[int, str]]] = []
    cur: list[tuple[int, str]] = []
    raw = enc = 0
    for item_id, text in items:
        text = text[:max_raw]
        t_enc = len(quote(text)) + 3          # +3 untuk "%0A" pemisah
        if cur and (raw + len(text) + 1 > max_raw
                    or enc + t_enc > max_encoded
                    or len(cur) >= max_items):
            batches.append(cur)
            cur, raw, enc = [], 0, 0
        cur.append((item_id, text))
        raw += len(text) + 1
        enc += t_enc
    if cur:
        batches.append(cur)
    return batches


def join_batch(batch: list[tuple[int, str]]) -> str:
    return "\n".join(text for _id, text in batch)


def split_batch_result(translated: str, n: int) -> list[str] | None:
    """Pecah hasil terjemahan batch kembali jadi `n` bagian.

    None bila jumlah baris tidak cocok (mesin menggabung/memecah baris);
    pemanggil lalu membagi batch jadi dua dan mencoba lagi."""
    parts = [p.strip() for p in translated.split("\n")]
    if parts and parts[-1] == "" and len(parts) == n + 1:
        parts.pop()
    return parts if len(parts) == n else None


def selection_request_url(text: str, target: str = DEFAULT_TARGET) -> str:
    """URL GET endpoint terjemahan teks (deteksi bahasa otomatis)."""
    text = (text or "").strip()[:MAX_SELECTION_CHARS]
    return (
        "https://translate.googleapis.com/translate_a/single?"
        + urlencode({
            "client": "gtx", "sl": "auto", "tl": normalize_target(target),
            "dt": "t", "dj": "0", "q": text,
        }, quote_via=quote)
    )


def normalize_server(url: str | None) -> str:
    """URL dasar server LibreTranslate, atau "" (= Google) bila tidak valid."""
    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and parts.hostname else ""


def service_name(server: str) -> str:
    host = urlsplit(server).hostname if server else None
    if host in ("127.0.0.1", "localhost"):
        return "a translation engine on this computer"
    return host or "Google Translate"


def build_request(
    text: str, target: str, server: str = ""
) -> tuple[str, bytes | None]:
    """-> (url, body). body None = GET (Google); bytes = POST JSON
    (LibreTranslate, `server` sudah dinormalisasi)."""
    if not server:
        return selection_request_url(text, target), None
    code = normalize_target(target)
    body = json.dumps({
        "q": (text or "").strip()[:MAX_SELECTION_CHARS],
        "source": "auto",
        "target": "zh" if code == "zh-CN" else code,   # LibreTranslate: "zh"
        "format": "text",
    }).encode("utf-8")
    return server + "/translate", body


def parse_response(raw: bytes | str, server: str = "") -> tuple[str, str] | None:
    """Seperti `parse_selection_response`, untuk Google maupun LibreTranslate."""
    if not server:
        return parse_selection_response(raw)
    try:
        data = json.loads(raw if isinstance(raw, str) else raw.decode("utf-8"))
        translated = data["translatedText"]
        det = data.get("detectedLanguage") or {}
        detected = det.get("language") if isinstance(det, dict) else None
    except (ValueError, UnicodeDecodeError, TypeError, KeyError, AttributeError):
        return None
    if not isinstance(translated, str) or not translated:
        return None
    return translated, detected if isinstance(detected, str) else "?"


def parse_selection_response(raw: bytes | str) -> tuple[str, str] | None:
    """-> (teks terjemahan, kode bahasa terdeteksi) atau None bila format
    tidak dikenali. Format: [[[terjemah, asli, ...], ...], null, "en", ...]"""
    try:
        data = json.loads(raw if isinstance(raw, str) else raw.decode("utf-8"))
        segments = data[0]
        translated = "".join(
            seg[0] for seg in segments
            if isinstance(seg, list) and seg and isinstance(seg[0], str)
        )
        detected = data[2] if len(data) > 2 and isinstance(data[2], str) else "?"
    except (ValueError, UnicodeDecodeError, IndexError, TypeError, KeyError):
        return None
    if not translated:
        return None
    return translated, detected
