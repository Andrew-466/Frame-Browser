"""Halaman Settings "Translation": pilih mesin + kelola model offline."""
from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from . import offline

ENGINES = (("google", "Google Translate (online)"),
           ("server", "LibreTranslate server"),
           ("offline", "Offline models (on this computer)"))


class _Bus(QObject):                 # sinyal dari thread kerja ke UI
    index = pyqtSignal(object)       # list[dict] atau str (pesan galat)
    progress = pyqtSignal(str)
    done = pyqtSignal(str)


class TranslationBox(QGroupBox):
    def __init__(self, settings: dict, store: offline.ModelStore) -> None:
        super().__init__("Translation")
        self._store = store
        self._rows: list[dict] = []
        self._busy = False
        self._bus = _Bus(self)
        self._bus.index.connect(self._on_index)
        self._bus.progress.connect(lambda m: self.lbl.setText(m))
        self._bus.done.connect(self._on_done)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.engine = QComboBox()
        for code, name in ENGINES:
            self.engine.addItem(name, code)
        self.engine.setCurrentIndex(
            max(0, self.engine.findData(settings.get("translate_engine", "google"))))
        form.addRow("Engine", self.engine)
        self.server = QLineEdit(settings.get("translate_server", ""))
        self.server.setPlaceholderText("e.g. http://localhost:5000")
        form.addRow("Server URL", self.server)
        lay.addLayout(form)
        self.engine.currentIndexChanged.connect(self._sync)

        self.models = QGroupBox("Offline models")
        ml = QVBoxLayout(self.models)
        self.note = QLabel(
            "Each model translates one direction (e.g. Indonesian → English); "
            "other pairs go through English, so they need two models. Best for "
            "formal text; slang and chat are translated worse than Google.")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("font-size: 11px; color: gray;")
        ml.addWidget(self.note)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter languages…")
        self.filter.textChanged.connect(self._fill)
        ml.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setMinimumHeight(220)
        self.list.itemSelectionChanged.connect(self._sync)
        ml.addWidget(self.list)
        row = QHBoxLayout()
        self.btn_get = QPushButton("Download")
        self.btn_get.clicked.connect(self._download)
        self.btn_del = QPushButton("Remove")
        self.btn_del.setObjectName("DangerButton")
        self.btn_del.clicked.connect(self._remove)
        self.btn_refresh = QPushButton("Refresh list")
        self.btn_refresh.clicked.connect(self._load_index)
        for b in (self.btn_get, self.btn_del, self.btn_refresh):
            row.addWidget(b)
        row.addStretch(1)
        ml.addLayout(row)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        ml.addWidget(self.lbl)
        lay.addWidget(self.models)

        if not offline.available():
            self.lbl.setText("Offline engine not installed: "
                             "pip install ctranslate2 sentencepiece")
        self._fill()
        self._sync()
        self._load_index()

    # ── nilai untuk disimpan ──────────────────────────────────────
    def values(self) -> tuple[str, str]:
        return str(self.engine.currentData()), self.server.text()

    # ── UI ────────────────────────────────────────────────────────
    def _sync(self) -> None:
        eng = self.engine.currentData()
        self.server.setEnabled(eng == "server")
        self.models.setEnabled(eng == "offline")
        sel = self._selected()
        have = self._installed()
        self.btn_get.setEnabled(
            not self._busy and sel is not None
            and (sel["from_code"], sel["to_code"]) not in have)
        self.btn_del.setEnabled(
            not self._busy and sel is not None
            and (sel["from_code"], sel["to_code"]) in have)

    def _installed(self):
        return self._store.installed()

    def _selected(self) -> dict | None:
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _fill(self) -> None:
        q = self.filter.text().strip().lower()
        have = self._installed()
        keep = self._selected()
        self.list.clear()
        rows = list(self._rows)
        known = {(r["from_code"], r["to_code"]) for r in rows}
        for (s, t) in have:                      # tetap tampil bila indeks gagal dimuat
            if (s, t) not in known:
                rows.append({"from_code": s, "to_code": t,
                             "from_name": s, "to_name": t, "link": ""})
        for r in sorted(rows, key=lambda r: (r["from_name"], r["to_name"])):
            label = f'{r["from_name"]} → {r["to_name"]}'
            if q and q not in label.lower():
                continue
            ok = (r["from_code"], r["to_code"]) in have
            it = QListWidgetItem(("✓  " if ok else "     ") + label)
            it.setData(Qt.ItemDataRole.UserRole, r)
            self.list.addItem(it)
            if keep and keep["link"] == r["link"] and keep["from_code"] == r["from_code"]:
                self.list.setCurrentItem(it)

    def _load_index(self) -> None:
        self.lbl.setText("Loading model list…")

        def work() -> None:
            try:
                self._bus.index.emit(offline.fetch_index())
            except Exception as exc:       # noqa: BLE001 - tampil ke pengguna
                self._bus.index.emit(f"Couldn't load the model list: {exc}")
        threading.Thread(target=work, daemon=True).start()

    def _on_index(self, result) -> None:
        if isinstance(result, str):
            self.lbl.setText(result)
        else:
            self._rows = result
            self.lbl.setText("")
        self._fill()
        self._sync()

    def _download(self) -> None:
        sel = self._selected()
        if not sel or not sel["link"] or self._busy:
            return
        self._busy = True
        self._sync()
        name = f'{sel["from_name"]} → {sel["to_name"]}'

        def prog(done: int, total: int) -> None:
            mb = done / 1e6
            self._bus.progress.emit(
                f"Downloading {name}… {mb:.0f}"
                + (f" / {total / 1e6:.0f} MB" if total else " MB"))

        def work() -> None:
            try:
                self._store.install(sel["link"], prog)
                self._bus.done.emit(f"{name} installed.")
            except Exception as exc:       # noqa: BLE001 - tampil ke pengguna
                self._bus.done.emit(f"Download failed: {exc}")
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, msg: str) -> None:
        self._busy = False
        self.lbl.setText(msg)
        self._fill()
        self._sync()

    def _remove(self) -> None:
        sel = self._selected()
        if sel:
            self._store.remove(sel["from_code"], sel["to_code"])
            self.lbl.setText("Model removed.")
            self._fill()
            self._sync()
