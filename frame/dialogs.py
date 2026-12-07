"""All dialogs: Bookmarks, History, Downloads, Settings."""
from __future__ import annotations

from collections import deque
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QUrl, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PyQt6.QtWebEngineCore import QWebEngineProfile
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSizePolicy, QSlider,
    QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QToolButton,
    QHeaderView, QAbstractItemView, QVBoxLayout, QWidget,
)

from .adblock import EasyListDownloader
from .core import (
    DEFAULT_HOME, SEARCH_ENGINES, detect_total_ram_gb, fmt_time, log,
)
from .download_item import DownloadItemWidget
from .icons import (
    SVG_EXPORT, SVG_EYE, SVG_EYE_OFF, SVG_FIND, SVG_UPLOAD, SVG_GAUGE, SVG_KEY, SVG_LANGUAGES, SVG_LOCK_LINE, SVG_MOON, SVG_PENCIL, SVG_PLUS,
    SVG_SHIELD, SVG_SLIDERS, SVG_SUN, SVG_TIMER, SVG_TRASH, SVG_USER,
    icon_from_svg,
)
from . import totp
from .switch import Switch as QCheckBox
from .vault import (
    PROTECTION_DEVICE, PROTECTION_PASSWORD, Credential, Vault, VaultError, VaultLocked,
)
from .theme import NEWTAB_ANIMS, THEME_LABELS, THEMES, apply_theme, current_colors
from .theme_picker import ThemeGallery
from .offline import ModelStore
from .offline_ui import TranslationBox
from .translate import normalize_server


# Neutral secondary text color — readable on dark (#202124) and light (#f1f3f4).
_MUTED = "#808080"


# ══════════════════════════════════════════════════════════════════════
#  Base list dialog (bookmarks / history share this)
# ══════════════════════════════════════════════════════════════════════
class _ListDialog(QDialog):
    open_requested = pyqtSignal(QUrl)

    def __init__(self, store, title, placeholder, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(title)
        self.resize(620, 460)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        open_btn = QPushButton("Open"); open_btn.clicked.connect(self._open_selected)
        del_btn = QPushButton("Delete"); del_btn.clicked.connect(self._delete_selected)
        close_btn = QPushButton("Close"); close_btn.clicked.connect(self.close)
        row.addWidget(open_btn); row.addWidget(del_btn)
        row.addStretch(1); row.addWidget(close_btn)
        lay.addLayout(row)

        self.refresh()

    def refresh(self) -> None:
        needle = self.search.text().strip().lower()
        self.list.clear()
        items = self._items()
        for it in reversed(items):
            if needle and not self._matches(needle, it):
                continue
            item = QListWidgetItem(self._display(it))
            item.setData(Qt.ItemDataRole.UserRole, it["url"])
            item.setToolTip(it["url"])
            self.list.addItem(item)
        if self.list.count() == 0:
            self.list.addItem(QListWidgetItem("No entries yet."))

    def _items(self) -> list[dict]:
        raise NotImplementedError

    def _matches(self, needle: str, it: dict) -> bool:
        return (needle in it["title"].lower()
                or needle in it["url"].lower())

    def _display(self, it: dict) -> str:
        return f"{it['title']}\n{it['url']}"

    def _open_item(self, item):
        url = item.data(Qt.ItemDataRole.UserRole)
        if url:
            self.open_requested.emit(QUrl(url))

    def _open_selected(self):
        item = self.list.currentItem()
        if item:
            self._open_item(item)

    def _delete_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if url:
            self.store.remove_bookmark(url)


# ══════════════════════════════════════════════════════════════════════
#  Wheel-safe slider
# ══════════════════════════════════════════════════════════════════════
class _WheelSafeSlider(QSlider):
    """QSlider yang tidak responsif terhadap scroll touchpad kecuali fokus.

    Saat tidak fokus: wheel event di-continue ke parent (QScrollArea)
    supaya scroll halaman tetap jalan.
    Saat fokus (user klik dulu): wheel berfungsi normal.
    """

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()
            parent = self.parent()
            if parent is not None:
                parent.event(event)


# ══════════════════════════════════════════════════════════════════════
#  Bookmarks
# ══════════════════════════════════════════════════════════════════════
class BookmarksDialog(_ListDialog):
    def __init__(self, store, parent=None) -> None:
        super().__init__(store, "Bookmarks", "Search bookmarks…", parent)
        self.store.bookmarks_changed.connect(self.refresh)

    def _items(self) -> list[dict]:
        return self.store.bookmarks

    def _delete_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if url:
            self.store.remove_bookmark(url)
            self.refresh()


# ══════════════════════════════════════════════════════════════════════
#  History
# ══════════════════════════════════════════════════════════════════════
class HistoryDialog(_ListDialog):
    def __init__(self, store, parent=None) -> None:
        super().__init__(store, "Browsing History", "Search history…", parent)

    def _items(self) -> list[dict]:
        return list(self.store.history)

    def _matches(self, needle: str, it: dict) -> bool:
        return super()._matches(needle, it) or needle in fmt_time(it["time"])

    def _display(self, it: dict) -> str:
        return f"{it['title']}\n{it['url']}\n{fmt_time(it['time'])}"

    def _delete_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if not url:
            return
        self.store.history = deque(
            (h for h in self.store.history if h["url"] != url),
            maxlen=self.store.MAX_HISTORY,
        )
        self.store.save()
        self.refresh()

    def _clear_all(self):
        if QMessageBox.question(
            self, "Delete history", "Delete all browsing history?"
        ) == QMessageBox.StandardButton.Yes:
            self.store.clear_history()
            self.refresh()


# ══════════════════════════════════════════════════════════════════════
#  Downloads
# ══════════════════════════════════════════════════════════════════════
class DownloadsDialog(QDialog):
    def __init__(self, parent=None, manager=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Downloads")
        self.resize(560, 440)
        self.items: list[DownloadItemWidget] = []
        self._manager = manager

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 8)
        lay.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Downloads")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        header.addWidget(title); header.addStretch(1)
        clear_btn = QPushButton("Clear finished")
        clear_btn.clicked.connect(self.clear_finished)
        header.addWidget(clear_btn)
        lay.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self.vbox = QVBoxLayout(container)
        self.vbox.setContentsMargins(0, 0, 8, 0)
        self.vbox.setSpacing(8); self.vbox.addStretch(1)
        self.scroll.setWidget(container)
        lay.addWidget(self.scroll, 1)

        self.empty_label = QLabel("No downloads yet.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {_MUTED};")
        self.vbox.insertWidget(0, self.empty_label)

        # Ringkasan di bawah daftar: "2 downloading · 3 queued · 4 done".
        self.summary = QLabel("")
        self.summary.setStyleSheet(f"font-size: 11px; color: {_MUTED};")
        lay.addWidget(self.summary)

        self._timer = QTimer(self)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        if self._manager is not None:
            self._manager.changed.connect(self._on_manager_changed)

    def add_download(self, req, show: bool = True) -> None:
        self.empty_label.hide()
        w = DownloadItemWidget(req, self._manager)
        self.vbox.insertWidget(self.vbox.count() - 1, w)
        self.items.append(w)
        self._update_summary()
        if show:
            self.show(); self.raise_(); self.activateWindow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._tick()        # segarkan segera setelah dibuka

    def _on_manager_changed(self) -> None:
        if self.isVisible():
            for w in self.items:
                w._refresh()
        self._update_summary()

    def _tick(self):
        # Dialog tersembunyi tidak perlu menggambar ulang tiap baris.
        if self.isVisible():
            for w in list(self.items):
                w.tick()
        self._update_summary()

    def _update_summary(self) -> None:
        counts: dict[str, int] = {}
        for w in self.items:
            counts[w.status_key()] = counts.get(w.status_key(), 0) + 1
        labels = (
            ("downloading", "downloading"), ("retrying", "reconnecting"),
            ("queued", "queued"), ("paused", "paused"), ("done", "done"),
            ("failed", "failed"), ("cancelled", "cancelled"),
        )
        parts = [f"{counts[k]} {txt}" for k, txt in labels if counts.get(k)]
        self.summary.setText(" · ".join(parts))

    def clear_finished(self):
        for w in list(self.items):
            if w.is_finished():
                self.vbox.removeWidget(w)
                w.setParent(None); w.deleteLater()
                self.items.remove(w)
                if self._manager is not None:
                    self._manager.forget(w.req)
        if not self.items:
            self.empty_label.show()
        self._update_summary()


# ══════════════════════════════════════════════════════════════════════
#  Settings
# ══════════════════════════════════════════════════════════════════════
def _theme_swatch(key: str) -> QIcon:
    """Kotak bulat kecil: separuh warna latar tema, separuh aksen."""
    c = THEMES[key]
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(c["border_light"]))
    p.setBrush(QColor(c["bg"]))
    p.drawEllipse(2, 2, 28, 28)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c["accent"]))
    p.drawPie(2, 2, 28, 28, 45 * 16, -180 * 16)
    p.end()
    return QIcon(pm)


_PAGE_ICONS = {
    "General": SVG_SLIDERS, "Privacy": SVG_SHIELD, "Performance": SVG_GAUGE,
    "Window Glow": SVG_SUN, "Sleeping Tabs": SVG_MOON, "Translation": SVG_LANGUAGES,
}


class SettingsDialog(QDialog):
    settings_saved = pyqtSignal()

    def __init__(self, store, profile: QWebEngineProfile, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.profile = profile
        self.setWindowTitle("Settings")

        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(920, max(720, avail.width() - 100))
            h = min(860, max(520, avail.height() - 120))
            self.resize(w, h)
        else:
            self.resize(780, 760)
        self.setMinimumSize(720, 520)

        self._old_low_end = store.settings.get("low_end_mode", False)
        self._old_aggr = store.settings.get("aggressive_process_mode", True)
        self._old_gpu = store.settings.get("hardware_acceleration", True)

        s = store.settings
        glow_mode = s.get("window_glow", "rgb")
        self._initial_theme = s.get("theme", "dark")
        self._initial_glow = {
            "enabled": glow_mode != "off",
            "mode": glow_mode if glow_mode in ("rgb", "static") else "rgb",
            "width": s.get("window_glow_width", 1),
            "taper": s.get("window_glow_taper", 0.4),
            "light_style": s.get("window_glow_light_style", "solid"),
            "light_sat": s.get("window_glow_light_sat", 0.95),
            "light_lightness": s.get("window_glow_light_lightness", 0.32),
        }
        self._dirty = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        # Daftar kategori di kiri, satu halaman per kategori di kanan.
        body = QHBoxLayout()
        body.setSpacing(16)
        self._nav = QListWidget()
        self._nav.setObjectName("SettingsNav")
        self._nav.setFixedWidth(180)
        self._nav.setIconSize(QSize(20, 20))
        self._pages = QStackedWidget()
        self._nav.currentRowChanged.connect(self._pages.setCurrentIndex)
        body.addWidget(self._nav)
        body.addWidget(self._pages, 1)

        # ── General ────────────────────────────────────────────────
        gb_general = QGroupBox("General")
        form_general = QFormLayout(gb_general)
        form_general.setContentsMargins(14, 18, 14, 14)
        form_general.setHorizontalSpacing(14)
        form_general.setVerticalSpacing(10)
        form_general.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow
        )
        form_general.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        form_general.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)

        self.engine = QComboBox()
        self.engine.addItems(list(SEARCH_ENGINES.keys()))
        self.engine.setCurrentText(s.get("search_engine", "Google"))
        self.engine.setMinimumWidth(300)
        self.engine.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        form_general.addRow("Search engine", self.engine)

        self.homepage = QLineEdit(s.get("homepage", DEFAULT_HOME))
        self.homepage.setMinimumWidth(300)
        self.homepage.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        form_general.addRow("Homepage", self.homepage)

        dl_wrap = QWidget()
        dl_row = QHBoxLayout(dl_wrap)
        dl_row.setContentsMargins(0, 0, 0, 0)
        dl_row.setSpacing(8)
        self.dl_dir = QLineEdit(s.get("download_dir", ""))
        self.dl_dir.setMinimumWidth(200)
        dl_row.addWidget(self.dl_dir, 1)
        browse = QPushButton("Choose…")
        browse.setFixedWidth(100)
        browse.setMinimumHeight(30)
        browse.clicked.connect(self._pick_dir)
        dl_row.addWidget(browse, 0)
        form_general.addRow("Download folder", dl_wrap)

        self.spin_dl_parallel = QSpinBox()
        self.spin_dl_parallel.setRange(1, 8)
        self.spin_dl_parallel.setValue(int(s.get("max_concurrent_downloads", 3)))
        self.spin_dl_parallel.setFixedWidth(140)
        self.spin_dl_parallel.setMinimumHeight(30)
        self.spin_dl_parallel.setToolTip(
            "Unduhan di atas batas ini antre otomatis dan jalan bergantian."
        )
        form_general.addRow("Simultaneous downloads", self.spin_dl_parallel)

        self.theme = ThemeGallery(                     # browser: hanya gelap / terang
            [(k, THEME_LABELS[k]) for k in ("dark", "light")], "browser",
            s.get("theme", "dark"), columns=2)
        form_general.addRow(QLabel("Theme"))             # galeri memakai lebar penuh
        form_general.addRow(self.theme)

        self.nt_theme = ThemeGallery(                  # warna + sudut + animasi tab baru
            [("auto", "Match browser")] + list(THEME_LABELS.items()), "newtab",
            s.get("newtab_theme", "auto"))
        form_general.addRow(QLabel("New tab style"))
        form_general.addRow(self.nt_theme)

        self.nt_anim = QComboBox()
        self.nt_anim.addItem("Match style", "auto")
        for key, label in NEWTAB_ANIMS.items():
            self.nt_anim.addItem(label, key)
        self.nt_anim.setCurrentIndex(
            max(0, self.nt_anim.findData(s.get("newtab_anim", "auto"))))
        form_general.addRow("New tab animation", self.nt_anim)

        self.theme.changed.connect(self._preview_theme)

        self._add_page("General", gb_general)

        # ── Privacy ────────────────────────────────────────────────
        gb_priv = QGroupBox("Privacy")
        pv = QVBoxLayout(gb_priv)
        pv.setContentsMargins(14, 18, 14, 14)
        pv.setSpacing(8)

        self.chk_history = QCheckBox("Save browsing history")
        self.chk_history.setChecked(s.get("save_history", True))
        pv.addWidget(self.chk_history)

        self.chk_restore = QCheckBox("Restore last session on start")
        self.chk_restore.setChecked(s.get("restore_session", True))
        pv.addWidget(self.chk_restore)

        self.chk_clear = QCheckBox(
            "Clear cache, cookies && history on exit"
        )
        self.chk_clear.setChecked(s.get("clear_on_exit", False))
        pv.addWidget(self.chk_clear)

        self.chk_adblock = QCheckBox(
            "Enable AdBlocker (block ads && trackers)"
        )
        self.chk_adblock.setChecked(s.get("adblock_enabled", True))
        pv.addWidget(self.chk_adblock)

        # ── EasyList (advanced adblock) ────────────────────────────
        easylist_row = QHBoxLayout()
        easylist_row.setSpacing(8)

        self.lbl_easylist = QLabel()
        self.lbl_easylist.setWordWrap(True)
        self.lbl_easylist.setStyleSheet(
            f"font-size: 11px; color: {_MUTED}; margin-left: 22px;"
        )
        easylist_row.addWidget(self.lbl_easylist, 1)

        self.btn_update_easylist = QPushButton("Update EasyList")
        self.btn_update_easylist.setFixedWidth(140)
        self.btn_update_easylist.clicked.connect(self._update_easylist)
        easylist_row.addWidget(self.btn_update_easylist)
        pv.addLayout(easylist_row)

        self._update_easylist_label()

        self.chk_auto_update = QCheckBox(
            "Auto-update EasyList in background (weekly)"
        )
        self.chk_auto_update.setChecked(s.get("adblock_auto_update", True))
        self.chk_auto_update.setToolTip(
            "Cek umur file EasyList tiap 6 jam. Kalau lebih dari 7 hari,\n"
            "download otomatis di background."
        )
        pv.addWidget(self.chk_auto_update)

        self.chk_cosmetic = QCheckBox(
            "Hide ad elements (cosmetic filter)"
        )
        self.chk_cosmetic.setChecked(s.get("cosmetic_filter_enabled", True))
        self.chk_cosmetic.setToolTip(
            "Menghilangkan elemen iklan sepenuhnya (bukan cuma block\n"
            "request-nya) dengan inject CSS `display:none`.\n\n"
            "Butuh ~1-2 MB memori per tab karena seluruh rule EasyList\n"
            "dimuat ke setiap halaman.\n\n"
            "Kalau situs jadi rusak / loading lambat, matikan opsi ini."
        )
        pv.addWidget(self.chk_cosmetic)

        data_row = QHBoxLayout()
        data_row.setSpacing(6)
        clear_cache = QPushButton("Clear cache")
        clear_cache.setObjectName("DangerButton")
        clear_cache.clicked.connect(self._clear_cache)
        clear_cookies = QPushButton("Clear cookies")
        clear_cookies.setObjectName("DangerButton")
        clear_cookies.clicked.connect(self._clear_cookies)
        clear_hist = QPushButton("Clear history")
        clear_hist.setObjectName("DangerButton")
        clear_hist.clicked.connect(self._clear_history)
        data_row.addWidget(clear_cache)
        data_row.addWidget(clear_cookies)
        data_row.addWidget(clear_hist)
        data_row.addStretch(1)
        pv.addLayout(data_row)

        self._add_page("Privacy", gb_priv)

        # ── Performance ────────────────────────────────────────────
        gb_perf = QGroupBox("Performance && Resources")
        pf = QVBoxLayout(gb_perf)
        pf.setContentsMargins(14, 18, 14, 14)
        pf.setSpacing(8)

        ram_gb = detect_total_ram_gb()
        info_text = (
            f"Detected RAM: <b>{ram_gb:.1f} GB</b>"
            if ram_gb is not None
            else "RAM cannot be detected automatically."
        )
        lbl_info = QLabel(info_text)
        lbl_info.setStyleSheet(f"font-size: 11px; color: {_MUTED};")
        pf.addWidget(lbl_info)

        self.chk_low_end = QCheckBox("Low Power Mode (requires restart)")
        self.chk_low_end.setChecked(s.get("low_end_mode", False))
        pf.addWidget(self.chk_low_end)

        lbl_hint = QLabel(
            "Reduces RAM and CPU usage on low-spec laptops. "
            "Effects: WebGL and PDF viewer disabled, renderer processes limited."
        )
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet(
            f"font-size: 11px; color: {_MUTED}; margin-left: 22px;"
        )
        pf.addWidget(lbl_hint)

        self.chk_debug_log = QCheckBox(
            "Save debug log to file (Menu → Open log folder; requires restart)"
        )
        self.chk_debug_log.setChecked(s.get("debug_log", True))
        pf.addWidget(self.chk_debug_log)

        self.chk_memlog = QCheckBox(
            "Log memory usage to frame.log (per tab / process; needs psutil)"
        )
        self.chk_memlog.setChecked(s.get("memlog_enabled", True))
        pf.addWidget(self.chk_memlog)
        row_mem = QHBoxLayout()
        row_mem.addWidget(QLabel("Memory log interval:"))
        self.spin_memlog = QSpinBox()
        self.spin_memlog.setRange(30, 3600)
        self.spin_memlog.setSingleStep(30)
        self.spin_memlog.setValue(int(s.get("memlog_interval_sec", 120)))
        self.spin_memlog.setSuffix(" sec")
        self.spin_memlog.setFixedWidth(130)
        row_mem.addWidget(self.spin_memlog)
        row_mem.addStretch(1)
        pf.addLayout(row_mem)

        self.chk_aggr = QCheckBox(
            "Limit renderer processes (saves RAM; requires restart)"
        )
        self.chk_aggr.setChecked(s.get("aggressive_process_mode", True))
        pf.addWidget(self.chk_aggr)

        self.chk_gpu = QCheckBox(
            "Hardware acceleration / GPU (turn off if Frame closes by itself; requires restart)"
        )
        self.chk_gpu.setChecked(s.get("hardware_acceleration", True))
        pf.addWidget(self.chk_gpu)

        lbl_aggr = QLabel(
            "Limits Chromium to 2 renderer processes. Saves RAM, but "
            "different sites may share a process (weaker isolation, and a "
            "crash can take down several tabs). Turn off for stronger "
            "site isolation."
        )
        lbl_aggr.setWordWrap(True)
        lbl_aggr.setStyleSheet(
            f"font-size: 11px; color: {_MUTED}; margin-left: 22px;"
        )
        pf.addWidget(lbl_aggr)

        self.chk_show_bookmarks = QCheckBox("Show bookmark bar")
        self.chk_show_bookmarks.setChecked(s.get("show_bookmark_bar", True))
        pf.addWidget(self.chk_show_bookmarks)

        row_tabs = QHBoxLayout()
        row_tabs.setSpacing(10)
        row_tabs.addWidget(QLabel("Max tabs:"))
        self.spin_max_tabs = QSpinBox()
        self.spin_max_tabs.setRange(1, 100)
        self.spin_max_tabs.setValue(s.get("max_tabs", 30))
        self.spin_max_tabs.setFixedWidth(110)
        row_tabs.addWidget(self.spin_max_tabs)
        row_tabs.addStretch(1)
        pf.addLayout(row_tabs)

        self._add_page("Performance", gb_perf)

        # ── Window Glow ────────────────────────────────────────────
        gb_glow = QGroupBox("Window Glow")
        gl = QVBoxLayout(gb_glow)
        gl.setContentsMargins(14, 18, 14, 14)
        gl.setSpacing(10)

        self.chk_glow = QCheckBox("Enable glow border")
        self.chk_glow.setChecked(self._initial_glow["enabled"])
        gl.addWidget(self.chk_glow)

        # Mode
        row_mode = QHBoxLayout()
        row_mode.setSpacing(10)
        row_mode.addWidget(QLabel("Mode:"))
        self.cmb_glow_mode = QComboBox()
        self.cmb_glow_mode.addItems(["rgb", "static"])
        self.cmb_glow_mode.setCurrentText(self._initial_glow["mode"])
        self.cmb_glow_mode.setFixedWidth(140)
        row_mode.addWidget(self.cmb_glow_mode)
        row_mode.addStretch(1)
        gl.addLayout(row_mode)

        # Thickness
        row_width = QHBoxLayout()
        row_width.setSpacing(10)
        lbl_width = QLabel("Thickness:")
        lbl_width.setFixedWidth(90)
        row_width.addWidget(lbl_width)
        self.sld_width = _WheelSafeSlider(Qt.Orientation.Horizontal)
        self.sld_width.setRange(1, 6)
        self.sld_width.setValue(int(self._initial_glow["width"]))
        self.sld_width.setTickInterval(1)
        self.sld_width.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.sld_width.setToolTip(
            "Ketebalan garis glow di tepi atas (1-6 px)."
        )
        self.lbl_width_val = QLabel(f"{self.sld_width.value()} px")
        self.lbl_width_val.setFixedWidth(48)
        self.lbl_width_val.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row_width.addWidget(self.sld_width, 1)
        row_width.addWidget(self.lbl_width_val)
        gl.addLayout(row_width)

        # Length (taper)
        row_taper = QHBoxLayout()
        row_taper.setSpacing(10)
        lbl_taper = QLabel("Length:")
        lbl_taper.setFixedWidth(90)
        row_taper.addWidget(lbl_taper)
        self.sld_taper = _WheelSafeSlider(Qt.Orientation.Horizontal)
        self.sld_taper.setRange(5, 100)
        self.sld_taper.setValue(int(self._initial_glow["taper"] * 100))
        self.sld_taper.setToolTip(
            "Seberapa jauh glow turun dari atas (dalam persen tinggi window)."
        )
        self.lbl_taper_val = QLabel(f"{self.sld_taper.value()}%")
        self.lbl_taper_val.setFixedWidth(48)
        self.lbl_taper_val.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row_taper.addWidget(self.sld_taper, 1)
        row_taper.addWidget(self.lbl_taper_val)
        gl.addLayout(row_taper)

        # Light mode section
        lbl_light_section = QLabel("Light mode:")
        lbl_light_section.setStyleSheet(
            f"color: {_MUTED}; font-size: 11px; margin-top: 4px;"
        )
        gl.addWidget(lbl_light_section)

        # Light style
        row_lstyle = QHBoxLayout()
        row_lstyle.setSpacing(10)
        lbl_lstyle = QLabel("Style:")
        lbl_lstyle.setFixedWidth(90)
        row_lstyle.addWidget(lbl_lstyle)
        self.cmb_light_style = QComboBox()
        self.cmb_light_style.addItems(["rgb", "solid"])
        self.cmb_light_style.setCurrentText(self._initial_glow["light_style"])
        self.cmb_light_style.setFixedWidth(140)
        self.cmb_light_style.setToolTip(
            "'rgb' = warna-warni, 'solid' = warna accent tema"
        )
        row_lstyle.addWidget(self.cmb_light_style)
        row_lstyle.addStretch(1)
        gl.addLayout(row_lstyle)

        # Light saturation
        row_lsat = QHBoxLayout()
        row_lsat.setSpacing(10)
        lbl_lsat = QLabel("Saturation:")
        lbl_lsat.setFixedWidth(90)
        row_lsat.addWidget(lbl_lsat)
        self.sld_light_sat = _WheelSafeSlider(Qt.Orientation.Horizontal)
        self.sld_light_sat.setRange(0, 100)
        self.sld_light_sat.setValue(int(self._initial_glow["light_sat"] * 100))
        self.sld_light_sat.setToolTip("Tinggi = warna kuat, rendah = pastel.")
        self.lbl_light_sat_val = QLabel(f"{self.sld_light_sat.value()}%")
        self.lbl_light_sat_val.setFixedWidth(48)
        self.lbl_light_sat_val.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row_lsat.addWidget(self.sld_light_sat, 1)
        row_lsat.addWidget(self.lbl_light_sat_val)
        gl.addLayout(row_lsat)

        # Light lightness
        row_llight = QHBoxLayout()
        row_llight.setSpacing(10)
        lbl_llight = QLabel("Brightness:")
        lbl_llight.setFixedWidth(90)
        row_llight.addWidget(lbl_llight)
        self.sld_light_light = _WheelSafeSlider(Qt.Orientation.Horizontal)
        self.sld_light_light.setRange(0, 100)
        self.sld_light_light.setValue(
            int(self._initial_glow["light_lightness"] * 100)
        )
        self.sld_light_light.setToolTip(
            "Rendah = gelap & kontras, tinggi = terang (bisa menyatu "
            "dengan background putih)."
        )
        self.lbl_light_light_val = QLabel(f"{self.sld_light_light.value()}%")
        self.lbl_light_light_val.setFixedWidth(48)
        self.lbl_light_light_val.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row_llight.addWidget(self.sld_light_light, 1)
        row_llight.addWidget(self.lbl_light_light_val)
        gl.addLayout(row_llight)

        # Hint
        lbl_glow_hint = QLabel(
            "Perubahan langsung terlihat. Klik Cancel untuk revert."
        )
        lbl_glow_hint.setWordWrap(True)
        lbl_glow_hint.setStyleSheet(
            f"font-size: 11px; color: {_MUTED}; margin-top: 4px;"
        )
        gl.addWidget(lbl_glow_hint)

        # Wire live preview
        self.chk_glow.stateChanged.connect(self._on_glow_control_changed)
        self.cmb_glow_mode.currentTextChanged.connect(self._on_glow_control_changed)
        self.cmb_light_style.currentTextChanged.connect(self._on_glow_control_changed)
        self.sld_width.valueChanged.connect(self._on_glow_control_changed)
        self.sld_taper.valueChanged.connect(self._on_glow_control_changed)
        self.sld_light_sat.valueChanged.connect(self._on_glow_control_changed)
        self.sld_light_light.valueChanged.connect(self._on_glow_control_changed)

        self._add_page("Window Glow", gb_glow)

        # ── Sleeping tabs ──────────────────────────────────────────
        gb_susp = QGroupBox("Sleeping Tabs (Auto-Suspend)")
        sp = QVBoxLayout(gb_susp)
        sp.setContentsMargins(14, 18, 14, 14)
        sp.setSpacing(8)

        self.chk_autosuspend = QCheckBox(
            "Automatically sleep inactive tabs"
        )
        self.chk_autosuspend.setChecked(s.get("auto_suspend_tabs", True))
        sp.addWidget(self.chk_autosuspend)

        row_susp = QHBoxLayout()
        row_susp.setSpacing(10)
        row_susp.addWidget(QLabel("After idle for:"))
        self.spin_suspend = QSpinBox()
        self.spin_suspend.setRange(30, 3600)
        self.spin_suspend.setSingleStep(30)
        self.spin_suspend.setValue(s.get("suspend_after_sec", 180))
        self.spin_suspend.setSuffix(" sec")
        self.spin_suspend.setFixedWidth(130)
        row_susp.addWidget(self.spin_suspend)
        row_susp.addStretch(1)
        sp.addLayout(row_susp)

        self.chk_restore_scroll = QCheckBox(
            "Restore scroll position on wake"
        )
        self.chk_restore_scroll.setChecked(s.get("restore_scroll", True))
        sp.addWidget(self.chk_restore_scroll)

        self.chk_skip_dirty = QCheckBox(
            "Skip sleep for tabs with unsaved forms"
        )
        self.chk_skip_dirty.setChecked(s.get("suspend_skip_dirty_form", True))
        self.chk_skip_dirty.setToolTip(
            "Detects input/textarea/select with values different from defaults.\n"
            "Useful to prevent losing drafts on sites not in the whitelist."
        )
        sp.addWidget(self.chk_skip_dirty)

        sp.addWidget(QLabel(
            "Pinned tabs and domains below are never slept."
        ))

        sp.addWidget(QLabel(
            "Domain whitelist (one per line, never slept):"
        ))
        self.wl_edit = QPlainTextEdit()
        self.wl_edit.setFixedHeight(110)
        self.wl_edit.setPlaceholderText(
            "mail.google.com\ndocs.google.com\narxiv.org"
        )
        self.wl_edit.setPlainText("\n".join(s.get("suspend_whitelist", [])))
        sp.addWidget(self.wl_edit)

        self._add_page("Sleeping Tabs", gb_susp)

        self.gb_tr = TranslationBox(s, ModelStore(self.store.dir / "offline"))
        self._add_page("Translation", self.gb_tr)

        lay.addLayout(body, 1)
        self._nav.setCurrentRow(0)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        if save_btn is not None:
            save_btn.setText("Save")
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn is not None:
            cancel_btn.setText("Cancel")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._connect_dirty_tracking()
        self._update_glow_controls_enabled()

    def _add_page(self, title: str, box: QGroupBox) -> None:
        """Satu kategori = satu halaman yang bisa di-scroll sendiri."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(4, 4, 12, 4)
        v.addWidget(box)
        v.addStretch(1)
        scroll.setWidget(page)
        self._pages.addWidget(scroll)
        item = QListWidgetItem(title)
        svg = _PAGE_ICONS.get(title)
        if svg:
            item.setIcon(icon_from_svg(svg, color=current_colors()["text"], size=20))
        self._nav.addItem(item)

    # ── EasyList helpers ───────────────────────────────────────────
    def _easylist_path(self) -> Path:
        """Path ke file easylist.txt di data dir user."""
        return self.store.dir / "easylist.txt"

    def _update_easylist_label(self) -> None:
        p = self._easylist_path()
        if p.exists():
            try:
                import time
                age_days = (time.time() - p.stat().st_mtime) / 86400.0
                size_kb = p.stat().st_size / 1024
                if age_days < 1:
                    age_txt = "today"
                elif age_days < 2:
                    age_txt = "1 day old"
                else:
                    age_txt = f"{int(age_days)} days old"
                warn = " ⚠️" if age_days > 14 else ""
                self.lbl_easylist.setText(
                    f"EasyList installed ({size_kb:.0f} KB, {age_txt}){warn}"
                )
                return
            except OSError:
                pass
        self.lbl_easylist.setText(
            "EasyList not installed — click Update to download "
            "(~2 MB, ~60k rules)."
        )

    def _update_easylist(self) -> None:
        """Download EasyList dari URL yang diset di settings."""
        url = self.store.settings.get(
            "adblock_easylist_url",
            "https://easylist.to/easylist/easylist.txt",
        )
        target = self._easylist_path()

        self.btn_update_easylist.setEnabled(False)
        self.btn_update_easylist.setText("Downloading…")

        self._downloader = EasyListDownloader(url, target, self)
        self._downloader.finished_ok.connect(self._on_easylist_ok)
        self._downloader.finished_err.connect(self._on_easylist_err)
        self._downloader.finished.connect(self._on_easylist_done)
        self._downloader.start()

    def _on_easylist_ok(self, rule_count: int) -> None:
        QMessageBox.information(
            self, "EasyList updated",
            f"EasyList berhasil di-download.\n\n"
            f"~{rule_count} baris rule dimuat.\n\n"
            f"Klik Save lalu restart Frame untuk mengaktifkan rules baru.",
        )
        self._update_easylist_label()
        self._mark_dirty()

    def _on_easylist_err(self, message: str) -> None:
        QMessageBox.warning(
            self, "EasyList download failed",
            f"Gagal download EasyList:\n\n{message}\n\n"
            f"Cek koneksi internet, atau ubah URL di "
            f"frame_data.json → settings.adblock_easylist_url.",
        )

    def _on_easylist_done(self) -> None:
        self.btn_update_easylist.setEnabled(True)
        self.btn_update_easylist.setText("Update EasyList")

    # ── Glow helpers ───────────────────────────────────────────────
    def _glow_widget(self):
        parent = self.parent()
        return getattr(parent, "glow", None)

    def _update_glow_controls_enabled(self) -> None:
        enabled = self.chk_glow.isChecked()
        for w in (
            self.cmb_glow_mode,
            self.sld_width,
            self.lbl_width_val,
            self.sld_taper,
            self.lbl_taper_val,
            self.cmb_light_style,
            self.sld_light_sat,
            self.lbl_light_sat_val,
            self.sld_light_light,
            self.lbl_light_light_val,
        ):
            w.setEnabled(enabled)

    def _on_glow_control_changed(self, *args) -> None:
        self._update_glow_controls_enabled()
        self._update_glow_labels()
        self._preview_glow()
        self._mark_dirty()

    def _update_glow_labels(self) -> None:
        self.lbl_width_val.setText(f"{self.sld_width.value()} px")
        self.lbl_taper_val.setText(f"{self.sld_taper.value()}%")
        self.lbl_light_sat_val.setText(f"{self.sld_light_sat.value()}%")
        self.lbl_light_light_val.setText(f"{self.sld_light_light.value()}%")

    def _preview_glow(self) -> None:
        glow = self._glow_widget()
        if glow is None:
            return

        if self.chk_glow.isChecked():
            mode = self.cmb_glow_mode.currentText()
        else:
            mode = "off"

        try:
            glow.set_mode(mode)
            glow.set_glow_width(self.sld_width.value())
            glow.set_taper_ratio(self.sld_taper.value() / 100.0)
            glow.set_light_style(self.cmb_light_style.currentText())
            glow.set_light_rgb_params(
                self.sld_light_sat.value() / 100.0,
                self.sld_light_light.value() / 100.0,
            )
        except (AttributeError, RuntimeError) as exc:
            log.debug("Glow preview failed: %s", exc)

    # ── Dirty tracking ─────────────────────────────────────────────
    def _connect_dirty_tracking(self) -> None:
        for chk in self.findChildren(QCheckBox):
            chk.stateChanged.connect(self._mark_dirty)
        for cmb in self.findChildren(QComboBox):
            cmb.currentTextChanged.connect(self._mark_dirty)
        for spn in self.findChildren(QSpinBox):
            spn.valueChanged.connect(self._mark_dirty)
        self.theme.changed.connect(self._mark_dirty)
        self.nt_theme.changed.connect(self._mark_dirty)
        self.homepage.textChanged.connect(self._mark_dirty)
        self.dl_dir.textChanged.connect(self._mark_dirty)
        self.wl_edit.textChanged.connect(self._mark_dirty)

    def _mark_dirty(self, *args) -> None:
        self._dirty = True

    def _preview_theme(self, name: str) -> None:
        if name:
            apply_theme(name)

    def reject(self) -> None:
        if self._dirty:
            res = QMessageBox.question(
                self,
                "Discard changes?",
                "You have unsaved changes.\n\n"
                "Discard them?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return

        try:
            if self.theme.currentData() != self._initial_theme:
                apply_theme(self._initial_theme)
        except (AttributeError, RuntimeError) as exc:
            log.debug("Failed to revert theme on reject: %s", exc)

        glow = self._glow_widget()
        if glow is not None:
            try:
                init = self._initial_glow
                glow.set_mode(init["mode"] if init["enabled"] else "off")
                glow.set_glow_width(init["width"])
                glow.set_taper_ratio(init["taper"])
                glow.set_light_style(init["light_style"])
                glow.set_light_rgb_params(init["light_sat"], init["light_lightness"])
            except (AttributeError, RuntimeError) as exc:
                log.debug("Failed to revert glow on reject: %s", exc)

        super().reject()

    # ── Save / clear ───────────────────────────────────────────────
    def _pick_dir(self):
        start = self.dl_dir.text().strip() or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "Choose download folder", start)
        if d:
            self.dl_dir.setText(d)

    def _save(self):
        s = self.store.settings
        s["search_engine"] = self.engine.currentText()
        s["homepage"] = self.homepage.text().strip() or DEFAULT_HOME
        s["download_dir"] = self.dl_dir.text().strip()
        s["translate_engine"], server = self.gb_tr.values()
        s["translate_server"] = normalize_server(server)
        s["max_concurrent_downloads"] = self.spin_dl_parallel.value()
        s["theme"] = self.theme.currentData()
        s["newtab_theme"] = self.nt_theme.currentData()
        s["newtab_anim"] = self.nt_anim.currentData()
        s["save_history"] = self.chk_history.isChecked()
        s["restore_session"] = self.chk_restore.isChecked()
        s["clear_on_exit"] = self.chk_clear.isChecked()
        s["adblock_enabled"] = self.chk_adblock.isChecked()
        s["adblock_auto_update"] = self.chk_auto_update.isChecked()
        s["cosmetic_filter_enabled"] = self.chk_cosmetic.isChecked()
        s["show_bookmark_bar"] = self.chk_show_bookmarks.isChecked()
        s["low_end_mode"] = self.chk_low_end.isChecked()
        s["aggressive_process_mode"] = self.chk_aggr.isChecked()
        s["hardware_acceleration"] = self.chk_gpu.isChecked()
        s["debug_log"] = self.chk_debug_log.isChecked()
        s["memlog_enabled"] = self.chk_memlog.isChecked()
        s["memlog_interval_sec"] = self.spin_memlog.value()
        s["max_tabs"] = self.spin_max_tabs.value()
        s["auto_suspend_tabs"] = self.chk_autosuspend.isChecked()
        s["suspend_after_sec"] = self.spin_suspend.value()
        s["restore_scroll"] = self.chk_restore_scroll.isChecked()
        s["suspend_skip_dirty_form"] = self.chk_skip_dirty.isChecked()

        # Glow
        if self.chk_glow.isChecked():
            s["window_glow"] = self.cmb_glow_mode.currentText()
        else:
            s["window_glow"] = "off"
        s["window_glow_width"] = self.sld_width.value()
        s["window_glow_taper"] = self.sld_taper.value() / 100.0
        s["window_glow_light_style"] = self.cmb_light_style.currentText()
        s["window_glow_light_sat"] = self.sld_light_sat.value() / 100.0
        s["window_glow_light_lightness"] = (
            self.sld_light_light.value() / 100.0
        )

        wl_lines = self.wl_edit.toPlainText().splitlines()
        s["suspend_whitelist"] = [
            w.strip().lower() for w in wl_lines if w.strip()
        ]

        self.store.save()
        self.settings_saved.emit()

        self._dirty = False
        self._initial_theme = self.theme.currentData()
        glow_mode = s["window_glow"]
        self._initial_glow = {
            "enabled": glow_mode != "off",
            "mode": glow_mode if glow_mode in ("rgb", "static") else "rgb",
            "width": s["window_glow_width"],
            "taper": s["window_glow_taper"],
            "light_style": s["window_glow_light_style"],
            "light_sat": s["window_glow_light_sat"],
            "light_lightness": s["window_glow_light_lightness"],
        }

        if (self.chk_low_end.isChecked() != self._old_low_end
                or self.chk_aggr.isChecked() != self._old_aggr
                or self.chk_gpu.isChecked() != self._old_gpu):
            QMessageBox.information(
                self, "Restart required",
                "Changes to <b>Low Power Mode</b> / <b>renderer process "
                "limit</b> will take effect after restarting the browser.\n\n"
                "Please close and reopen Frame."
            )

        self.accept()

    def _clear_cache(self):
        self.profile.clearHttpCache()
        QMessageBox.information(self, "Done", "Cache cleared.")

    def _clear_cookies(self):
        self.profile.cookieStore().deleteAllCookies()
        QMessageBox.information(self, "Done", "Cookies cleared.")

    def _clear_history(self):
        self.store.clear_history()
        QMessageBox.information(self, "Done", "Browsing history cleared.")

# ══════════════════════════════════════════════════════════════════════
#  Password Manager
# ══════════════════════════════════════════════════════════════════════
class CredentialEditDialog(QDialog):
    """Dialog untuk tambah / edit credential."""

    def __init__(self, cred: Credential | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Credential" if cred else "Tambah Credential")
        self.resize(480, 340)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.domain = QLineEdit(cred.domain if cred else "")
        self.domain.setPlaceholderText("example.com  (tanpa https://)")
        form.addRow("Domain:", self.domain)

        self.url = QLineEdit(cred.url if cred else "")
        self.url.setPlaceholderText("https://example.com/login (opsional)")
        form.addRow("Login URL:", self.url)

        self.title = QLineEdit(cred.title if cred else "")
        self.title.setPlaceholderText("Contoh: Akun Gmail Utama")
        form.addRow("Label:", self.title)

        self.username = QLineEdit(cred.username if cred else "")
        self.username.setPlaceholderText("user@example.com")
        form.addRow("Username:", self.username)

        self.password = QLineEdit(cred.password if cred else "")
        self.totp = QLineEdit(cred.totp if cred else "")
        self.totp.setPlaceholderText("Kunci 2FA atau tautan otpauth:// (opsional)")
        form.addRow("Password:", self._secret_row(self.password))
        form.addRow("Kunci 2FA:", self._secret_row(self.totp))

        self.notes = QPlainTextEdit(cred.notes if cred else "")
        self.notes.setFixedHeight(70)
        self.notes.setPlaceholderText("Catatan tambahan (opsional)")
        form.addRow("Catatan:", self.notes)

        lay.addLayout(form)
        lay.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        if save_btn is not None:
            save_btn.setText("Simpan")
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if cancel_btn is not None:
            cancel_btn.setText("Batal")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    @staticmethod
    def _secret_row(edit: QLineEdit) -> QWidget:
        """Kolom rahasia (tersamar) + tombol ikon mata untuk menampilkan/menyembunyikan."""
        color = current_colors()["text"]
        edit.setEchoMode(QLineEdit.EchoMode.Password)
        btn = QToolButton()
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip("Tampilkan / sembunyikan")
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(40, 40)
        c = current_colors()
        btn.setStyleSheet(
            f"QToolButton {{ background: {c['bg_lighter']}; border: 1px solid {c['border']};"
            f" border-radius: 10px; }} QToolButton:hover {{ background: {c['accent_soft']}; }}"
            f" QToolButton:checked {{ background: {c['accent_soft']}; border-color: {c['accent']}; }}")
        show, hide = (icon_from_svg(s, color=color, size=18) for s in (SVG_EYE, SVG_EYE_OFF))
        btn.setIcon(show)

        def toggled(on: bool) -> None:
            edit.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
            btn.setIcon(hide if on else show)
        btn.toggled.connect(toggled)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(edit, 1)
        row.addWidget(btn)
        w = QWidget()
        w.setLayout(row)
        return w

    def _save(self) -> None:
        domain = self.domain.text().strip().lower()
        if not domain:
            QMessageBox.warning(self, "Domain kosong", "Domain wajib diisi.")
            return
        # Normalize: strip protocol dan www.
        if "://" in domain:
            domain = domain.split("://", 1)[1]
        if "/" in domain:
            domain = domain.split("/", 1)[0]
        if domain.startswith("www."):
            domain = domain[4:]
        if not domain:
            QMessageBox.warning(
                self, "Domain tidak valid", "Domain tidak valid."
            )
            return

        username = self.username.text().strip()
        if not username:
            QMessageBox.warning(self, "Username kosong", "Username wajib diisi.")
            return

        password = self.password.text()
        if not password:
            QMessageBox.warning(self, "Password kosong", "Password wajib diisi.")
            return

        raw_totp = self.totp.text().strip()
        totp_key = totp.parse_secret(raw_totp)
        if raw_totp and not totp_key:
            QMessageBox.warning(self, "Kunci 2FA tidak valid",
                                "Isi dengan kunci Base32 (huruf A-Z dan angka 2-7) "
                                "atau tautan otpauth://.")
            return

        self._result = Credential(
            totp=totp_key,
            domain=domain,
            username=username,
            password=password,
            url=self.url.text().strip(),
            title=self.title.text().strip() or domain,
            notes=self.notes.toPlainText().strip(),
        )
        self.accept()

    def result_credential(self) -> Credential:
        return self._result


class PasswordManagerDialog(QDialog):
    """Main password manager dialog.

    State:
      - Locked: tampilkan unlock form atau create form
      - Unlocked: tampilkan list credentials
    """

    def __init__(self, vault: Vault, store, parent=None) -> None:
        super().__init__(parent)
        self.vault = vault
        self.store = store
        self.setWindowTitle("Password Manager")
        self.resize(720, 560)
        self._close_after_unlock: bool = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── Header ─────────────────────────────────────────────────
        header = QFrame()
        header.setObjectName("PwmgrHeader")
        header.setFixedHeight(56)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 20, 0)

        self.header_title = QLabel("Password Manager")
        self.header_title.setStyleSheet(
            "font-size: 15px; font-weight: 600;"
        )
        hl.addWidget(self.header_title)
        hl.addStretch(1)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(
            f"color: {_MUTED}; font-size: 11px;"
        )
        hl.addWidget(self.status_label)

        self.lock_btn = QPushButton()
        self.lock_btn.setIcon(icon_from_svg(SVG_LOCK_LINE, color=current_colors()["text"], size=16))
        self.lock_btn.setIconSize(QSize(16, 16))
        self.lock_btn.setText("Kunci")
        self.lock_btn.setFixedWidth(90)
        self.lock_btn.clicked.connect(self._lock_now)
        self.lock_btn.hide()
        hl.addWidget(self.lock_btn)

        lay.addWidget(header)

        # ── Stacked content ────────────────────────────────────────
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # Page 0: Create vault
        self.page_create = self._build_create_page()
        self.stack.addWidget(self.page_create)

        # Page 1: Unlock vault
        self.page_unlock = self._build_unlock_page()
        self.stack.addWidget(self.page_unlock)

        # Page 2: Main list
        self.page_list = self._build_list_page()
        self.stack.addWidget(self.page_list)

        # ── Initial state ──────────────────────────────────────────
        self._refresh_state()

    # ── Page builders ──────────────────────────────────────────────
    def _build_create_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(14)
        lay.addStretch(1)

        title = QLabel("Buat Master Password")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        desc = QLabel(
            "Master password melindungi semua credential Anda.\n"
            "Tidak ada cara untuk recover password ini — "
            "kalau lupa, semua credential hilang.\n\n"
            "Gunakan password yang kuat dan unik (minimal 8 karakter)."
        )
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {_MUTED}; font-size: 12px;")
        lay.addWidget(desc)

        lay.addSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.create_pw = QLineEdit()
        self.create_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.create_pw.setMinimumWidth(280)
        form.addRow("Master password:", self.create_pw)

        self.create_pw2 = QLineEdit()
        self.create_pw2.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Konfirmasi:", self.create_pw2)

        lay.addLayout(form)
        lay.addSpacing(14)

        create_btn = QPushButton("Buat Vault")
        create_btn.setFixedHeight(36)
        create_btn.clicked.connect(self._create_vault)
        lay.addWidget(create_btn)

        lay.addStretch(1)
        return w

    def _build_unlock_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(14)
        lay.addStretch(1)

        title = QLabel("🔒 Vault Terkunci")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        desc = QLabel("Masukkan master password untuk membuka.")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {_MUTED}; font-size: 12px;")
        lay.addWidget(desc)
        self.unlock_desc = desc

        lay.addSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.unlock_pw = QLineEdit()
        self.unlock_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.unlock_pw.setMinimumWidth(280)
        self.unlock_pw.returnPressed.connect(self._unlock_vault)
        form.addRow("Master password:", self.unlock_pw)
        self._unlock_form = form

        lay.addLayout(form)
        lay.addSpacing(14)

        unlock_btn = QPushButton("Buka")
        self.unlock_btn = unlock_btn
        unlock_btn.setFixedHeight(36)
        unlock_btn.clicked.connect(self._unlock_vault)
        lay.addWidget(unlock_btn)

        lay.addStretch(1)
        return w

    def _build_list_page(self) -> QWidget:
        self._totp_timer = QTimer(self)
        self._totp_timer.timeout.connect(self._tick_totp)
        self._totp_timer.start(1000)
        c = current_colors()
        ic = c["text"]
        w = QWidget()
        w.setStyleSheet(f"""
            QToolButton#PwTool {{ border: none; border-radius: 8px; padding: 7px; background: transparent; }}
            QToolButton#PwTool:hover {{ background: {c["bg_lighter"]}; }}
            QToolButton#PwTool:pressed {{ background: {c["accent_soft"]}; }}
            QToolButton#PwDanger:hover {{ background: {c["danger"]}; }}
            QToolButton#PwAdd {{ border: none; border-radius: 8px; padding: 7px 14px;
                background: {c["accent"]}; color: {c["check_fg"]}; font-weight: 600; }}
            QToolButton#PwAdd:hover {{ background: {c["accent_hover"]}; }}
            QTableWidget#PwTable {{ border: 1px solid {c["border"]}; border-radius: 10px;
                background: {c["bg_light"]}; outline: none;
                selection-background-color: {c["accent_soft"]}; selection-color: {c["text"]}; }}
            QTableWidget#PwTable QHeaderView {{ background: {c["bg_light"]}; border: none; }}
            QTableWidget#PwTable::item {{ padding: 4px 10px; border: none; }}
            QTableWidget#PwTable::item:selected {{ background: {c["accent_soft"]}; color: {c["text"]}; }}
            QTableWidget#PwTable::item:hover {{ background: {c["bg_lighter"]}; }}
            QTableWidget#PwTable QHeaderView::section {{ background: {c["bg_light"]}; border: none;
                border-bottom: 1px solid {c["border"]}; padding: 8px 10px; color: {c["text_dim"]};
                font-weight: 600; text-align: left; }}
        """)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Cari credential…")
        self.search.addAction(icon_from_svg(SVG_FIND, color=c["text_dim"], size=16),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh_list)
        lay.addWidget(self.search)

        # Toolbar ikon
        def tool(svg, tip, slot, name="PwTool", text=""):
            b = QToolButton()
            b.setObjectName(name)
            b.setIcon(icon_from_svg(svg, color=(c["check_fg"] if name == "PwAdd" else ic), size=18))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if text:
                b.setText(text)
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.clicked.connect(slot)
            return b

        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(tool(SVG_PLUS, "Tambah credential", self._add_credential, "PwAdd", "Tambah"))
        row.addWidget(tool(SVG_PENCIL, "Edit", self._edit_selected))
        row.addWidget(tool(SVG_TRASH, "Hapus", self._delete_selected, "PwTool"))
        row.addSpacing(8)
        row.addWidget(tool(SVG_EXPORT, "Cadangkan (file terenkripsi)", self._export_backup))
        row.addWidget(tool(SVG_UPLOAD, "Pulihkan dari cadangan", self._import_backup))
        row.addStretch(1)
        row.addWidget(tool(SVG_USER, "Salin username", lambda: self._copy_field("user")))
        row.addWidget(tool(SVG_TIMER, "Salin kode 2FA", lambda: self._copy_field("2fa")))
        row.addWidget(tool(SVG_KEY, "Salin password", lambda: self._copy_field("pass")))
        lay.addLayout(row)

        self.table = QTableWidget()
        self.table.setObjectName("PwTable")
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Domain", "Username", "Label", "2FA"])
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemDoubleClicked.connect(lambda _: self._edit_selected())
        lay.addWidget(self.table, 1)

        self.empty = QLabel("Belum ada credential.\nKlik Tambah, atau simpan lewat tawaran saat login di situs.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(f"color: {c['text_dim']};")
        lay.addWidget(self.empty)

        self.count_label = QLabel()
        self.count_label.setStyleSheet(f"color: {_MUTED}; font-size: 11px;")
        lay.addWidget(self.count_label)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        self.mode_label = QLabel()
        self.mode_label.setWordWrap(True)
        self.mode_label.setStyleSheet(f"color: {_MUTED}; font-size: 11px;")
        mode_row.addWidget(self.mode_label, 1)
        self.mode_btn = QPushButton()
        self.mode_btn.clicked.connect(self._toggle_protection)
        mode_row.addWidget(self.mode_btn)
        lay.addLayout(mode_row)

        return w

    # ── State management ───────────────────────────────────────────
    def _refresh_state(self) -> None:
        # Tidak ada master password: vault selalu pakai mode perangkat
        # (DPAPI di Windows). Dibuat & dibuka otomatis, tanpa dialog.
        self._vault_problem = ""
        if not self.vault.exists:
            if self.vault.can_use_device_key:
                try:
                    self.vault.create()
                except VaultError as exc:
                    log.warning("Vault tidak bisa dibuat: %s", exc)
                    self._vault_problem = str(exc)
            else:
                # Tidak ada DPAPI (non-Windows): buat vault tanpa kunci
                # sehingga tidak perlu master password.
                try:
                    self.vault.create()
                except VaultError as exc:
                    log.warning("Vault tidak bisa dibuat: %s", exc)
                    self._vault_problem = str(exc)

        if self.vault.exists and not self.vault.is_unlocked:
            try:
                self.vault.auto_unlock()
            except VaultError as exc:
                self._vault_problem = str(exc)
        if not self.vault.is_unlocked and not self._vault_problem:
            self._vault_problem = "Vault terkunci atau tidak bisa dibuka."
        if (self.vault.exists and not self.vault.is_unlocked
                and self.vault.peek_protection() == PROTECTION_PASSWORD):
            # Vault lama dengan master password: minta password, jangan tampilkan daftar kosong.
            self.stack.setCurrentIndex(1)
            self.header_title.setText("Password Manager")
            self.status_label.setText("Vault terkunci")
            self.lock_btn.hide()
            self.unlock_pw.setFocus()
            return

        self.stack.setCurrentIndex(2)
        self.header_title.setText("Password Manager")
        self.status_label.setText(
            f"{self.vault.count} Saved credentials"
        )
        self.lock_btn.hide()
        self.mode_btn.hide()
        self._refresh_list()

    def _refresh_mode_row(self) -> None:
        if self.vault.protection == PROTECTION_DEVICE:
            self.mode_label.setText(
                "Mode perangkat: kunci dilindungi akun Windows Anda "
                "(seperti Chrome/Edge). Siapa pun yang bisa login ke "
                "Windows ini bisa membuka vault."
            )
            self.mode_btn.setText("Gunakan master password…")
            self.mode_btn.setVisible(True)
        else:
            self.mode_label.setText(
                "Mode master password: vault dikunci dan meminta password "
                "setiap kali dibuka."
            )
            self.mode_btn.setText("Beralih ke mode perangkat")
            self.mode_btn.setVisible(self.vault.can_use_device_key)

    def _toggle_protection(self) -> None:
        try:
            if self.vault.protection == PROTECTION_DEVICE:
                pw1, ok = QInputDialog.getText(
                    self, "Master password", "Master password baru "
                    "(minimal 8 karakter):", QLineEdit.EchoMode.Password,
                )
                if not ok:
                    return
                pw2, ok = QInputDialog.getText(
                    self, "Master password", "Ulangi master password:",
                    QLineEdit.EchoMode.Password,
                )
                if not ok:
                    return
                if pw1 != pw2:
                    QMessageBox.warning(
                        self, "Not Matching",
                        "Password confirmation does not match.",
                    )
                    return
                self.vault.switch_to_password(pw1)
            else:
                res = QMessageBox.question(
                    self, "Beralih ke mode perangkat",
                    "Vault tidak lagi meminta master password. Siapa pun "
                    "yang bisa login ke akun Windows ini bisa membuka "
                    "vault, dan file vault tidak bisa dipindah ke komputer "
                    "lain.\n\nLanjutkan?",
                )
                if res != QMessageBox.StandardButton.Yes:
                    return
                self.vault.switch_to_device()
        except VaultError as exc:
            QMessageBox.critical(self, "Gagal", str(exc))
            return
        self._notify_parent()
        self._refresh_state()

    def _create_vault(self) -> None:
        pw1 = self.create_pw.text()
        pw2 = self.create_pw2.text()
        if not pw1:
            QMessageBox.warning(self, "Empty", "The master password is required.")
            return
        if pw1 != pw2:
            QMessageBox.warning(
                self, "Not Matching", "Password confirmation does not match."
            )
            return
        try:
            self.vault.create(pw1)
        except VaultError as exc:
            QMessageBox.critical(self, "Fail", str(exc))
            return

        self.create_pw.clear()
        self.create_pw2.clear()
        self._notify_parent()
        self._refresh_state()

    def set_close_after_unlock(self, flag: bool) -> None:
        self._close_after_unlock = bool(flag)

    def _unlock_vault(self) -> None:
        device = self.vault.peek_protection() == PROTECTION_DEVICE
        pw = None if device else self.unlock_pw.text()
        if not device and not pw:
            return
        try:
            ok = self.vault.unlock(pw)
        except VaultError as exc:
            QMessageBox.critical(self, "Fail", str(exc))
            return
        if not ok:
            QMessageBox.warning(
                self, "Wrong Password", "Master password does not match."
            )
            self.unlock_pw.selectAll()
            self.unlock_pw.setFocus()
            return
        self.unlock_pw.clear()
        self._notify_parent()

        if self._close_after_unlock:
            self.accept()
            return

        self._refresh_state()

    def _lock_now(self) -> None:
        self.vault.lock()
        self._notify_parent()
        self._refresh_state()

    def _notify_parent(self) -> None:
        parent = self.parent()
        if parent is not None and hasattr(parent, "_refresh_pwmgr_icon"):
            try:
                parent._refresh_pwmgr_icon()
                parent._bump_vault_lock()
            except Exception:
                log.debug("notify parent gagal", exc_info=True)

    # ── List operations ────────────────────────────────────────────
    def _tick_totp(self) -> None:
        """Perbarui kolom 2FA tiap detik: kode + sisa detik."""
        left = totp.seconds_left()
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 3)
            key = it.data(Qt.ItemDataRole.UserRole) if it else ""
            if key:
                c = totp.code(key)
                it.setText(f"{c[:3]} {c[3:]}  ({left}s)")

    def _refresh_list(self) -> None:
        if not self.vault.is_unlocked:
            return
        needle = self.search.text().strip().lower()
        creds = self.vault.all_credentials()

        # Sort by domain
        creds.sort(key=lambda c: (c.domain.lower(), c.username.lower()))

        filtered = [
            c for c in creds
            if not needle
            or needle in c.domain.lower()
            or needle in c.username.lower()
            or needle in (c.title or "").lower()
        ]

        self.table.setRowCount(len(filtered))
        for row, c in enumerate(filtered):
            item_domain = QTableWidgetItem(c.domain)
            item_user = QTableWidgetItem(c.username)
            item_title = QTableWidgetItem(c.title or "")

            # id unik — domain+username bisa kembar (password beda)
            item_domain.setData(Qt.ItemDataRole.UserRole, c.id)
            item_user.setData(Qt.ItemDataRole.UserRole, c.username)
            self.table.setItem(row, 0, item_domain)
            self.table.setItem(row, 1, item_user)
            self.table.setItem(row, 2, item_title)
            self.table.setItem(row, 3, QTableWidgetItem(""))
            self.table.item(row, 3).setData(Qt.ItemDataRole.UserRole, c.totp)

        self.count_label.setText(
            f"{len(filtered)} dari {len(creds)} credential"
        )
        self.empty.setVisible(not filtered)
        self.table.setVisible(bool(filtered))
        self._tick_totp()

    def _selected_credential(self) -> Credential | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        cred_id = item.data(Qt.ItemDataRole.UserRole)
        for c in self.vault.all_credentials():
            if c.id == cred_id:
                return c
        return None

    def _selected_index(self) -> int:
        row = self.table.currentRow()
        if row < 0:
            return -1
        item = self.table.item(row, 0)
        if item is None:
            return -1
        return self.vault.index_of(item.data(Qt.ItemDataRole.UserRole))

    def _ask_password(self, title: str, label: str) -> str | None:
        pw, ok = QInputDialog.getText(self, title, label, QLineEdit.EchoMode.Password)
        return pw if ok else None

    def _export_backup(self) -> None:
        if not self._vault_ready():
            return
        import datetime
        default = f"frame-backup-{datetime.date.today():%Y%m%d}.framebak"
        path, _ = QFileDialog.getSaveFileName(
            self, "Simpan cadangan", default, "Frame backup (*.framebak)")
        if not path:
            return
        pw = self._ask_password("Password cadangan",
                                "Buat password untuk file cadangan ini (min. 8 karakter).\n"
                                "Tanpa password ini cadangan tidak bisa dibuka.")
        if pw is None:
            return
        if pw != self._ask_password("Password cadangan", "Ulangi password:"):
            QMessageBox.warning(self, "Tidak cocok", "Password tidak sama. Cadangan dibatalkan.")
            return
        try:
            n = self.vault.export_backup(Path(path), pw)
        except (VaultError, VaultLocked) as exc:
            QMessageBox.critical(self, "Gagal", str(exc))
            return
        QMessageBox.information(self, "Cadangan tersimpan",
                                f"{n} credential disimpan ke:\n{path}\n\nSimpan file ini di tempat aman, "
                                "dan jangan lupa passwordnya.")

    def _import_backup(self) -> None:
        if not self._vault_ready():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih file cadangan", "", "Frame backup (*.framebak);;Semua file (*)")
        if not path:
            return
        pw = self._ask_password("Password cadangan", "Masukkan password file cadangan:")
        if pw is None:
            return
        try:
            added, skipped = self.vault.import_backup(Path(path), pw)
        except (VaultError, VaultLocked) as exc:
            QMessageBox.warning(self, "Gagal memulihkan", str(exc))
            return
        self._refresh_list()
        self.status_label.setText(f"{self.vault.count} credential tersimpan")
        QMessageBox.information(self, "Pemulihan selesai",
                                f"{added} credential ditambahkan, {skipped} dilewati (sudah ada).")

    def _vault_ready(self) -> bool:
        """Pastikan vault terbuka sebelum mengubah apa pun; beri tahu pengguna bila tidak."""
        if self.vault.is_unlocked or self.vault.auto_unlock():
            return True
        QMessageBox.warning(
            self, "Vault tidak bisa dipakai",
            "Credential tidak bisa disimpan karena vault terkunci atau tidak bisa dibuka.\n\n"
            + (getattr(self, "_vault_problem", "") or "Tutup dan buka lagi Password Manager."))
        self._refresh_state()           # vault master password: tampilkan layar buka kunci
        return False

    def _add_credential(self) -> None:
        if not self._vault_ready():
            return
        dlg = CredentialEditDialog(parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.vault.add(dlg.result_credential())
        except (VaultError, VaultLocked) as exc:
            QMessageBox.critical(self, "Gagal", str(exc))
            return
        self._refresh_list()
        self.status_label.setText(
            f"{self.vault.count} credential tersimpan"
        )

    def _edit_selected(self) -> None:
        idx = self._selected_index()
        if idx < 0:
            QMessageBox.information(
                self, "Pilih dulu", "Pilih satu credential untuk diedit."
            )
            return
        cred = self.vault.all_credentials()[idx]
        dlg = CredentialEditDialog(cred, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.vault.update(idx, dlg.result_credential())
        except (VaultError, VaultLocked) as exc:
            QMessageBox.critical(self, "Gagal", str(exc))
            return
        self._refresh_list()

    def _delete_selected(self) -> None:
        idx = self._selected_index()
        if idx < 0:
            QMessageBox.information(
                self, "Pilih dulu", "Pilih satu credential untuk dihapus."
            )
            return
        cred = self.vault.all_credentials()[idx]
        res = QMessageBox.question(
            self, "Hapus credential",
            f"Hapus credential untuk <b>{cred.domain}</b> "
            f"(user: {cred.username})?",
        )
        if res != QMessageBox.StandardButton.Yes:
            return
        try:
            self.vault.remove(idx)
        except VaultError as exc:
            QMessageBox.critical(self, "Gagal", str(exc))
            return
        self._refresh_list()
        self.status_label.setText(
            f"{self.vault.count} credential tersimpan"
        )

    def _copy_field(self, which: str) -> None:
        cred = self._selected_credential()
        if cred is None:
            QMessageBox.information(
                self, "Pilih dulu",
                "Pilih satu credential terlebih dahulu."
            )
            return
        if which == "2fa":
            if not cred.totp:
                QMessageBox.information(self, "Tidak ada 2FA",
                                        "Credential ini belum punya kunci 2FA. Tambahkan lewat Edit.")
                return
            value = totp.code(cred.totp)
        else:
            value = cred.username if which == "user" else cred.password
        if not value:
            return
        clipboard = QGuiApplication.clipboard()
        clipboard.setText(value)
        # Auto-clear clipboard after 30s so passwords don't linger.
        QTimer.singleShot(30_000, lambda: self._clear_clipboard(clipboard, value))

    @staticmethod
    def _clear_clipboard(clipboard, value: str) -> None:
        try:
            if clipboard.text() == value:
                clipboard.clear()
        except RuntimeError:
            pass