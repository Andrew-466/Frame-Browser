<div align="center">

<img src="frame/data/ikon.png" alt="Frame logo" width="120">

# Frame

**A lightweight PyQt6 WebEngine browser, built for low-spec laptops.**

[![Tests](https://img.shields.io/github/actions/workflow/status/<owner>/<repo>/tests.yml?branch=main&label=tests)](../../actions)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#-system-requirements)
[![PyQt6](https://img.shields.io/badge/PyQt6-%E2%89%A56.6-41cd52)](#-system-requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](#-license)
[![Version](https://img.shields.io/badge/version-0.2.0-orange)](#-project-status)

**Language:** [🇮🇩 Indonesia](./README.id.md) · 🇬🇧 English

</div>

---

## 📋 Table of Contents

1. [Introduction](#-introduction)
2. [System Requirements](#-system-requirements)
3. [Installation](#-installation)
4. [Usage Guide](#-usage-guide)
5. [Project Structure & Code Documentation](#-project-structure--code-documentation)
6. [Testing](#-testing)
7. [Known Limitations](#-known-limitations)
8. [Contributing](#-contributing)
9. [Reporting Bugs](#-reporting-bugs)
10. [License](#-license)
11. [Contact](#-contact)
12. [Project Status](#-project-status)

---

## 📖 Introduction

**Frame** is a lightweight web browser built on top of **PyQt6** and the **QtWebEngine (Chromium)** rendering engine. This project exists to address one specific problem: most modern browsers (Chrome, Edge, Firefox) are fairly heavy on RAM/CPU, making them sluggish on low-spec laptops — while existing "lightweight" browser alternatives often sacrifice basic security features or day-to-day usability to get there.

Frame tries to strike a middle ground: it still runs on a mature, secure Chromium engine (via QtWebEngine), but with configuration, process limits, and a power-saving mode that can be tuned for devices with limited RAM — without dropping the core features expected from a modern browser.

### ✨ Key Features

| Category | Features |
|---|---|
| **Performance** | Low-End Mode (WebGL/PDF viewer disabled, renderer process limits), automatic system RAM detection, auto-suspend for idle tabs with a domain whitelist, optional GPU switch (Hardware acceleration), memory log in `frame.log` |
| **Tabs & Navigation** | Multi-tab with pin, duplicate, reopen closed tab (`Ctrl+Shift+T`), session + scroll-position restore, tab strip merged into the title bar (Chrome-style), media controls when you hover a tab |
| **Privacy & Security** | EasyList-based AdBlocker (network rules + cosmetic filters, auto-update), private browsing window (in-memory cache, no persistent cookies), WebRTC IP-leak protection, URL scheme whitelist (blocks `javascript:`, `data:`, `vbscript:`, etc.), per-site permission manager (camera/microphone/location/notifications) |
| **Password Manager** | Encrypted vault (AES-256-GCM) with *device* protection (Windows DPAPI, auto-unlock) or *master password* (Argon2id), floating autofill / save-password boxes, built-in **2FA authenticator** (TOTP, with live code and countdown), encrypted backup & restore (`.framebak`) |
| **Interface** | 9 themes (Dark, Light, Midnight, Nord, Forest, Violet, AMOLED, Paper, Rose) picked from preview cards, new-tab styles and animations, frameless window with custom title bar + glow border, small clock + date in the title bar, right-side utilities sidebar (up to 6 pinned tools), animated switches, bookmark bar with overflow menu, find-in-page, toast notifications |
| **Media** | Hover a tab that plays audio/video → card with play/pause, progress and a **mini screen** (small always-on-top window with the video) |
| **Translate** | Page translation in place (Google web endpoint, your own LibreTranslate server, or fully **offline** with Argos models), selected-text translation dialog |
| **Convenience** | Bookmarks, history (max. 5,000 entries), download manager with queue/retry, quick notes (all notes also open in a tab) — all with built-in UI |
| **OS Integration** | Can be registered as a default-browser candidate (Windows/Linux), single-instance with IPC (a link clicked from another app is forwarded to the already-open window instead of opening a new one) |

### 🛠️ Core Technologies

- **[Python](https://www.python.org/)** 3.10+ — primary language
- **[PyQt6](https://www.riverbankcomputing.com/software/pyqt/)** — Qt6 bindings for the desktop UI
- **[PyQt6-WebEngine](https://pypi.org/project/PyQt6-WebEngine/)** (Chromium/QtWebEngine) — web page rendering engine
- **[pytest](https://pytest.org/)** — automated test framework
- **[PyInstaller](https://pyinstaller.org/)** — standalone build packaging (`.exe`/binary)
- **GitHub Actions** — CI, running the test matrix on Ubuntu/Windows/macOS × Python 3.10/3.12

> Frame does **not** use an external database or backend server — all data (bookmarks, history, session, settings) is stored locally as JSON files in the user's data directory (on Windows: `%APPDATA%\Frame\Frame`). Saved logins live in a separate encrypted file, `vault.json`. No `.env` file is required to run this project.

---

## 💻 System Requirements

Make sure the following are in place before installing:

| Requirement | Minimum Version | Notes |
|---|---|---|
| **Python** | 3.10 or newer | Check with `python --version` |
| **pip** | Latest version recommended | `python -m pip install --upgrade pip` |
| **RAM** | 4 GB (minimum), 8 GB (recommended) | Below 4 GB, Low-End Mode is enabled automatically |
| **Operating System** | Windows 10+, macOS 11+, or Linux (X11/Wayland) | |
| **Disk space** | ~500 MB free | For PyQt6 dependencies + QtWebEngine's bundled Chromium components |

### Python dependencies (installed automatically via `pip install`)

- `PyQt6 >= 6.6`
- `PyQt6-WebEngine >= 6.6`
- `cryptography >= 42.0` (vault encryption)
- `argon2-cffi >= 23.1` (master-password key derivation)
- `tldextract >= 5.1` (matching saved logins to sites)
- `psutil >= 5.9` (memory log)
- *(optional, dev)* `pytest >= 7.0`
- *(optional, offline translation)* `ctranslate2` and `sentencepiece`

### Additional system libraries (Linux only)

QtWebEngine needs a few system libraries that are usually not installed by default:

```bash
sudo apt install libegl1 libgl1 libxkbcommon-x11-0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xfixes0 libxcb-sync1 libxcb-xkb1 libdbus-1-3
```

> Windows and macOS don't need this extra step — all native dependencies already ship inside the `PyQt6-WebEngine` wheel.

---

## 🚀 Installation

### 1. Clone the repository

```bash
git clone https://github.com/<owner>/<repo>.git
cd <repo>
```

### 2. Create a virtual environment (strongly recommended)

```bash
python -m venv .venv

# Activate it:
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (cmd)
.venv\Scripts\activate.bat
# Linux / macOS
source .venv/bin/activate
```

### 3. Install the project and its dependencies

```bash
# Standard install
pip install -e .

# If you also want to run the test suite (dev)
pip install -e ".[dev]"

```

Running `pip install -e .` reads `pyproject.toml`, installs `PyQt6`/`PyQt6-WebEngine`, and registers the `frame` command as an entry point (see the `[project.scripts]` section in `pyproject.toml`).

### 4. Environment variables & configuration

Frame **does not require a `.env` file**. There's no API key, secret, or database connection to configure before running the app. The only relevant environment variable is optional:

| Variable | Purpose | Required? |
|---|---|---|
| `QTWEBENGINE_CHROMIUM_FLAGS` | Overrides the Chromium flags Frame applies by default (e.g. for performance experiments) | No — if set manually, Frame will print a warning to stderr that its built-in flags (including WebRTC protection) are not being applied |

Day-to-day app settings (theme, low-end mode, auto-suspend whitelist, etc.) are **not** configured through a manual config file — they're all available from the in-app **Settings** menu once the app is running, and are automatically saved as JSON in the user's data directory.

### 5. Database

**No database needs to be set up.** Bookmarks, history, session, and settings are stored as local JSON files (managed by the `frame/store.py` module), created automatically the first time the app runs.

---

## 📘 Usage Guide

### Running in a development environment

From the project root (with the virtual environment active):

```bash
python -m frame
```

Alternative — if the project is already installed (`pip install -e .`), you can also run it directly:

```bash
frame
```

On first launch, Frame automatically detects the system's RAM. If less than 4 GB is detected, **Low-End Mode** is enabled automatically (this can be changed manually at any time from Settings).

### Opening a URL directly from the command line

```bash
python -m frame https://example.com
```

If Frame is already running (another instance is detected via the single-instance mechanism), the URL is automatically forwarded to the already-open window instead of opening a new one.

### Running the test suite

```bash
pytest -q
```

### Building a standalone executable ("production" build)

Frame already ships a `Frame.spec` file for [PyInstaller](https://pyinstaller.org/):

```bash
pip install pyinstaller
pyinstaller Frame.spec
```

The build output will appear in the `dist/` folder.

### Registering Frame as a default-browser candidate (optional)

- **Windows**: run `python scripts/install_windows_default.py` and follow the on-screen instructions (import the generated `.reg` file, then manually select Frame via *Settings → Apps → Default apps* — Windows doesn't allow apps to change the default browser automatically).
- **Linux**: use a standard `.desktop` file (`xdg-settings set default-web-browser frame.desktop`).

### 🧰 Utilities sidebar (right edge)

A slim bar on the right holds up to **6 pinned tools**. Use the sliders button at the bottom of the bar (*Choose utilities*) to tick which tools are pinned; the *Tools* menu lists all of them.

- **Translate page / selection** – page text is replaced in place, so the original fonts, CSS and layout stay (click again to restore; *Translate to* picks the language). Selected text (right-click → *Translate selection*) opens a small dialog with automatic source-language detection. Engines (Settings): `google` (unofficial web endpoint, no API key), `server` (your own LibreTranslate URL) or `offline` (Argos models, runs on 127.0.0.1; needs `ctranslate2` + `sentencepiece` and a downloaded language pair).
- **Pick color from page** – freeze the visible page, click a pixel to copy it as HEX / RGB / HSL (`Tab` switches the format).
- **Measure pixels** – drag a rectangle to read its size; the size is copied to the clipboard.
- **Quick note / All notes** – a scratchpad saved automatically to `quick_note.txt`; *All notes* opens them in a tab.
- **Downloads**, **Clear cache now** (HTTP cache only; cookies/logins stay) and **Log memory now**.

### 🔑 Password Manager (`Ctrl+Shift+P`)

- **Vault**: stored in `vault.json`, AES-256-GCM. Choose *device* protection (key wrapped by Windows DPAPI, opens automatically — any program running as the same Windows user could decrypt it) or a **master password** (Argon2id; locks after `password_manager_autolock_sec`, default 300 s).
- **Save & autofill**: after you submit a login form a small floating box asks *Save / Not now*. When you focus a login field, a floating box lists matching accounts. Offered on `https://` pages (and `localhost`) only.
- **2FA authenticator**: paste the setup key (or an `otpauth://` link) into the *2FA key* field of a credential. The list shows a live 6-digit code (HMAC-SHA1, 30 s) with a countdown; copy it with one click. Codes depend on a correct system clock (Windows: `w32tm /resync` in an admin terminal).
- **Backup & restore**: export everything to an encrypted `.framebak` file (protected by a password you choose); import merges and skips entries that already exist.

### 🎬 Media on tabs & mini screen

Hover a tab for ~0.4 s: if the page has audio/video, a card appears under the tab with the title, a progress bar, **play/pause** and **mini screen**. The mini screen moves the page into a small, draggable, resizable always-on-top window that shows only the video (use *Back* to return). Works on `http(s)` pages. On sites that wrap the video in complicated layers, some of the page may stay visible around the video.

### 🕒 Title-bar clock

A small clock sits next to the window buttons; hover it for the full date (day, date, month, year).

### Basic usage examples

| Action | How |
|---|---|
| New tab | `Ctrl+T` or click the `+` icon |
| Reopen the last closed tab | `Ctrl+Shift+T` |
| Address bar | `Ctrl+L` |
| Bookmark page / toggle bookmark bar | `Ctrl+D` / `Ctrl+Shift+B` |
| History / Downloads | `Ctrl+H` / `Ctrl+J` |
| Zoom in / out / reset | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` |
| DevTools | `F12` |
| Password Manager | `Ctrl+Shift+P` |
| Back / Forward | `Alt+←` / `Alt+→` |
| Switch tabs | `Ctrl+Tab` / click a tab |
| Find in page | `Ctrl+F` |
| Private window | ☰ menu → *New Private Window* |
| Fullscreen | `F11` |
| Open Settings (theme, low-end mode, auto-suspend) | ☰ menu → *Settings* |

---

## 🗂️ Project Structure & Code Documentation

```
browser3/
├── frame/                      # Main source code (Python package)
│   ├── __main__.py             # Entry point: python -m frame
│   ├── core.py                 # Paths, logging, i18n, RAM detection, Chromium flags
│   ├── main_window.py          # Main window (frameless + tabs + toolbar)
│   ├── web.py                  # WebView, BrowserTab, BrowserTabBar, FrameWebPage
│   ├── tab_container.py        # Decouples QTabBar from QStackedWidget (tabs in title bar)
│   ├── titlebar.py             # Custom title bar (drag, resize, window buttons)
│   ├── chrome.py               # Frameless window chrome + glow border effect
│   ├── downloads.py            # DownloadManager: queue + auto-retry
│   ├── download_logic.py       # Pure logic (scheduler, ETA, file kinds) — unit-tested
│   ├── ui_bars.py              # FindBar, BookmarkBar (with overflow), DownloadShelf
│   ├── theme.py                # Theme colors, QSS stylesheet, Qt palette
│   ├── icons.py                # SVG icon → QIcon rendering (DPI-aware, cached)
│   ├── dialogs.py               # Bookmarks, History, Downloads, Settings dialogs
│   ├── store.py                # Persistence: bookmarks, history, session, settings (JSON)
│   ├── suspend_manager.py      # Idle tab auto-suspend, pinning, whitelist
│   ├── permissions.py          # Per-origin permission manager (camera, mic, etc.)
│   ├── adblock.py              # Host-list based AdBlocker
│   ├── internal.py             # `frame://` scheme + New Tab page
│   ├── private_window.py       # Private browsing window (MainWindow wrapper)
│   ├── singleton.py            # Single-instance IPC (QLocalServer/QLocalSocket)
│   ├── spinner.py              # Spinning loading indicator on tabs
│   ├── toast.py                # Non-blocking toast notifications
│   ├── sidebar.py              # Right-side utilities bar (pinned tools)
│   ├── media.py                # Tab-hover media card + mini screen
│   ├── vault.py / passwords.py # Encrypted vault, credential logic
│   ├── totp.py                 # 2FA codes (RFC 6238)
│   ├── dpapi.py                # Windows DPAPI wrapper (device protection)
│   ├── password_bridge.py      # QWebChannel bridge for autofill
│   ├── autofill_popup.py       # Floating autofill list
│   ├── save_prompt.py          # Floating save-password box
│   ├── switch.py               # Animated on/off switch widget
│   ├── theme_picker.py         # Theme preview cards
│   ├── translate.py, pagetranslate.py, offline.py, offline_ui.py  # Translation (online/offline)
│   ├── picker.py, colorutil.py, noteio.py, tools_ui.py             # Color picker, ruler, notes
│   ├── memlog.py, memmonitor.py                                    # Memory log
│   ├── devtools.py             # F12 DevTools window
│   └── data/                   # Static assets: adblock_hosts.txt, autofill.js, qwebchannel.js, icons, i18n
├── scripts/                     # Support scripts (Windows default-browser registration)
├── tests/                       # Unit tests (pytest)
├── run_frame.py                 # Dedicated entry point for PyInstaller
├── Frame.spec                   # PyInstaller build configuration
├── pyproject.toml                # Project metadata & dependencies
└── .github/workflows/tests.yml   # CI: test matrix (3 OSes × 2 Python versions)
```

### Overview of the main modules

<details>
<summary><strong>frame/core.py</strong> — Application foundation</summary>

Contains data-directory paths, logging setup, the i18n loader, the list of search engines, URL safety validation (`is_safe_url`), and the RAM-detection + Chromium-flag-building logic (`pre_init_should_use_low_end()`, `detect_total_ram_gb()`). These functions are called very early, **before** `QApplication` is created.
</details>

<details>
<summary><strong>frame/main_window.py</strong> — Main window</summary>

The `MainWindow` class: assembles the navigation toolbar, address bar, tab container, and all dialogs. Handles session restore, keyboard shortcuts, and coordination between modules (theme, suspend manager, permission manager).
</details>

<details>
<summary><strong>frame/web.py</strong> — Web engine layer</summary>

`WebView` (a `QWebEngineView` subclass), `BrowserTab` (one tab = one `WebView` + metadata), `BrowserTabBar` (custom tab bar with fixed width & eliding), and `FrameWebPage` (a `QWebEnginePage` subclass for intercepting navigation, permission requests, and fullscreen).
</details>

<details>
<summary><strong>frame/store.py</strong> — Data persistence</summary>

The `Store` class: reads/writes bookmarks, history (capped at 5,000 entries via a `deque`), the last tab session, and user settings — all as local JSON files in the data directory. No external database dependency.
</details>

<details>
<summary><strong>frame/suspend_manager.py</strong> — Idle tab management</summary>

Suspends tabs that have been inactive beyond a certain duration (default 180 seconds) to save RAM, with exceptions for pinned tabs, whitelisted domains, or tabs with an unsubmitted form.
</details>

<details>
<summary><strong>frame/permissions.py</strong> — Per-site permissions</summary>

Handles the <code>featurePermissionRequested</code> signal from <code>QWebEnginePage</code> (camera, microphone, location, notifications, clipboard, mouse lock). Permission decisions are stored per-origin so the user isn't asked repeatedly.
</details>

<details>
<summary><strong>frame/adblock.py</strong> — Ad blocker</summary>

Three layers: the built-in host list (<code>frame/data/adblock_hosts.txt</code>), <strong>EasyList</strong> network rules (downloaded and refreshed automatically; unsupported rule types are counted and skipped) and <strong>cosmetic filters</strong> (element hiding). Extendable via <code>filters.txt</code> in the user's data directory. Active in every mode, including private browsing.
</details>

<details>
<summary><strong>frame/vault.py</strong> — Password vault</summary>

AES-256-GCM storage with two protectors: Windows DPAPI (device) or Argon2id master password. Also implements the encrypted <code>.framebak</code> export/import (merge, skipping existing entries). <code>VaultLocked</code> is a separate error from <code>VaultError</code> so the UI can show the unlock page.
</details>

<details>
<summary><strong>frame/media.py</strong> — Media card & mini screen</summary>

<code>MediaHover</code> polls the hovered tab's page (read-only JavaScript) once per second while visible. <code>MiniPlayer</code> temporarily re-parents the tab's web view into a small always-on-top window and injects CSS so the <code>&lt;video&gt;</code> fills it; <em>Back</em> restores everything. A diagnostic line (<code>Layar mini: …</code>) is written to <code>frame.log</code>.
</details>

> Every module has a docstring at the top of the file briefly explaining its responsibility — open the relevant file directly for details on each function/class's parameters and return values.

---

## 🧪 Testing

This project has ~30 test files under `tests/`, covering among others: AdBlocker and EasyList parsing, permissions, store, suspend manager, URL safety and navigation policy, downloads, vault (encryption, master password, backup), TOTP (RFC 6238 vectors), autofill policy and bridge, translation, offline engine, memory log, color utilities, notes, window snap and the title-bar clock.

> Tests that import QtWebEngine need a working PyQt6-WebEngine install (a normal desktop setup, or the Linux libraries listed above).

Run the whole suite:

```bash
pytest -q
```

CI (GitHub Actions, `.github/workflows/tests.yml`) runs these tests automatically on every `push`/`pull request` to the `main`/`master` branch, across a matrix of **Ubuntu, Windows, and macOS** × **Python 3.10 and 3.12**.

There's also an optional `.pre-commit-config.yaml` that runs `pytest` automatically before every `git commit` (enable it with `pre-commit install`).

---

## ⚠️ Known Limitations

- **WebRTC**: Frame restricts ICE candidates to public interfaces only (`--force-webrtc-ip-handling-policy=default_public_interface_only`) to close the classic "WebRTC leak" that exposes your real IP while a VPN is active. Always on; to disable it, launch with your own `QTWEBENGINE_CHROMIUM_FLAGS` (Frame will then warn that its defaults, including this protection, are not applied).
- **User-Agent**: Frame **deliberately does not spoof** the QtWebEngine User-Agent. Spoofing the UA without also adjusting Client Hints can make the fingerprint even more distinctive, and doesn't solve fingerprinting from other signals (TLS ClientHello, canvas/WebGL, font list, etc.) anyway.
- **DNS**: DNS queries go out in plaintext to the OS resolver (no built-in DNS-over-HTTPS yet). This matches the default behavior of most other browsers.
- **Default permissions**: All web permission requests (camera, microphone, location, etc.) are **denied by default** unless the user explicitly grants them.
- **Renderer process limit**: by default Frame caps Chromium at 2 renderer processes (`--renderer-process-limit=2 --process-per-site`) to save RAM. Once the cap is reached, different sites can share a process, which weakens isolation. Turn it off in *Settings → Performance & Resources* (restart required).
- **Autofill**: only offered on `https://` pages (and `localhost`); the floating list appears when you focus a login field. In *device* protection mode the vault key is bound to your Windows account (DPAPI): any program running as the same user can decrypt it, exactly like other browsers' built-in stores. Use a master password for stronger protection.
- **Downloads**: files are saved to your download folder automatically, except executable types (`.exe`, `.msi`, `.bat`, `.ps1`, `.lnk`, …), which ask for confirmation first. At most *Simultaneous downloads* (Settings, default 3) run at once; the rest queue automatically, and network interruptions are retried up to 3 times. Large files can use Chromium's parallel downloading when the server supports `Range`.
- **Debug log**: written to `logs/frame.log` in the data folder (rotated, URL query strings removed). Open it via Menu → *Open log folder*; turn it off in Settings.
- **OS link handlers** (`mailto:`, `tel:`, `magnet:`…) open only after a genuine user click/keypress on the page (within ~1.5 s). Redirects and JavaScript-synthesised clicks (`link.click()`) are blocked, since they produce no real input event. Residual gap: a page can still delay a navigation by up to ~1.5 s after a real click made elsewhere on it.
- **GPU / crashes**: on some Windows GPU drivers QtWebEngine can crash natively (an "access violation"). Turn off *Settings → Performance → Hardware acceleration / GPU* and restart. Native crashes leave a Python trace in `logs/crash.log`.
- **Mini screen**: shows one video at a time and has no seek/next controls (use the tab for that). On sites with unusual player layouts parts of the page may remain visible; closing and reopening the mini screen re-detects the video.
- **2FA codes** need an accurate system clock; a few seconds of drift is fine, a minute is not.
- **Not a full browser replacement**: no extensions and no cross-device bookmark sync — good for personal use/experimentation, not yet ideal as a general user's daily-driver browser.

---

## 🤝 Contributing

Contributions of any kind — bug reports, feature ideas, or pull requests — are very welcome.

1. **Fork** this repository, then create a new branch from `main`:
   ```bash
   git checkout -b feature/your-feature-name
   ```
2. Make sure your dev environment is installed: `pip install -e ".[dev]"`.
3. Write/update tests for your change under `tests/`.
4. Run the test suite before committing:
   ```bash
   pytest -q
   ```
5. (Optional but recommended) enable the pre-commit hook: `pre-commit install`.
6. Commit with a clear message, then open a **Pull Request** against `main` describing the change and the reasoning behind it.

For larger changes (e.g. a UI redesign or architectural change), it's a good idea to open a discussion **Issue** first before writing code, to make sure the direction lines up with the project's goals.

---

## 🐛 Reporting Bugs

Before filing a report, check whether a similar issue already exists. If not, open a new issue and include the following so it can be diagnosed faster:

- **Frame version** (see `frame/__init__.py` → `__version__`, or `pyproject.toml`)
- **Operating system** and version (e.g. Windows 11 23H2)
- **Python version** (`python --version`) and **PyQt6** version (`pip show PyQt6`)
- **Clear, ordered reproduction steps**
- **Expected behavior** vs. **actual behavior**
- **Console log** from running `python -m frame` in a terminal (not by double-clicking), including any error/traceback
- **Screenshot/screen recording**, if it's UI/appearance-related

---

## 📄 License

This project is licensed under the **MIT License** — see the [`LICENSE`](./LICENSE) file for the full text.

---

## 📬 Contact

The fastest way to ask questions, suggest ideas, or report issues is through **GitHub Issues** on this repository. Fill in the other contact details below as you prefer, as the project maintainer:

- **Issues/Discussion**: use the *Issues* tab on this GitHub repository
- **Maintainer**: `<your name/username>`
- **Email** *(optional)*: `<your contact email>`

---

## 📊 Project Status

| Aspect | Status |
|---|---|
| **Latest release version** | `0.2.0` (see `pyproject.toml`) |
| **Development status** | Actively developed (pre-1.0, not yet recommended for wide distribution to general users) |
| **CI/Build** | GitHub Actions — test matrix across 3 OSes × 2 Python versions (see badge above) |
| **Test coverage** | ~30 test files (`pytest -q`); UI-heavy parts (media card, mini screen, popups) are verified by hand |
| **Supported platforms** | Windows 10+, macOS 11+, Linux (X11/Wayland) |

---

<div align="center">

Built with 🖤 using Python & PyQt6.

</div>
