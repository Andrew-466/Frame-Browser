from __future__ import annotations

import tempfile
from pathlib import Path

from frame.noteio import MAX_NOTE_CHARS, read_note, write_note


def test_roundtrip_and_no_tmp_left():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "sub" / "note.txt"
        assert read_note(p) == ""
        assert write_note(p, "halo — dunia ✓")
        assert read_note(p) == "halo — dunia ✓"
        assert not list(p.parent.glob("*.tmp"))


def test_truncates_huge_note():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "n.txt"
        assert write_note(p, "x" * (MAX_NOTE_CHARS + 50))
        assert len(read_note(p)) == MAX_NOTE_CHARS
