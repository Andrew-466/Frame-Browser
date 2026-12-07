"""Kartu unduhan: header (ikon+nama) dan footer (status, ikon, bar)."""
from __future__ import annotations

import pytest

pytest.importorskip("PyQt6.QtWebEngineCore")

from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest as R  # noqa: E402

from frame.download_item import (  # noqa: E402
    DownloadFooter, DownloadHeader, DownloadItemWidget, DownloadProgressBar,
)

S = R.DownloadState


class Fake(QObject):
    totalBytesChanged = pyqtSignal()
    stateChanged = pyqtSignal(object)
    isPausedChanged = pyqtSignal()

    def __init__(self, name="a.zip", got=0, total=100, state=S.DownloadInProgress,
                 paused=False):
        super().__init__()
        self.n, self.g, self.t, self.st, self.p = name, got, total, state, paused

    def downloadFileName(self): return self.n
    def downloadDirectory(self): return "/tmp"
    def totalBytes(self): return self.t
    def receivedBytes(self): return self.g
    def state(self): return self.st
    def isPaused(self): return self.p
    def interruptReasonString(self): return ""
    def cancel(self): pass


def test_card_is_split_into_header_and_footer():
    w = DownloadItemWidget(Fake("song.mp3"))
    assert isinstance(w.header, DownloadHeader)
    assert isinstance(w.footer, DownloadFooter)
    assert w.header.name.full_text() == "song.mp3"
    assert not w.header.kind_icon.pixmap().isNull()
    # Alias lama tetap menunjuk widget yang sama.
    assert w.bar is w.footer.bar and w.status is w.footer.status
    assert isinstance(w.bar, DownloadProgressBar)


def test_footer_buttons_are_icon_only_with_tooltips():
    f = DownloadFooter()
    for b in (f.pause_btn, f.retry_btn, f.cancel_btn, f.open_btn, f.folder_btn):
        assert b.text() == ""
        assert not b.icon().isNull()
        assert b.toolTip()


@pytest.mark.parametrize("state,paused,visible,enabled_open", [
    (S.DownloadInProgress, False, {"pause": True, "cancel": True}, False),
    (S.DownloadInProgress, True, {"pause": True, "cancel": True}, False),
    (S.DownloadCompleted, False, {"pause": False, "cancel": False}, True),
])
def test_button_states(state, paused, visible, enabled_open):
    w = DownloadItemWidget(Fake(got=50, state=state, paused=paused))
    w.show()
    assert w.pause_btn.isVisible() is visible["pause"]
    assert w.cancel_btn.isVisible() is visible["cancel"]
    assert w.open_btn.isEnabled() is enabled_open
    assert w.pause_btn.toolTip() == ("Resume" if paused else "Pause")
    w.close()


def test_progress_value_and_state_property():
    w = DownloadItemWidget(Fake(got=25, total=100))
    assert w.bar.value() == 25
    assert w.bar.property("dl") == "downloading"
    done = DownloadItemWidget(Fake(got=100, total=100, state=S.DownloadCompleted))
    assert done.bar.value() == 100 and done.bar.property("dl") == "done"
    unknown = DownloadItemWidget(Fake(got=5, total=0))
    assert unknown.bar.maximum() == unknown.bar.minimum()   # mode tak-tentu


def test_progress_bar_paints_every_state_without_error():
    from PyQt6.QtGui import QImage
    for val, rng, state in ((0, (0, 100), "downloading"),
                            (40, (0, 100), "downloading"),
                            (100, (0, 100), "done"),
                            (10, (0, 100), "failed"),
                            (0, (0, 0), "downloading")):
        bar = DownloadProgressBar()
        bar.resize(300, 6)
        bar.setRange(*rng)
        bar.setValue(val)
        bar.setProperty("dl", state)
        img = QImage(300, 6, QImage.Format.Format_ARGB32)
        bar.render(img)
        assert not img.isNull()


def test_long_filename_is_elided_with_full_tooltip():
    name = "x" * 200 + ".mp3"
    w = DownloadItemWidget(Fake(name))
    w.resize(400, 120)
    w.show()
    w.name._apply()
    assert w.name.text().endswith("…")
    assert w.name.toolTip() == name
    w.close()
