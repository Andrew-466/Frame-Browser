"""Windows DPAPI (CryptProtectData / CryptUnprotectData) via ctypes.

Dipakai untuk membungkus kunci vault dengan kredensial akun Windows —
mekanisme yang sama dengan penyimpanan password Chrome/Edge/Opera.

Hanya tersedia di Windows. Di platform lain `default_protector()`
mengembalikan None dan Vault jatuh ke mode master password.
"""
from __future__ import annotations

import sys
from typing import Protocol


class ProtectorError(Exception):
    """DPAPI gagal (mis. blob dari akun/komputer Windows lain)."""


class Protector(Protocol):
    def protect(self, data: bytes) -> bytes: ...
    def unprotect(self, blob: bytes) -> bytes: ...


# Entropy = domain separation: blob DPAPI milik aplikasi lain di akun
# yang sama tidak bisa dipakai di sini dan sebaliknya. Ini BUKAN rahasia
# (ada di source) — jangan dianggap sebagai lapisan keamanan tambahan.
_ENTROPY = b"frame-browser/vault/v2"


class WindowsDpapiProtector:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise ProtectorError("DPAPI hanya tersedia di Windows")

    def protect(self, data: bytes) -> bytes:
        return _crypt(data, protect=True)

    def unprotect(self, blob: bytes) -> bytes:
        return _crypt(blob, protect=False)


def _crypt(data: bytes, *, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR if protect else ctypes.c_void_p,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    CRYPTPROTECT_UI_FORBIDDEN = 0x1

    in_buf = ctypes.create_string_buffer(data, len(data))
    ent_buf = ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    blob_in = DATA_BLOB(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    blob_ent = DATA_BLOB(
        len(_ENTROPY), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_char))
    )
    blob_out = DATA_BLOB()

    ok = fn(
        ctypes.byref(blob_in),
        "Frame vault" if protect else None,
        ctypes.byref(blob_ent),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise ProtectorError(
            f"DPAPI gagal (kode {ctypes.get_last_error()})"
        )
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def default_protector() -> Protector | None:
    """Protector bawaan platform, atau None kalau tidak tersedia."""
    if sys.platform == "win32":
        try:
            return WindowsDpapiProtector()
        except ProtectorError:
            return None
    return None
