from __future__ import annotations

from frame.colorutil import (
    format_color, next_format, text_color_for, to_hex, to_hsl, to_rgb,
)


def test_hex_uppercase_and_clamp():
    assert to_hex(255, 0, 128) == "#FF0080"
    assert to_hex(300, -5, 0) == "#FF0000"


def test_rgb_string():
    assert to_rgb(1, 2, 3) == "rgb(1, 2, 3)"


def test_hsl_known_values():
    assert to_hsl(255, 0, 0) == "hsl(0, 100%, 50%)"
    assert to_hsl(0, 0, 0) == "hsl(0, 0%, 0%)"
    assert to_hsl(255, 255, 255) == "hsl(0, 0%, 100%)"
    assert to_hsl(0, 0, 255) == "hsl(240, 100%, 50%)"


def test_format_color_dispatch_and_fallback():
    c = (10, 20, 30)
    assert format_color(c, "hex") == "#0A141E"
    assert format_color(c, "RGB") == "rgb(10, 20, 30)"
    assert format_color(c, "hsl").startswith("hsl(")
    assert format_color(c, "bogus") == "#0A141E"


def test_next_format_cycles():
    assert next_format("hex") == "rgb"
    assert next_format("rgb") == "hsl"
    assert next_format("hsl") == "hex"
    assert next_format("x") == "hex"


def test_text_color_contrast():
    assert text_color_for((255, 255, 255)) == "#000000"
    assert text_color_for((0, 0, 0)) == "#FFFFFF"
