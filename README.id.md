<div align="center">

<img src="frame/data/ikon.png" alt="Frame logo" width="120">

# Frame

**Browser ringan berbasis PyQt6 WebEngine, dibangun untuk laptop berspesifikasi rendah.**

[![Tests](https://img.shields.io/github/actions/workflow/status/<owner>/<repo>/tests.yml?branch=main&label=tests)](../../actions)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#-prasyarat-sistem)
[![PyQt6](https://img.shields.io/badge/PyQt6-%E2%89%A56.6-41cd52)](#-prasyarat-sistem)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](#-lisensi)
[![Version](https://img.shields.io/badge/version-0.2.0-orange)](#-status-proyek)

**Bahasa:** 🇮🇩 Indonesia · [🇬🇧 English](./README.md)

</div>

---

## 📋 Daftar Isi

1. [Pengenalan](#-pengenalan)
2. [Prasyarat Sistem](#-prasyarat-sistem)
3. [Instalasi](#-instalasi)
4. [Panduan Penggunaan](#-panduan-penggunaan)
5. [Struktur Proyek & Dokumentasi Kode](#-struktur-proyek--dokumentasi-kode)
6. [Pengujian](#-pengujian)
7. [Keterbatasan yang Diketahui](#-keterbatasan-yang-diketahui)
8. [Kontribusi](#-kontribusi)
9. [Melaporkan Bug](#-melaporkan-bug)
10. [Lisensi](#-lisensi)
11. [Kontak](#-kontak)
12. [Status Proyek](#-status-proyek)

---

## 📖 Pengenalan

**Frame** adalah browser web ringan yang dibangun di atas **PyQt6** dan mesin render **QtWebEngine (Chromium)**. Proyek ini dibuat untuk menjawab satu masalah spesifik: kebanyakan browser modern (Chrome, Edge, Firefox) cukup boros RAM/CPU, sehingga terasa berat di laptop berspesifikasi rendah — sementara alternatif browser "ringan" yang ada seringkali mengorbankan fitur keamanan dasar atau kenyamanan pemakaian sehari-hari.

Frame mencoba mengambil jalan tengah: tetap berbasis mesin Chromium yang matang dan aman (lewat QtWebEngine), tapi dengan konfigurasi, batasan proses, dan mode hemat daya yang bisa disesuaikan untuk perangkat dengan RAM terbatas — tanpa menghilangkan fitur inti yang diharapkan dari browser modern.

### ✨ Fitur Unggulan

| Kategori | Fitur |
|---|---|
| **Performa** | Mode Hemat Daya (WebGL/PDF viewer off, batas proses renderer), auto-deteksi RAM sistem, auto-suspend tab idle dengan whitelist domain, saklar GPU (Hardware acceleration), log memori di `frame.log` |
| **Tab & Navigasi** | Multi-tab dengan pin, duplikat, buka ulang tab tertutup (`Ctrl+Shift+T`), restore session + posisi scroll, tab bar menyatu dengan title bar (gaya Chrome), kontrol media saat mouse di atas tab |
| **Privasi & Keamanan** | AdBlocker berbasis EasyList (aturan jaringan + filter kosmetik, update otomatis), jendela penyamaran (cache di memori, tanpa cookie persisten), proteksi kebocoran IP via WebRTC, whitelist skema URL (blokir `javascript:`, `data:`, `vbscript:`, dll.), manajer izin per-situs (kamera/mikrofon/lokasi/notifikasi) |
| **Password Manager** | Vault terenkripsi (AES-256-GCM) dengan proteksi *perangkat* (Windows DPAPI, buka otomatis) atau *master password* (Argon2id), kotak melayang untuk autofill / simpan password, **autentikator 2FA** bawaan (TOTP, kode langsung + hitung mundur), cadangan & pemulihan terenkripsi (`.framebak`) |
| **Antarmuka** | 9 tema (Dark, Light, Midnight, Nord, Forest, Violet, AMOLED, Paper, Rose) dipilih lewat kartu pratinjau, gaya & animasi tab baru, jendela frameless dengan custom title bar + glow border, jam + tanggal kecil di title bar, sidebar utilitas di kanan (maks. 6 alat tersemat), saklar beranimasi, bookmark bar dengan overflow menu, find-in-page, toast notification |
| **Media** | Arahkan mouse ke tab yang memutar audio/video → kartu dengan putar/jeda, progres, dan **layar mini** (jendela kecil selalu-di-atas berisi video) |
| **Terjemahan** | Terjemahkan halaman di tempat (endpoint web Google, server LibreTranslate sendiri, atau **offline** dengan model Argos), dialog terjemah teks terpilih |
| **Kenyamanan** | Bookmark, riwayat (maks. 5000 entri), manajer unduhan dengan antrean/retry, catatan cepat (semua catatan juga bisa dibuka di tab) — semuanya dengan UI bawaan |
| **Integrasi OS** | Bisa didaftarkan sebagai kandidat default browser (Windows/Linux), single-instance dengan IPC (klik link dari aplikasi lain akan diteruskan ke jendela yang sudah terbuka, bukan membuka jendela baru) |

### 🛠️ Teknologi Utama

- **[Python](https://www.python.org/)** 3.10+ — bahasa utama
- **[PyQt6](https://www.riverbankcomputing.com/software/pyqt/)** — binding Qt6 untuk antarmuka desktop
- **[PyQt6-WebEngine](https://pypi.org/project/PyQt6-WebEngine/)** (Chromium/QtWebEngine) — mesin render halaman web
- **[pytest](https://pytest.org/)** — kerangka pengujian otomatis
- **[PyInstaller](https://pyinstaller.org/)** — pembuatan build standalone (`.exe`/binary)
- **GitHub Actions** — CI, menjalankan test matrix di Ubuntu/Windows/macOS × Python 3.10/3.12

> Frame **tidak** menggunakan database eksternal maupun server backend — semua data (bookmark, riwayat, sesi, pengaturan) disimpan lokal dalam file JSON di direktori data pengguna (di Windows: `%APPDATA%\Frame\Frame`). Login tersimpan ada di file terenkripsi terpisah, `vault.json`. Tidak ada file `.env` yang dibutuhkan untuk menjalankan proyek ini.

---

## 💻 Prasyarat Sistem

Pastikan hal-hal berikut terpenuhi sebelum instalasi:

| Kebutuhan | Versi Minimum | Keterangan |
|---|---|---|
| **Python** | 3.10 atau lebih baru | Cek dengan `python --version` |
| **pip** | Versi terbaru disarankan | `python -m pip install --upgrade pip` |
| **RAM** | 4 GB (minimum), 8 GB (disarankan) | Di bawah 4 GB, Mode Hemat Daya otomatis aktif |
| **Sistem Operasi** | Windows 10+, macOS 11+, atau Linux (X11/Wayland) | |
| **Ruang disk** | ± 500 MB kosong | Untuk dependensi PyQt6 + komponen Chromium bawaan QtWebEngine |

### Dependensi Python (terpasang otomatis lewat `pip install`)

- `PyQt6 >= 6.6`
- `PyQt6-WebEngine >= 6.6`
- `cryptography >= 42.0` (enkripsi vault)
- `argon2-cffi >= 23.1` (turunan kunci master password)
- `tldextract >= 5.1` (mencocokkan login tersimpan dengan situs)
- `psutil >= 5.9` (log memori)
- *(opsional, dev)* `pytest >= 7.0`
- *(opsional, terjemahan offline)* `ctranslate2` dan `sentencepiece`

### Library sistem tambahan (khusus Linux)

QtWebEngine butuh beberapa library sistem yang biasanya tidak terpasang secara default:

```bash
sudo apt install libegl1 libgl1 libxkbcommon-x11-0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xfixes0 libxcb-sync1 libxcb-xkb1 libdbus-1-3
```

> Windows dan macOS tidak butuh langkah tambahan ini — semua dependensi native sudah dibawa oleh wheel `PyQt6-WebEngine`.

---

## 🚀 Instalasi

### 1. Kloning repositori

```bash
git clone https://github.com/<owner>/<repo>.git
cd <repo>
```

### 2. Buat virtual environment (sangat disarankan)

```bash
python -m venv .venv

# Aktifkan:
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (cmd)
.venv\Scripts\activate.bat
# Linux / macOS
source .venv/bin/activate
```

### 3. Instal proyek beserta dependensinya

```bash
# Instalasi standar
pip install -e .

# Kalau ingin sekalian menjalankan test suite (dev)
pip install -e ".[dev]"

```

Perintah `pip install -e .` membaca `pyproject.toml`, memasang `PyQt6`/`PyQt6-WebEngine`, dan mendaftarkan perintah `frame` sebagai entry point (lihat bagian `[project.scripts]` di `pyproject.toml`).

### 4. Variabel lingkungan & konfigurasi

Frame **tidak memerlukan file `.env`**. Tidak ada API key, secret, atau koneksi database yang perlu dikonfigurasi sebelum menjalankan aplikasi. Satu-satunya environment variable yang relevan bersifat opsional:

| Variabel | Fungsi | Wajib? |
|---|---|---|
| `QTWEBENGINE_CHROMIUM_FLAGS` | Override flag Chromium yang dipakai Frame secara default (mis. untuk eksperimen performa) | Tidak — kalau di-set manual, Frame akan menampilkan warning di stderr bahwa flag bawaannya (termasuk proteksi WebRTC) tidak diterapkan |

Pengaturan aplikasi sehari-hari (tema, mode hemat daya, whitelist auto-suspend, dsb.) **tidak** diatur lewat file konfigurasi manual — semuanya tersedia lewat menu **Settings** di dalam aplikasi setelah dijalankan, dan otomatis tersimpan sebagai JSON di direktori data pengguna.

### 5. Database

**Tidak ada database yang perlu disiapkan.** Bookmark, riwayat, sesi, dan pengaturan disimpan sebagai file JSON lokal (dikelola oleh modul `frame/store.py`), dibuat otomatis saat aplikasi pertama kali dijalankan.

---

## 📘 Panduan Penggunaan

### Menjalankan di lingkungan pengembangan

Dari root direktori proyek (dengan virtual environment aktif):

```bash
python -m frame
```

Alternatif — kalau proyek sudah ter-install (`pip install -e .`), bisa juga langsung:

```bash
frame
```

Saat pertama kali dijalankan, Frame otomatis mendeteksi RAM sistem. Kalau RAM terdeteksi di bawah 4 GB, **Mode Hemat Daya** akan aktif otomatis (bisa diubah manual kapan saja lewat Settings).

### Membuka URL langsung dari command line

```bash
python -m frame https://example.com
```

Kalau Frame sudah berjalan (instance lain terdeteksi lewat mekanisme single-instance), URL akan otomatis diteruskan ke jendela yang sudah terbuka — bukan membuka jendela baru.

### Menjalankan test suite

```bash
pytest -q
```

### Membangun executable standalone (build "produksi")

Frame sudah menyediakan `Frame.spec` untuk [PyInstaller](https://pyinstaller.org/):

```bash
pip install pyinstaller
pyinstaller Frame.spec
```

Hasil build akan muncul di folder `dist/`.

### Menjadikan Frame sebagai kandidat default browser (opsional)

- **Windows**: jalankan `python scripts/install_windows_default.py` lalu ikuti instruksi di layar (import file `.reg` yang dihasilkan, lalu pilih Frame secara manual lewat *Settings → Apps → Default apps* — Windows tidak mengizinkan aplikasi mengubah default browser secara otomatis).
- **Linux**: gunakan berkas `.desktop` standar (`xdg-settings set default-web-browser frame.desktop`).

### 🧰 Sidebar utilitas (sisi kanan)

Bilah tipis di kanan menampung maksimal **6 alat tersemat**. Pakai tombol penggeser di bawah bilah (*Choose utilities*) untuk mencentang alat yang disematkan; menu *Tools* menampilkan semuanya.

- **Translate page / selection** – teks halaman diganti langsung di tempat, jadi font, CSS, dan layout asli tetap (klik lagi untuk mengembalikan; *Translate to* memilih bahasa). Teks terpilih (klik kanan → *Translate selection*) tampil di dialog kecil dengan deteksi bahasa otomatis. Mesin (Settings): `google` (endpoint web tidak resmi, tanpa API key), `server` (URL LibreTranslate milikmu) atau `offline` (model Argos, berjalan di 127.0.0.1; butuh `ctranslate2` + `sentencepiece` dan pasangan bahasa yang diunduh).
- **Pick color from page** – bekukan tampilan halaman, klik satu piksel untuk menyalin warnanya sebagai HEX / RGB / HSL (`Tab` mengganti format).
- **Measure pixels** – tarik kotak untuk membaca ukurannya; ukuran disalin ke clipboard.
- **Quick note / All notes** – catatan cepat tersimpan otomatis ke `quick_note.txt`; *All notes* membukanya di tab.
- **Downloads**, **Clear cache now** (hanya cache HTTP; cookie/login tetap) dan **Log memory now**.

### 🔑 Password Manager (`Ctrl+Shift+P`)

- **Vault**: disimpan di `vault.json`, AES-256-GCM. Pilih proteksi *perangkat* (kunci dibungkus Windows DPAPI, terbuka otomatis — program apa pun dengan akun Windows yang sama bisa mendekripsinya) atau **master password** (Argon2id; terkunci setelah `password_manager_autolock_sec`, default 300 dtk).
- **Simpan & autofill**: setelah kamu mengirim form login, kotak kecil melayang menanyakan *Simpan / Jangan sekarang*. Saat kolom login difokuskan, kotak melayang menampilkan akun yang cocok. Hanya di halaman `https://` (dan `localhost`).
- **Autentikator 2FA**: tempel kunci setup (atau tautan `otpauth://`) ke kolom *Kunci 2FA* pada kredensial. Daftar menampilkan kode 6 digit langsung (HMAC-SHA1, 30 dtk) dengan hitung mundur; salin dengan satu klik. Kode bergantung pada jam sistem yang benar (Windows: `w32tm /resync` di terminal admin).
- **Cadangan & pemulihan**: ekspor semuanya ke file `.framebak` terenkripsi (dilindungi password pilihanmu); impor menggabungkan dan melewati entri yang sudah ada.

### 🎬 Media di tab & layar mini

Arahkan mouse ke tab ±0,4 detik: bila halamannya punya audio/video, kartu muncul di bawah tab berisi judul, bar progres, **putar/jeda** dan **layar mini**. Layar mini memindahkan halaman ke jendela kecil yang bisa digeser dan diubah ukurannya, selalu di atas, hanya menampilkan video (tombol *Kembali* mengembalikannya). Berjalan di halaman `http(s)`. Di situs dengan lapisan pemutar yang rumit, sebagian halaman bisa tetap terlihat di sekitar video.

### 🕒 Jam di title bar

Jam kecil di samping tombol jendela; arahkan mouse untuk tanggal lengkap (hari, tanggal, bulan, tahun).

### Contoh penggunaan fitur utama

| Aksi | Cara |
|---|---|
| Tab baru | `Ctrl+T` atau klik ikon `+` |
| Buka ulang tab yang baru ditutup | `Ctrl+Shift+T` |
| Address bar | `Ctrl+L` |
| Bookmark halaman / tampilkan bookmark bar | `Ctrl+D` / `Ctrl+Shift+B` |
| Riwayat / Unduhan | `Ctrl+H` / `Ctrl+J` |
| Zoom besar / kecil / reset | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` |
| DevTools | `F12` |
| Password Manager | `Ctrl+Shift+P` |
| Mundur / Maju | `Alt+←` / `Alt+→` |
| Pindah tab | `Ctrl+Tab` / klik tab |
| Cari di halaman | `Ctrl+F` |
| Jendela penyamaran | Menu ☰ → *New Private Window* |
| Fullscreen | `F11` |
| Buka Settings (tema, mode hemat daya, auto-suspend) | Menu ☰ → *Settings* |

---

## 🗂️ Struktur Proyek & Dokumentasi Kode

```
browser3/
├── frame/                      # Source code utama (package Python)
│   ├── __main__.py             # Entry point: python -m frame
│   ├── core.py                 # Path, logging, i18n, deteksi RAM, flag Chromium
│   ├── main_window.py          # Jendela utama (frameless + tab + toolbar)
│   ├── web.py                  # WebView, BrowserTab, BrowserTabBar, FrameWebPage
│   ├── tab_container.py        # Pemisah QTabBar dari QStackedWidget (tab di title bar)
│   ├── titlebar.py             # Custom title bar (drag, resize, tombol jendela)
│   ├── chrome.py               # Window chrome frameless + efek glow border
│   ├── downloads.py            # DownloadManager: antrean + retry otomatis
│   ├── download_logic.py       # Logika murni (antrean, ETA, jenis file) — diuji unit
│   ├── ui_bars.py              # FindBar, BookmarkBar (dengan overflow), DownloadShelf
│   ├── theme.py                # Warna tema, stylesheet QSS, Qt palette
│   ├── icons.py                # Render ikon SVG → QIcon (DPI-aware, cached)
│   ├── dialogs.py               # Dialog Bookmarks, History, Downloads, Settings
│   ├── store.py                # Persistensi: bookmark, riwayat, sesi, pengaturan (JSON)
│   ├── suspend_manager.py      # Auto-suspend tab idle, pin, whitelist
│   ├── permissions.py          # Manajer izin per-origin (kamera, mikrofon, dll.)
│   ├── adblock.py              # AdBlocker berbasis daftar host
│   ├── internal.py             # Skema `frame://` + halaman New Tab
│   ├── private_window.py       # Jendela penyamaran (wrapper MainWindow)
│   ├── singleton.py            # Single-instance IPC (QLocalServer/QLocalSocket)
│   ├── spinner.py              # Indikator loading berputar di tab
│   ├── toast.py                # Notifikasi toast non-blocking
│   ├── sidebar.py              # Bilah utilitas sisi kanan (alat tersemat)
│   ├── media.py                # Kartu media saat hover tab + layar mini
│   ├── vault.py / passwords.py # Vault terenkripsi, logika kredensial
│   ├── totp.py                 # Kode 2FA (RFC 6238)
│   ├── dpapi.py                # Pembungkus Windows DPAPI (proteksi perangkat)
│   ├── password_bridge.py      # Jembatan QWebChannel untuk autofill
│   ├── autofill_popup.py       # Daftar autofill melayang
│   ├── save_prompt.py          # Kotak simpan-password melayang
│   ├── switch.py               # Widget saklar on/off beranimasi
│   ├── theme_picker.py         # Kartu pratinjau tema
│   ├── translate.py, pagetranslate.py, offline.py, offline_ui.py  # Terjemahan (online/offline)
│   ├── picker.py, colorutil.py, noteio.py, tools_ui.py             # Pemilih warna, penggaris, catatan
│   ├── memlog.py, memmonitor.py                                    # Log memori
│   ├── devtools.py             # Jendela DevTools (F12)
│   └── data/                   # Aset statis: adblock_hosts.txt, autofill.js, qwebchannel.js, ikon, string i18n
├── scripts/                     # Script pendukung (registrasi default browser Windows)
├── tests/                       # Unit test (pytest)
├── run_frame.py                 # Entry point khusus untuk PyInstaller
├── Frame.spec                   # Konfigurasi build PyInstaller
├── pyproject.toml                # Metadata proyek & dependensi
└── .github/workflows/tests.yml   # CI: test matrix (3 OS × 2 versi Python)
```

### Penjelasan modul-modul utama

<details>
<summary><strong>frame/core.py</strong> — Fondasi aplikasi</summary>

Berisi path direktori data, setup logging, loader i18n, daftar mesin pencari, validasi keamanan URL (`is_safe_url`), dan logika deteksi RAM + pembangunan flag Chromium (`pre_init_should_use_low_end()`, `detect_total_ram_gb()`). Fungsi-fungsi ini dipanggil paling awal, **sebelum** `QApplication` dibuat.
</details>

<details>
<summary><strong>frame/main_window.py</strong> — Jendela utama</summary>

Kelas `MainWindow`: merangkai toolbar navigasi, address bar, tab container, dan seluruh dialog. Menangani restore session, shortcut keyboard, serta koordinasi antar-modul (tema, suspend manager, permission manager).
</details>

<details>
<summary><strong>frame/web.py</strong> — Lapisan web engine</summary>

`WebView` (subclass `QWebEngineView`), `BrowserTab` (satu tab = satu `WebView` + metadata), `BrowserTabBar` (tab bar custom dengan lebar tetap & elide), dan `FrameWebPage` (subclass `QWebEnginePage` untuk intercept navigasi, permission request, dan fullscreen).
</details>

<details>
<summary><strong>frame/store.py</strong> — Persistensi data</summary>

Kelas `Store`: baca/tulis bookmark, riwayat (dibatasi `deque` 5000 entri), sesi tab terakhir, dan pengaturan pengguna — semuanya sebagai file JSON di direktori data. Tidak ada dependensi database eksternal.
</details>

<details>
<summary><strong>frame/suspend_manager.py</strong> — Manajemen tab idle</summary>

Menidurkan tab yang tidak aktif melebihi durasi tertentu (default 180 detik) untuk menghemat RAM, dengan pengecualian untuk tab yang di-pin, domain whitelist, atau tab dengan form yang belum disubmit.
</details>

<details>
<summary><strong>frame/permissions.py</strong> — Izin per-situs</summary>

Menangani sinyal <code>featurePermissionRequested</code> dari <code>QWebEnginePage</code> (kamera, mikrofon, lokasi, notifikasi, clipboard, mouse lock). Keputusan izin disimpan per-origin sehingga tidak perlu ditanya berulang kali.
</details>

<details>
<summary><strong>frame/adblock.py</strong> — Pemblokir iklan</summary>

Tiga lapis: daftar host bawaan (<code>frame/data/adblock_hosts.txt</code>), aturan jaringan <strong>EasyList</strong> (diunduh dan diperbarui otomatis; tipe aturan yang tidak didukung dihitung lalu dilewati) dan <strong>filter kosmetik</strong> (menyembunyikan elemen). Bisa ditambah lewat <code>filters.txt</code> di direktori data pengguna. Aktif di semua mode, termasuk jendela penyamaran.
</details>

<details>
<summary><strong>frame/vault.py</strong> — Vault password</summary>

Penyimpanan AES-256-GCM dengan dua pelindung: Windows DPAPI (perangkat) atau master password Argon2id. Juga berisi ekspor/impor <code>.framebak</code> terenkripsi (gabung, melewati entri yang sudah ada). <code>VaultLocked</code> berbeda dari <code>VaultError</code> sehingga UI bisa menampilkan halaman buka kunci.
</details>

<details>
<summary><strong>frame/media.py</strong> — Kartu media & layar mini</summary>

<code>MediaHover</code> membaca halaman tab yang di-hover (JavaScript hanya-baca) tiap detik selama terlihat. <code>MiniPlayer</code> memindahkan sementara tampilan web tab ke jendela kecil selalu-di-atas dan menyuntikkan CSS agar <code>&lt;video&gt;</code> memenuhinya; <em>Kembali</em> memulihkan semuanya. Baris diagnosis (<code>Layar mini: …</code>) ditulis ke <code>frame.log</code>.
</details>

> Setiap modul memiliki docstring di baris paling atas file yang menjelaskan tanggung jawabnya secara singkat — silakan buka langsung file terkait untuk detail parameter dan nilai kembalian tiap fungsi/kelas.

---

## 🧪 Pengujian

Proyek ini memiliki ±30 file test di `tests/`, antara lain: AdBlocker dan parsing EasyList, izin, store, suspend manager, keamanan URL dan kebijakan navigasi, unduhan, vault (enkripsi, master password, cadangan), TOTP (vektor RFC 6238), kebijakan dan jembatan autofill, terjemahan, mesin offline, log memori, utilitas warna, catatan, window snap dan jam title bar.

> Test yang mengimpor QtWebEngine butuh PyQt6-WebEngine yang berfungsi (desktop normal, atau library Linux di atas).

Jalankan seluruh test:

```bash
pytest -q
```

CI (GitHub Actions, `.github/workflows/tests.yml`) menjalankan test ini otomatis di setiap `push`/`pull request` ke branch `main`/`master`, pada matriks **Ubuntu, Windows, dan macOS** × **Python 3.10 dan 3.12**.

Ada juga `.pre-commit-config.yaml` opsional yang menjalankan `pytest` otomatis sebelum setiap `git commit` (aktifkan dengan `pre-commit install`).

---

## ⚠️ Keterbatasan yang Diketahui

- **WebRTC**: Frame membatasi ICE candidate ke interface publik saja (`--force-webrtc-ip-handling-policy=default_public_interface_only`) untuk menutup celah kebocoran IP asli saat VPN aktif. Selalu aktif; untuk mematikannya, jalankan dengan `QTWEBENGINE_CHROMIUM_FLAGS` buatan sendiri (Frame akan memperingatkan bahwa flag bawaannya, termasuk proteksi ini, tidak diterapkan).
- **User-Agent**: Frame **sengaja tidak menyamarkan** User-Agent QtWebEngine. Menyamarkan UA tanpa menyesuaikan Client Hints justru bisa membuat fingerprint lebih mencolok, dan tidak menyelesaikan fingerprinting dari sinyal lain (TLS ClientHello, canvas/WebGL, font list, dll).
- **DNS**: Query DNS keluar plaintext ke resolver OS (belum ada DNS-over-HTTPS bawaan). Sama seperti perilaku default mayoritas browser lain.
- **Permission default**: Semua permintaan izin situs web (kamera, mikrofon, lokasi, dll.) **ditolak secara default** kecuali pengguna mengizinkan secara eksplisit.
- **Batas proses renderer**: secara default Frame membatasi Chromium ke 2 proses renderer (`--renderer-process-limit=2 --process-per-site`) demi hemat RAM. Setelah batas tercapai, situs berbeda bisa berbagi satu proses sehingga isolasi melemah. Matikan lewat *Settings → Performance & Resources* (perlu restart).
- **Autofill**: hanya ditawarkan di halaman `https://` (dan `localhost`); daftar melayang muncul saat kolom login difokuskan. Pada mode perlindungan *perangkat*, kunci vault terikat ke akun Windows (DPAPI): program apa pun yang berjalan sebagai user yang sama bisa mendekripsinya, sama seperti penyimpanan bawaan browser lain. Pakai master password untuk perlindungan lebih kuat.
- **Unduhan**: file disimpan otomatis ke folder unduhan, kecuali tipe eksekutabel (`.exe`, `.msi`, `.bat`, `.ps1`, `.lnk`, …) yang meminta konfirmasi dulu. Unduhan yang berjalan bersamaan dibatasi sesuai *Simultaneous downloads* (Settings, default 3); sisanya antre otomatis, dan gangguan jaringan dicoba ulang hingga 3 kali. File besar bisa memakai unduhan paralel Chromium bila server mendukung `Range`.
- **Log debug**: ditulis ke `logs/frame.log` di folder data (dirotasi, query string URL dibuang). Buka lewat Menu → *Open log folder*; bisa dimatikan di Settings.
- **Handler link OS** (`mailto:`, `tel:`, `magnet:`…) hanya dibuka setelah klik/tekan tombol asli pengguna di halaman (dalam ±1,5 detik). Redirect dan klik sintetis dari JavaScript (`link.click()`) diblokir karena tidak menghasilkan event input asli. Celah yang tersisa: halaman masih bisa menunda navigasi hingga ±1,5 detik setelah klik asli di bagian lain halaman itu.
- **GPU / crash**: pada beberapa driver GPU Windows, QtWebEngine bisa crash native ("access violation"). Matikan *Settings → Performance → Hardware acceleration / GPU* lalu restart. Crash native meninggalkan jejak Python di `logs/crash.log`.
- **Layar mini**: hanya satu video, tanpa kontrol geser/berikutnya (pakai tab untuk itu). Di situs dengan susunan pemutar tak biasa sebagian halaman bisa tetap terlihat; tutup lalu buka lagi layar mini untuk mendeteksi ulang video.
- **Kode 2FA** butuh jam sistem akurat; selisih beberapa detik tidak masalah, semenit sudah masalah.
- **Bukan pengganti browser lengkap**: belum ada extension atau bookmark sync antar-perangkat — cocok untuk pemakaian pribadi/eksperimen, belum ideal sebagai browser harian utama bagi pengguna umum.

---

## 🤝 Kontribusi

Kontribusi dalam bentuk apa pun — laporan bug, ide fitur, atau pull request — sangat diterima.

1. **Fork** repositori ini, lalu buat branch baru dari `main`:
   ```bash
   git checkout -b fitur/nama-fitur-anda
   ```
2. Pastikan lingkungan dev terpasang: `pip install -e ".[dev]"`.
3. Tulis/lengkapi test untuk perubahan Anda di `tests/`.
4. Jalankan test suite sebelum commit:
   ```bash
   pytest -q
   ```
5. (Opsional tapi disarankan) aktifkan pre-commit hook: `pre-commit install`.
6. Commit dengan pesan yang jelas, lalu buka **Pull Request** ke branch `main` dengan deskripsi perubahan dan alasannya.

Untuk perubahan besar (mis. redesign UI atau perubahan arsitektur), disarankan membuka **Issue** diskusi terlebih dahulu sebelum mulai coding, supaya arahnya sejalan dengan tujuan proyek.

---

## 🐛 Melaporkan Bug

Sebelum melapor, cek dulu apakah masalah serupa sudah ada di daftar **Issues**. Kalau belum, buat issue baru dan sertakan informasi berikut supaya lebih cepat ditelusuri:

- **Versi Frame** (lihat `frame/__init__.py` → `__version__`, atau `pyproject.toml`)
- **Sistem Operasi** dan versinya (mis. Windows 11 23H2)
- **Versi Python** (`python --version`) dan **PyQt6** (`pip show PyQt6`)
- **Langkah reproduksi** yang jelas dan terurut
- **Perilaku yang diharapkan** vs **yang terjadi**
- **Log konsol** saat menjalankan `python -m frame` dari terminal (bukan double-click), termasuk pesan error/traceback kalau ada
- **Screenshot/rekaman layar** kalau berkaitan dengan tampilan/UI

---

## 📄 Lisensi

Proyek ini dilisensikan di bawah **Lisensi MIT** — lihat berkas [`LICENSE`](./LICENSE) untuk teks lengkapnya.

---

## 📬 Kontak

Cara tercepat untuk bertanya, memberi saran, atau melaporkan masalah adalah lewat **GitHub Issues** di repositori ini. Isi bagian kontak lain di bawah sesuai preferensi Anda sebagai pengelola proyek:

- **Issues/Diskusi**: gunakan tab *Issues* di repositori GitHub ini
- **Pengelola proyek**: `<isi nama/username Anda>`
- **Email** *(opsional)*: `<isi email kontak Anda>`

---

## 📊 Status Proyek

| Aspek | Status |
|---|---|
| **Versi rilis terbaru** | `0.2.0` (lihat `pyproject.toml`) |
| **Status pengembangan** | Aktif dikembangkan (pre-1.0, belum direkomendasikan untuk distribusi luas ke pengguna awam) |
| **CI/Build** | GitHub Actions — test matrix 3 OS × 2 versi Python (lihat badge di atas) |
| **Cakupan pengujian** | ±30 file test (`pytest -q`); bagian UI berat (kartu media, layar mini, popup) diverifikasi manual |
| **Platform didukung** | Windows 10+, macOS 11+, Linux (X11/Wayland) |

---

<div align="center">

Dibuat dengan 🖤 menggunakan Python & PyQt6.

</div>
