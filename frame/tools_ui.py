"""Dialog utilitas: Penerjemah teks terpilih & Catatan Cepat."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QDesktopServices, QFont, QGuiApplication, QTextCharFormat, QTextListFormat,
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPlainTextEdit, QPushButton, QMessageBox, QTextEdit,
    QToolButton, QVBoxLayout, QWidget,
)

from .core import log
from .icons import (
    SVG_APP_WINDOW, SVG_BOLD, SVG_COPY, SVG_FOLDER_OPEN, SVG_ITALIC, SVG_LIST,
    SVG_LIST_ORDERED, SVG_OPEN_FILE, SVG_PLUS, SVG_SAVE, SVG_TRASH, icon_from_svg,
)
from .theme import current_colors
from .noteio import (
    import_legacy, list_notes, new_note_path, note_title, read_note, write_note,
)
from .translate import (
    LANGUAGES, MAX_SELECTION_CHARS, build_request, language_name,
    normalize_server, normalize_target, parse_response, service_name,
)


class TranslateDialog(QDialog):
    """Terjemahkan teks terpilih. Deteksi bahasa sumber otomatis."""

    target_changed = pyqtSignal(str)     # agar pilihan bahasa diingat

    def __init__(self, parent: QWidget, text: str, target: str,
                 server: str = "") -> None:
        super().__init__(parent)
        self._server = normalize_server(server)
        self.setWindowTitle("Translate")
        self.resize(520, 420)
        self._text = (text or "").strip()
        self._nam = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None

        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.lbl_src = QLabel("Original text")
        top.addWidget(self.lbl_src, 1)
        top.addWidget(QLabel("To:"))
        self.cmb = QComboBox()
        for code, name in LANGUAGES.items():
            self.cmb.addItem(name, code)
        self.cmb.setCurrentIndex(
            max(0, self.cmb.findData(normalize_target(target)))
        )
        self.cmb.currentIndexChanged.connect(self._on_target_changed)
        top.addWidget(self.cmb)
        lay.addLayout(top)

        self.src = QPlainTextEdit(self._text[:MAX_SELECTION_CHARS])
        self.src.setReadOnly(True)
        self.src.setMaximumHeight(130)
        lay.addWidget(self.src)

        lay.addWidget(QLabel("Translation"))
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        lay.addWidget(self.out, 1)

        self.lbl_note = QLabel(
            f"The text is sent to {service_name(self._server)} to be translated."
        )
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setStyleSheet("font-size: 11px; color: gray;")
        lay.addWidget(self.lbl_note)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_copy = QPushButton("Copy translation")
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self.out.toPlainText())
        )
        btns.addWidget(self.btn_copy)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        btns.addWidget(btn_close)
        lay.addLayout(btns)

        if len(self._text) > MAX_SELECTION_CHARS:
            self.lbl_note.setText(
                self.lbl_note.text()
                + f" Only the first {MAX_SELECTION_CHARS} characters are translated."
            )
        QTimer.singleShot(0, self._request)

    # ── Jaringan ────────────────────────────────────────────────────
    def current_target(self) -> str:
        return str(self.cmb.currentData() or "id")

    def _on_target_changed(self, _i: int) -> None:
        self.target_changed.emit(self.current_target())
        self._request()

    def _request(self) -> None:
        if self._reply is not None:
            self._reply.abort()
            self._reply.deleteLater()
            self._reply = None
        self.out.setPlainText("Translating…")
        self.btn_copy.setEnabled(False)
        url, body = build_request(self._text, self.current_target(), self._server)
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(10_000)
        if body is None:
            self._reply = self._nam.get(req)
        else:
            req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                          "application/json")
            self._reply = self._nam.post(req, body)
        self._reply.finished.connect(self._on_finished)

    def _on_finished(self) -> None:
        reply, self._reply = self._reply, None
        if reply is None:
            return
        try:
            if reply.error() == QNetworkReply.NetworkError.OperationCanceledError:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                log.info("Translate gagal: %s", reply.errorString())
                self.out.setPlainText(
                    "Translation failed (check your internet connection).")
                return
            parsed = parse_response(bytes(reply.readAll()), self._server)
            if parsed is None:
                self.out.setPlainText(
                    "The translation service returned an unrecognized response.")
                return
            text, detected = parsed
            self.out.setPlainText(text)
            self.btn_copy.setEnabled(True)
            self.lbl_src.setText(f"Original text ({language_name(detected)})")
        finally:
            reply.deleteLater()

    def closeEvent(self, e) -> None:
        if self._reply is not None:
            self._reply.abort()
        super().closeEvent(e)


class QuickNoteDialog(QDialog):
    """Catatan cepat: banyak catatan Markdown (daftar di kiri), tersimpan
    otomatis di folder `notes/` pada folder data Frame."""

    open_tab = pyqtSignal()

    def __init__(self, parent: QWidget, folder: Path, legacy: Path | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Quick Note")
        self.resize(860, 520)
        self._dir = Path(folder)
        self._path: Path | None = None
        self._dirty = False
        self._loading = False
        if legacy is not None:
            import_legacy(self._dir, legacy)

        c = current_colors()
        self.setStyleSheet(f"""
            QListWidget#NoteList {{ background: transparent; border: none; outline: none; }}
            QListWidget#NoteList::item {{ padding: 9px 12px; border-radius: 8px; margin: 1px 0; }}
            QListWidget#NoteList::item:hover {{ background: {c["bg_lighter"]}; }}
            QListWidget#NoteList::item:selected {{ background: {c["accent_soft"]}; color: {c["text"]}; }}
            QToolButton#NoteTool {{ border: none; border-radius: 8px; padding: 6px; background: transparent; }}
            QToolButton#NoteTool:hover {{ background: {c["bg_lighter"]}; }}
            QToolButton#NoteTool:pressed {{ background: {c["accent_soft"]}; }}
            QToolButton#NoteDanger:hover {{ background: rgba(255, 80, 80, 40); }}
            QTextEdit#NoteEdit {{ border: none; background: transparent; padding: 4px 8px;
                                 font-size: 15px; }}
            QFrame#NoteSide {{ background: {c["bg_light"]}; border-radius: 12px; }}
        """)
        ic, ic_dim = c["text"], c["text_dim"]

        def tool(svg, tip, slot, key="", name="NoteTool", color=ic):
            b = QToolButton()
            b.setObjectName(name)
            b.setIcon(icon_from_svg(svg, color=color, size=20))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(tip + (f" ({key})" if key else ""))
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if key:
                b.setShortcut(key)
            b.clicked.connect(slot)
            return b

        root = QHBoxLayout(self)
        root.setSpacing(12)
        side = QFrame()
        side.setObjectName("NoteSide")
        side.setFixedWidth(210)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        head = QHBoxLayout()
        title = QLabel("Notes")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        head.addWidget(title, 1)
        head.addWidget(tool(SVG_PLUS, "New note", self._new, "Ctrl+N"))
        sl.addLayout(head)
        self.list = QListWidget()
        self.list.setObjectName("NoteList")
        sl.addWidget(self.list, 1)
        root.addWidget(side)

        right = QVBoxLayout()
        bar = QHBoxLayout()
        bar.setSpacing(2)
        for svg, tip, key, slot in (
            (SVG_BOLD, "Bold", "Ctrl+B", self._bold),
            (SVG_ITALIC, "Italic", "Ctrl+I", self._italic),
            (SVG_LIST, "Bulleted list", "", lambda: self._list(QTextListFormat.Style.ListDisc)),
            (SVG_LIST_ORDERED, "Numbered list", "", lambda: self._list(QTextListFormat.Style.ListDecimal)),
        ):
            bar.addWidget(tool(svg, tip, slot, key))
        bar.addStretch(1)
        for svg, tip, slot, name in (
            (SVG_COPY, "Copy text", self._copy, "NoteTool"),
            (SVG_SAVE, "Save a copy as…", self._save_as, "NoteTool"),
            (SVG_OPEN_FILE, "Open file", self._open_file, "NoteTool"),
            (SVG_FOLDER_OPEN, "Show folder", self._open_folder, "NoteTool"),
            (SVG_APP_WINDOW, "Open all notes in a tab", self.open_tab.emit, "NoteTool"),
            (SVG_TRASH, "Delete note", self._delete, "NoteDanger"),
        ):
            bar.addWidget(tool(svg, tip, slot, name=name,
                               color=c["danger"] if name == "NoteDanger" else ic_dim))
        right.addLayout(bar)

        self.edit = QTextEdit()
        self.edit.setObjectName("NoteEdit")
        self.edit.setAcceptRichText(False)        # tempel = teks biasa
        self.edit.setPlaceholderText("Write a note… saved automatically.")
        right.addWidget(self.edit, 1)

        foot = QHBoxLayout()
        self.lbl = QLabel("Saved")
        self.lbl.setStyleSheet(f"font-size: 11px; color: {ic_dim};")
        foot.addWidget(self.lbl)
        self.lbl_path = QLabel()
        self.lbl_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_path.setStyleSheet(f"font-size: 11px; color: {ic_dim};")
        self.lbl_path.setAlignment(Qt.AlignmentFlag.AlignRight)
        foot.addWidget(self.lbl_path, 1)
        right.addLayout(foot)
        root.addLayout(right, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(800)
        self._timer.timeout.connect(self._save)
        self.edit.textChanged.connect(self._on_changed)
        self._reload_list()
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self._new()
        self.list.currentItemChanged.connect(self._on_select)

    # ── Daftar & pindah catatan ─────────────────────────────────────
    def _reload_list(self, select: Path | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for path, title in list_notes(self._dir):
            it = QListWidgetItem(title)
            it.setData(Qt.ItemDataRole.UserRole, str(path))
            self.list.addItem(it)
            if select is not None and path == select:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        if select is None and self.list.count():
            self.list.setCurrentRow(0)
            self._open(Path(self.list.item(0).data(Qt.ItemDataRole.UserRole)))

    def _on_select(self, cur, _prev) -> None:
        if cur is not None:
            target, prev = Path(cur.data(Qt.ItemDataRole.UserRole)), self._path
            self._leave()
            if prev is not None and not prev.exists():   # catatan kosong terhapus
                self._reload_list(select=target)
            self._open(target)

    def _open(self, path: Path) -> None:
        self._loading = True
        self._path = path
        self.edit.setMarkdown(read_note(path))
        self._loading = False
        self._dirty = False
        self.lbl.setText("Saved")
        self.lbl_path.setText(str(path))

    def _leave(self) -> None:
        """Simpan catatan yang ditinggalkan; catatan kosong dihapus."""
        self._timer.stop()
        self._save()
        if self._path and not self.edit.toPlainText().strip():
            self._path.unlink(missing_ok=True)

    def _new(self) -> None:
        self._leave()
        path = new_note_path(self._dir)
        write_note(path, "")
        self._reload_list(select=path)
        self._open(path)
        self.edit.setFocus()

    def _delete(self) -> None:
        if self._path and QMessageBox.question(
                self, "Delete note", "Delete this note?"
        ) == QMessageBox.StandardButton.Yes:
            self._timer.stop()
            self._dirty = False
            self._path.unlink(missing_ok=True)
            self._path = None
            self._reload_list()
            if not self.list.count():
                self._new()

    # ── Format ──────────────────────────────────────────────────────
    def _merge(self, **kw) -> None:
        f = QTextCharFormat()
        if "bold" in kw:
            f.setFontWeight(QFont.Weight.Bold if kw["bold"] else QFont.Weight.Normal)
        if "italic" in kw:
            f.setFontItalic(kw["italic"])
        self.edit.mergeCurrentCharFormat(f)
        self.edit.setFocus()

    def _bold(self) -> None:
        self._merge(bold=self.edit.fontWeight() < QFont.Weight.Bold)

    def _italic(self) -> None:
        self._merge(italic=not self.edit.fontItalic())

    def _list(self, style) -> None:
        c = self.edit.textCursor()
        lst = c.currentList()
        if lst is not None and lst.format().style() == style:
            blk = c.block()
            lst.remove(blk)
            bf = blk.blockFormat()
            bf.setIndent(0)
            c.setBlockFormat(bf)
        else:
            c.createList(style)
        self.edit.setFocus()

    # ── Aksi ────────────────────────────────────────────────────────
    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.edit.toPlainText())
        self.lbl.setText("Copied")

    def _save_as(self) -> None:
        name, _ = QFileDialog.getSaveFileName(
            self, "Save note as", str(Path.home() / "note.md"),
            "Markdown (*.md);;Text (*.txt)")
        if name:
            ok = write_note(Path(name), self.edit.toMarkdown())
            self.lbl.setText("Saved a copy" if ok else "Could not save the copy!")

    def _open_file(self) -> None:
        self._save()
        if self._path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))

    def _open_folder(self) -> None:
        self._save()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._dir)))

    def _on_changed(self) -> None:
        if self._loading:
            return
        self._dirty = True
        self.lbl.setText("Saving…")
        self._timer.start()

    def _save(self) -> None:
        if not self._dirty or self._path is None:
            return
        text = self.edit.toMarkdown()
        ok = write_note(self._path, text)
        self._dirty = not ok
        it = self.list.currentItem()
        if ok and it is not None:
            it.setText(note_title(text))
        self.lbl.setText(
            f"Saved · {len(self.edit.toPlainText())} characters"
            if ok else "Could not save the note!")

    def flush(self) -> None:
        self._timer.stop()
        self._save()

    def closeEvent(self, e) -> None:
        self._leave()
        super().closeEvent(e)
