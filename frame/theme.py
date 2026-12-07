"""Theme colors, stylesheet, Qt palette, and global applier."""
from __future__ import annotations

import re

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from .icons import chevron_png_path, switch_png_path

THEMES = {
    "dark": {
        "bg": "#16181d",
        "bg_light": "#22262e",
        "bg_lighter": "#2c313a",
        "toolbar": "#1b1e25",
        "toolbar_glow": "#1e2531",
        "tab_active": "#2c313a",
        "statusbar": "#1b1e25",

        "accent": "#7ea6ff",
        "accent_hover": "#96b8ff",
        "accent_soft": "rgba(126, 166, 255, 38)",
        "accent_subtle": "rgba(126, 166, 255, 20)",
        "accent_glow": "rgba(126, 166, 255, 90)",

        "text": "#e8ecf2",
        "text_dim": "#c5cdd8",
        "border": "#333942",
        "border_light": "#3f4650",
        "muted": "#8c95a3",

        "success": "#5ec28a",
        "warn": "#e0b05a",
        "danger": "#ef6b6b",

        "check_fg": "#16181d",
        "shape": 1.0,      # skala sudut membulat (<1 tegas, >1 lembut)
        "anim": "snow",    # animasi tab baru: snow | rain | rise | stars | none
    },
    "light": {
        "bg": "#eef2f7",
        "bg_light": "#ffffff",
        "bg_lighter": "#f5f8fc",
        "toolbar": "#e3ebf5",
        "toolbar_glow": "#dbe6f5",
        "tab_active": "#ffffff",
        "statusbar": "#e3ebf5",

        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "accent_soft": "rgba(37, 99, 235, 26)",
        "accent_subtle": "rgba(37, 99, 235, 15)",
        "accent_glow": "rgba(37, 99, 235, 70)",

        "text": "#1a1f2e",
        "text_dim": "#3b4252",
        "border": "#d0d8e5",
        "border_light": "#e0e6f0",
        "muted": "#64748b",

        "success": "#16a34a",
        "warn": "#d97706",
        "danger": "#dc2626",

        "check_fg": "#ffffff",
        "shape": 1.0,
        "anim": "snow",
    },
}


def _variant(base: str, accent: str, hover: str, **kw) -> dict:
    """Tema turunan: salin `base`, ganti warna aksen (alpha ikut gelap/terang)."""
    c = dict(THEMES[base])
    r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
    a = (26, 15, 70) if base == "light" else (38, 20, 90)
    c.update(accent=accent, accent_hover=hover,
             accent_soft=f"rgba({r}, {g}, {b}, {a[0]})",
             accent_subtle=f"rgba({r}, {g}, {b}, {a[1]})",
             accent_glow=f"rgba({r}, {g}, {b}, {a[2]})")
    c.update(kw)
    return c


THEMES["midnight"] = _variant(
    "dark", "#4cc9f0", "#7bd8f5",
    bg="#0b1220", bg_light="#131c2e", bg_lighter="#1b2740", toolbar="#0f1729",
    toolbar_glow="#14203a", tab_active="#1b2740", statusbar="#0f1729",
    text="#e6edf7", text_dim="#bfcbe0", border="#1f2c47", border_light="#2b3b5c",
    muted="#8393ad", check_fg="#0b1220", shape=1.5, anim="stars")
THEMES["nord"] = _variant(
    "dark", "#88c0d0", "#9fd0de",
    bg="#2e3440", bg_light="#3b4252", bg_lighter="#434c5e", toolbar="#343b49",
    toolbar_glow="#3a4252", tab_active="#434c5e", statusbar="#343b49",
    text="#eceff4", text_dim="#d8dee9", border="#4c566a", border_light="#5b667c",
    muted="#9aa5ba", success="#a3be8c", warn="#ebcb8b", danger="#bf616a",
    check_fg="#2e3440", shape=0.5, anim="grid")
THEMES["forest"] = _variant(
    "dark", "#5ec28a", "#7ad3a1",
    bg="#0f1a15", bg_light="#172620", bg_lighter="#20352c", toolbar="#13211b",
    toolbar_glow="#182c23", tab_active="#20352c", statusbar="#13211b",
    text="#e4f0ea", text_dim="#bcd2c6", border="#25392f", border_light="#33493e",
    muted="#86a193", check_fg="#0f1a15", shape=1.3, anim="rise")
THEMES["violet"] = _variant(
    "dark", "#b794f6", "#c9aefa",
    bg="#17131f", bg_light="#221c2d", bg_lighter="#2d2539", toolbar="#1c1726",
    toolbar_glow="#251e33", tab_active="#2d2539", statusbar="#1c1726",
    text="#ece7f5", text_dim="#cfc6e0", border="#352d45", border_light="#453b59",
    muted="#9b90b2", check_fg="#17131f", shape=1.6, anim="rain")
THEMES["amoled"] = _variant(
    "dark", "#7ea6ff", "#96b8ff",
    bg="#000000", bg_light="#0e0e10", bg_lighter="#19191c", toolbar="#060607",
    toolbar_glow="#0b0b0e", tab_active="#19191c", statusbar="#060607",
    text="#f2f2f2", text_dim="#c9c9cf", border="#1f1f23", border_light="#2c2c31",
    muted="#8a8a93", check_fg="#000000", shape=0.3, anim="none")
THEMES["paper"] = _variant(
    "light", "#b45309", "#92400e",
    bg="#f4efe6", bg_light="#fffdf8", bg_lighter="#faf6ee", toolbar="#e9e1d2",
    toolbar_glow="#e2d8c5", tab_active="#fffdf8", statusbar="#e9e1d2",
    text="#2b2418", text_dim="#4a3f2c", border="#d9ceb8", border_light="#e6dcc8",
    muted="#7a6e58", success="#3f7d3a", warn="#b45309", danger="#b91c1c", shape=1.0, anim="none")
THEMES["rose"] = _variant(
    "light", "#db2777", "#be185d",
    bg="#fbf1f3", bg_light="#ffffff", bg_lighter="#fdf6f7", toolbar="#f3dfe3",
    toolbar_glow="#eed3d9", tab_active="#ffffff", statusbar="#f3dfe3",
    text="#2a1a1f", text_dim="#4d3039", border="#ecd0d7", border_light="#f4e0e5",
    muted="#8a6670", shape=1.8, anim="drift")

THEME_LABELS = {
    "dark": "Dark", "light": "Light", "midnight": "Midnight", "nord": "Nord",
    "forest": "Forest", "violet": "Violet", "amoled": "AMOLED black",
    "paper": "Paper", "rose": "Rose",
}


def is_light(name: str) -> bool:
    """Tema terang = latar lebih terang dari abu-abu tengah."""
    return QColor(THEMES.get(name, THEMES["dark"])["bg"]).lightness() > 128


_current_theme = "dark"


# Animasi latar tab baru (kunci -> nama di Settings).
NEWTAB_ANIMS = {"snow": "Snow", "rain": "Rain", "rise": "Rising dots",
                "stars": "Stars", "grid": "Dot grid", "drift": "Drift", "none": "None"}
_newtab_theme = "auto"


def set_newtab_theme(name: str | None) -> None:
    global _newtab_theme
    _newtab_theme = name or "auto"


def newtab_colors() -> dict:
    """Palet halaman tab baru (gaya sendiri, atau ikut tema browser)."""
    return THEMES.get(_newtab_theme) or current_colors()


def current_colors() -> dict:
    """Palet warna tema yang sedang aktif (untuk widget yang menggambar sendiri)."""
    return THEMES.get(_current_theme, THEMES["dark"])


def build_stylesheet(theme: str = "dark") -> str:
    c = THEMES.get(theme, THEMES["dark"])

    def _img(direction: str) -> str:
        path = chevron_png_path(direction, c["muted"])
        return f'image: url("{path}");' if path else ""

    arrow_down, arrow_up = _img("down"), _img("up")

    def _switch(on: bool, track: str, knob: str) -> str:
        path = switch_png_path(on, track, knob)
        return f'image: url("{path}");' if path else ""

    knob_on = c.get("check_fg", "#ffffff")
    sw_off = _switch(False, c["border_light"], c["muted"])
    sw_off_hover = _switch(False, c["border_light"], c["text"])
    sw_on = _switch(True, c["accent"], knob_on)
    sw_on_hover = _switch(True, c["accent_hover"], knob_on)
    sw_off_dis = _switch(False, c["border"], c["border_light"])
    sw_on_dis = _switch(True, c["muted"], c["bg"])
    btn_border = c["border"] if is_light(theme) else c["border_light"]

    css = f"""
    /* ═══════════════════════════════════════════════════════════
       Base
       ═══════════════════════════════════════════════════════════ */
    QMainWindow, QDialog {{
        background-color: {c['bg']};
    }}
    QWidget {{
        color: {c['text']};
    }}
    QLabel {{
        background: transparent;
        color: {c['text']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Custom Title Bar
       ═══════════════════════════════════════════════════════════ */
    QWidget#CustomTitleBar {{
        background-color: {c['toolbar']};
        border-bottom: 1px solid {c['border']};
    }}
    QLabel#CustomTitleBarClock {{
        color: {c['text_dim']};
        font-size: 11px;
        background: transparent;
    }}
    QLabel#CustomTitleBarTitle {{
        color: {c['text']};
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.2px;
        background: transparent;
    }}
    QLabel#CustomTitleBarIcon {{
        background: transparent;
    }}
    QToolButton#CustomTitleBarButton {{
        background: transparent;
        border: none;
        border-radius: 4px;
        color: {c['muted']};
        font-size: 14px;
        padding: 0;
    }}
    QToolButton#CustomTitleBarButton:hover {{
        background-color: {c['accent_subtle']};
        color: {c['accent']};
    }}
    QToolButton#CustomTitleBarButton:pressed {{
        background-color: {c['accent_soft']};
    }}
    QToolButton#CustomTitleBarClose:hover {{
        background-color: #e81123;
        color: #ffffff;
    }}
    QToolButton#CustomTitleBarClose:pressed {{
        background-color: #c50f1f;
        color: #ffffff;
    }}

    /* ═══════════════════════════════════════════════════════════
       Checkbox & Radio
       ═══════════════════════════════════════════════════════════ */
    QCheckBox {{
        spacing: 10px;
        color: {c['text']};
        background: transparent;
    }}
    /* Saklar on/off (gambar dibuat di icons.switch_png_path) */
    QCheckBox::indicator {{
        width: 36px;
        height: 20px;
        border: none;
        background: transparent;
        {sw_off}
    }}
    QCheckBox::indicator:hover {{
        {sw_off_hover}
    }}
    QCheckBox::indicator:checked {{
        {sw_on}
    }}
    QCheckBox::indicator:checked:hover {{
        {sw_on_hover}
    }}
    QCheckBox::indicator:disabled {{
        {sw_off_dis}
    }}
    QCheckBox::indicator:checked:disabled {{
        {sw_on_dis}
    }}

    QRadioButton {{
        spacing: 8px;
        color: {c['text']};
        background: transparent;
    }}
    QRadioButton::indicator {{
        width: 16px;
        height: 16px;
        border: 1px solid {c['border_light']};
        border-radius: 8px;
        background-color: {c['bg_light']};
    }}
    QRadioButton::indicator:hover {{
        border-color: {c['accent']};
    }}
    QRadioButton::indicator:checked {{
        background-color: {c['accent']};
        border: 4px solid {c['bg_light']};
        outline: 1px solid {c['accent']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Group Box
       ═══════════════════════════════════════════════════════════ */
    QGroupBox {{
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        margin-top: 14px;
        padding: 12px 10px 10px 10px;
        font-weight: 600;
        background-color: {c['bg_light']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 0 6px;
        color: {c['accent']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Toolbar
       ═══════════════════════════════════════════════════════════ */
    QToolBar {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {c['toolbar_glow']}, stop:1 {c['toolbar']});
        border: none;
        padding: 6px 8px;
        spacing: 4px;
    }}
    QToolBar QToolButton {{
        border-radius: 8px;
        padding: 5px;
        color: {c['text']};
    }}
    QToolBar QToolButton:hover {{
        background-color: {c['accent_subtle']};
    }}
    QToolBar QToolButton:pressed {{
        background-color: {c['accent_soft']};
    }}
    QToolButton::menu-indicator {{ image: none; }}

    /* ═══════════════════════════════════════════════════════════
       Line Edit / Plain Text Edit
       ═══════════════════════════════════════════════════════════ */
    QLineEdit {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 14px;
        padding: 6px 14px;
        font-size: 13px;
        selection-background-color: {c['accent']};
        selection-color: #ffffff;
    }}
    QLineEdit:hover {{
        border-color: {c['border_light']};
    }}
    QLineEdit:focus {{
        border: 1px solid {c['accent']};
        background-color: {c['accent_subtle']};
    }}

    QPlainTextEdit {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        font-family: ui-monospace, Menlo, Consolas, monospace;
        font-size: 12px;
        selection-background-color: {c['accent']};
        selection-color: #ffffff;
    }}
    QPlainTextEdit:focus {{
        border: 2px solid {c['accent']};
        background-color: {c['accent_subtle']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Tabs
       ═══════════════════════════════════════════════════════════ */
    /* Garis di bawah baris tab memisahkannya dari halaman. */
    QTabWidget::pane {{
        border: none;
        border-top: 1px solid {c['border']};
        background: {c['bg']};
    }}
    QTabBar {{
        background: {c['toolbar']};
        qproperty-drawBase: 0;
    }}
    /* Tab digambar sendiri oleh BrowserTabBar (web.py); di sini hanya
       tombol scroll bawaan Qt yang muncul saat tab sangat banyak. */
    QTabBar QToolButton {{
        background: {c['toolbar']};
        border: none;
        border-radius: 6px;
        padding: 0;
    }}
    QTabBar QToolButton:hover {{
        background: {c['accent_subtle']};
    }}

    QToolButton#NewTabButton {{
        background: transparent;
        border: none;
        border-radius: 6px;
        font-size: 18px;
        font-weight: 400;
        color: {c['text']};
        padding: 0;
    }}
    QToolButton#NewTabButton:hover {{
        background-color: {c['accent_subtle']};
        color: {c['accent']};
    }}
    QToolButton#NewTabButton:pressed {{
        background-color: {c['accent_soft']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Status bar
       ═══════════════════════════════════════════════════════════ */
    QStatusBar {{
        background-color: {c['statusbar']};
        color: {c['muted']};
        border: none;
        font-size: 11px;
    }}
    QStatusBar::item {{ border: none; }}

    /* ═══════════════════════════════════════════════════════════
       Progress bar
       ═══════════════════════════════════════════════════════════ */
    QProgressBar {{
        background-color: {c['bg_light']};
        border: none;
        border-radius: 4px;
    }}
    QProgressBar::chunk {{
        background-color: {c['accent']};
        border-radius: 4px;
    }}
    /* Status unduhan (property "dl" diset oleh item unduhan) */
    QProgressBar[dl="done"]::chunk {{
        background-color: {c['success']};
    }}
    QProgressBar[dl="queued"]::chunk,
    QProgressBar[dl="paused"]::chunk,
    QProgressBar[dl="retrying"]::chunk {{
        background-color: {c['warn']};
    }}
    QProgressBar[dl="failed"]::chunk,
    QProgressBar[dl="cancelled"]::chunk {{
        background-color: {c['danger']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Kartu unduhan (dialog Downloads): header atas + footer bawah
       ═══════════════════════════════════════════════════════════ */
    QFrame#DownloadCard {{
        background-color: {c['bg_light']};
        border: 1px solid {c['border']};
        border-radius: 10px;
    }}
    QFrame#DownloadCard:hover {{
        border: 1px solid {c['border_light']};
    }}
    QWidget#DownloadHeader {{
        background: transparent;
    }}
    QWidget#DownloadFooter {{
        background-color: {c['toolbar']};
        border-top: 1px solid {c['border']};
        border-bottom-left-radius: 9px;
        border-bottom-right-radius: 9px;
    }}
    QLabel#DownloadName {{
        font-size: 13px;
        font-weight: 600;
    }}
    QLabel#DownloadStatus {{
        font-size: 11px;
        color: {c['muted']};
    }}
    QLabel#DownloadStatus[dl="done"] {{ color: {c['success']}; }}
    QLabel#DownloadStatus[dl="failed"] {{ color: {c['danger']}; }}
    QLabel#DownloadStatus[dl="paused"],
    QLabel#DownloadStatus[dl="queued"],
    QLabel#DownloadStatus[dl="retrying"] {{ color: {c['warn']}; }}

    QToolButton#DownloadIconButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 0;
    }}
    QToolButton#DownloadIconButton:hover {{
        background-color: {c['accent_soft']};
        border: 1px solid {c['accent']};
    }}
    QToolButton#DownloadIconButton:pressed {{
        background-color: {c['accent_glow']};
    }}
    QToolButton#DownloadIconButton:disabled {{
        background: transparent;
        border: 1px solid transparent;
    }}

    /* ═══════════════════════════════════════════════════════════
       Buttons
       ═══════════════════════════════════════════════════════════ */
    QPushButton {{
        background-color: {c['bg_lighter']};
        color: {c['text']};
        border: 1px solid {btn_border};
        border-radius: 8px;
        padding: 7px 16px;
        min-height: 18px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        border-color: {c['accent']};
        background-color: {c['accent_soft']};
        color: {c['accent']};
    }}
    QPushButton:pressed {{
        background-color: {c['accent_glow']};
    }}
    QPushButton:focus {{
        border-color: {c['accent']};
    }}
    /* Tombol utama dialog (Save, OK, ...) */
    QPushButton:default {{
        background-color: {c['accent']};
        border-color: {c['accent']};
        color: {c.get('check_fg', '#ffffff')};
        font-weight: 600;
    }}
    QPushButton:default:hover {{
        background-color: {c['accent_hover']};
        border-color: {c['accent_hover']};
        color: {c.get('check_fg', '#ffffff')};
    }}
    QPushButton:default:pressed {{
        background-color: {c['accent']};
    }}
    /* Aksi merusak (hapus cache/cookie/riwayat) */
    QPushButton#DangerButton {{
        color: {c['danger']};
    }}
    QPushButton#DangerButton:hover {{
        background-color: {c['danger']};
        border-color: {c['danger']};
        color: #ffffff;
    }}
    QPushButton:disabled {{
        color: {c['muted']};
        background-color: {c['bg']};
        border-color: {c['border']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Lists
       ═══════════════════════════════════════════════════════════ */
    QListWidget {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        padding: 4px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 8px 10px;
        border-radius: 6px;
        color: {c['text']};
    }}
    QListWidget::item:hover {{
        background-color: {c['accent_subtle']};
    }}
    QListWidget::item:selected {{
        background-color: {c['accent_soft']};
        color: {c['accent']};
    }}

    /* Daftar kategori di dialog Settings */
    QListWidget#SettingsNav {{
        background: transparent;
        border: none;
        padding: 0;
        outline: none;
        font-size: 13px;
    }}
    QListWidget#SettingsNav::item {{
        padding: 10px 14px;
        margin: 2px 0;
        border-radius: 8px;
        color: {c['text_dim']};
    }}
    QListWidget#SettingsNav::item:hover {{
        background-color: {c['accent_subtle']};
        color: {c['text']};
    }}
    QListWidget#SettingsNav::item:selected {{
        background-color: {c['accent_soft']};
        color: {c['accent']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Menus
       ═══════════════════════════════════════════════════════════ */
    QMenu {{
        background-color: {c['bg_light']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 7px 26px 7px 14px;
        border-radius: 6px;
        color: {c['text']};
    }}
    QMenu::item:selected {{
        background-color: {c['accent_soft']};
        color: {c['accent']};
    }}
    QMenu::separator {{
        height: 1px;
        background: {c['border']};
        margin: 5px 8px;
    }}

    /* ═══════════════════════════════════════════════════════════
       Combo & Spin
       ═══════════════════════════════════════════════════════════ */
    QComboBox {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        min-width: 160px;
    }}
    QComboBox:hover {{
        border-color: {c['border_light']};
    }}
    QComboBox:focus, QComboBox:on {{
        border: 1px solid {c['accent']};
        background-color: {c['accent_subtle']};
    }}
    QComboBox {{
        padding-right: 30px;
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 30px;
        border: none;
        background: transparent;
    }}
    QComboBox::down-arrow {{
        {arrow_down}
        width: 12px;
        height: 12px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        selection-background-color: {c['accent_soft']};
        selection-color: {c['accent']};
        outline: none;
    }}

    QSpinBox {{
        background-color: {c['bg_light']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        min-width: 100px;
    }}
    QSpinBox {{
        padding-right: 30px;
    }}
    QSpinBox:focus {{
        border: 1px solid {c['accent']};
        background-color: {c['accent_subtle']};
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        subcontrol-origin: border;
        width: 24px;
        border: none;
        background: transparent;
        border-radius: 5px;
    }}
    QSpinBox::up-button {{
        subcontrol-position: top right;
        margin: 4px 4px 0 0;
    }}
    QSpinBox::down-button {{
        subcontrol-position: bottom right;
        margin: 0 4px 4px 0;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
        background: {c['accent_soft']};
    }}
    QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {{
        background: {c['accent_glow']};
    }}
    QSpinBox::up-arrow {{
        {arrow_up}
        width: 10px;
        height: 10px;
    }}
    QSpinBox::down-arrow {{
        {arrow_down}
        width: 10px;
        height: 10px;
    }}

    /* ═══════════════════════════════════════════════════════════
       Slider
       ═══════════════════════════════════════════════════════════ */
    QSlider::groove:horizontal {{
        height: 4px;
        border-radius: 2px;
        background: {c['border_light']};
    }}
    QSlider::sub-page:horizontal {{
        height: 4px;
        border-radius: 2px;
        background: {c['accent']};
    }}
    QSlider::handle:horizontal {{
        width: 12px;
        height: 12px;
        margin: -6px 0;      /* (alur 4px - total 16px) / 2 */
        border-radius: 8px;
        background: {c['accent']};
        border: 2px solid {c['bg_light']};
    }}
    QSlider::handle:horizontal:hover {{
        background: {c['accent_hover']};
    }}
    QSlider::handle:horizontal:pressed {{
        background: {c['accent']};
        border-color: {c['accent_soft']};
    }}
    QSlider::groove:horizontal:disabled, QSlider::sub-page:horizontal:disabled {{
        background: {c['border']};
    }}
    QSlider::handle:horizontal:disabled {{
        background: {c['muted']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Scroll area
       ═══════════════════════════════════════════════════════════ */
    QScrollArea {{
        border: none;
        background: transparent;
    }}

    QFrame#BookmarkBar {{
        background-color: {c['toolbar']};
        border: none;
        border-bottom: 1px solid {c['accent_subtle']};
    }}

    /* ═══════════════════════════════════════════════════════════
       Dialog buttons
       ═══════════════════════════════════════════════════════════ */
    QDialogButtonBox QPushButton {{
        min-width: 80px;
    }}

    /* ═══════════════════════════════════════════════════════════
       Tooltips
       ═══════════════════════════════════════════════════════════ */
    QToolTip {{
        background-color: {c['bg_lighter']};
        color: {c['text']};
        border: 1px solid {c['accent_subtle']};
        padding: 4px 8px;
        border-radius: 4px;
    }}

    /* ═══════════════════════════════════════════════════════════
       Scrollbar
       ═══════════════════════════════════════════════════════════ */
    QScrollBar:vertical {{
        background: {c['bg']};
        width: 10px;
        margin: 0;
        border: none;
    }}
    QScrollBar::handle:vertical {{
        background: {c['border']};
        min-height: 24px;
        border-radius: 5px;
        margin: 2px 1px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {c['accent']};
    }}
    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0;
        background: transparent;
        border: none;
    }}
    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {{
        background: transparent;
    }}

    QScrollBar:horizontal {{
        background: {c['bg']};
        height: 10px;
        margin: 0;
        border: none;
    }}
    QScrollBar::handle:horizontal {{
        background: {c['border']};
        min-width: 24px;
        border-radius: 5px;
        margin: 1px 2px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {c['accent']};
    }}
    QScrollBar::add-line:horizontal,
    QScrollBar::sub-line:horizontal {{
        width: 0;
        background: transparent;
        border: none;
    }}
    QScrollBar::add-page:horizontal,
    QScrollBar::sub-page:horizontal {{
        background: transparent;
    }}
    """
    k = c.get("shape", 1.0)       # sudut 2px (garis tipis) dibiarkan
    return re.sub(
        r"border-radius:\s*(\d+)px",
        lambda m: m.group(0) if m.group(1) == "2" else f"border-radius: {round(int(m.group(1)) * k)}px",
        css,
    )


def build_palette(theme: str = "dark") -> QPalette:
    """Qt palette fallback when stylesheet doesn't apply to some widget."""
    c = THEMES.get(theme, THEMES["dark"])
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(c["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(c["bg_light"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(c["bg"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(c["bg_light"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(c["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(c["bg_lighter"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(c["text"]))
    return pal


def apply_theme(theme_name: str) -> None:
    """Apply theme to the whole application (all top-level windows)."""
    app = QApplication.instance()
    if app is None:
        return

    global _current_theme
    _current_theme = theme_name if theme_name in THEMES else "dark"
    app.setStyleSheet(build_stylesheet(theme_name))
    app.setPalette(build_palette(theme_name))

    style = app.style()
    if style is not None:
        for widget in app.allWidgets():
            try:
                style.unpolish(widget)
                style.polish(widget)
                widget.update()
            except RuntimeError:
                continue