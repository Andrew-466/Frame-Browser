"""Baca/tulis catatan cepat secara atomik (tanpa dependensi Qt)."""
from __future__ import annotations

import os
from pathlib import Path

MAX_NOTE_CHARS = 200_000


def read_note(path: Path) -> str:
    try:
        return Path(path).read_text("utf-8")[:MAX_NOTE_CHARS]
    except (OSError, UnicodeDecodeError):
        return ""


def write_note(path: Path, text: str) -> bool:
    """Tulis ke file sementara lalu `os.replace` agar tidak setengah jadi."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text((text or "")[:MAX_NOTE_CHARS], "utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# ── Banyak catatan: satu file Markdown per catatan di folder `notes/` ──
def notes_dir(base: Path) -> Path:
    return Path(base) / "notes"


def note_title(text: str) -> str:
    """Judul = baris pertama yang berisi teks (tanpa tanda Markdown)."""
    for line in (text or "").splitlines():
        t = line.strip().lstrip("#>*-+ ").strip("*_` ")
        if t:
            return t[:40]
    return "Untitled"


def list_notes(folder: Path) -> list[tuple[Path, str]]:
    """[(path, judul)] — terbaru diubah di atas."""
    files = sorted(Path(folder).glob("*.md"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return [(p, note_title(read_note(p))) for p in files]


def new_note_path(folder: Path) -> Path:
    import time
    stem = time.strftime("%Y%m%d-%H%M%S")
    p, n = Path(folder) / f"{stem}.md", 1
    while p.exists():
        p, n = Path(folder) / f"{stem}-{n}.md", n + 1
    return p


def import_legacy(folder: Path, legacy: Path) -> None:
    """Catatan tunggal lama (quick_note.txt) jadi catatan pertama; file
    lama dibiarkan sebagai cadangan."""
    folder = Path(folder)
    if not any(folder.glob("*.md")) and Path(legacy).exists():
        text = read_note(legacy)
        if text.strip():
            write_note(new_note_path(folder), text)
