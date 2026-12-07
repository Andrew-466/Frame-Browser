"""Main Frame window (frameless + tapered glow border)."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QAction, QDesktopServices, QGuiApplication, QIcon, QKeySequence,
)
from PyQt6.QtWebEngineCore import QWebEngineProfile
from PyQt6.QtWidgets import (
    QApplication, QHBoxLayout, QLineEdit, QMainWindow, QMenu, QMessageBox, QStatusBar,
    QTabWidget, QToolBar, QToolButton,
)

from html import escape as html_escape

from .adblock import AdBlocker, EasyListAutoUpdater
from .chrome import (
    CustomTitleBar, FramelessHelper, GlowBorder, GlowMode,
    clamp_rect_to_screen,
)
from .core import (
    APP_NAME, DEFAULT_HOME, SCHEME, SEARCH_ENGINES, is_risky_download,
    is_safe_url, log, log_dir, redact_url, tr,
)
from .dialogs import (
    BookmarksDialog, DownloadsDialog, HistoryDialog, SettingsDialog,
)
from .downloads import DownloadManager
from .autofill_popup import AutofillPopup
from .media import MediaHover
from .save_prompt import SavePasswordBar
from .passwords import (
    autofill_allowed, domain_matches, effective_domain, find_matches,
    is_homograph,
)
from .vault import (
    PROTECTION_DEVICE, PROTECTION_PASSWORD,
    Credential, Vault, VaultError, VaultLocked,
)
from .devtools import DevToolsWindow, open_devtools_for
from .icons import (
    SVG_BACK, SVG_DOWNLOAD, SVG_ENTER, SVG_FORWARD, SVG_HOME,
    SVG_INFO, SVG_INSECURE, SVG_LOCK, SVG_MENU, SVG_NOTE, SVG_PICKER,
    SVG_RELOAD, SVG_RULER, SVG_TRANSLATE,
    SVG_APP_WINDOW, SVG_GAUGE, SVG_TRASH,
    SVG_SEARCH, SVG_STAR_FILLED, SVG_STAR_OUTLINE,
    clear_icon_cache, icon_from_svg,
)
from .internal import InternalSchemeHandler
from .memmonitor import MemoryMonitor
from .picker import start_picker
from .spinner import TabSpinner
from .store import Store
from .suspend_manager import SuspendManager
from .theme import THEMES, apply_theme, set_newtab_theme
from .toast import ToastHost
from .ui_bars import BookmarkBar, DownloadShelf, FindBar
from .web import BrowserTab, BrowserTabBar
from . import offline as _offline
from .noteio import notes_dir
from .sidebar import UtilityBar
from . import translate as _tr


def _load_app_icon() -> QIcon:
    """Load app icon with all resolutions for sharp title bar + taskbar."""
    data_dir = Path(__file__).parent / "data"
    ico_path = data_dir / "ikon.ico"
    png_path = data_dir / "ikon.png"

    icon = QIcon()
    added = False

    if ico_path.exists():
        icon.addFile(str(ico_path))
        added = True

    if png_path.exists():
        for size in (16, 24, 32, 48, 64, 128, 256):
            icon.addFile(str(png_path), QSize(size, size))
        added = True

    if not added:
        log.warning("No icon file in %s", data_dir)

    return icon


_PERSISTENT_PROFILE: QWebEngineProfile | None = None


def _persistent_profile(data_dir: Path) -> QWebEngineProfile:
    """Profil browser yang menyimpan cookie/login ke disk.

    Sengaja BUKAN `QWebEngineProfile.defaultProfile()`: di Qt 6 baru
    profil default berstatus off-the-record (tanpa storageName, cookie
    tidak disimpan) sehingga login hilang setiap aplikasi ditutup,
    walau `setPersistentStoragePath()` dipanggil. Profil yang diberi nama
    otomatis persisten.
    """
    global _PERSISTENT_PROFILE
    if _PERSISTENT_PROFILE is None:
        profile = QWebEngineProfile("frame", QApplication.instance())
        profile.setPersistentStoragePath(str(data_dir / "profile"))
        profile.setCachePath(str(data_dir / "cache"))
        profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        if profile.isOffTheRecord():  # pragma: no cover - jaga-jaga
            log.warning("Profil browser off-the-record: login tidak akan tersimpan")
        _PERSISTENT_PROFILE = profile
    return _PERSISTENT_PROFILE


# Ukuran ikon toolbar (px). Naikkan bila terasa kecil, turunkan bila sesak.
TOOLBAR_ICON_PX = 26


class MainWindow(QMainWindow):
    """Main browser window. Incognito mode via `private=True`."""

    _private_windows: list["MainWindow"] = []

    def __init__(
        self,
        pre_init_low_end: bool | None = None,
        *,
        private: bool = False,
    ) -> None:
        super().__init__()
        self._private = private
        self.setWindowTitle(tr("private.title") if private else APP_NAME)
        self.resize(1200, 800)
        self.setMinimumSize(720, 480)
        self.setWindowIcon(_load_app_icon())

        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )

        self.store = Store(self)
        _theme = self.store.settings.get("theme", "dark")
        apply_theme(_theme)
        set_newtab_theme(self.store.settings.get("newtab_theme"))

        glow_mode: GlowMode = self.store.settings.get("window_glow", "rgb")
        if glow_mode not in ("off", "static", "rgb"):
            glow_mode = "rgb"

        if not private and not self.store.settings.get("first_run_done"):
            if pre_init_low_end:
                self.store.settings["low_end_mode"] = True
                self.store.settings["max_tabs"] = 8
                self.store.settings["auto_suspend_tabs"] = True
                self.store.settings["suspend_after_sec"] = 120
            self.store.settings["first_run_done"] = True
            self.store.save()

        # ── Profile ────────────────────────────────────────────────
        if private:
            self.profile = QWebEngineProfile(self)
            self.profile.setHttpCacheType(
                QWebEngineProfile.HttpCacheType.MemoryHttpCache
            )
            self.profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
            )
        else:
            self.profile = _persistent_profile(self.store.dir)
            try:
                if self.store.settings.get("low_end_mode", False):
                    self.profile.setHttpCacheMaximumSize(25 * 1024 * 1024)
                else:
                    self.profile.setHttpCacheMaximumSize(150 * 1024 * 1024)
            except (AttributeError, RuntimeError) as exc:
                log.debug("setHttpCacheMaximumSize failed: %s", exc)

        self.adblocker = AdBlocker(self.store.dir, self)
        self.adblocker.enabled = self.store.settings.get("adblock_enabled", True)
        self.adblocker.set_cosmetic_enabled(
            self.store.settings.get("cosmetic_filter_enabled", True)
        )
        self.profile.setUrlRequestInterceptor(self.adblocker)
        self.adblocker.install_cosmetic_script(self.profile)

        # Auto-updater EasyList (fix #5)
        self._easylist_updater: EasyListAutoUpdater | None = None
        if not private:
            self._start_easylist_auto_updater()

        self.profile.downloadRequested.connect(self.handle_download)
        self.internal_handler = InternalSchemeHandler(self.store, self)
        self.profile.installUrlSchemeHandler(SCHEME, self.internal_handler)

        # ── Lazy dialogs ───────────────────────────────────────────
        self._bookmarks_dlg: BookmarksDialog | None = None
        self._history_dlg: HistoryDialog | None = None
        self._downloads_dlg: DownloadsDialog | None = None
        self.download_manager = DownloadManager(
            max_active=int(
                self.store.settings.get("max_concurrent_downloads", 3)
            ),
            parent=self,
        )
        self.download_manager.download_finished.connect(
            self._on_download_finished
        )
        self._settings_dlg: SettingsDialog | None = None
        self._devtools_windows: dict[int, DevToolsWindow] = {}

        # ── Password Manager ───────────────────────────────────────
        self.vault = Vault(self.store.dir / "vault.json")
        self._pwmgr_dlg = None
        # Mode perangkat (DPAPI): vault terbuka otomatis, tanpa master
        # password. Mode master password tetap terkunci sampai dibuka.
        if self.store.settings.get("password_manager_enabled", True):
            self.vault.auto_unlock()

        # Auto-lock timer
        self._vault_lock_timer = QTimer(self)
        self._vault_lock_timer.setSingleShot(True)
        self._vault_lock_timer.timeout.connect(self._lock_vault)

        self._pending_save_credential: tuple[str, str, str, str] | None = None

        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        # ── Tab spinners ───────────────────────────────────────────
        # tab.id() -> TabSpinner
        self._tab_spinners: dict[int, TabSpinner] = {}

        # ── Tabs ───────────────────────────────────────────────────
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(False)
        _tab_bar = BrowserTabBar()
        self.tabs.setTabBar(_tab_bar)
        _tab_bar.tabCloseRequested.connect(self.close_tab)   # tombol × tab
        self.tabs.currentChanged.connect(self.current_tab_changed)
        tb = self.tabs.tabBar()
        tb.setUsesScrollButtons(True)
        tb.setElideMode(Qt.TextElideMode.ElideRight)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tb.customContextMenuRequested.connect(self._tab_context_menu)
        tb.middle_clicked.connect(self.close_tab)

        plus_btn = QToolButton()
        plus_btn.setObjectName("NewTabButton")
        plus_btn.setText("+")
        plus_btn.setToolTip("New tab (Ctrl+T)")
        plus_btn.setFixedSize(28, 28)
        plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_btn.clicked.connect(lambda: self.add_new_tab())
        self.tabs.setCornerWidget(plus_btn, Qt.Corner.TopRightCorner)

        self.suspend_mgr = SuspendManager(self.tabs, self.store)
        self._picker = None
        self._note_dlg = None
        self._page_fs = False            # fullscreen yang diminta halaman
        self._page_fs_state: dict = {}
        self._translate_dlgs: list = []
        self._offline = None                  # mesin terjemahan offline (malas)
        self._page_translators: dict = {}     # id(tab) -> PageTranslator

        # ── Bookmark bar ───────────────────────────────────────────
        if private:
            self.bookmark_bar = None
        else:
            self.bookmark_bar = BookmarkBar(self.store)
            self.bookmark_bar.open_requested.connect(self.open_url_in_current)
            self.bookmark_bar.set_user_visible(
                self.store.settings.get("show_bookmark_bar", True)
            )

        # ── Download shelf & find bar ──────────────────────────────
        self.download_shelf = DownloadShelf()
        self.download_shelf.set_manager(self.download_manager)
        self.download_shelf.hide()
        self.download_shelf.show_all_requested.connect(self.show_downloads)

        self.findbar = FindBar()
        self.findbar.hide()

        # Kartu mengambang (anak dari widget tab, jadi tampil di atas halaman web)
        self.save_prompt_bar = SavePasswordBar(self.tabs)
        self.save_prompt_bar.save_requested.connect(
            self._on_save_password_requested
        )
        self.save_prompt_bar.dismiss_requested.connect(
            self._on_dismiss_save_password
        )

        self.media_hover = MediaHover(self)
        self.tabs.tabBar().hovered.connect(self.media_hover.on_hover)
        self.autofill_popup = AutofillPopup(self.tabs)
        self.autofill_popup.picked.connect(self._on_autofill_picked)
        self.autofill_popup.manage.connect(self.show_password_manager)
        self._af_hide_timer = QTimer(self)
        self._af_hide_timer.setSingleShot(True)
        self._af_hide_timer.setInterval(300)     # beri waktu klik pada kotak sebelum ditutup
        self._af_hide_timer.timeout.connect(self.autofill_popup.hide)

        # ── Chrome: glow border + title bar ────────────────────────
        self.glow = GlowBorder(
            theme_getter=lambda: self.store.settings.get("theme", "dark"),
            mode=glow_mode,
            glow_width=self.store.settings.get("window_glow_width", 1),
            radius=8,
            taper_ratio=self.store.settings.get("window_glow_taper", 0.4),
            light_style=self.store.settings.get("window_glow_light_style", "solid"),
            light_sat=self.store.settings.get("window_glow_light_sat", 0.95),
            light_lightness=self.store.settings.get(
                "window_glow_light_lightness", 0.32
            ),
        )
        glow_lay = self.glow.content_layout()

        self.title_bar = CustomTitleBar(self)
        glow_lay.addWidget(self.title_bar)

        self._build_toolbar()
        glow_lay.addWidget(self.navtb)

        if self.bookmark_bar is not None:
            glow_lay.addWidget(self.bookmark_bar)
        glow_lay.addWidget(self.findbar)
        self.sidebar = UtilityBar(
            self._util_catalog, self.store.settings.get("sidebar_utils", []),
            self._save_sidebar, self,
        )
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.tabs, 1)
        body.addWidget(self.sidebar)
        glow_lay.addLayout(body, 1)
        glow_lay.addWidget(self.download_shelf)

        # ── Orphan status bar ──────────────────────────────────────
        self.status = QStatusBar(self)

        self.setCentralWidget(self.glow)

        # ── Toast ──────────────────────────────────────────────────
        self.toast = ToastHost(self)

        # ── Frameless resize helper ────────────────────────────────
        self._frameless = FramelessHelper(
            window=self,
            source_widget=self.glow,
            border=self.glow.glow_width() + 4,
        )

        # ── Shortcuts ──────────────────────────────────────────────
        self._make_shortcut(QKeySequence("Ctrl+T"), lambda: self.add_new_tab())
        self._make_shortcut(QKeySequence("Ctrl+W"),
                            lambda: self.close_tab(self.tabs.currentIndex()))
        self._make_shortcut(QKeySequence("Ctrl+L"), self.focus_urlbar)
        self._make_shortcut(QKeySequence("Ctrl+R"), lambda: self.current_view().reload())
        self._make_shortcut(QKeySequence("F5"), lambda: self.current_view().reload())
        self._make_shortcut(QKeySequence("Ctrl+Shift+T"), self.reopen_last_tab)
        self._make_shortcut(QKeySequence("Ctrl+D"), self.toggle_bookmark)
        self._make_shortcut(QKeySequence("Ctrl+Shift+B"), self.toggle_bookmark_bar)
        self._make_shortcut(QKeySequence("Ctrl+H"), self.show_history)
        self._make_shortcut(QKeySequence("Ctrl+J"), self.show_downloads)
        self._make_shortcut(QKeySequence("Ctrl+F"), self.show_find)
        self._make_shortcut(QKeySequence("Ctrl+="), self.zoom_in)
        self._make_shortcut(QKeySequence("Ctrl++"), self.zoom_in)
        self._make_shortcut(QKeySequence("Ctrl+-"), self.zoom_out)
        self._make_shortcut(QKeySequence("Ctrl+0"), self.zoom_reset)
        self._make_shortcut(QKeySequence("F11"), self.toggle_fullscreen)
        self._make_shortcut(QKeySequence("F12"), self._toggle_devtools)
        self._make_shortcut(
            QKeySequence("Ctrl+Shift+P"), self.show_password_manager
        )
        self._make_shortcut(QKeySequence("Alt+Left"), lambda: self.current_view().back())
        self._make_shortcut(QKeySequence("Alt+Right"), lambda: self.current_view().forward())

        self.closed_tabs: list[QUrl] = []

        # ── Auto-suspend timer ─────────────────────────────────────
        self._suspend_timer = QTimer(self)
        self._suspend_timer.setInterval(30_000)
        self._suspend_timer.timeout.connect(self._maybe_suspend_tabs)
        if self.store.settings.get("auto_suspend_tabs", False):
            self._suspend_timer.start()

        # ── Memory log ke frame.log ────────────────────────────────
        self._memmon = MemoryMonitor(self)
        self.suspend_mgr.memory_hook = self._memmon
        self._memmon.apply_settings()

        # ── Restore session / initial tab ──────────────────────────
        restored = False
        if (
            not private
            and self.store.settings.get("restore_session", True)
            and self.store.session
        ):
            urls = [
                u for u in self.store.session
                if u and u != "about:blank" and is_safe_url(u)
            ]
            if urls:
                for u in urls:
                    self.add_new_tab(QUrl(u), "New Tab", switch=False, force=True)
                self.tabs.setCurrentIndex(0)
                restored = True

                max_t = self.store.settings.get("max_tabs", 30)
                if self.tabs.count() > max_t:
                    for i in range(max_t, self.tabs.count()):
                        self._suspend_tab(i)

        if not restored:
            self.add_new_tab(None, "New Tab")

    # ── Screen change (DPR changed) ────────────────────────────────
    # ── Change event: screen change (DPR) + window state ───────────
    def changeEvent(self, event) -> None:
        super().changeEvent(event)

        screen_change = getattr(QEvent.Type, "ScreenChangeInternal", None)
        if screen_change is not None and event.type() == screen_change:
            clear_icon_cache()
            self._rebuild_icons()
            return

        if event.type() == QEvent.Type.WindowStateChange:
            if hasattr(self, "title_bar"):
                QTimer.singleShot(0, self._refresh_title_bar)
                self.title_bar.sync_max_button()
            if not (self.isMaximized() or self.isFullScreen()):
                # Kembali dari maximize: pastikan window tidak lebih besar
                # dari layar (bagian bawah tidak boleh terpotong).
                QTimer.singleShot(0, self.ensure_on_screen)
            QTimer.singleShot(50, lambda: self._log_geometry("state"))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            QTimer.singleShot(0, self.ensure_on_screen)

    def _avail_geometry(self):
        screen = (
            QGuiApplication.screenAt(self.geometry().center())
            or self.screen()
            or QGuiApplication.primaryScreen()
        )
        return None if screen is None else screen.availableGeometry()

    def ensure_on_screen(self, strict: bool = True) -> None:
        """Jepit window ke area kerja layar (lihat `clamp_rect_to_screen`)."""
        if self.isMaximized() or self.isFullScreen() or self.isMinimized():
            return
        avail = self._avail_geometry()
        if avail is None:
            return
        cur = self.geometry()
        rect = clamp_rect_to_screen(cur, avail, strict=strict)
        if rect != cur:
            log.info(
                "Window clamped to screen: %s -> %s (avail=%s)",
                cur.getRect(), rect.getRect(), avail.getRect(),
            )
            self.setGeometry(rect)
        self._log_geometry("clamp" if rect != cur else "ok")

    def _log_geometry(self, reason: str) -> None:
        """Catat ukuran window vs layar vs view, untuk diagnosis."""
        try:
            avail = self._avail_geometry()
            tab = self.tabs.currentWidget()
            view = getattr(tab, "view", None)
            screen = self.screen()
            log.info(
                "Geometry[%s] state=%s win=%s avail=%s view=%s dpr=%s",
                reason, int(self.windowState().value),
                self.geometry().getRect(),
                None if avail is None else avail.getRect(),
                None if view is None else (view.width(), view.height()),
                None if screen is None else screen.devicePixelRatio(),
            )
        except (AttributeError, RuntimeError) as exc:
            log.debug("geometry log failed: %s", exc)

    def eventFilter(self, obj, event) -> bool:
        """Global event filter — bump auto-lock vault saat user aktif."""
        try:
            et = event.type()
            from PyQt6.QtCore import QEvent
            if et in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.KeyPress,
                QEvent.Type.Wheel,
                QEvent.Type.TouchBegin,
            ):
                if self.vault.is_unlocked:
                    self._bump_vault_lock()
        except (AttributeError, RuntimeError):
            pass
        return super().eventFilter(obj, event)

    def _refresh_title_bar(self) -> None:
        """Re-render title bar icon + force repaint setelah state change."""
        if not hasattr(self, "title_bar"):
            return
        try:
            self.title_bar.refresh_icon()
            self.title_bar.update()
            style = self.style()
            if style is not None:
                for w in (self.title_bar,
                          self.title_bar.icon_label,
                          self.title_bar.title_label):
                    try:
                        style.unpolish(w)
                        style.polish(w)
                    except (AttributeError, RuntimeError):
                        pass
        except (AttributeError, RuntimeError) as exc:
            log.debug("Failed to refresh title bar: %s", exc)

    # ── Spinner helpers ────────────────────────────────────────────
    def _start_spinner(self, tab) -> None:
        spinner = self._tab_spinners.get(id(tab))
        if spinner is None:
            return
        theme = THEMES.get(self.store.settings.get("theme", "dark"), THEMES["dark"])
        spinner.set_color(theme["muted"])
        spinner.start()

    def _stop_spinner(self, tab) -> None:
        spinner = self._tab_spinners.get(id(tab))
        if spinner is None:
            return
        spinner.stop()
        # Favicon bisa datang setelah loadFinished; pastikan pakai
        # yang terbaru kalau sudah ada.
        self._update_tab_icon(tab)

    def _start_easylist_auto_updater(self) -> None:
        """Start background auto-updater EasyList."""
        if not self.store.settings.get("adblock_auto_update", True):
            if self._easylist_updater is not None:
                self._easylist_updater.stop()
                self._easylist_updater = None
            return

        url = self.store.settings.get(
            "adblock_easylist_url",
            "https://easylist.to/easylist/easylist.txt",
        )

        if self._easylist_updater is None:
            self._easylist_updater = EasyListAutoUpdater(
                self.store.dir, url, parent=self
            )
            self._easylist_updater.update_started.connect(
                lambda: log.info("EasyList auto-update started")
            )
            self._easylist_updater.update_finished.connect(
                self._on_easylist_auto_update_finished
            )
        else:
            self._easylist_updater.set_url(url)

        self._easylist_updater.start()

    def _on_easylist_auto_update_finished(
        self, ok: bool, message: str
    ) -> None:
        """Callback setelah auto-update selesai."""
        if not ok:
            log.debug("Auto-update failed silently: %s", message)
            return
        try:
            self.adblocker = AdBlocker(self.store.dir, self)
            self.adblocker.enabled = self.store.settings.get(
                "adblock_enabled", True
            )
            self.adblocker.set_cosmetic_enabled(
                self.store.settings.get("cosmetic_filter_enabled", True)
            )
            self.profile.setUrlRequestInterceptor(self.adblocker)
            self.adblocker.install_cosmetic_script(self.profile)
            self.toast.show_message(
                "EasyList updated in background",
                key="easylist", duration_ms=2500,
            )
        except (RuntimeError, AttributeError) as exc:
            log.warning("Failed to reload adblocker after update: %s", exc)

    # ── Toolbar ────────────────────────────────────────────────────
    def _build_toolbar(self) -> None:
        theme = THEMES.get(self.store.settings.get("theme", "dark"), THEMES["dark"])
        ic = theme["text"]

        self.navtb = QToolBar("Navigation")
        self.navtb.setIconSize(QSize(TOOLBAR_ICON_PX, TOOLBAR_ICON_PX))
        self.navtb.setMovable(False)

        def add_action(svg, tip, slot):
            icon = icon_from_svg(svg, color=ic, size=TOOLBAR_ICON_PX)
            act = QAction(icon, "", self)
            act.setToolTip(tip)
            act.triggered.connect(slot)
            self.navtb.addAction(act)
            return act

        add_action(SVG_BACK, "Back (Alt+←)", lambda: self.current_view().back())
        add_action(SVG_FORWARD, "Forward (Alt+→)", lambda: self.current_view().forward())
        add_action(SVG_RELOAD, "Reload (Ctrl+R)", lambda: self.current_view().reload())
        add_action(SVG_HOME, "Home", self.navigate_home)

        self.navtb.addSeparator()

        self.urlbar = QLineEdit()
        self.urlbar.setMinimumWidth(260)
        self.urlbar.setPlaceholderText("Search or type a URL")
        self.urlbar.returnPressed.connect(self.navigate_to_url)
        self.urlbar.textEdited.connect(lambda _: self._bump_vault_lock())
        self.navtb.addWidget(self.urlbar)

        self.security_action = QAction(
            icon_from_svg(SVG_INFO, color=theme["muted"], size=16), "", self
        )
        self.security_action.setToolTip("Internal page")
        self.security_action.triggered.connect(self._show_connection_info)
        self.urlbar.addAction(
            self.security_action, QLineEdit.ActionPosition.LeadingPosition
        )

        search_icon = icon_from_svg(SVG_SEARCH, color="#808080", size=18)
        self.urlbar.addAction(search_icon, QLineEdit.ActionPosition.TrailingPosition)

        self.autofill_action = QAction(
            icon_from_svg(SVG_LOCK, color="#4caf50", size=18), "", self
        )
        self.autofill_action.setToolTip("Isi password tersimpan")
        self.autofill_action.triggered.connect(self.offer_autofill)
        self.urlbar.addAction(
            self.autofill_action, QLineEdit.ActionPosition.TrailingPosition
        )
        self.autofill_action.setVisible(False)

        self.urlbar.setClearButtonEnabled(True)

        add_action(SVG_ENTER, "Open (Enter)", self.navigate_to_url)

        self.star_action = QAction(
            icon_from_svg(SVG_STAR_OUTLINE, color=ic, size=TOOLBAR_ICON_PX), "", self
        )
        self.star_action.setToolTip("Bookmark this page (Ctrl+D)")
        self.star_action.triggered.connect(self.toggle_bookmark)
        self.navtb.addAction(self.star_action)

        add_action(SVG_DOWNLOAD, "Downloads (Ctrl+J)", self.show_downloads)
        self.pwmgr_action = QAction(
            icon_from_svg(SVG_LOCK, color=ic, size=TOOLBAR_ICON_PX), "", self
        )
        self.pwmgr_action.setToolTip("Password manager (Ctrl+Shift+P)")
        self.pwmgr_action.triggered.connect(self.show_password_manager)
        self.navtb.addAction(self.pwmgr_action)

        # Satu tombol Tools yang menampung alat tambahan.
        self.navtb.addSeparator()
        tools_menu = QMenu(self)

        def add_action(menu, svg, text, slot):
            act = QAction(text, self)
            if svg is not None:
                act.setIcon(icon_from_svg(svg, color=ic, size=24))
            act.triggered.connect(lambda _=False, f=slot: f())
            menu.addAction(act)

        def add_group(svg, title, items):
            """Satu entri di Tools yang terbuka jadi beberapa bagian."""
            sub = QMenu(title, tools_menu)
            sub.setIcon(icon_from_svg(svg, color=ic, size=24))
            for item_svg, text, slot in items:
                add_action(sub, item_svg, text, slot)
            tools_menu.addMenu(sub)
            return sub

        # Terjemahan: halaman + bahasa tujuan (pilihan diingat).
        from PyQt6.QtGui import QActionGroup
        tr_menu = add_group(SVG_TRANSLATE, "Translate", [
            (None, "Show original", self.translate_page),   # toggle: memulihkan teks asli
        ])
        orig_act = tr_menu.actions()[0]

        def _sync_original() -> None:
            tab = self.tabs.currentWidget()
            run = self._page_translators.get(id(tab)) if tab is not None else None
            orig_act.setEnabled(run is not None and run.active)
        tr_menu.aboutToShow.connect(_sync_original)
        lang_menu = QMenu("Translate to", tr_menu)
        lang_group = QActionGroup(lang_menu)
        cur_lang = _tr.normalize_target(
            self.store.settings.get("translate_target", "id")
        )
        for code, name in _tr.LANGUAGES.items():
            la = lang_menu.addAction(name)
            la.setCheckable(True)
            la.setChecked(code == cur_lang)
            lang_group.addAction(la)
            la.triggered.connect(
                lambda _=False, c=code: self._translate_to(c)
            )
        tr_menu.addMenu(lang_menu)

        add_group(SVG_NOTE, "Notes", [
            (None, "Quick note", self.show_quick_note),
            (None, "All notes (in tab)", self.open_notes_tab),
        ])
        tools_menu.addSeparator()
        add_action(tools_menu, SVG_PICKER, "Pick color from page", self.pick_color)
        add_action(tools_menu, SVG_RULER, "Measure pixels", self.measure_pixels)
        tools_menu.addSeparator()
        add_action(tools_menu, None, "Clear cache now", self.clear_cache_now)
        add_action(tools_menu, None, "Log memory now", self.log_memory_now)
        self._tools_menu = tools_menu
        self._util_catalog = {            # semua utilitas; sidebar menyemat maks. 6
            "translate": (SVG_TRANSLATE, "Translate", tr_menu),
            "note": (SVG_NOTE, "Quick note", self.show_quick_note),
            "notes_tab": (SVG_APP_WINDOW, "All notes (in tab)", self.open_notes_tab),
            "picker": (SVG_PICKER, "Pick color from page", self.pick_color),
            "ruler": (SVG_RULER, "Measure pixels", self.measure_pixels),
            "downloads": (SVG_DOWNLOAD, "Downloads", self.show_downloads),
            "clear_cache": (SVG_TRASH, "Clear cache now", self.clear_cache_now),
            "log_memory": (SVG_GAUGE, "Log memory now", self.log_memory_now),
        }
        if getattr(self, "sidebar", None) is not None:      # toolbar dibangun ulang (ganti tema)
            self.sidebar._catalog = self._util_catalog
            self.sidebar.refresh()

        menu = QMenu(self)

        def add_menu_item(text, slot, shortcut=None):
            display = f"{text}\t{shortcut}" if shortcut else text
            act = QAction(display, self)
            act.triggered.connect(slot)
            menu.addAction(act)
            return act

        add_menu_item("New tab", lambda: self.add_new_tab(), "Ctrl+T")
        add_menu_item("Incognito window", self.open_private_window)
        menu.addSeparator()
        add_menu_item("Bookmarks", self.show_bookmarks)
        add_menu_item("History", self.show_history, "Ctrl+H")
        add_menu_item("Downloads", self.show_downloads, "Ctrl+J")
        menu.addSeparator()
        add_menu_item("Find in page", self.show_find, "Ctrl+F")
        add_menu_item("Zoom in", self.zoom_in, "Ctrl++")
        add_menu_item("Zoom out", self.zoom_out, "Ctrl+-")
        add_menu_item("Reset zoom", self.zoom_reset, "Ctrl+0")
        add_menu_item("Fullscreen", self.toggle_fullscreen, "F11")
        menu.addSeparator()
        add_menu_item("Sleep idle tabs now", self._suspend_idle_now)
        add_menu_item(tr("menu.settings"), self.show_settings)
        add_menu_item("Open log folder", self.open_log_folder)
        menu.addSeparator()
        add_menu_item("Quit", self.close, "Ctrl+Q")

        menu_btn = QToolButton()
        menu_btn.setIcon(icon_from_svg(SVG_MENU, color=ic, size=TOOLBAR_ICON_PX))
        menu_btn.setToolTip("Menu")
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_btn.setMenu(menu)
        self.navtb.addWidget(menu_btn)

    def _make_shortcut(self, seq, func) -> None:
        act = QAction(self)
        act.setShortcut(seq)
        act.triggered.connect(func)
        self.addAction(act)

    # ── Tab management ─────────────────────────────────────────────
    def _forget_tab(self, tab) -> None:
        if tab is None:
            return
        if hasattr(self, "media_hover"):
            self.media_hover.forget_tab(tab)
        tr = self._page_translators.pop(id(tab), None)
        if tr is not None:
            tr.stop(restore=False)
            tr.deleteLater()
        self.closed_tabs.append(tab.view.url())
        self.suspend_mgr.forget(tab)
        # Hentikan spinner kalau masih jalan.
        spinner = self._tab_spinners.pop(id(tab), None)
        if spinner is not None:
            spinner.stop()
        dt = self._devtools_windows.pop(id(tab), None)
        if dt is not None:
            try:
                dt.close()
            except RuntimeError:
                pass

    def _format_tab_label(self, tab, title: str) -> str:
        title = (title or "New Tab").strip()
        if self.suspend_mgr.is_suspended(tab):
            return "(tidak aktif) " + title[:20]
        if self.suspend_mgr.is_pinned(tab):
            return "(pinned) " + title[:28]
        return title[:32]

    def add_new_tab(self, qurl=None, label="New Tab", switch=True, force=False):
        if not force:
            max_t = self.store.settings.get("max_tabs", 30)
            if self.tabs.count() >= max_t:
                QMessageBox.information(
                    self, tr("tab.limit.title"),
                    tr("tab.limit.body", count=self.tabs.count(), max=max_t),
                )
                return None

        tab = BrowserTab(self, profile=self.profile)
        i = self.tabs.addTab(tab, label)
        if switch:
            self.tabs.setCurrentIndex(i)
        self.suspend_mgr.touch(tab)

        # Spinner per tab.
        spinner = TabSpinner(self, tab)
        try:
            tab.password_bridge.credentialSubmitted.connect(
                lambda d, u, p, url, t=tab: self._on_credential_submitted(
                    t, d, u, p, url
                )
            )
            tab.password_bridge.fieldFocused.connect(
                lambda x, y, w, h, t=tab: self._on_field_focused(t, x, y, w, h)
            )
            tab.password_bridge.fieldBlurred.connect(
                lambda t=tab: self._on_field_blurred(t)
            )
        except (AttributeError, RuntimeError) as exc:
            log.debug("Bridge connect gagal: %s", exc)
        self._install_autofill_script(tab)
        self._tab_spinners[id(tab)] = spinner


        try:
            tab.view.page().fullScreenRequested.connect(
                lambda req, t=tab: self._on_page_fullscreen(req, t)
            )
        except (AttributeError, RuntimeError) as exc:
            log.debug("fullScreenRequested connect gagal: %s", exc)
        tab.view.urlChanged.connect(lambda url, t=tab: self.update_urlbar(url, t))
        tab.view.titleChanged.connect(lambda title, t=tab: self.update_tab_title(t, title))
        tab.view.iconChanged.connect(lambda _icon, t=tab: self._update_tab_icon(t))
        tab.view.loadStarted.connect(lambda t=tab: self._start_spinner(t))
        tab.view.loadFinished.connect(lambda ok, t=tab: self._stop_spinner(t))
        tab.view.loadFinished.connect(lambda ok, t=tab: self.on_load_finished(t, ok))

        if qurl is None:
            target = QUrl("frame://newtab")
        elif isinstance(qurl, QUrl):
            target = qurl
        else:
            target = QUrl(qurl)

        if target.isEmpty() or not is_safe_url(target.toString()):
            if not target.isEmpty():
                log.warning("add_new_tab blocked: %s", target.toString()[:120])
            target = QUrl("frame://newtab")

        tab.view.setUrl(target)
        return tab

    def _update_tab_icon(self, tab) -> None:
        i = self.tabs.indexOf(tab)
        if i == -1:
            return
        if self.suspend_mgr.is_suspended(tab):
            return
        spinner = self._tab_spinners.get(id(tab))
        if spinner is not None and spinner.is_running():
            return
        try:
            icon = tab.view.icon()
        except RuntimeError:
            return
        if icon is not None and not icon.isNull():
            self.tabs.setTabIcon(i, icon)

    def close_tab(self, i: int) -> None:
        if i < 0:
            return
        if self._page_fs:
            self._set_page_fullscreen(False, notify_page=False)
        if self.tabs.count() <= 1:
            self.close()
            return
        self._forget_tab(self.tabs.widget(i))
        self.tabs.removeTab(i)

    def on_ad_navigation_blocked(self, view, host: str, was_popup: bool) -> None:
        """Dipanggil FrameWebPage saat redirect/popup ke host iklan ditahan."""
        self.toast.show_message(
            f"Blocked ad {'popup' if was_popup else 'redirect'}: {host}",
            key="adnav", duration_ms=2200,
        )
        if not was_popup:
            return

        def _close_popup() -> None:
            for i in range(self.tabs.count()):
                w = self.tabs.widget(i)
                if getattr(w, "view", None) is view:
                    opener = getattr(view, "opener_tab", None)
                    self.close_tab(i)
                    if opener is not None and self.tabs.indexOf(opener) >= 0:
                        self.tabs.setCurrentWidget(opener)
                    return

        QTimer.singleShot(0, _close_popup)

    def reopen_last_tab(self) -> None:
        if self.closed_tabs:
            url = self.closed_tabs.pop()
            self.add_new_tab(url, "New Tab")

    def current_tab_changed(self, i: int) -> None:
        if i < 0:
            return
        if self._page_fs:
            self._set_page_fullscreen(False, notify_page=False)
        tab = self.tabs.widget(i)
        if tab is None:
            return

        self.suspend_mgr.touch(tab)
        if self.suspend_mgr.is_suspended(tab):
            self._unsuspend_tab(i)
        self._bump_vault_lock()
        if hasattr(self, "autofill_popup"):
            self.autofill_popup.hide()
        if hasattr(self, "save_prompt_bar") and self.save_prompt_bar.isVisible():
            self.save_prompt_bar.hide()
            self.save_prompt_bar.clear_credential()

        qurl = tab.view.url()
        self.update_urlbar(qurl, tab)
        self.setWindowTitle(tr("private.title") if self._private else APP_NAME)
        if self.findbar.isVisible():
            self.findbar.set_view(tab.view)

        if self.store.settings.get("auto_suspend_tabs", False):
            self._suspend_timer.start()

    def current_view(self):
        tab = self.tabs.currentWidget()
        return tab.view if tab else None

    def update_tab_title(self, tab, title=None) -> None:
        i = self.tabs.indexOf(tab)
        if i == -1:
            return
        if self.suspend_mgr.is_suspended(tab):
            return

        if title is None:
            title = tab.view.title()
        title = title or "New Tab"
        self.tabs.setTabText(i, self._format_tab_label(tab, title))
        self.tabs.setTabToolTip(i, title)
        if self.tabs.currentWidget() is tab:
            self.setWindowTitle(f"{title[:60]} - {APP_NAME}")

    def on_load_finished(self, tab, ok: bool) -> None:
        self.update_tab_title(tab)
        self._bump_vault_lock()
        if ok:
            url = tab.view.url().toString()
            if url.startswith("http"):
                self.store.add_history(tab.view.title(), url)
        if tab is self.tabs.currentWidget():
            self._refresh_star()
            self._update_security_indicator(tab.view.url())

    # ── Suspend / resume ───────────────────────────────────────────
    def _apply_suspended_ui(self, idx: int, res: tuple) -> None:
        tab = self.tabs.widget(idx)
        if tab is None:
            return
        # Support 3-tuple (compat) & 4-tuple (dengan favicon)
        url = res[0]
        title = res[1]
        favicon = res[3] if len(res) >= 4 else None

        self.tabs.setTabText(idx, "(tidak aktif) " + (title or "Tab")[:20])
        self.tabs.setTabToolTip(
            idx, f"{title}\n{url}\n\n(asleep — click to reload)"
        )
        if favicon is not None:
            try:
                if not favicon.isNull():
                    self.tabs.setTabIcon(idx, favicon)
            except (AttributeError, RuntimeError):
                pass

    def _suspend_tab(self, idx: int, manual: bool = False) -> None:
        res = self.suspend_mgr.suspend(idx, manual=manual)
        if res is None:
            return
        self._apply_suspended_ui(idx, res)

    def _unsuspend_tab(self, idx: int) -> None:
        tab = self.tabs.widget(idx)
        if tab is None:
            return
        res = self.suspend_mgr.unsuspend(idx)
        if res is None:
            return
        url, scroll_y = res
        title = tab.view.title() or "Tab"
        self.tabs.setTabText(idx, self._format_tab_label(tab, title))
        self.tabs.setTabToolTip(idx, url)

        if scroll_y:
            def _restore_scroll(ok):
                if not ok:
                    return
                try:
                    tab.view.page().runJavaScript(
                        f"window.scrollTo(0, {int(scroll_y)});",
                        lambda _: None,
                    )
                except (AttributeError, RuntimeError):
                    pass

            try:
                tab.view.loadFinished.disconnect(_restore_scroll)
            except TypeError:
                pass
            tab.view.loadFinished.connect(_restore_scroll)

    def _maybe_suspend_tabs(self) -> None:
        if not self.store.settings.get("auto_suspend_tabs", False):
            return
        timeout = self.store.settings.get("suspend_after_sec", 180)
        for tab in self.suspend_mgr.idle_tabs(timeout):
            self.suspend_mgr.check_dirty_and_suspend(
                tab, on_done=self._make_auto_suspend_cb(tab)
            )

    def _make_auto_suspend_cb(self, tab):
        def cb(ok: bool, res):
            if not (ok and res is not None):
                return
            try:
                idx = self.tabs.indexOf(tab)
            except RuntimeError:
                return
            if idx < 0:
                return
            self._apply_suspended_ui(idx, res)
        return cb

    def _suspend_idle_now(self) -> None:
        indices, skipped = self.suspend_mgr.suspendable_now()
        for i in indices:
            self._suspend_tab(i)
        if indices:
            msg = f"{len(indices)} tab(s) put to sleep."
            if skipped:
                msg += f" ({skipped} skipped — whitelist/pinned)"
            self.toast.show_message(msg, key="suspend")
        else:
            self.toast.show_message(
                "No tabs to put to sleep.", key="suspend"
            )

    # ── Navigation ─────────────────────────────────────────────────
    def focus_urlbar(self) -> None:
        self.urlbar.setFocus()
        self.urlbar.selectAll()

    def navigate_home(self) -> None:
        view = self.current_view()
        if view:
            view.setUrl(QUrl(self.store.settings.get("homepage", DEFAULT_HOME)))

    def navigate_to_url(self) -> None:
        text = self.urlbar.text().strip()
        if not text:
            return
        self._bump_vault_lock()
        view = self.current_view()
        if view is None:
            return

        if text.startswith(("frame://", "about:", "file://", "view-source:")):
            if not is_safe_url(text):
                self.toast.show_message(
                    tr("url.blocked", url=text[:80]), key="url", duration_ms=4000
                )
                return
            view.setUrl(QUrl(text))
            return

        looks_like_url = text.startswith(("http://", "https://")) or (
            "." in text and " " not in text and not text.startswith(".")
        )
        if looks_like_url:
            url = text if text.startswith(("http://", "https://")) else "http://" + text
        else:
            engine_name = self.store.settings.get("search_engine", "Google")
            engine = SEARCH_ENGINES.get(engine_name, SEARCH_ENGINES["Google"])
            q = QUrl.toPercentEncoding(text).data().decode()
            url = f"{engine['action']}?{engine['param']}={q}"

        if not is_safe_url(url):
            self.toast.show_message(
                tr("url.blocked", url=url[:80]), key="url", duration_ms=4000
            )
            return
        view.setUrl(QUrl(url))
        self.urlbar.clearFocus()

    def update_urlbar(self, qurl, tab=None) -> None:
        if tab is not None and tab is not self.tabs.currentWidget():
            return
        self.urlbar.setText(qurl.toString())
        self.urlbar.setCursorPosition(0)
        self._refresh_star()
        self._update_security_indicator(qurl)
        self._update_autofill_action(qurl)

    def _update_security_indicator(self, qurl: QUrl) -> None:
        if not hasattr(self, "security_action"):
            return

        scheme = qurl.scheme().lower()
        host = qurl.host() or ""
        theme = THEMES.get(self.store.settings.get("theme", "dark"), THEMES["dark"])

        if scheme == "https":
            icon = icon_from_svg(SVG_LOCK, color="#4caf50", size=16)
            tip = (f"Encrypted connection (HTTPS)\n{host}" if host
                   else "Encrypted connection (HTTPS)")
        elif scheme == "http":
            icon = icon_from_svg(SVG_INSECURE, color="#f44336", size=16)
            tip = (f"Not encrypted (HTTP) — do not enter sensitive data!\n{host}"
                   if host else
                   "Not encrypted (HTTP) — do not enter sensitive data!")
        elif scheme == "frame":
            icon = icon_from_svg(SVG_INFO, color=theme["muted"], size=16)
            tip = "Frame internal page"
        elif scheme == "file":
            icon = icon_from_svg(SVG_INFO, color=theme["muted"], size=16)
            tip = "Local file"
        elif scheme in ("about", "view-source"):
            icon = icon_from_svg(SVG_INFO, color=theme["muted"], size=16)
            tip = f"Page {scheme}:"
        else:
            icon = icon_from_svg(SVG_INFO, color=theme["muted"], size=16)
            tip = scheme or "Unknown"

        self.security_action.setIcon(icon)
        self.security_action.setToolTip(tip)

    def _show_connection_info(self) -> None:
        view = self.current_view()
        if view is None:
            return
        qurl = view.url()
        scheme = qurl.scheme().lower()
        host = qurl.host() or "(none)"

        if scheme == "https":
            title = "Encrypted Connection"
            body = (
                f"<p><b>Scheme:</b> HTTPS</p>"
                f"<p><b>Host:</b> {host}</p>"
                "<p>Traffic between Frame and the server is encrypted with "
                "TLS. The server certificate is verified by Chromium.</p>"
                "<p style='color:#888;font-size:11px'>"
                "Frame does not perform pinning or additional validation — "
                "certificate trust relies entirely on the system trust store.</p>"
            )
        elif scheme == "http":
            title = "Unencrypted Connection"
            body = (
                f"<p><b>Scheme:</b> HTTP</p>"
                f"<p><b>Host:</b> {host}</p>"
                "<p><b style='color:#f44336'>Warning:</b> this page is "
                "not encrypted. Do not enter passwords, card numbers, or "
                "other sensitive data — it can be intercepted on public "
                "networks.</p>"
            )
        elif scheme == "frame":
            title = "Frame Internal Page"
            body = (
                f"<p><b>Scheme:</b> frame://</p>"
                f"<p><b>Host:</b> {host}</p>"
                "<p>This page is generated by Frame itself, not fetched "
                "from the internet.</p>"
            )
        elif scheme == "file":
            title = "Local File"
            body = (
                f"<p><b>Scheme:</b> file://</p>"
                f"<p><b>Path:</b> {qurl.toLocalFile()}</p>"
                "<p>Content is read from disk. Network access from "
                "file:// pages is disabled by default.</p>"
            )
        else:
            title = f"Page {scheme or 'unknown'}"
            body = (
                f"<p><b>Scheme:</b> {scheme or '(none)'}</p>"
                f"<p><b>URL:</b> {qurl.toString()}</p>"
            )

        QMessageBox.information(self, title, body)

    def _update_autofill_action(self, qurl: QUrl) -> None:
        """Tampilkan tombol autofill kalau ada credential untuk URL ini."""
        if not hasattr(self, "autofill_action"):
            return

        # Hanya untuk halaman web biasa
        if qurl.scheme().lower() not in ("http", "https"):
            self.autofill_action.setVisible(False)
            return

        # Password manager harus aktif
        if not self.store.settings.get("password_manager_enabled", True):
            self.autofill_action.setVisible(False)
            return

        # Vault harus unlocked & sudah ada
        if not self.vault.exists or not self.vault.is_unlocked:
            self.autofill_action.setVisible(False)
            return

        host = qurl.host()
        if not host or not autofill_allowed(qurl.scheme(), host):
            self.autofill_action.setVisible(False)
            return

        # Homograph check — kalau mencurigakan, jangan tampilkan tombol
        # (mengurangi risiko user "klik isi password" di domain palsu)
        if is_homograph(host):
            self.autofill_action.setVisible(False)
            return

        try:
            matches = find_matches(self.vault, host)
        except Exception:
            matches = []

        self.autofill_action.setVisible(len(matches) > 0)

    # ── Bookmark ───────────────────────────────────────────────────
    def _refresh_star(self) -> None:
        view = self.current_view()
        if view is None:
            return
        url = view.url().toString()
        theme = THEMES.get(self.store.settings.get("theme", "dark"), THEMES["dark"])
        marked = self.store.is_bookmarked(url)
        svg = SVG_STAR_FILLED if marked else SVG_STAR_OUTLINE
        self.star_action.setIcon(
            icon_from_svg(svg, color=theme["accent"] if marked else theme["text"], size=TOOLBAR_ICON_PX)
        )

    def toggle_bookmark(self) -> None:
        view = self.current_view()
        if view is None:
            return
        url = view.url().toString()
        if not url or url.startswith("frame://"):
            return
        added = self.store.toggle_bookmark(view.title(), url)
        self._refresh_star()
        self.toast.show_message(
            "Bookmark added" if added else "Bookmark removed",
            key="bookmark",
            duration_ms=2000,
        )
        if self._bookmarks_dlg is not None and self._bookmarks_dlg.isVisible():
            self._bookmarks_dlg.refresh()

    def toggle_bookmark_bar(self) -> None:
        if self.bookmark_bar is None:
            return
        visible = not self.bookmark_bar._user_wants_visible
        self.bookmark_bar.set_user_visible(visible)
        self.store.settings["show_bookmark_bar"] = visible
        self.store.save()

    # ── Tab context menu ───────────────────────────────────────────
    def _tab_context_menu(self, pos) -> None:
        idx = self.tabs.tabBar().tabAt(pos)
        if idx < 0:
            return

        tab = self.tabs.widget(idx)
        url = tab.view.url().toString() if tab else ""
        susp = self.suspend_mgr.is_suspended(tab)
        pinned = self.suspend_mgr.is_pinned(tab)
        wl = self.suspend_mgr.is_whitelisted(url)

        menu = QMenu(self)
        act_reload = menu.addAction("Reload")
        act_dup = menu.addAction("Duplicate tab")
        act_pin = menu.addAction("Unpin tab" if pinned else "Pin tab")

        act_susp = menu.addAction("Wake tab" if susp else "Sleep tab")

        if url.startswith("http"):
            act_wl = menu.addAction(
                "Remove from whitelist" if wl
                else "Add to whitelist (anti-suspend)"
            )
        else:
            act_wl = None

        menu.addSeparator()
        act_close = menu.addAction("Close tab")
        act_close_others = menu.addAction("Close other tabs")
        act_close_right = menu.addAction("Close tabs to the right")
        menu.addSeparator()
        act_reopen = menu.addAction("Reopen closed tab")
        act_reopen.setEnabled(bool(self.closed_tabs))

        chosen = menu.exec(self.tabs.tabBar().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_reload:
            tab.view.reload()
        elif chosen is act_dup:
            self.duplicate_tab(idx)
        elif chosen is act_pin:
            self.toggle_pin(idx)
        elif chosen is act_susp:
            if susp:
                self._unsuspend_tab(idx)
            else:
                self._suspend_tab(idx, manual=True)
        elif act_wl is not None and chosen is act_wl:
            added, host = self.suspend_mgr.toggle_whitelist(url)
            if host:
                action = ("Added to whitelist" if added
                          else "Removed from whitelist")
                self.toast.show_message(f"{action}: {host}", key="whitelist")
        elif chosen is act_close:
            self.close_tab(idx)
        elif chosen is act_close_others:
            self.close_other_tabs(idx)
        elif chosen is act_close_right:
            self.close_tabs_to_right(idx)
        elif chosen is act_reopen:
            self.reopen_last_tab()

    def duplicate_tab(self, idx: int) -> None:
        tab = self.tabs.widget(idx)
        if tab is None:
            return
        susp_url = self.suspend_mgr.suspended_url(tab)
        url = QUrl(susp_url) if susp_url else tab.view.url()
        self.add_new_tab(url, "New Tab", switch=True)

    def toggle_pin(self, idx: int) -> None:
        tab = self.tabs.widget(idx)
        if tab is None:
            return
        bar = self.tabs.tabBar()
        if self.suspend_mgr.is_pinned(tab):
            self.suspend_mgr.unpin(tab)
        else:
            self.suspend_mgr.pin(tab)
            bar.moveTab(idx, 0)
        self.update_tab_title(tab)

    def close_other_tabs(self, keep_idx: int) -> None:
        keep = self.tabs.widget(keep_idx)
        for i in reversed(range(self.tabs.count())):
            if self.tabs.widget(i) is not keep:
                self._forget_tab(self.tabs.widget(i))
                self.tabs.removeTab(i)

    def close_tabs_to_right(self, idx: int) -> None:
        for i in reversed(range(idx + 1, self.tabs.count())):
            self._forget_tab(self.tabs.widget(i))
            self.tabs.removeTab(i)

    # ── Dialogs ────────────────────────────────────────────────────
    def show_bookmarks(self) -> None:
        if self._bookmarks_dlg is None:
            self._bookmarks_dlg = BookmarksDialog(self.store, self)
            self._bookmarks_dlg.open_requested.connect(self.open_url_in_current)
        else:
            self._bookmarks_dlg.refresh()
        self._bookmarks_dlg.show(); self._bookmarks_dlg.raise_()
        self._bookmarks_dlg.activateWindow()

    def show_history(self) -> None:
        if self._history_dlg is None:
            self._history_dlg = HistoryDialog(self.store, self)
            self._history_dlg.open_requested.connect(self.open_url_in_current)
        else:
            self._history_dlg.refresh()
        self._history_dlg.show(); self._history_dlg.raise_()
        self._history_dlg.activateWindow()

    def show_downloads(self) -> None:
        if self._downloads_dlg is None:
            self._downloads_dlg = DownloadsDialog(
                self, manager=self.download_manager
            )
        self._downloads_dlg.show(); self._downloads_dlg.raise_()
        self._downloads_dlg.activateWindow()

    # ── Utilitas: terjemah, color picker, penggaris, catatan, cache ─
    def translate_page(self) -> None:
        """Terjemahkan teks halaman di tempat; panggil lagi untuk kembali."""
        from .pagetranslate import PageTranslator
        tab = self.tabs.currentWidget()
        if tab is None:
            return
        key = id(tab)
        running = self._page_translators.pop(key, None)
        if running is not None and running.active:
            running.stop(restore=True)
            running.deleteLater()
            self.toast.show_message("Showing the original page.", key="translate")
            return
        view = tab.view
        if not _tr.is_translatable_url(view.url().toString()):
            self.toast.show_message(
                "This page can't be translated.", key="translate"
            )
            return
        target = _tr.normalize_target(
            self.store.settings.get("translate_target", "id")
        )
        server = self._translate_server(view)
        if server is None:
            return
        tr = PageTranslator(view, target, self, server)
        tr.status.connect(lambda m: self.toast.show_message(m, key="translate"))
        tr.finished.connect(
            lambda t, k=key: (
                self._page_translators.pop(k, None) is t and t.deleteLater()
            )
        )
        self._page_translators[key] = tr
        self.toast.show_message(
            f"Translating to {_tr.language_name(target)}… "
            f"(page text is sent to {_tr.service_name(server)})",
            key="translate",
        )
        tr.start()

    def _translate_server(self, view) -> str | None:
        """URL mesin terjemahan terpilih; "" = Google; None = tidak bisa dipakai."""
        st = self.store.settings
        eng = st.get("translate_engine", "google")
        if eng == "server":
            return _tr.normalize_server(st.get("translate_server"))
        if eng != "offline":
            return ""
        if not _offline.available():
            self.toast.show_message(
                "Offline translation needs: pip install ctranslate2 sentencepiece",
                key="translate")
            return None
        if self._offline is None:
            self._offline = _offline.Engine(
                _offline.ModelStore(self.store.dir / "offline"))
            self._offline_srv = _offline.LocalServer(self._offline)
        if view is not None:           # bahasa halaman membantu memilih model sumber
            view.page().runJavaScript(
                "document.documentElement.lang",
                lambda v: setattr(self._offline, "hint", v or ""))
        return self._offline_srv.url

    def translate_selection(self, text: str) -> None:
        from .tools_ui import TranslateDialog
        target = self.store.settings.get("translate_target", "id")
        server = self._translate_server(self.current_view())
        if server is None:
            return
        dlg = TranslateDialog(self, text, target, server)
        dlg.target_changed.connect(self._remember_translate_target)
        self._translate_dlgs.append(dlg)
        dlg.finished.connect(
            lambda _r, d=dlg: self._translate_dlgs.remove(d)
            if d in self._translate_dlgs else None
        )
        dlg.show()

    def _translate_to(self, code: str) -> None:
        """Pilih bahasa tujuan lalu langsung terjemahkan halaman ini."""
        self._remember_translate_target(code)
        tab = self.tabs.currentWidget()
        running = self._page_translators.get(id(tab)) if tab is not None else None
        if running is not None and running.active:
            self.translate_page()          # panggilan ini hanya memulihkan teks asli
        self.translate_page()

    def _remember_translate_target(self, code: str) -> None:
        self.store.settings["translate_target"] = _tr.normalize_target(code)
        self.store.save()

    def _start_picker(self, mode: str) -> None:
        view = self.current_view()
        if view is None:
            return
        if self._picker is not None:
            try:
                self._picker._finish("")
            except RuntimeError:
                pass
            self._picker = None
        fmt = self.store.settings.get("color_format", "hex")
        self._picker = start_picker(view, mode, fmt, self._on_picker_done)
        if self._picker is None:
            self.toast.show_message(
                "Couldn't capture the page area.", key="picker"
            )

    def pick_color(self) -> None:
        self._start_picker("color")

    def measure_pixels(self) -> None:
        self._start_picker("ruler")

    def _on_picker_done(self, message: str) -> None:
        self._picker = None
        self.toast.show_message(message, key="picker")

    def show_quick_note(self) -> None:
        from .tools_ui import QuickNoteDialog
        if self._note_dlg is None:
            self._note_dlg = QuickNoteDialog(
                self, notes_dir(self.store.dir), self.store.dir / "quick_note.txt"
            )
            self._note_dlg.open_tab.connect(self.open_notes_tab)
        self._note_dlg.show(); self._note_dlg.raise_()
        self._note_dlg.activateWindow()

    def open_notes_tab(self) -> None:
        if self._note_dlg is not None:
            self._note_dlg.flush()          # halaman membaca file, jadi simpan dulu
        self.add_new_tab(QUrl("frame://notes"), "Notes")

    def clear_cache_now(self) -> None:
        try:
            self.profile.clearHttpCache()
        except (AttributeError, RuntimeError) as exc:
            log.warning("clearHttpCache failed: %s", exc)
            self.toast.show_message("Couldn't clear the cache.", key="cache")
            return
        self.toast.show_message(
            "Cache cleared (cookies and logins are kept).", key="cache"
        )

    def log_memory_now(self) -> None:
        from . import memlog
        if not memlog.available():
            self.toast.show_message(
                "Memory logging needs psutil (pip install psutil).",
                key="memlog",
            )
            return
        self._memmon.log_now()
        self.toast.show_message("Memory snapshot written to log.", key="memlog")

    def open_log_folder(self) -> None:
        d = log_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("Cannot open log folder %s: %s", d, exc)
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def show_settings(self) -> None:
        if self._settings_dlg is None:
            self._settings_dlg = SettingsDialog(self.store, self.profile, self)
            self._settings_dlg.settings_saved.connect(self._apply_settings)
        self._settings_dlg.show(); self._settings_dlg.raise_()
        self._settings_dlg.activateWindow()

    def _apply_settings(self) -> None:
        theme_name = self.store.settings.get("theme", "dark")
        apply_theme(theme_name)
        set_newtab_theme(self.store.settings.get("newtab_theme"))
        for i in range(self.tabs.count()):         # halaman frame:// dibuat dengan warna tema
            t = self.tabs.widget(i)
            v = getattr(t, "view", None)
            if v is not None and v.url().scheme() == SCHEME.decode():
                t._match_page_background(v.page())
                v.reload()
        self.download_manager.set_max_active(
            int(self.store.settings.get("max_concurrent_downloads", 3))
        )

        if hasattr(self, "glow"):
            self.glow.refresh_theme()
            self.glow.set_glow_width(
                self.store.settings.get("window_glow_width", 1)
            )
            self.glow.set_light_style(
                self.store.settings.get("window_glow_light_style", "solid")
            )
            self.glow.set_light_rgb_params(
                self.store.settings.get("window_glow_light_sat", 0.95),
                self.store.settings.get("window_glow_light_lightness", 0.32),
            )
            self.glow.set_taper_ratio(
                self.store.settings.get("window_glow_taper", 0.4)
            )

        self.toast.show_message(
            "Settings saved", key="settings", duration_ms=2000
        )
        if self.bookmark_bar is not None:
            self.bookmark_bar.set_user_visible(
                self.store.settings.get("show_bookmark_bar", True)
            )
            self.bookmark_bar.refresh()
        # Reload adblocker — supaya EasyList baru langsung aktif.
        self.adblocker = AdBlocker(self.store.dir, self)
        self.adblocker.enabled = self.store.settings.get("adblock_enabled", True)
        self.adblocker.set_cosmetic_enabled(
            self.store.settings.get("cosmetic_filter_enabled", True)
        )
        self.profile.setUrlRequestInterceptor(self.adblocker)
        self.adblocker.install_cosmetic_script(self.profile)

        if self.store.settings.get("auto_suspend_tabs", False):
            self._suspend_timer.start()
        else:
            self._suspend_timer.stop()
        self._memmon.apply_settings()

        # Restart / stop auto-updater sesuai setting
        self._start_easylist_auto_updater()

        self._rebuild_icons()

    def _save_sidebar(self, ids: list[str]) -> None:
        self.store.settings["sidebar_utils"] = ids
        self.store.save()

    def _rebuild_icons(self) -> None:
        parent_layout = self.glow.content_layout()
        parent_layout.removeWidget(self.navtb)
        self.navtb.deleteLater()
        self._build_toolbar()
        parent_layout.insertWidget(1, self.navtb)
        self._refresh_star()
        self.tabs.tabBar().update()      # tab digambar sendiri, ikut tema baru
        view = self.current_view()
        if view is not None:
            self._update_security_indicator(view.url())

    def open_url_in_current(self, qurl: QUrl) -> None:
        s = qurl.toString()
        if not is_safe_url(s):
            self.toast.show_message(
                tr("url.blocked", url=s[:80]), key="url", duration_ms=4000
            )
            return
        view = self.current_view()
        if view:
            view.setUrl(qurl)
        self.raise_(); self.activateWindow()

    def show_find(self) -> None:
        view = self.current_view()
        if view:
            self.findbar.open_bar(view)

    # ── Password manager ───────────────────────────────────────────
    def _lock_vault(self) -> None:
        """Lock vault + refresh icon."""
        if self.vault.is_unlocked:
            self.vault.lock()
            self.toast.show_message(
                "Vault terkunci", key="vault", duration_ms=2000
            )
        self._refresh_pwmgr_icon()

    def _bump_vault_lock(self) -> None:
        """Reset auto-lock timer."""
        if not self.vault.is_unlocked:
            return
        if self.vault.protection != PROTECTION_PASSWORD:
            # Mode perangkat tidak punya master password untuk diminta
            # ulang, jadi auto-lock tidak ada gunanya.
            self._vault_lock_timer.stop()
            return
        timeout = self.store.settings.get(
            "password_manager_autolock_sec", 300
        )
        if timeout > 0:
            self._vault_lock_timer.start(timeout * 1000)
        else:
            self._vault_lock_timer.stop()

    def _refresh_pwmgr_icon(self) -> None:
        """Ubah warna ikon gembok sesuai status vault (locked/unlocked)."""
        theme = THEMES.get(
            self.store.settings.get("theme", "dark"), THEMES["dark"]
        )
        color = theme["accent"] if self.vault.is_unlocked else theme["text"]
        if hasattr(self, "pwmgr_action"):
            self.pwmgr_action.setIcon(
                icon_from_svg(SVG_LOCK, color=color, size=TOOLBAR_ICON_PX)
            )

    def show_password_manager(self) -> None:
        """Buka dialog password manager."""
        if not self.store.settings.get("password_manager_enabled", True):
            self.toast.show_message(
                "Password manager dimatikan di Settings",
                key="pwmgr", duration_ms=3000,
            )
            return

        from .dialogs import PasswordManagerDialog
        if self._pwmgr_dlg is None:
            self._pwmgr_dlg = PasswordManagerDialog(
                self.vault, self.store, self
            )
            self._pwmgr_dlg.finished.connect(self._on_pwmgr_closed)
        # Manual open — tidak auto-close setelah unlock
        try:
            self._pwmgr_dlg.set_close_after_unlock(False)
        except AttributeError:
            pass
        self._pwmgr_dlg.show()
        self._pwmgr_dlg.raise_()
        self._pwmgr_dlg.activateWindow()
        self._refresh_pwmgr_icon()

    def _refresh_autofill_after_dialog(self) -> None:
        view = self.current_view()
        if view is not None:
            self._update_autofill_action(view.url())

    def offer_autofill(self) -> None:
        view = self.current_view()
        if view is None:
            return
        url = view.url()
        host = url.host()
        if not host:
            return
        self._bump_vault_lock()

        # Homograph check dulu — kalau mencurigakan, warning
        if is_homograph(host):
            self.toast.show_message(
                f"⚠ Domain mencurigakan (homograph): {host}",
                key="pwmgr-warn",
                duration_ms=6000,
            )
            return

        if not autofill_allowed(view.url().scheme(), host):
            self.toast.show_message(
                "Autofill dinonaktifkan: halaman ini tidak memakai HTTPS",
                key="pwmgr-warn", duration_ms=5000,
            )
            return

        if not self.vault.is_unlocked:
            # Trigger unlock dialog
            self.show_password_manager()
            return

        matches = find_matches(self.vault, host)
        if not matches:
            eff = effective_domain(host)
            self.toast.show_message(
                f"Tidak ada password untuk {eff}",
                key="pwmgr", duration_ms=3000,
            )
            return

        if len(matches) == 1:
            self._do_autofill(view, matches[0].credential)
            return

        # Multiple — tampilkan pilihan via menu
        menu = QMenu(self)
        for m in matches:
            c = m.credential
            label = f"{c.username}  ({c.domain})"
            act = menu.addAction(label)
            act.triggered.connect(
                lambda _, cred=c: self._do_autofill(view, cred)
            )
        menu.exec(
            self.navtb.mapToGlobal(self.navtb.rect().center())
        )

    def _on_field_focused(self, tab, x: float, y: float, w: float, h: float) -> None:
        """Kolom login difokuskan: tampilkan akun yang cocok di bawah kolom itu."""
        self._af_hide_timer.stop()
        if tab is not self.tabs.currentWidget():
            return
        view = tab.view
        url = view.url()
        host = url.host()
        if (not host or not self.store.settings.get("password_manager_enabled", True)
                or self._private
                or not self.vault.exists or not self.vault.is_unlocked
                or is_homograph(host) or not autofill_allowed(url.scheme(), host)):
            self.autofill_popup.hide()
            return
        try:
            creds = [m.credential for m in find_matches(self.vault, host)]
        except VaultLocked:
            creds = []
        self.autofill_popup.show_for(view, creds, (x, y, w, h))
        if creds:
            self._bump_vault_lock()

    def _on_field_blurred(self, tab) -> None:
        if tab is self.tabs.currentWidget():
            self._af_hide_timer.start()

    def _on_autofill_picked(self, cred: Credential) -> None:
        view = self.current_view()
        if view is not None:
            self._do_autofill(view, cred)

    def _do_autofill(self, view, cred: Credential) -> None:
        """Inject JS autofill ke halaman aktif."""
        import json as _json
        from PyQt6.QtWebEngineCore import QWebEngineScript

        # Cek ulang tepat sebelum inject: halaman bisa saja sudah pindah
        # domain sejak menu autofill dibuka.
        host = view.url().host()
        if (is_homograph(host)
                or not autofill_allowed(view.url().scheme(), host)
                or not domain_matches(cred.domain, effective_domain(host))):
            log.warning("Autofill dibatalkan: host %s != %s", host, cred.domain)
            return

        username = _json.dumps(cred.username)
        password = _json.dumps(cred.password)

        js = f"""
        (function() {{
            if (typeof window.__frame_autofill !== "function") {{
                return {{ error: "autofill script not loaded" }};
            }}
            return window.__frame_autofill({username}, {password});
        }})();
        """
        try:
            # ApplicationWorld: kredensial tidak lewat scope JS halaman,
            # jadi halaman tidak bisa menimpa __frame_autofill untuk
            # mencurinya.
            view.page().runJavaScript(
                js,
                QWebEngineScript.ScriptWorldId.ApplicationWorld,
                self._on_autofill_done,
            )
            self._bump_vault_lock()
        except (AttributeError, RuntimeError) as exc:
            log.warning("Autofill gagal: %s", exc)

    def _on_autofill_done(self, result) -> None:
        if isinstance(result, dict) and result.get("error"):
            self.toast.show_message(
                f"Autofill gagal: {result['error']}",
                key="pwmgr", duration_ms=4000,
            )
            return
        if isinstance(result, dict):
            u = result.get("user", 0)
            p = result.get("pass", 0)
            if u == 0 and p == 0:
                self.toast.show_message(
                    "Tidak menemukan form login di halaman ini",
                    key="pwmgr", duration_ms=3000,
                )
            else:
                self.toast.show_message(
                    f"Autofill: {u} username, {p} password",
                    key="pwmgr", duration_ms=2500,
                )

    def _install_autofill_script(self, tab) -> None:
        try:
            from PyQt6.QtWebEngineCore import QWebEngineScript

            page = tab.view.page()
            if page is None:
                return
            scripts = page.scripts()

            qwebchannel_js = self._load_qwebchannel_js()
            if qwebchannel_js:
                qc_script = QWebEngineScript()
                qc_script.setName("qwebchannel-lib")
                qc_script.setInjectionPoint(
                    QWebEngineScript.InjectionPoint.DocumentCreation
                )
                qc_script.setWorldId(
                    QWebEngineScript.ScriptWorldId.ApplicationWorld
                )
                qc_script.setRunsOnSubFrames(False)
                qc_script.setSourceCode(qwebchannel_js)
                scripts.insert(qc_script)
            else:
                log.warning(
                    "qwebchannel.js tidak tersedia — autofill bridge "
                    "akan gagal"
                )

            # ── autofill.js — inject di DocumentReady
            js_path = Path(__file__).parent / "data" / "autofill.js"
            if not js_path.exists():
                log.warning("autofill.js tidak ditemukan di %s", js_path)
                return
            source = js_path.read_text("utf-8")

            script = QWebEngineScript()
            script.setName("frame-autofill")
            script.setInjectionPoint(
                QWebEngineScript.InjectionPoint.DocumentReady
            )
            script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
            script.setRunsOnSubFrames(False)
            script.setSourceCode(source)
            scripts.insert(script)
            log.debug("autofill.js + qwebchannel.js injected untuk tab")
        except Exception as exc:
            log.warning("Gagal install autofill script: %s", exc)

    @staticmethod
    def _load_qwebchannel_js() -> str:
        from PyQt6.QtCore import QFile, QIODevice

        # 1. Qt resource
        f = QFile(":/qtwebchannel/qwebchannel.js")
        if f.open(QIODevice.OpenModeFlag.ReadOnly):
            content = bytes(f.readAll()).decode("utf-8")
            f.close()
            if len(content) > 500:
                return content

        # 2. Bundled fallback
        bundled = Path(__file__).parent / "data" / "qwebchannel.js"
        if bundled.exists():
            try:
                content = bundled.read_text("utf-8")
                if len(content) > 500:
                    return content
            except OSError as exc:
                log.warning("Gagal baca %s: %s", bundled, exc)

        return ""

    # ── Save-password prompt ──────────────────────────────────────
    def _on_credential_submitted(
        self, tab, domain: str, username: str, password: str, url: str
    ) -> None:
        log.info("Credential submitted: domain=%s", domain)
        self._bump_vault_lock()

        if self._private:
            log.info("Save prompt skipped: jendela penyamaran")
            return

        if not self.store.settings.get("password_manager_enabled", True):
            log.info("Save prompt skipped: password_manager_enabled=False")
            return

        eff = effective_domain(domain)
        if not eff:
            log.info(
                "Save prompt skipped: effective_domain kosong untuk %s",
                domain,
            )
            return

        if not self.vault.exists and self.vault.can_use_device_key:
            # Mode perangkat: buat vault diam-diam (tanpa master password)
            try:
                self.vault.create()
                self._refresh_pwmgr_icon()
                self.toast.show_message(
                    "Vault dibuat & terikat ke akun Windows ini. Aplikasi "
                    "lain di akun yang sama bisa membacanya — pakai master "
                    "password di Password Manager untuk perlindungan lebih.",
                    key="pwmgr-vault-new", duration_ms=9000,
                )
            except VaultError as exc:
                log.warning("Gagal membuat vault perangkat: %s", exc)
                self.toast.show_message(
                    f"Gagal membuat vault: {exc}",
                    key="pwmgr-save", duration_ms=4000,
                )
                return

        if not self.vault.exists:
            log.info("Save prompt: vault belum dibuat, membuka dialog")
            self._pending_save_credential = (eff, username, password, url)
            QTimer.singleShot(300, self._open_pwmgr_for_pending)
            return

        if (not self.vault.is_unlocked
                and self.vault.peek_protection() == PROTECTION_DEVICE):
            self.vault.auto_unlock()

        if not self.vault.is_unlocked:
            log.info(
                "Save prompt: vault terkunci, simpan pending + "
                "buka dialog unlock"
            )
            self._pending_save_credential = (eff, username, password, url)
            self.toast.show_message(
                "Buka Password Manager untuk simpan password",
                key="pwmgr-locked",
                duration_ms=4000,
            )
            QTimer.singleShot(300, self._open_pwmgr_for_pending)
            return

        try:
            for c in self.vault.all_credentials():
                if (c.domain == eff
                        and c.username == username
                        and c.password == password):
                    log.info(
                        "Save prompt skipped: credential sudah ada (%s)", eff
                    )
                    return
        except VaultLocked:
            log.info("Save prompt skipped: VaultLocked saat iterasi")
            return

        log.info("Save prompt SHOWING untuk domain=%s", eff)
        self.save_prompt_bar.set_credential(
            eff, username, password, url
        )
        self.save_prompt_bar.present(self.current_view())

    def _open_pwmgr_for_pending(self) -> None:
        from .dialogs import PasswordManagerDialog
        if self._pwmgr_dlg is None:
            self._pwmgr_dlg = PasswordManagerDialog(
                self.vault, self.store, self
            )
            self._pwmgr_dlg.finished.connect(self._on_pwmgr_closed)
        try:
            self._pwmgr_dlg.set_close_after_unlock(True)
        except AttributeError:
            pass
        self._pwmgr_dlg.show()
        self._pwmgr_dlg.raise_()
        self._pwmgr_dlg.activateWindow()
        self._refresh_pwmgr_icon()

    def _on_pwmgr_closed(self, result) -> None:
        self._refresh_autofill_after_dialog()
        self._bump_vault_lock()

        pending = self._pending_save_credential
        self._pending_save_credential = None

        if pending is None:
            return
        if not self.vault.is_unlocked:
            log.info("Pending save dibatalkan: vault masih terkunci")
            return

        domain, user, pwd, u = pending
        # Cek duplikat dulu (kalau user sudah tambah manual)
        try:
            for c in self.vault.all_credentials():
                if (c.domain == domain
                        and c.username == user
                        and c.password == pwd):
                    log.info("Pending save: credential sudah ada")
                    return
        except VaultLocked:
            return

        log.info(
            "Save prompt SHOWING (dari pending) domain=%s user=%s",
            domain, user,
        )
        self.save_prompt_bar.set_credential(domain, user, pwd, u)
        self.save_prompt_bar.present(self.current_view())

    def _on_save_password_requested(self) -> None:
        domain, username, password, url = (
            self.save_prompt_bar.credential()
        )
        if not domain or not password:
            self._on_dismiss_save_password()
            return

        # Bump lock karena user baru saja aktif
        self._bump_vault_lock()

        # Cari title dari halaman aktif
        title = ""
        try:
            view = self.current_view()
            if view is not None:
                title = view.title() or ""
        except Exception:
            pass

        try:
            self.vault.add(Credential(
                domain=domain,
                username=username,
                password=password,
                url=url,
                title=title or domain,
            ))
            self.toast.show_message(
                f"Password disimpan untuk {domain}",
                key="pwmgr-save", duration_ms=2500,
            )
        except VaultError as exc:
            self.toast.show_message(
                f"Gagal simpan: {exc}", key="pwmgr-save", duration_ms=4000,
            )
        except VaultLocked:
            self.toast.show_message(
                "Vault terkunci — buka dulu password manager",
                key="pwmgr-save", duration_ms=4000,
            )

        self.save_prompt_bar.hide()
        self.save_prompt_bar.clear_credential()

    def _on_dismiss_save_password(self) -> None:
        self.save_prompt_bar.hide()
        self.save_prompt_bar.clear_credential()

    def _toggle_devtools(self) -> None:
        """Buka / fokus DevTools untuk tab yang aktif."""
        tab = self.tabs.currentWidget()
        if tab is None:
            return

        tid = id(tab)
        existing = self._devtools_windows.get(tid)

        # Kalau sudah ada dan visible → fokus
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.raise_()
                    existing.activateWindow()
                    return
            except RuntimeError:
                pass
            self._devtools_windows.pop(tid, None)

        # Buat DevTools baru
        win = open_devtools_for(tab.view, self)
        self._devtools_windows[tid] = win

    # ── Downloads ──────────────────────────────────────────────────
    def handle_download(self, download) -> None:
        dl_dir = self.store.settings.get("download_dir") or str(
            Path.home() / "Downloads"
        )
        try:
            Path(dl_dir).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("Cannot create download folder (%s): %s", dl_dir, exc)
            dl_dir = str(Path.home())
        if is_risky_download(download.downloadFileName()):
            ans = QMessageBox.warning(
                self, "Unduhan berisiko",
                f"<b>{html_escape(download.downloadFileName())}</b> adalah "
                "file yang bisa dijalankan langsung oleh sistem.<br><br>"
                "Unduh hanya jika Anda memercayai situs ini. Lanjutkan?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                download.cancel()
                return
        try:
            dl_url = download.url().toString()
        except RuntimeError:
            dl_url = ""
        log.info("Download requested: %s <- %s",
                 download.downloadFileName(), redact_url(dl_url))
        if dl_url and self.download_manager.find_active_duplicate(
            dl_url, download.downloadFileName()
        ):
            # Halaman sering memicu unduhan yang sama dua kali.
            download.cancel()
            self.toast.show_message(
                "Already downloading this file", key="dl-dup",
                duration_ms=2000,
            )
            return
        download.setDownloadDirectory(dl_dir)
        # Qt membuang unduhan yang tidak di-accept di handler ini, jadi
        # SEMUA di-accept; manager yang menjeda kelebihannya (antrean).
        download.accept()
        self.download_manager.add(download)

        self.download_shelf.add_download(download)

        if self._downloads_dlg is None:
            self._downloads_dlg = DownloadsDialog(
                self, manager=self.download_manager
            )
        self._downloads_dlg.add_download(download, show=False)

    def _on_download_finished(self, req) -> None:
        try:
            name = req.downloadFileName()
        except RuntimeError:
            return
        self.toast.show_message(
            f"Downloaded: {name}", key="download", duration_ms=2500
        )

    # ── Zoom / Fullscreen / Private ────────────────────────────────
    def zoom_in(self) -> None:
        view = self.current_view()
        if view:
            view.setZoomFactor(min(5.0, round(view.zoomFactor() + 0.1, 2)))
            self.toast.show_message(
                f"Zoom {int(view.zoomFactor() * 100)}%",
                key="zoom", duration_ms=1200,
            )

    def zoom_out(self) -> None:
        view = self.current_view()
        if view:
            view.setZoomFactor(max(0.25, round(view.zoomFactor() - 0.1, 2)))
            self.toast.show_message(
                f"Zoom {int(view.zoomFactor() * 100)}%",
                key="zoom", duration_ms=1200,
            )

    def zoom_reset(self) -> None:
        view = self.current_view()
        if view:
            view.setZoomFactor(1.0)
            self.toast.show_message(
                "Zoom 100%", key="zoom", duration_ms=1200
            )

    def _on_page_fullscreen(self, request, tab) -> None:
        """Tombol fullscreen di pemutar (YouTube, dll). Tanpa `accept()`
        Chromium menganggap permintaan ditolak, sehingga tidak terjadi apa-apa."""
        if request.toggleOn() and tab is not self.tabs.currentWidget():
            try:
                request.reject()
            except AttributeError:
                pass
            return
        request.accept()
        self._set_page_fullscreen(bool(request.toggleOn()), notify_page=False)

    def _set_page_fullscreen(self, on: bool, *, notify_page: bool = True) -> None:
        if on == self._page_fs:
            return
        widgets = [self.title_bar, self.navtb, self.tabs.tabBar(),
                   self.download_shelf, self.findbar, self.save_prompt_bar]
        if self.bookmark_bar is not None:
            widgets.append(self.bookmark_bar)
        if on:
            self._page_fs = True
            self._page_fs_state = {
                "visible": [(w, w.isVisible()) for w in widgets],
                "was_full": self.isFullScreen(),
                "was_max": self.isMaximized(),
            }
            for w in widgets:
                w.hide()
            self.glow.set_mode("off")
            self.showFullScreen()
            return
        st, self._page_fs_state = self._page_fs_state, {}
        self._page_fs = False
        for w, was_visible in st.get("visible", []):
            try:
                w.setVisible(was_visible)
            except RuntimeError:
                pass
        self.glow.set_mode(self.store.settings.get("window_glow", "rgb"))
        if not st.get("was_full", False):
            if st.get("was_max", False):
                self.showMaximized()
            else:
                self.showNormal()
        if notify_page:
            view = self.current_view()
            if view is not None:
                try:
                    from PyQt6.QtWebEngineCore import QWebEnginePage
                    view.page().triggerAction(
                        QWebEnginePage.WebAction.ExitFullScreen
                    )
                except (AttributeError, RuntimeError):
                    pass

    def toggle_fullscreen(self) -> None:
        if self._page_fs:
            self._set_page_fullscreen(False)
            return
        if self.isFullScreen():
            self.showNormal()
            self.title_bar.show()
            self.glow.set_mode(
                self.store.settings.get("window_glow", "rgb")
            )
        else:
            self.showFullScreen()
            self.title_bar.hide()
            self.glow.set_mode("off")

    def open_private_window(self) -> None:
        from .private_window import PrivateWindow
        MainWindow._private_windows = [
            w for w in MainWindow._private_windows if w.isVisible()
        ]
        win = PrivateWindow()
        MainWindow._private_windows.append(win)
        win.show()

    # ── Close ──────────────────────────────────────────────────────
    def closeEvent(self, event) -> None:
        if self._note_dlg is not None:
            self._note_dlg.flush()          # catatan yang belum sempat tersimpan
        try:
            self.download_shelf._auto_hide.stop()
        except (RuntimeError, AttributeError) as exc:
            log.debug("auto_hide.stop: %s", exc)
        for dt in list(self._devtools_windows.values()):
            try:
                dt.close()
            except RuntimeError:
                pass
        self._devtools_windows.clear()
        try:
            self._suspend_timer.stop()
        except RuntimeError as exc:
            log.debug("suspend_timer.stop: %s", exc)
        try:
            self._memmon.stop()
        except RuntimeError:
            pass
        try:
            if self._easylist_updater is not None:
                self._easylist_updater.stop()
        except RuntimeError:
            pass

        # Stop semua spinner yang masih jalan.
        for spinner in list(self._tab_spinners.values()):
            try:
                spinner.stop()
            except RuntimeError:
                pass
        self._tab_spinners.clear()
        try:
            self._vault_lock_timer.stop()
        except RuntimeError:
            pass
        try:
            self.vault.lock()
        except Exception:
            pass

        if not self._private:
            urls = []
            for i in range(self.tabs.count()):
                t = self.tabs.widget(i)
                if t is None:
                    continue
                susp_url = self.suspend_mgr.suspended_url(t)
                if susp_url:
                    urls.append(susp_url)
                    continue
                u = t.view.url().toString()
                if u and u != "about:blank":
                    urls.append(u)
            self.store.session = urls

            if self.store.settings.get("clear_on_exit", False):
                try:
                    self.profile.clearHttpCache()
                    self.profile.cookieStore().deleteAllCookies()
                except (RuntimeError, AttributeError) as exc:
                    log.warning("Failed to clear data on exit: %s", exc)
                self.store.history.clear()

            self.store.flush()
        event.accept()