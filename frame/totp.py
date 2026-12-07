"""Kode 2FA (TOTP, RFC 6238) tanpa dependensi: HMAC-SHA1, 6 digit, 30 detik."""
from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
from urllib.parse import parse_qs, urlsplit


def parse_secret(text: str) -> str:
    """Kunci Base32 dari teks mentah atau tautan otpauth://. "" bila tidak valid."""
    text = (text or "").strip()
    if text.lower().startswith("otpauth://"):
        text = (parse_qs(urlsplit(text).query).get("secret") or [""])[0]
    key = "".join(text.split()).replace("-", "").upper()
    try:
        return key if key and base64.b32decode(key + "=" * (-len(key) % 8)) else ""
    except ValueError:
        return ""


def code(secret: str, now: float | None = None, step: int = 30, digits: int = 6) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    counter = int((time.time() if now is None else now) // step)
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0xF
    num = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 10 ** digits
    return str(num).zfill(digits)


def seconds_left(now: float | None = None, step: int = 30) -> int:
    return step - int((time.time() if now is None else now) % step)
