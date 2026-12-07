"""DevTools window — F12 untuk buka Chrome DevTools panel."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMainWindow

from .core import log


class DevToolsWindow(QMainWindow):
    """Window terpisah yang menampilkan DevTools untuk QWebEnginePage."""

    def __init__(self, inspected_page: QWebEnginePage, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Frame — DevTools")
        self.resize(1100, 700)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._view = QWebEngineView(self)
        self._devtools_page = QWebEnginePage(self._view)
        self._view.setPage(self._devtools_page)
        self.setCentralWidget(self._view)

        try:
            inspected_page.setDevToolsPage(self._devtools_page)
            log.info("DevTools attached to page")
        except (AttributeError, RuntimeError) as exc:
            log.warning("setDevToolsPage failed: %s", exc)


def open_devtools_for(view: QWebEngineView, parent=None) -> DevToolsWindow:
    """Buka DevTools untuk QWebEngineView yang diberikan."""
    win = DevToolsWindow(view.page(), parent)
    win.show()
    win.raise_()
    win.activateWindow()
    return win