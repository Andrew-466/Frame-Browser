from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, QUrl, pyqtSignal, pyqtSlot

from .core import log
from .passwords import effective_domain

_MAX_FIELD = 512


class PasswordBridge(QObject):
    """Bridge yang di-expose ke JS via QWebChannel (ApplicationWorld).

    JS hanya dipercaya untuk `username` dan `password`. Domain dan URL
    SELALU diambil dari tab (`url_provider`) — nilai yang dikirim JS
    hanya dipakai untuk mendeteksi ketidakcocokan (mis. redirect di
    tengah jalan), tidak pernah untuk menentukan domain penyimpanan.
    """

    credentialSubmitted = pyqtSignal(str, str, str, str)
    fieldFocused = pyqtSignal(float, float, float, float)   # kolom login difokuskan (px CSS)
    fieldBlurred = pyqtSignal()

    def __init__(
        self,
        url_provider: Callable[[], QUrl] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._url_provider = url_provider

    @pyqtSlot(str, str, str, str)
    def reportLogin(
        self, domain: str, username: str, password: str, url: str
    ) -> None:
        """Dipanggil dari JS saat form login di-submit."""
        if not password or len(password) > _MAX_FIELD:
            return
        if len(username) > _MAX_FIELD:
            return
        if self._url_provider is None:
            return

        tab_url = self._url_provider()
        if tab_url is None or tab_url.scheme().lower() not in ("http", "https"):
            return
        tab_host = tab_url.host()
        if not tab_host:
            return

        # Klaim JS harus sama dengan tab; kalau beda (redirect / forgery)
        # lebih aman tidak menyimpan apa-apa.
        if effective_domain(domain) != effective_domain(tab_host):
            log.debug(
                "reportLogin diabaikan: klaim JS %r != tab %r", domain, tab_host
            )
            return

        log.debug("PasswordBridge.reportLogin host=%s", tab_host)
        self.credentialSubmitted.emit(
            tab_host, username, password, tab_url.toString()
        )

    @pyqtSlot(float, float, float, float)
    def reportFieldFocus(self, x: float, y: float, w: float, h: float) -> None:
        """Dipanggil dari JS saat kolom login difokuskan. Hanya posisi, tanpa isi kolom."""
        if self._url_provider is None:
            return
        tab_url = self._url_provider()
        if tab_url is None or tab_url.scheme().lower() not in ("http", "https"):
            return
        vals = (x, y, w, h)
        if any(v != v or abs(v) > 100_000 for v in vals):        # NaN / tidak masuk akal
            return
        self.fieldFocused.emit(x, y, w, h)

    @pyqtSlot()
    def reportFieldBlur(self) -> None:
        self.fieldBlurred.emit()
