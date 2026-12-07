"""Single-instance IPC untuk Frame — pakai QLocalServer/QLocalSocket.

Skema:
  1. Saat startup, coba connect ke socket existing.
  2. Kalau connect berhasil → ada instance lain → kirim URL ke sana,
     return True (caller exit tanpa membuat MainWindow).
  3. Kalau connect gagal → tidak ada instance → caller memanggil
     `start_server()` LEBIH DULU sebelum membuat MainWindow, lalu
     memeriksa `server.listening`.

Keamanan / ketahanan:
  - Socket hanya bisa diakses pemilik (UserAccessOption) dan namanya
    memuat username, sehingga user lain di mesin yang sama tidak bisa
    mengirim URL atau bentrok nama.
  - Socket "basi" hanya dihapus setelah dicek benar-benar tidak ada
    instance hidup di baliknya (tidak ada lagi perebutan socket).
  - Pembacaan payload non-blocking (signal), dengan batas ukuran,
    jumlah URL, dan timeout — klien yang macet tidak membekukan UI.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QLocalServer, QLocalSocket

from .core import is_safe_url, log

SOCKET_BASE = "frame-browser-single-instance-v1"
CONNECT_TIMEOUT_MS = 400
PROBE_TIMEOUT_MS = 1000
READ_TIMEOUT_MS = 500

# Baris khusus di payload: minta instance yang berjalan mengangkat window-nya.
# Bukan URL (\x01 bukan whitespace maupun pemisah baris), jadi tidak bisa
# tertukar dengan URL sungguhan.
RAISE_MARKER = "\x01raise"

MAX_PAYLOAD_BYTES = 64 * 1024
MAX_URLS = 20
MAX_URL_LEN = 8192


def _socket_name() -> str:
    """Nama socket per-user."""
    try:
        import getpass
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 — getuser bisa gagal di lingkungan aneh
        user = ""
    user = re.sub(r"[^A-Za-z0-9_.-]", "_", user)[:64]
    return f"{SOCKET_BASE}-{user}" if user else SOCKET_BASE


def _instance_alive(name: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(name)
    alive = sock.waitForConnected(PROBE_TIMEOUT_MS)
    if alive:
        sock.disconnectFromServer()
    return alive


def try_forward_to_existing(urls: list[str]) -> bool:
    """Coba kirim URLs ke instance yang sudah berjalan.

    Return True kalau ada instance lain dan URLs berhasil dikirim —
    caller harus exit tanpa membuat MainWindow.
    Return False kalau tidak ada instance (caller harus buat window baru).
    """
    sock = QLocalSocket()
    sock.connectToServer(_socket_name())
    if not sock.waitForConnected(CONNECT_TIMEOUT_MS):
        return False

    # Selalu kirim marker "raise" — juga saat tidak ada URL, supaya
    # meluncurkan Frame lagi mengangkat window yang sudah terbuka.
    payload = "\n".join([RAISE_MARKER, *urls]).encode("utf-8")
    sock.write(payload)
    sock.waitForBytesWritten(READ_TIMEOUT_MS)
    sock.disconnectFromServer()
    return True


def wants_raise(data: bytes) -> bool:
    """True kalau payload memuat permintaan angkat-window."""
    text = data[:MAX_PAYLOAD_BYTES].decode("utf-8", errors="ignore")
    return RAISE_MARKER in (ln.strip() for ln in text.splitlines())


def parse_payload(data: bytes) -> list[str]:
    """Ubah payload mentah menjadi daftar URL yang aman & terbatas."""
    text = data[:MAX_PAYLOAD_BYTES].decode("utf-8", errors="ignore")
    urls: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line == RAISE_MARKER or len(line) > MAX_URL_LEN:
            continue
        if not is_safe_url(line):
            log.warning("IPC: URL ditolak: %s", line[:80])
            continue
        urls.append(line)
        if len(urls) >= MAX_URLS:
            break
    return urls


class _Server(QObject):
    """QLocalServer wrapper — emit `urls_received` saat ada payload masuk."""

    urls_received = pyqtSignal(list)
    raise_requested = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(
            QLocalServer.SocketOption.UserAccessOption
        )
        self._server.newConnection.connect(self._on_connection)
        self.listening: bool = self._listen()

    def _listen(self) -> bool:
        name = _socket_name()
        if self._server.listen(name):
            log.debug("Single-instance server listening di %s", name)
            return True

        if (self._server.serverError()
                == QAbstractSocket.SocketError.AddressInUseError):
            if _instance_alive(name):
                log.info("Instance lain sudah berjalan di %s", name)
                return False
            # Socket basi (instance sebelumnya crash) — aman dihapus.
            QLocalServer.removeServer(name)
            if self._server.listen(name):
                return True

        log.warning(
            "Tidak bisa listen di %s: %s", name, self._server.errorString()
        )
        return False

    def _on_connection(self) -> None:
        sock = self._server.nextPendingConnection()
        if sock is None:
            return

        buf = bytearray()
        state = {"done": False}

        def finish() -> None:
            if state["done"]:
                return
            state["done"] = True
            try:
                buf.extend(bytes(sock.readAll()))
                sock.abort()
                sock.deleteLater()
            except RuntimeError:
                pass
            raw = bytes(buf)
            urls = parse_payload(raw)
            if urls:
                self.urls_received.emit(urls)      # callback juga mengangkat window
            elif wants_raise(raw):
                self.raise_requested.emit()

        def on_ready() -> None:
            if state["done"]:
                return
            try:
                buf.extend(bytes(sock.readAll()))
            except RuntimeError:
                return
            if len(buf) > MAX_PAYLOAD_BYTES:
                finish()

        sock.readyRead.connect(on_ready)
        sock.disconnected.connect(finish)
        QTimer.singleShot(READ_TIMEOUT_MS, finish)

        # Data/disconnect bisa sudah terjadi sebelum signal tersambung.
        on_ready()
        if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            finish()

    def close(self) -> None:
        try:
            self._server.close()
        except RuntimeError:
            pass
        QLocalServer.removeServer(_socket_name())


def start_server(
    on_urls: Callable[[list[str]], None],
    on_raise: Callable[[], None] | None = None,
) -> _Server:
    """Jalankan IPC server. `on_urls` dipanggil saat ada URL dari instance
    lain; `on_raise` saat instance lain diluncurkan tanpa URL.

    Periksa `server.listening`: False berarti instance lain sudah memegang
    socket (kalah balapan) — caller sebaiknya meneruskan URL ke sana lalu
    keluar.
    """
    server = _Server()
    server.urls_received.connect(on_urls)
    if on_raise is not None:
        server.raise_requested.connect(on_raise)
    return server
