"""Konversi & format warna (tanpa dependensi Qt)."""
from __future__ import annotations

import colorsys

FORMATS = ("hex", "rgb", "hsl")


def _clamp(v: int) -> int:
    return max(0, min(255, int(v)))


def to_hex(r: int, g: int, b: int) -> str:
    return f"#{_clamp(r):02X}{_clamp(g):02X}{_clamp(b):02X}"


def to_rgb(r: int, g: int, b: int) -> str:
    return f"rgb({_clamp(r)}, {_clamp(g)}, {_clamp(b)})"


def to_hsl_tuple(r: int, g: int, b: int) -> tuple[int, int, int]:
    h, l, s = colorsys.rgb_to_hls(
        _clamp(r) / 255, _clamp(g) / 255, _clamp(b) / 255
    )
    return round(h * 360) % 360, round(s * 100), round(l * 100)


def to_hsl(r: int, g: int, b: int) -> str:
    h, s, l = to_hsl_tuple(r, g, b)
    return f"hsl({h}, {s}%, {l}%)"


def format_color(rgb: tuple[int, int, int], fmt: str = "hex") -> str:
    fmt = (fmt or "hex").lower()
    if fmt == "rgb":
        return to_rgb(*rgb)
    if fmt == "hsl":
        return to_hsl(*rgb)
    return to_hex(*rgb)


def next_format(fmt: str) -> str:
    try:
        return FORMATS[(FORMATS.index(fmt) + 1) % len(FORMATS)]
    except ValueError:
        return FORMATS[0]


def text_color_for(rgb: tuple[int, int, int]) -> str:
    """Hitam/putih agar teks terbaca di atas warna `rgb` (luminansi WCAG)."""
    def lin(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
    return "#000000" if lum > 0.179 else "#FFFFFF"
