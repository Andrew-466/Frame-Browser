"""Terjemahan offline memakai model Argos Translate (tanpa dependensi Qt).

Hanya butuh `ctranslate2` + `sentencepiece` (opsional, dicek saat
dipakai) — bukan paket `argostranslate` utuh yang menyeret torch.
Model `.argosmodel` = zip berisi `metadata.json`, `model/` (CTranslate2)
dan `sentencepiece.model`; diunduh per pasangan bahasa oleh pengguna.

Mesin dipasang sebagai server HTTP kecil di 127.0.0.1 yang berbicara
seperti LibreTranslate (`POST /translate`), sehingga kode terjemahan
halaman/teks terpilih tidak perlu tahu apakah mesinnya offline.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

INDEX_URL = ("https://raw.githubusercontent.com/argosopentech/"
             "argospm-index/main/index.json")
MAX_UNPACKED = 1_500_000_000        # batas aman isi zip model (byte)
MAX_SENTENCE = 250                  # potong kalimat lebih panjang dari ini
_NON_LATIN = {"ja", "ko", "zh", "zt", "ru", "uk", "bg", "ar", "fa", "ur",
              "hi", "th", "el", "he"}


def available() -> bool:
    try:
        import ctranslate2  # noqa: F401
        import sentencepiece  # noqa: F401
    except ImportError:
        return False
    return True


# ── Deteksi bahasa dari aksara ─────────────────────────────────────
_SCRIPTS = (                       # (kode, rentang Unicode)
    ("ja", re.compile("[぀-ヿ]")),
    ("ko", re.compile("[가-힯ᄀ-ᇿ]")),
    ("zh", re.compile("[一-鿿]")),
    ("ru", re.compile("[Ѐ-ӿ]")),
    ("ar", re.compile("[؀-ۿ]")),
    ("hi", re.compile("[ऀ-ॿ]")),
    ("th", re.compile("[฀-๿]")),
    ("el", re.compile("[Ͱ-Ͽ]")),
    ("he", re.compile("[֐-׿]")),
)


def detect_script(text: str) -> str | None:
    """Kode bahasa untuk teks beraksara non-Latin, None bila Latin/tak jelas.
    Kana menang atas Han (Jepang memakai keduanya)."""
    counts = {c: len(rx.findall(text)) for c, rx in _SCRIPTS}
    letters = sum(1 for ch in text if ch.isalpha()) or 1
    code, n = max(counts.items(), key=lambda kv: kv[1])
    if n / letters < 0.3:
        return None
    return "ja" if code == "zh" and counts["ja"] else code


def split_sentences(text: str) -> list[str]:
    """Pecah per kalimat (ujung .!?。！？), lalu potong yang masih terlalu panjang."""
    out: list[str] = []
    for s in re.split(r"(?<=[.!?。！？])\s+", text.strip()):
        while len(s) > MAX_SENTENCE:
            cut = s.rfind(" ", 0, MAX_SENTENCE)
            cut = cut if cut > 0 else MAX_SENTENCE
            out.append(s[:cut])
            s = s[cut:].lstrip()
        if s:
            out.append(s)
    return out


# ── Penyimpanan model ──────────────────────────────────────────────
class ModelStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def installed(self) -> dict[tuple[str, str], dict]:
        found: dict[tuple[str, str], dict] = {}
        for meta in self.root.glob("*/metadata.json"):
            try:
                m = json.loads(meta.read_text("utf-8"))
                found[(m["from_code"], m["to_code"])] = {
                    "dir": meta.parent,
                    "target_prefix": m.get("target_prefix", "") or "",
                }
            except (OSError, ValueError, KeyError):
                continue
        return found

    def remove(self, src: str, tgt: str) -> None:
        info = self.installed().get((src, tgt))
        if info:
            shutil.rmtree(info["dir"], ignore_errors=True)

    def install(self, url: str, progress=None) -> tuple[str, str]:
        """Unduh + pasang satu `.argosmodel`; -> (from, to). Memblokir:
        panggil dari thread. `progress(bytes_done, total_or_0)`."""
        if not url.startswith("https://"):
            raise ValueError("Model download must use https.")
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            tmp_dir = Path(tmp)
            archive = tmp_dir / "pkg.zip"
            with urllib.request.urlopen(url, timeout=30) as r, \
                    open(archive, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while chunk := r.read(256 * 1024):
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            return self._unpack(archive, tmp_dir)

    def _unpack(self, archive: Path, tmp_dir: Path) -> tuple[str, str]:
        out = tmp_dir / "x"
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("Model archive is unexpectedly large.")
            base = out.resolve()
            for name in z.namelist():                  # cegah zip-slip
                if not (out / name).resolve().is_relative_to(base):
                    raise ValueError("Unsafe path in model archive.")
            z.extractall(out)
        metas = list(out.glob("**/metadata.json"))
        if not metas:
            raise ValueError("Not a valid Argos model (no metadata.json).")
        pkg = metas[0].parent
        m = json.loads(metas[0].read_text("utf-8"))
        src, tgt = m["from_code"], m["to_code"]
        if not (pkg / "model").is_dir() or not (
                (pkg / "sentencepiece.model").exists()):
            raise ValueError("Unsupported model format.")
        dest = self.root / f"{src}_{tgt}"
        shutil.rmtree(dest, ignore_errors=True)
        shutil.move(str(pkg), str(dest))
        return src, tgt


def fetch_index(url: str = INDEX_URL) -> list[dict]:
    """Daftar model yang tersedia: [{from_code, from_name, to_code, to_name, link}]."""
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))
    rows = []
    for p in data:
        if p.get("type", "translate") == "translate" and p.get("links"):
            rows.append({k: p.get(k, "") for k in
                         ("from_code", "from_name", "to_code", "to_name")}
                        | {"link": p["links"][0]})
    return rows


# ── Mesin ──────────────────────────────────────────────────────────
class Engine:
    def __init__(self, store: ModelStore) -> None:
        self.store = store
        self.hint = ""              # bahasa halaman (<html lang>), opsional
        self._cache: dict[tuple[str, str], tuple] = {}
        self._lock = threading.Lock()

    def route(self, src: str, tgt: str) -> list[tuple[str, str]] | None:
        have = self.store.installed()
        if (src, tgt) in have:
            return [(src, tgt)]
        if (src, "en") in have and ("en", tgt) in have:     # lewat Inggris
            return [(src, "en"), ("en", tgt)]
        return None

    def guess_source(self, text: str, tgt: str) -> str | None:
        have = {s for s, _t in self.store.installed()}
        code = detect_script(text)
        if code:
            return code if code in have else None
        hint = re.split(r"[-_]", self.hint.lower())[0] if self.hint else ""
        if hint in have and hint != tgt:
            return hint
        latin = [s for s in have if s not in _NON_LATIN and s != tgt]
        return latin[0] if len(latin) == 1 else None

    def _load(self, pair: tuple[str, str]):
        if pair not in self._cache:
            import ctranslate2
            import sentencepiece as spm
            info = self.store.installed()[pair]
            d = info["dir"]
            self._cache[pair] = (
                ctranslate2.Translator(str(d / "model"), device="cpu",
                                       inter_threads=1, intra_threads=4),
                spm.SentencePieceProcessor(
                    model_file=str(d / "sentencepiece.model")),
                info["target_prefix"],
            )
        return self._cache[pair]

    def _run(self, pair: tuple[str, str], sentences: list[str]) -> list[str]:
        tr, sp, prefix = self._load(pair)
        tokens = [sp.encode(s, out_type=str) for s in sentences]
        res = tr.translate_batch(
            tokens, beam_size=2, num_hypotheses=1, max_decoding_length=512,
            target_prefix=[[prefix]] * len(tokens) if prefix else None,
        )
        out = []
        for r in res:
            toks = r.hypotheses[0]
            if prefix and toks and toks[0] == prefix:
                toks = toks[1:]
            out.append(sp.decode_pieces(toks).replace("▁", " ").strip())
        return out

    def translate(self, text: str, src: str, tgt: str) -> str:
        """Teks berbaris-baris -> terjemahan dengan jumlah baris sama."""
        route = self.route(src, tgt)
        if route is None:
            raise LookupError(f"No offline model for {src} → {tgt}.")
        lines = text.split("\n")
        with self._lock:
            for pair in route:
                lines = self._translate_lines(pair, lines)
        return "\n".join(lines)

    def _translate_lines(self, pair, lines: list[str]) -> list[str]:
        sents: list[str] = []
        spans: list[tuple[int, int]] = []
        for ln in lines:
            parts = split_sentences(ln) if ln.strip() else []
            spans.append((len(sents), len(sents) + len(parts)))
            sents.extend(parts)
        done = self._run(pair, sents) if sents else []
        return [" ".join(done[a:b]) for a, b in spans]

    def handle(self, payload: dict) -> dict:
        """Isi permintaan gaya LibreTranslate -> isi respons."""
        text = str(payload.get("q", ""))
        tgt = str(payload.get("target", ""))
        src = str(payload.get("source", "auto"))
        if src == "auto":
            src = self.guess_source(text, tgt) or ""
            if not src:
                raise LookupError("Can't tell the source language; "
                                  "download its model or open a page with a lang tag.")
        return {"translatedText": self.translate(text, src, tgt),
                "detectedLanguage": {"language": src}}


class LocalServer:
    """Server loopback; menolak permintaan yang membawa header Origin
    (artinya datang dari halaman web, bukan dari Frame)."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._srv: ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        if self._srv is None:
            engine = self.engine

            class H(BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def do_POST(self):
                    code, body = 200, {}
                    try:
                        if self.headers.get("Origin") or self.path != "/translate":
                            raise PermissionError("forbidden")
                        n = min(int(self.headers.get("Content-Length") or 0), 100_000)
                        body = engine.handle(json.loads(self.rfile.read(n)))
                    except PermissionError:
                        code, body = 403, {"error": "forbidden"}
                    except Exception as exc:       # noqa: BLE001 - dilaporkan ke klien
                        code, body = 400, {"error": str(exc)}
                    raw = json.dumps(body).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

            self._srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
            self._srv.daemon_threads = True
            threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self._srv.server_address[1]}"

    def stop(self) -> None:
        if self._srv:
            self._srv.shutdown()
            self._srv = None
