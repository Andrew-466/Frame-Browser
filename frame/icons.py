"""SVG icons + renderer ke QIcon dengan cache. DPI-aware."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QStyle

from .core import data_dir, log

SVG_BACK = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M16.46 4.11a1 1 0 0 0-1.04.07l-10 7a.997.997 0 0 0 0 1.64l10 7c.17.12.37.18.57.18a.997.997 0 0 0 1-1V5c0-.37-.21-.71-.54-.89ZM15 17.08 7.74 12 15 6.92z"/></svg>"""
SVG_FORWARD = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="m18.57 11.18-10-7c-.31-.21-.7-.24-1.04-.07-.33.17-.54.51-.54.89v14c0 .37.21.71.54.89.15.08.3.11.46.11.2 0 .4-.06.57-.18l10-7a.997.997 0 0 0 0-1.64ZM9 17.08V6.92L16.26 12z"/></svg>"""
SVG_RELOAD = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M21.21 8.11c-.25-.59-.56-1.16-.92-1.7-.36-.53-.77-1.03-1.22-1.48s-.95-.86-1.48-1.22c-.54-.36-1.11-.67-1.7-.92-.6-.26-1.24-.45-1.88-.58-1.32-.27-2.71-.27-4.03 0-.64.13-1.27.33-1.88.58-.59.25-1.16.56-1.7.92-.53.36-1.03.77-1.48 1.22-.17.17-.32.35-.48.52L1.99 3v6h6L5.86 6.87c.15-.18.31-.36.48-.52.36-.36.76-.69 1.18-.98.43-.29.89-.54 1.36-.74.48-.2.99-.36 1.5-.47a8 8 0 0 1 4.73.47c.47.2.93.45 1.36.74.42.29.82.62 1.18.98s.69.76.98 1.18c.29.43.54.89.74 1.36.2.48.36.99.47 1.5.11.53.16 1.07.16 1.61a7.85 7.85 0 0 1-.63 3.11c-.2.47-.45.93-.74 1.36-.29.42-.62.82-.98 1.18s-.76.69-1.18.98c-.43.29-.89.54-1.36.74-.48.2-.99.36-1.5.47a8 8 0 0 1-4.73-.47c-.47-.2-.93-.45-1.36-.74-.42-.29-.82-.62-1.18-.98s-.69-.76-.98-1.18c-.29-.43-.54-.89-.74-1.36-.2-.48-.36-.99-.47-1.5A8 8 0 0 1 3.99 12h-2c0 .68.07 1.36.2 2.01.13.64.33 1.27.58 1.88.25.59.56 1.16.92 1.7.36.53.77 1.03 1.22 1.48s.95.86 1.48 1.22c.54.36 1.11.67 1.7.92.6.26 1.24.45 1.88.58.66.13 1.34.2 2.01.2s1.35-.07 2.01-.2c.64-.13 1.27-.33 1.88-.58.59-.25 1.16-.56 1.7-.92.53-.36 1.03-.77 1.48-1.22s.86-.95 1.22-1.48c.36-.54.67-1.11.92-1.7.26-.6.45-1.24.58-1.88.13-.66.2-1.33.2-2.01s-.07-1.36-.2-2.01c-.13-.64-.33-1.27-.58-1.88Z"/></svg>"""
SVG_HOME = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M3 13h1v7c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2v-7h1c.4 0 .77-.24.92-.62.15-.37.07-.8-.22-1.09l-8.99-9a.996.996 0 0 0-1.41 0l-9.01 9c-.29.29-.37.72-.22 1.09s.52.62.92.62Zm9-8.59 6 6V20H6v-9.59z"/></svg>"""
SVG_ENTER = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M18 12c0 1.65-1.35 3-3 3H9v-3l-5 4 5 4v-3h6c2.76 0 5-2.24 5-5V4h-2z"/></svg>"""
SVG_STAR_OUTLINE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M22 9.24l-7.19-.62L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21 12 17.27 18.18 21l-1.63-7.03L22 9.24zM12 15.4l-3.76 2.27 1-4.28-3.32-2.88 4.38-.38L12 6.1l1.71 4.04 4.38.38-3.32 2.88 1 4.28L12 15.4z"/></svg>"""
SVG_STAR_FILLED = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z"/></svg>"""
SVG_DOWNLOAD = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M11 3h2v8.17l2.59-2.58L17 10l-5 5-5-5 1.41-1.41L11 11.17z"/><path d="M4 17h2v3h12v-3h2v3c0 1.1-.9 2-2 2H6c-1.1 0-2-.9-2-2z"/></svg>"""
SVG_MENU = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M3 6h18v2H3zM3 11h18v2H3zM3 16h18v2H3z"/></svg>"""
SVG_SEARCH = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0A4.5 4.5 0 1 1 14 9.5 4.5 4.5 0 0 1 9.5 14z"/></svg>"""
SVG_LOCK = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M12 1C9.24 1 7 3.24 7 6v3H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V11c0-1.1-.9-2-2-2h-1V6c0-2.76-2.24-5-5-5zm-3 5c0-1.66 1.34-3 3-3s3 1.34 3 3v3H9V6zm3 8c1.1 0 2 .9 2 2 0 .74-.4 1.38-1 1.72V19c0 .55-.45 1-1 1s-1-.45-1-1v-1.28c-.6-.35-1-.98-1-1.72 0-1.1.9-2 2-2z"/></svg>"""
SVG_INSECURE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M1 21h22L12 2 1 21zm12-3h-2v-2h2v2zm0-4h-2v-4h2v4z"/></svg>"""
SVG_INFO = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M11 7h2v2h-2zm0 4h2v6h-2zm1-9C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z"/></svg>"""
SVG_CLOSE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>"""
SVG_ARROW_UP = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M7.41 15.41 12 10.83l4.59 4.58L18 14l-6-6-6 6z"/></svg>"""
SVG_ARROW_DOWN = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z"/></svg>"""
SVG_CHEVRON_RIGHT = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="currentColor" viewBox="0 0 24 24"><path d="M10 6 8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z"/></svg>"""

def _stroke(inner: str, color: str = "currentColor", width: float = 2) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="{width}" stroke-linecap="round" '
        f'stroke-linejoin="round">{inner}</svg>'
    )


# Ikon aksi unduhan (gaya garis, warna mengikuti `color`).
SVG_PAUSE = _stroke('<line x1="9" y1="5" x2="9" y2="19"/><line x1="15" y1="5" x2="15" y2="19"/>', width=2.6)
SVG_PLAY = _stroke('<polygon points="7 4 19 12 7 20 7 4" fill="currentColor"/>')
SVG_RETRY = _stroke('<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>')
SVG_FOLDER = _stroke('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>')
# Ikon alat toolbar (gaya garis, bentuk dari set Lucide, lisensi ISC).
SVG_TRANSLATE = _stroke('<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>')
SVG_PICKER = _stroke('<path d="m2 22 1-1h3l9-9"/><path d="M3 21v-3l9-9"/><path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3z"/>')
SVG_RULER = _stroke('<path d="M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.41 2.41 0 0 1 0-3.4l2.6-2.6a2.41 2.41 0 0 1 3.4 0Z"/><path d="m14.5 12.5 2-2"/><path d="m11.5 9.5 2-2"/><path d="m8.5 6.5 2-2"/><path d="m17.5 15.5 2-2"/>')
SVG_KEY = _stroke('<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5" fill="currentColor"/>')
SVG_PENCIL = _stroke('<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>')
SVG_USER = _stroke('<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>')
SVG_TIMER = _stroke('<line x1="10" x2="14" y1="2" y2="2"/><line x1="12" x2="15" y1="14" y2="11"/><circle cx="12" cy="14" r="8"/>')
SVG_FIND = _stroke('<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>')
SVG_LOCK_LINE = _stroke('<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>')
SVG_EYE = _stroke('<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>')
SVG_EYE_OFF = _stroke('<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>')
SVG_UPLOAD = _stroke('<path d="M12 3v12"/><path d="m17 8-5-5-5 5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>')
SVG_EXPORT = _stroke('<path d="M12 15V3"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>')
SVG_PLAY = _stroke('<path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"/>')
SVG_PAUSE = _stroke('<rect x="14" y="3" width="5" height="18" rx="1"/><rect x="5" y="3" width="5" height="18" rx="1"/>')
SVG_MINI = _stroke('<path d="M21 9V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v10c0 1.1.9 2 2 2h4"/><rect width="10" height="7" x="12" y="13" rx="2"/>')
SVG_EXPAND = _stroke('<path d="M15 3h6v6"/><path d="m21 3-7 7"/><path d="m3 21 7-7"/><path d="M9 21H3v-6"/>')
SVG_NOTE = _stroke('<path d="M15.5 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8.5z"/><path d="M15 3v6h6"/>')
SVG_TOOLS = _stroke('<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94z"/>')
SVG_OPEN_FILE = _stroke('<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>')

# Ikon editor catatan — Lucide (https://lucide.dev, lisensi ISC; juga ada di svgrepo.com).
SVG_BOLD = _stroke('<path d="M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8"/>')
SVG_ITALIC = _stroke('<line x1="19" x2="10" y1="4" y2="4"/><line x1="14" x2="5" y1="20" y2="20"/><line x1="15" x2="9" y1="4" y2="20"/>')
SVG_LIST = _stroke('<path d="M3 5h.01"/><path d="M3 12h.01"/><path d="M3 19h.01"/><path d="M8 5h13"/><path d="M8 12h13"/><path d="M8 19h13"/>')
SVG_LIST_ORDERED = _stroke('<path d="M11 5h10"/><path d="M11 12h10"/><path d="M11 19h10"/><path d="M4 4h1v5"/><path d="M4 9h2"/><path d="M6.5 20H3.4c0-1 2.6-1.925 2.6-3.5a1.5 1.5 0 0 0-2.6-1.02"/>')
SVG_PLUS = _stroke('<path d="M5 12h14"/><path d="M12 5v14"/>')
SVG_COPY = _stroke('<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>')
SVG_SAVE = _stroke('<path d="M12 15V3"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>')
SVG_FOLDER_OPEN = _stroke('<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>')
SVG_APP_WINDOW = _stroke('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M10 4v4"/><path d="M2 8h20"/><path d="M6 4v4"/>')
SVG_TRASH = _stroke('<path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>')
SVG_SLIDERS = _stroke('<path d="M10 5H3"/><path d="M12 19H3"/><path d="M14 3v4"/><path d="M16 17v4"/><path d="M21 12h-9"/><path d="M21 19h-5"/><path d="M21 5h-7"/><path d="M8 10v4"/><path d="M8 12H3"/>')
SVG_SHIELD = _stroke('<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>')
SVG_GAUGE = _stroke('<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>')
SVG_SUN = _stroke('<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>')
SVG_MOON = _stroke('<path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/>')
SVG_LANGUAGES = _stroke('<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>')

# ═══════════════════════════════════════════════════════════════════════
#  Ikon standar Qt (system style) — fallback bila SVG/PNG tidak tersedia
# ═══════════════════════════════════════════════════════════════════════

_STANDARD_MAP: dict[str, QStyle.StandardPixmap] = {
    "back": QStyle.StandardPixmap.SP_ArrowBack,
    "forward": QStyle.StandardPixmap.SP_ArrowForward,
    "reload": QStyle.StandardPixmap.SP_BrowserReload,
    "home": QStyle.StandardPixmap.SP_DirHomeIcon,
    "close": QStyle.StandardPixmap.SP_DialogCloseButton,
    "dialog-ok": QStyle.StandardPixmap.SP_DialogOkButton,
    "dialog-cancel": QStyle.StandardPixmap.SP_DialogCancelButton,
    "dialog-yes": QStyle.StandardPixmap.SP_DialogYesButton,
    "dialog-no": QStyle.StandardPixmap.SP_DialogNoButton,
    "folder": QStyle.StandardPixmap.SP_DirIcon,
    "file": QStyle.StandardPixmap.SP_FileIcon,
    "computer": QStyle.StandardPixmap.SP_ComputerIcon,
    "trash": QStyle.StandardPixmap.SP_TrashIcon,
    "media-play": QStyle.StandardPixmap.SP_MediaPlay,
    "media-pause": QStyle.StandardPixmap.SP_MediaPause,
    "media-stop": QStyle.StandardPixmap.SP_MediaStop,
    "apply": QStyle.StandardPixmap.SP_DialogApplyButton,
    "reset": QStyle.StandardPixmap.SP_BrowserStop,
    "search": QStyle.StandardPixmap.SP_FileDialogContentsView,
    "message-info": QStyle.StandardPixmap.SP_MessageBoxInformation,
    "message-warning": QStyle.StandardPixmap.SP_MessageBoxWarning,
    "message-critical": QStyle.StandardPixmap.SP_MessageBoxCritical,
    "message-question": QStyle.StandardPixmap.SP_MessageBoxQuestion,
}


def standard_icon(name: str, size: int = 24) -> QIcon | None:
    """Ikon standar Qt (native OS style) untuk `name`. None kalau tidak ada."""
    sp = _STANDARD_MAP.get(name)
    if sp is None:
        return None
    style = QApplication.style()
    if style is None:
        return None
    return style.standardIcon(sp, None, None)


# ── Ikon PNG buatan sendiri (frame/data/icons/<Nama>@2x.png) ─────────
# Berkas PNG berupa topeng putih-transparan 48x48 (= 24 px @2x). Saat
# dipakai, topeng diwarnai sesuai tema, sama seperti SVG `currentColor`.
# Kunci = SVG bawaan, sehingga semua pemanggil `icon_from_svg(SVG_X, ...)`
# otomatis memakai PNG. Bila PNG hilang/rusak, SVG bawaan dipakai lagi.
_ICON_DIR = Path(__file__).parent / "data" / "icons"
_PNG_FOR_SVG: dict[str, str] = {
    SVG_BACK: "Back", SVG_FORWARD: "Forward", SVG_RELOAD: "Reload",
    SVG_HOME: "Home", SVG_DOWNLOAD: "Download", SVG_LOCK: "Lock",
    SVG_MENU: "Menu", SVG_STAR_FILLED: "Star_Filled",
    SVG_STAR_OUTLINE: "Star_Outline", SVG_TRANSLATE: "Translate",
    SVG_PICKER: "Picker", SVG_RULER: "Ruler", SVG_NOTE: "Note",
    SVG_TOOLS: "Tools",
}


@lru_cache(maxsize=32)
def _png_source(name: str) -> QPixmap | None:
    pm = QPixmap(str(_ICON_DIR / f"{name}@2x.png"))
    if pm.isNull():
        return None
    # Qt menganggap nama berakhiran "@2x" sebagai dpr 2 (ukuran logis 24x24).
    # Kita ingin piksel apa adanya (48x48) karena skala dihitung sendiri di
    # bawah; tanpa ini glyph tergambar separuh ukuran di pojok kiri-atas.
    pm.setDevicePixelRatio(1.0)
    return pm


@lru_cache(maxsize=32)
def _png_cropped(name: str) -> QPixmap | None:
    """PNG dipotong ke isi gambarnya (+2 px @2x) dan dijadikan persegi di
    tengah. Dipakai untuk ukuran kecil (<= 20 px) agar glyph tidak
    tenggelam di ruang kosong tepi kanvas 24x24."""
    src = _png_source(name)
    if src is None:
        return None
    img = src.toImage()
    w, h = img.width(), img.height()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if img.pixelColor(x, y).alpha() > 24:
                xs.append(x)
                ys.append(y)
    if not xs:
        return src
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    side = max(x1 - x0, y1 - y0) + 1 + 4          # +2 px tiap sisi
    cx, cy = (x0 + x1 + 1) / 2, (y0 + y1 + 1) / 2
    left, top = int(round(cx - side / 2)), int(round(cy - side / 2))
    out = QPixmap(side, side)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(-left, -top, src)
    p.end()
    return out


def _tinted_png_icon(name: str, color: str, size: int, dpr: float) -> QIcon | None:
    src = _png_cropped(name) if size <= 20 else _png_source(name)
    if src is None:
        return None
    physical = max(1, int(round(size * dpr)))
    scaled = src.scaled(
        physical, physical,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    out = QPixmap(scaled.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, scaled)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), QColor(color))
    p.end()
    out.setDevicePixelRatio(dpr)
    return QIcon(out)


# Ikon jenis file: kotak berwarna membulat + glyph putih.
_KIND_GLYPHS = {
    "archive": '<rect x="5" y="5" width="14" height="4" rx="1"/><path d="M6 9v8a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V9"/><path d="M10.5 13h3"/>',
    "image": '<rect x="5" y="5" width="14" height="14" rx="2"/><circle cx="9.5" cy="9.5" r="1.4"/><path d="m19 15-3.2-3.2a1.6 1.6 0 0 0-2.3 0L7 18"/>',
    "video": '<polygon points="9 7 17 12 9 17 9 7" fill="#ffffff"/>',
    "audio": '<path d="M10 17V7l8-1.5V15"/><circle cx="8" cy="17" r="2"/><circle cx="16" cy="15" r="2"/>',
    "doc": '<path d="M14 4H8a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V8z"/><path d="M14 4v4h4"/><path d="M9 13h6"/><path d="M9 16.5h6"/>',
    "exec": '<polyline points="7 8 11 12 7 16"/><line x1="13" y1="16" x2="17" y2="16"/>',
    "other": '<path d="M14 4H8a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V8z"/><path d="M14 4v4h4"/>',
}
# Warna tile per jenis (cukup kontras di tema gelap maupun terang).
_KIND_COLORS = {
    "archive": "#d9922b", "image": "#2fa57a", "video": "#8b5cf6",
    "audio": "#e0527f", "doc": "#4f7cf0", "exec": "#e5534b",
    "other": "#7b8494",
}


def _kind_svg(kind: str) -> str:
    kind = kind if kind in _KIND_GLYPHS else "other"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24"><defs><linearGradient id="g" x1="0" y1="0" '
        'x2="1" y2="1"><stop offset="0" stop-color="#ffffff" '
        'stop-opacity="0.22"/><stop offset="1" stop-color="#000000" '
        'stop-opacity="0.12"/></linearGradient></defs>'
        f'<rect width="24" height="24" rx="6.5" fill="{_KIND_COLORS[kind]}"/>'
        '<rect width="24" height="24" rx="6.5" fill="url(#g)"/>'
        '<g fill="none" stroke="#ffffff" stroke-width="1.7" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f'{_KIND_GLYPHS[kind]}</g></svg>'
    )


def file_icon(kind: str, size: int = 16) -> QIcon:
    """Ikon tile berwarna untuk jenis file unduhan."""
    return icon_from_svg(_kind_svg(kind), color="#000000", size=size)


_icon_cache: dict = {}


def _current_dpr() -> float:
    """Device pixel ratio layar utama. Fallback ke 1.0 kalau QApplication
    belum ada."""
    app = QApplication.instance()
    if app is None:
        return 1.0
    screen = app.primaryScreen()
    if screen is None:
        return 1.0
    try:
        return max(1.0, float(screen.devicePixelRatio()))
    except (AttributeError, RuntimeError):
        return 1.0


def icon_from_svg(svg_code: str, color: str = "#000000", size: int = 24) -> QIcon:
    """Render SVG jadi QIcon, DPI-aware."""
    dpr = _current_dpr()
    key = (hash(svg_code), color, size, dpr)
    if key in _icon_cache:
        return _icon_cache[key]

    png_name = _PNG_FOR_SVG.get(svg_code)
    if png_name is not None:
        png_icon = _tinted_png_icon(png_name, color, size, dpr)
        if png_icon is not None:
            _icon_cache[key] = png_icon
            return png_icon

    svg_code = svg_code.replace("currentColor", color)
    ba = QByteArray(svg_code.encode("utf-8"))
    renderer = QSvgRenderer(ba)

    physical = max(1, int(round(size * dpr)))
    pixmap = QPixmap(physical, physical)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(dpr)

    icon = QIcon(pixmap)
    _icon_cache[key] = icon
    return icon


@lru_cache(maxsize=16)
def spinner_frames(
    color: str = "#8ab4f8",
    size: int = 16,
    frame_count: int = 8,
) -> tuple:
    """Pre-render a rotating arc spinner as a tuple of QIcons.

    - `color` — accent color (biasanya THEMES[theme]["accent"])
    - `size`  — logical pixels (harus sama dengan setIconSize tab bar)
    - `frame_count` — number of rotation frames (8 = smooth enough)

    Returns a tuple (not list) so `@lru_cache` can hash the result.
    Each frame is a 270° arc rotated by `360/frame_count` degrees.
    """
    dpr = _current_dpr()
    physical = max(1, int(round(size * dpr)))
    stroke = max(2, int(round(2 * dpr)))
    margin = max(2, int(round(2.5 * dpr)))

    color_obj = QColor(color)
    rect = QRectF(
        margin, margin,
        physical - 2 * margin,
        physical - 2 * margin,
    )

    frames = []
    for i in range(frame_count):
        # Qt angles are in 1/16th of a degree, counterclockwise from
        # 3 o'clock. We sweep 270° and rotate the start clockwise.
        start_deg = 90 - (360 * i / frame_count)
        start_angle = int(start_deg * 16)
        span_angle = int(270 * 16)

        pix = QPixmap(physical, physical)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color_obj)
        pen.setWidth(stroke)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, start_angle, span_angle)
        p.end()
        pix.setDevicePixelRatio(dpr)
        frames.append(QIcon(pix))

    return tuple(frames)

# ══════════════════════════════════════════════════════════════════════
#  QSS image helpers — render SVG → PNG file path
# ══════════════════════════════════════════════════════════════════════
_CHECK_SVG_TPL = (
    '<svg xmlns="http://www.w3.org/2000/svg" '
    'viewBox="0 0 {size} {size}" width="{size}" height="{size}">'
    '<path fill="none" stroke="{color}" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round" '
    'd="M3.5 8.5 L6.5 11.5 L12.5 4.5"/></svg>'
)

# Panah kecil (viewBox 12x12) untuk dropdown combo & tombol spin di QSS.
_CHEVRON_TPL = (
    '<svg xmlns="http://www.w3.org/2000/svg" '
    'viewBox="0 0 {{size}} {{size}}" width="{{size}}" height="{{size}}">'
    '<path fill="none" stroke="{{color}}" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" d="{path}"/></svg>'
)
_CHEVRON_DOWN_SVG = _CHEVRON_TPL.format(path="M3 4.5 L6 7.5 L9 4.5")
_CHEVRON_UP_SVG = _CHEVRON_TPL.format(path="M3 7.5 L6 4.5 L9 7.5")


@lru_cache(maxsize=32)
def _svg_to_png_path(
    svg_template: str, color: str, size: int, prefix: str
) -> str:
    """Render SVG template → PNG file, return path dengan forward-slash.

    PNG di-render pada 2× resolusi supaya QSS scale-down tetap tajam
    di Hi-DPI. Cached per (template, color, size, prefix).
    """
    try:
        cache_dir = data_dir() / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("Cannot create icon cache folder: %s", exc)
        return ""

    key = hashlib.md5(
        f"{prefix}:{color}:{size}".encode("utf-8")
    ).hexdigest()[:10]
    png_path = cache_dir / f"{prefix}_{key}.png"

    if not png_path.exists():
        svg = svg_template.format(color=color, size=size)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        scale = 2
        physical = size * scale
        pixmap = QPixmap(physical, physical)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        if not pixmap.save(str(png_path), "PNG"):
            log.warning("Failed to save %s PNG to %s", prefix, png_path)
            return ""

    return str(png_path).replace("\\", "/")


def check_png_path(color: str, size: int = 16) -> str:
    """Checkmark PNG untuk `QCheckBox::indicator:checked` `image:`."""
    return _svg_to_png_path(_CHECK_SVG_TPL, color, size, "check")


_SWITCH_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 20" '
    'width="36" height="20"><rect width="36" height="20" rx="10" '
    'fill="{track}"/><circle cx="{cx}" cy="10" r="7" fill="{knob}"/></svg>'
)


@lru_cache(maxsize=32)
def switch_png_path(on: bool, track: str, knob: str) -> str:
    """Saklar 36x20 untuk `QCheckBox::indicator` (PNG 2x agar tajam)."""
    try:
        cache_dir = data_dir() / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("Cannot create icon cache folder: %s", exc)
        return ""
    key = hashlib.md5(f"switch:{int(on)}:{track}:{knob}".encode()).hexdigest()[:10]
    png_path = cache_dir / f"switch_{key}.png"
    if not png_path.exists():
        svg = _SWITCH_SVG.format(track=track, knob=knob, cx=26 if on else 10)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pixmap = QPixmap(72, 40)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        if not pixmap.save(str(png_path), "PNG"):
            log.warning("Failed to save switch PNG to %s", png_path)
            return ""
    return str(png_path).replace("\\", "/")


def chevron_png_path(direction: str, color: str) -> str:
    """Panah 12 px ("up"/"down") untuk `QComboBox::down-arrow` dst."""
    tpl = _CHEVRON_UP_SVG if direction == "up" else _CHEVRON_DOWN_SVG
    return _svg_to_png_path(tpl, color, 12, f"chev_{direction}")


def clear_icon_cache() -> None:
    _icon_cache.clear()
    spinner_frames.cache_clear()
    _svg_to_png_path.cache_clear()