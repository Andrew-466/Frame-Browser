"""Terjemahan halaman langsung di tempat (tanpa pengalihan ke situs lain).

Cara kerja:
1. Script kecil dijalankan di *isolated world* (halaman tidak bisa
   mengintip atau mengubahnya) lalu mengumpulkan text node yang layak
   terjemah. Hanya `nodeValue` yang diganti, jadi font, CSS, dan layout
   asli tetap dipakai.
2. Python mengirim teks berkelompok ke endpoint terjemahan lewat Qt
   Network (bukan dari dalam halaman, sehingga CSP situs tidak
   menghalangi dan halaman tidak melihat permintaannya).
3. Hasil dimasukkan kembali ke node yang sama. Konten yang muncul
   belakangan (scroll tak berujung, SPA) dipantau MutationObserver dan
   diterjemahkan juga.
4. "Show original" (atau "Translate page" di menu klik kanan) = kembalikan teks asli.

Tidak dilakukan: iframe lintas-origin, shadow DOM tertutup, teks di
dalam gambar/canvas, atribut (title/placeholder/alt).
"""
from __future__ import annotations

import json

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .core import log
from .translate import (
    build_request, join_batch, language_name, make_batches, normalize_server,
    normalize_target, parse_response, split_batch_result,
)

_WORLD = 2            # QWebEngineScript.UserWorld (terpisah dari script halaman)
_FETCH_CHUNK = 300    # node yang diambil per putaran
_MAX_PARALLEL = 2     # request berbarengan (kecil agar tidak kena pembatasan)
_POLL_MS = 1200
_MAX_ERRORS = 4

_JS_BOOT = r"""
(function () {
  if (window.__frameTr) return;
  var SKIP = {SCRIPT:1, STYLE:1, NOSCRIPT:1, CODE:1, PRE:1, TEXTAREA:1,
    INPUT:1, SELECT:1, OPTION:1, SVG:1, MATH:1, KBD:1, SAMP:1, IFRAME:1,
    CANVAS:1, TEMPLATE:1};
  var LETTER = /\p{L}/u;
  var st = {nodes: [], orig: [], queue: [], seen: new WeakSet(),
            lang0: null, hadLang: false, obs: null};

  function blocked(el) {
    for (var e = el; e; e = e.parentElement) {
      if (SKIP[(e.tagName || '').toUpperCase()]) return true;
      if (e.isContentEditable) return true;
      if (e.getAttribute && e.getAttribute('translate') === 'no') return true;
      if (e.classList && e.classList.contains('notranslate')) return true;
    }
    return false;
  }
  function add(node) {
    if (st.seen.has(node)) return;
    st.seen.add(node);
    var v = node.nodeValue;
    if (!v || v.length > 1500 || !LETTER.test(v)) return;
    var p = node.parentElement;
    if (!p || blocked(p)) return;
    st.nodes.push(node); st.orig.push(v); st.queue.push(st.nodes.length - 1);
  }
  function scan(n) {
    if (n.nodeType === 3) { add(n); return; }
    if (n.nodeType !== 1 || SKIP[(n.tagName || '').toUpperCase()]) return;
    var w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT, null), t;
    while ((t = w.nextNode())) add(t);
  }

  window.__frameTr = {
    start: function (lang) {
      var de = document.documentElement;
      st.hadLang = de.hasAttribute('lang');
      st.lang0 = de.getAttribute('lang');
      de.setAttribute('lang', lang);          // font/hyphenation sesuai bahasa baru
      scan(document.body || de);
      st.obs = new MutationObserver(function (ms) {
        for (var i = 0; i < ms.length; i++)
          for (var j = 0; j < ms[i].addedNodes.length; j++) scan(ms[i].addedNodes[j]);
      });
      st.obs.observe(de, {childList: true, subtree: true});
      return st.queue.length;
    },
    take: function (max) {
      var q = st.queue;
      if (!q.length) return '[]';
      var look = q.slice(0, 2000), tail = q.slice(2000);
      var h = window.innerHeight || 800, vis = [], rest = [];
      for (var i = 0; i < look.length; i++) {
        var n = st.nodes[look[i]], p = n && n.parentElement;
        var r = p && p.getBoundingClientRect();
        (r && r.bottom > -200 && r.top < h + 600 ? vis : rest).push(look[i]);
      }
      var order = vis.concat(rest), took = order.slice(0, max);
      st.queue = order.slice(max).concat(tail);
      var out = [];
      for (var k = 0; k < took.length; k++) {
        var t = (st.nodes[took[k]].nodeValue || '').replace(/\s+/g, ' ').trim();
        if (t) out.push([took[k], t]);
      }
      return JSON.stringify(out);
    },
    apply: function (pairs) {
      for (var i = 0; i < pairs.length; i++) {
        var n = st.nodes[pairs[i][0]];
        if (!n || !n.isConnected) continue;
        var o = st.orig[pairs[i][0]];
        n.nodeValue = o.match(/^\s*/)[0] + pairs[i][1] + o.match(/\s*$/)[0];
      }
    },
    restore: function () {
      if (st.obs) st.obs.disconnect();
      for (var i = 0; i < st.nodes.length; i++)
        if (st.nodes[i].isConnected) st.nodes[i].nodeValue = st.orig[i];
      var de = document.documentElement;
      if (st.hadLang) de.setAttribute('lang', st.lang0); else de.removeAttribute('lang');
      delete window.__frameTr;
    }
  };
})();
"""


class PageTranslator(QObject):
    status = pyqtSignal(str)        # pesan untuk toast
    finished = pyqtSignal(object)   # dikirim bila berhenti sendiri

    def __init__(self, view, target: str, parent=None, server: str = "") -> None:
        super().__init__(parent)
        self._view = view
        self._target = normalize_target(target)
        self._server = normalize_server(server)
        self._nam = QNetworkAccessManager(self)
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._tick)
        self._gen = 0
        self.active = False
        self._queue: list[list[tuple[int, str]]] = []
        self._replies: set[QNetworkReply] = set()
        self._fetching = False
        self._errors = 0
        self._total = 0
        self._done = 0
        self._checked_lang = False
        self._announced = False
        self._more = False             # masih ada node antre di halaman
        view.loadStarted.connect(self._on_load_started)

    # ── Kontrol ─────────────────────────────────────────────────────
    def start(self) -> None:
        self.active = True
        self._gen += 1
        src = _JS_BOOT + f"\nwindow.__frameTr.start({json.dumps(self._target)});"
        self._js(src)
        self._timer.start()
        QTimer.singleShot(150, self._tick)

    def stop(self, restore: bool = True) -> None:
        self._gen += 1                      # jawaban yang masih jalan diabaikan
        self.active = False
        self._timer.stop()
        for r in list(self._replies):
            r.abort()
        self._replies.clear()
        self._queue.clear()
        self._fetching = False
        try:
            self._view.loadStarted.disconnect(self._on_load_started)
        except (TypeError, RuntimeError):
            pass
        if restore:
            self._js("if (window.__frameTr) window.__frameTr.restore();")

    def _on_load_started(self) -> None:
        # Halaman baru: DOM lama hilang, tidak ada yang perlu dipulihkan.
        self.stop(restore=False)
        self.finished.emit(self)

    def _fail(self, message: str) -> None:
        self.stop(restore=False)
        self.status.emit(message)
        self.finished.emit(self)

    # ── JS ──────────────────────────────────────────────────────────
    def _js(self, src: str, callback=None) -> None:
        try:
            page = self._view.page()
            if callback is None:
                page.runJavaScript(src, _WORLD)
            else:
                page.runJavaScript(src, _WORLD, callback)
        except (RuntimeError, AttributeError) as exc:
            log.debug("PageTranslator JS gagal: %s", exc)

    def _tick(self) -> None:
        if (not self.active or self._fetching or self._queue
                or len(self._replies) > 0):
            return
        self._fetching = True
        gen = self._gen
        self._js(
            f"window.__frameTr ? window.__frameTr.take({_FETCH_CHUNK}) : '[]'",
            lambda res, g=gen: self._on_items(res, g),
        )

    def _on_items(self, result, gen: int) -> None:
        if gen != self._gen:
            return
        self._fetching = False
        try:
            items = [(int(i), str(t)) for i, t in json.loads(result or "[]")]
        except (ValueError, TypeError):
            return
        self._more = len(items) >= _FETCH_CHUNK
        if not items:
            return
        self._total += len(items)
        self._queue.extend(make_batches(items))
        self._pump()

    # ── Jaringan ────────────────────────────────────────────────────
    def _pump(self) -> None:
        while self.active and self._queue and len(self._replies) < _MAX_PARALLEL:
            self._send(self._queue.pop(0))

    def _send(self, batch: list[tuple[int, str]]) -> None:
        url, body = build_request(join_batch(batch), self._target, self._server)
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(12_000)
        if body is None:
            reply = self._nam.get(req)
        else:
            req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                          "application/json")
            reply = self._nam.post(req, body)
        self._replies.add(reply)
        gen = self._gen
        reply.finished.connect(
            lambda r=reply, b=batch, g=gen: self._on_reply(r, b, g)
        )

    def _on_reply(self, reply: QNetworkReply, batch, gen: int) -> None:
        self._replies.discard(reply)
        try:
            if gen != self._gen:
                return
            err = reply.error()
            if err != QNetworkReply.NetworkError.NoError:
                self._errors += 1
                log.info("Translate halaman: %s", reply.errorString())
                if self._errors >= _MAX_ERRORS:
                    self._fail("Translation failed (check your internet connection).")
                    return
                self._queue.insert(0, batch)      # coba lagi
                return
            parsed = parse_response(bytes(reply.readAll()), self._server)
            if parsed is None:
                self._handle_unparsed(batch)
                return
            text, detected = parsed
            if not self._checked_lang:
                self._checked_lang = True
                if detected != "?" and self._same_language(detected):
                    self.stop(restore=True)
                    self.status.emit(
                        f"This page is already in {language_name(self._target)}."
                    )
                    self.finished.emit(self)
                    return
            parts = split_batch_result(text, len(batch))
            if parts is None:
                if len(batch) > 1:               # bagi dua lalu ulangi
                    mid = len(batch) // 2
                    self._queue[:0] = [batch[:mid], batch[mid:]]
                    return
                parts = [" ".join(text.split())]
            self._apply([(i, p) for (i, _), p in zip(batch, parts) if p])
            self._done += len(batch)
            self._report()
        finally:
            reply.deleteLater()
            if self.active:
                self._pump()

    def _handle_unparsed(self, batch) -> None:
        if len(batch) > 1:
            mid = len(batch) // 2
            self._queue[:0] = [batch[:mid], batch[mid:]]
        # satu item yang tak terbaca dibiarkan apa adanya

    def _same_language(self, detected: str) -> bool:
        d, t = (detected or "").lower(), self._target.lower()
        if d == t:
            return True
        return "-" not in t and d.split("-")[0] == t

    def _apply(self, pairs: list[tuple[int, str]]) -> None:
        if pairs:
            payload = json.dumps(pairs, ensure_ascii=True)
            self._js(f"if (window.__frameTr) window.__frameTr.apply({payload});")

    def _report(self) -> None:
        if self._queue or self._replies:
            if self._total >= 80:
                self.status.emit(f"Translating… {self._done}/{self._total}")
        elif not self._announced and not self._more:
            self._announced = True
            self.status.emit(
                f"Page translated to {language_name(self._target)}. "
                "Use Tools ▸ Translate ▸ Show original to restore the text."
            )
