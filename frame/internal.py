"""Internal `frame://` scheme + New Tab page (theme-aware, modern).

New Tab page cards come from **bookmarks** (user-curated), not history.
"""
from __future__ import annotations

import html as html_mod
import json
from urllib.parse import urlparse

from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtWebEngineCore import (
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)

from .core import SCHEME, SEARCH_ENGINES
from .theme import NEWTAB_ANIMS, THEMES, is_light as _is_light


def register_scheme() -> None:
    scheme = QWebEngineUrlScheme(SCHEME)
    scheme.setFlags(
        QWebEngineUrlScheme.Flag.SecureScheme
        | QWebEngineUrlScheme.Flag.LocalAccessAllowed
        | QWebEngineUrlScheme.Flag.ViewSourceAllowed
    )
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    QWebEngineUrlScheme.registerScheme(scheme)


# ══════════════════════════════════════════════════════════════════════
#  New Tab page CSS
# ══════════════════════════════════════════════════════════════════════
def _newtab_css(theme: str) -> str:
    c = THEMES.get(theme, THEMES["dark"])
    is_light = _is_light(theme)

    if is_light:
        page_bg = c["bg"]
        card_bg = "rgba(255, 255, 255, 0.72)"
        card_border = "rgba(0, 0, 0, 0.06)"
        card_hover = "#ffffff"
        input_bg = "#ffffff"
        shadow = "0 4px 24px -10px rgba(0, 0, 0, 0.12)"
        accent_2 = {"light": "#0d5bcf"}.get(theme, c["accent_hover"])
        fav_text = c["check_fg"]
        snow = "#9aa3ad"
    else:
        page_bg = c["bg"]
        card_bg = "rgba(255, 255, 255, 0.045)"
        card_border = "rgba(255, 255, 255, 0.08)"
        card_hover = "rgba(255, 255, 255, 0.09)"
        input_bg = "rgba(255, 255, 255, 0.05)"
        shadow = "0 4px 24px -10px rgba(0, 0, 0, 0.55)"
        accent_2 = {"dark": "#5b8def"}.get(theme, c["accent_hover"])
        fav_text = "#17181a" if theme == "dark" else c["check_fg"]
        snow = "#ffffff"

    return f"""
    :root {{
        --bg: {c['bg']};
        --bg-light: {c['bg_light']};
        --text: {c['text']};
        --muted: {c['muted']};
        --accent: {c['accent']};
        --accent-2: {accent_2};
        --border: {c['border']};
        --card-bg: {card_bg};
        --card-border: {card_border};
        --card-hover: {card_hover};
        --input-bg: {input_bg};
        --shadow: {shadow};
        --snow: {snow};
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    html, body {{ height: 100%; }}

    #bg {{
        position: fixed;
        inset: 0;
        width: 100%;
        height: 100%;
        pointer-events: none;
    }}
    body > :not(#bg):not(script) {{ position: relative; z-index: 1; }}

    body {{
        min-height: 100vh;
        background: {page_bg};
        color: var(--text);
        font-family: 'Inter', 'Segoe UI', system-ui, -apple-system, sans-serif;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 34px;
        padding: 56px 24px;
        -webkit-font-smoothing: antialiased;
    }}

    .logo {{
        font-size: 56px;
        font-weight: 800;
        letter-spacing: -2.5px;
        color: var(--text);
        animation: fadeDown 0.5s cubic-bezier(0.16, 1, 0.3, 1) backwards,
                   float 4s ease-in-out infinite;
        user-select: none;
    }}
    .logo .mark {{ color: var(--accent); }}

    form {{
        width: min(640px, 92vw);
        animation: fadeDown 0.55s 0.05s cubic-bezier(0.16, 1, 0.3, 1) backwards;
    }}

    input[type=text] {{
        width: 100%;
        padding: 17px 26px;
        font-size: 15px;
        font-family: inherit;
        border-radius: 30px;
        border: 1px solid var(--border);
        background: var(--input-bg);
        color: var(--text);
        outline: none;
        transition: border-color 0.2s ease,
                    box-shadow 0.2s ease,
                    transform 0.2s ease;
        box-shadow: var(--shadow);
    }}

    input[type=text]::placeholder {{ color: var(--muted); }}

    input[type=text]:focus {{
        border-color: var(--accent);
        box-shadow: var(--shadow);
        transform: translateY(-1px);
    }}

    .grid {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 14px;
        width: min(640px, 92vw);
        animation: fadeUp 0.5s cubic-bezier(0.16, 1, 0.3, 1) backwards;
        animation-delay: calc(0.18s);
    }}

    @media (max-width: 640px) {{
        .grid {{ grid-template-columns: repeat(2, 1fr); }}
        .logo {{ font-size: 42px; letter-spacing: -2px; }}
        body {{ gap: 26px; padding: 32px 16px; }}
    }}

    .card {{
        text-decoration: none;
        color: var(--text);
        background: var(--card-bg);
        border: 1px solid var(--card-border);
        border-radius: 16px;
        padding: 18px 12px 14px 12px;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 10px;
        transition: transform 0.18s cubic-bezier(0.34, 1.56, 0.64, 1),
                    background 0.18s ease,
                    border-color 0.18s ease,
                    box-shadow 0.18s ease;
        animation: fadeUp 0.5s cubic-bezier(0.16, 1, 0.3, 1) backwards;
        animation-delay: calc(var(--i, 0) * 45ms + 0.12s);
        cursor: pointer;
    }}

    .card:hover {{
        background: var(--card-hover);
        border-color: var(--accent);
        transform: translateY(-4px);
        box-shadow: var(--shadow);
    }}

    .card:active {{ transform: translateY(-2px); }}

    .fav {{
        width: 48px;
        height: 48px;
        border-radius: 14px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(135deg, var(--accent) 0%, var(--accent-2) 100%);
        color: {fav_text};
        font-weight: 700;
        font-size: 20px;
        letter-spacing: -0.5px;
        transition: transform 0.2s cubic-bezier(0.34, 1.56, 0.64, 1);
    }}

    .card:hover .fav {{ transform: scale(1.08) rotate(-3deg); }}

    .t {{
        font-size: 12.5px;
        font-weight: 600;
        text-align: center;
        color: var(--text);
        width: 100%;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        letter-spacing: -0.1px;
    }}

    .host {{
        font-size: 11px;
        color: var(--muted);
        width: 100%;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        text-align: center;
        margin-top: -4px;
    }}

    .empty {{
        width: min(640px, 92vw);
        text-align: center;
        color: var(--muted);
        font-size: 13.5px;
        line-height: 1.65;
        animation: fadeUp 0.5s 0.15s cubic-bezier(0.16, 1, 0.3, 1) backwards;
    }}

    .empty strong {{ color: var(--text); font-weight: 600; }}

    .empty kbd {{
        display: inline-block;
        background: var(--card-bg);
        border: 1px solid var(--card-border);
        border-radius: 5px;
        padding: 1px 6px;
        font-size: 11px;
        font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
        color: var(--text);
        margin: 0 2px;
    }}

    .hint {{
        color: var(--muted);
        font-size: 11.5px;
        opacity: 0.72;
        animation: fadeUp 0.55s 0.3s cubic-bezier(0.16, 1, 0.3, 1) backwards;
        text-align: center;
    }}

    .hint kbd {{
        font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
        font-size: 11px;
        background: transparent;
        border: none;
        color: var(--muted);
    }}

    @keyframes fadeUp {{
        from {{ opacity: 0; transform: translateY(14px); }}
        to   {{ opacity: 1; transform: translateY(0); }}
    }}

    @keyframes fadeDown {{
        from {{ opacity: 0; transform: translateY(-12px); }}
        to   {{ opacity: 1; transform: translateY(0); }}
    }}

    @keyframes float {{
        0%   {{ transform: translateY(0); }}
        50%  {{ transform: translateY(-6px); }}
        100% {{ transform: translateY(0); }}
    }}

    @media (prefers-reduced-motion: reduce) {{
        .logo, form, .card, .empty, .hint {{ animation: none !important; }}
        .card, .fav {{ transition: none !important; animation: none !important; }}
    }}
    """


# ══════════════════════════════════════════════════════════════════════
#  New Tab page helpers
# ══════════════════════════════════════════════════════════════════════
def _host_of(url: str) -> str:
    try:
        h = urlparse(url).netloc.lower()
    except ValueError:
        return ""
    if h.startswith("www."):
        h = h[4:]
    if ":" in h:
        h = h.split(":", 1)[0]
    return h


def _short_title(site: dict) -> str:
    title = (site.get("title") or "").strip()
    if not title:
        title = _host_of(site["url"]) or site["url"]
    return title[:26]


def _initial(site: dict) -> str:
    base = (site.get("title") or "").strip() or _host_of(site["url"]) or "?"
    return base[:1].upper() or "?"


def render_newtab(store) -> str:
    theme = store.settings.get("newtab_theme", "auto")      # gaya tab baru
    if theme not in THEMES:
        theme = store.settings.get("theme", "dark")
    anim = store.settings.get("newtab_anim", "auto")
    if anim not in NEWTAB_ANIMS:
        anim = THEMES[theme].get("anim", "snow")
    engine_name = store.settings.get("search_engine", "Google")
    engine = SEARCH_ENGINES.get(engine_name, SEARCH_ENGINES["Google"])

    sites = list(store.bookmarks)[:8]

    if sites:
        cards_html = []
        for i, bm in enumerate(sites):
            url = html_mod.escape(bm["url"], quote=True)
            title = html_mod.escape(_short_title(bm))
            host = html_mod.escape(_host_of(bm["url"]))
            initial = html_mod.escape(_initial(bm))
            cards_html.append(
                f'<a class="card" href="{url}" style="--i:{i}" '
                f'title="{html_mod.escape(bm["title"] or bm["url"], quote=True)}\n{url}">'
                f'<div class="fav">{initial}</div>'
                f'<div class="t">{title}</div>'
                + (f'<div class="host">{host}</div>' if host else "")
                + "</a>"
            )
        grid = f'<div class="grid">{"".join(cards_html)}</div>'
    else:
        grid = (
            '<div class="empty">'
            "No bookmarks yet.<br>"
            "Add one with <kbd>Ctrl</kbd>+<kbd>D</kbd> on sites you visit "
            "often &mdash; they will appear here."
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>New Tab</title>
<style>{_newtab_css(theme)}</style>
</head>
<body>
  <canvas id="bg"></canvas>
  <div class="logo">Frame<span class="mark">.</span></div>
  <form action="{engine['action']}" method="get">
    <input type="text" name="{engine['param']}"
           placeholder="Search with {html_mod.escape(engine_name)} or type a URL"
           autofocus autocomplete="off" spellcheck="false">
  </form>
  {grid}
  <p class="hint">
    <kbd>Ctrl+T</kbd> new tab
    &nbsp;·&nbsp;
    <kbd>Ctrl+L</kbd> address bar
    &nbsp;·&nbsp;
    <kbd>Ctrl+D</kbd> bookmark
    &nbsp;·&nbsp;
    <kbd>Ctrl+J</kbd> downloads
  </p>
<script>
(function() {{
  var cv = document.getElementById('bg'), cx = cv.getContext('2d');
  var mode = '{anim}';     // snow | rain | rise | stars | grid | drift | none
  if (mode === 'none') {{ cv.style.display = 'none'; return; }}
  var color = getComputedStyle(document.documentElement)
    .getPropertyValue(mode === 'rain' || mode === 'rise' ? '--accent' : '--snow').trim();
  var still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var W, H, dots = [];
  function vyOf(d) {{
    if (mode === 'rain') return 4 + d.r * 1.6;
    if (mode === 'rise') return -(0.2 + d.r * 0.12);
    if (mode === 'stars' || mode === 'grid') return 0;
    if (mode === 'drift') return 0.05 + d.r * 0.05;
    return d.r * 0.22;               // salju: besar = lebih dekat = lebih cepat
  }}
  function size() {{
    var r = devicePixelRatio || 1;
    W = innerWidth; H = innerHeight;
    cv.width = W * r; cv.height = H * r;
    cx.setTransform(r, 0, 0, r, 0, 0);
    if (mode === 'grid') {{               // kisi titik, berdenyut bergelombang
      dots = [];
      for (var gy = 20; gy < H; gy += 40) for (var gx = 20; gx < W; gx += 40)
        dots.push({{x: gx, y: gy, r: 2, vx: 0, vy: 0, ph: (gx + gy) / 90, a: 1}});
      return;
    }}
    var n = mode === 'stars' ? Math.min(180, Math.round(W * H / 7000))
          : mode === 'rain' ? Math.min(90, Math.round(W * H / 16000))
          : Math.min(140, Math.round(W * H / 9000));
    while (dots.length < n) dots.push({{
      x: Math.random() * W, y: Math.random() * H,
      r: 1.5 + Math.random() * 2.5,   // sisi kotak (px)
      vx: (Math.random() - 0.5) * 0.3, vy: 0, ph: Math.random() * 6.28,
      a: 0.3 + Math.random() * 0.5
    }});
    dots.length = n;
    dots.forEach(function(d) {{
      d.vy = vyOf(d);
      if (mode === 'rain' || mode === 'stars') d.vx = 0;
      else if (mode === 'drift') d.vx = 0.5 + d.r * 0.25;     // tertiup angin ke kanan
    }});
  }}
  // Kotak memudar saat mendekati konten (teks tak punya latar) dan hilang di belakangnya.
  var FADE = 48;
  var blockers = document.querySelectorAll('.logo, form, .empty, .grid, .hint');
  var rects = [];
  function measure() {{   // sekali per frame, bukan per titik
    rects = Array.prototype.map.call(blockers, function(b) {{
      return b.getBoundingClientRect();
    }});
  }}
  function visibility(d) {{
    var v = 1;
    for (var i = 0; i < rects.length; i++) {{
      var r = rects[i];
      var dx = Math.max(r.left - (d.x + d.r), d.x - r.right, 0);
      var dy = Math.max(r.top - (d.y + d.r), d.y - r.bottom, 0);
      v = Math.min(v, Math.sqrt(dx * dx + dy * dy) / FADE);
    }}
    return v;
  }}
  function draw() {{
    cx.clearRect(0, 0, W, H);
    measure();
    cx.fillStyle = color;
    var t = performance.now();
    for (var i = 0; i < dots.length; i++) {{
      var d = dots[i];
      if (!still) {{
        d.x += d.vx; d.y += d.vy;
        if (d.y > H + 12) {{ d.y = -12; d.x = Math.random() * W; }}
        else if (d.y < -12) {{ d.y = H + 12; d.x = Math.random() * W; }}
        if (d.x < -4) d.x = W + 4; else if (d.x > W + 4) d.x = -4;
      }}
      var a = d.a;
      if (mode === 'stars') a *= 0.55 + 0.45 * Math.sin(t / 700 + d.ph);   // berkelip
      else if (mode === 'rain') a *= 0.6;
      else if (mode === 'grid') a = 0.08 + 0.35 * (0.5 + 0.5 * Math.sin(t / 900 + d.ph));
      cx.globalAlpha = a * visibility(d);
      if (mode === 'rain') cx.fillRect(d.x, d.y, 1, 6 + d.r * 3);          // garis jatuh
      else cx.fillRect(d.x, d.y, d.r, d.r);
    }}
    if (!still) requestAnimationFrame(draw);
  }}
  size(); draw();
  addEventListener('resize', function() {{ size(); if (still) draw(); }});
}})();
</script>
</body>
</html>"""


# ══════════════════════════════════════════════════════════════════════
#  frame://version page
# ══════════════════════════════════════════════════════════════════════
def render_notes(store) -> str:
    """frame://notes — penampil catatan (baca saja); sunting lewat Tools ▸ Quick note."""
    from .noteio import list_notes, notes_dir, read_note

    theme = store.settings.get("theme", "dark")
    c = THEMES.get(theme, THEMES["dark"])
    notes = [{"title": t, "text": read_note(p)}
             for p, t in list_notes(notes_dir(store.dir))]
    data = json.dumps(notes).replace("<", "\\u003c")     # aman di dalam <script>
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Frame · Notes</title>
<style>
  body {{ margin:0; display:flex; height:100vh; background:{c["bg"]}; color:{c["text"]};
         font:15px/1.6 system-ui,sans-serif; }}
  #side {{ width:260px; flex:none; border-right:1px solid {c["border"]}; background:{c["bg_light"]};
          display:flex; flex-direction:column; }}
  #q {{ margin:12px; padding:8px 10px; border-radius:8px; border:1px solid {c["border"]};
       background:{c["bg"]}; color:{c["text"]}; outline:none; }}
  #list {{ overflow:auto; flex:1; }}
  #list div {{ padding:10px 16px; cursor:pointer; white-space:nowrap; overflow:hidden;
              text-overflow:ellipsis; }}
  #list div:hover {{ background:{c["bg_lighter"]}; }}
  #list div.on {{ background:{c["bg_lighter"]}; box-shadow:inset 3px 0 {c["accent"]}; }}
  #view {{ flex:1; overflow:auto; padding:32px 48px; max-width:760px; }}
  #empty {{ color:{c["text_dim"]}; }}
  h1,h2,h3 {{ margin:.8em 0 .3em; }} code {{ background:{c["bg_lighter"]}; padding:1px 5px; border-radius:4px; }}
  .hint {{ color:{c["text_dim"]}; font-size:12px; margin-top:32px; }}
</style></head><body>
<div id="side"><input id="q" placeholder="Search notes…"><div id="list"></div></div>
<div id="view"></div>
<script id="data" type="application/json">{data}</script>
<script>
var notes = JSON.parse(document.getElementById('data').textContent), cur = 0;
function esc(s) {{ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}
function inl(s) {{
  s = esc(s).replace(/\\\\([\\\\`*_{{}}\\[\\]()#+\\-.!|>~])/g, function(m, ch) {{ return '&#' + ch.charCodeAt(0) + ';'; }});
  return s.replace(/\\*\\*(.+?)\\*\\*/g,'<b>$1</b>').replace(/\\*(.+?)\\*/g,'<i>$1</i>').replace(/`(.+?)`/g,'<code>$1</code>');
}}
function md(t) {{
  var out = [], list = null, m;
  function close() {{ if (list) {{ out.push('</' + list + '>'); list = null; }} }}
  t.split('\\n').forEach(function(l) {{
    if ((m = l.match(/^(#{{1,3}})\\s+(.*)/))) {{ close(); out.push('<h' + m[1].length + '>' + inl(m[2]) + '</h' + m[1].length + '>'); }}
    else if ((m = l.match(/^\\s*[-*+]\\s+(.*)/))) {{ if (list != 'ul') {{ close(); out.push('<ul>'); list = 'ul'; }} out.push('<li>' + inl(m[1]) + '</li>'); }}
    else if ((m = l.match(/^\\s*\\d+[.)]\\s+(.*)/))) {{ if (list != 'ol') {{ close(); out.push('<ol>'); list = 'ol'; }} out.push('<li>' + inl(m[1]) + '</li>'); }}
    else if (!l.trim()) close();
    else {{ close(); out.push('<p>' + inl(l) + '</p>'); }}
  }});
  close(); return out.join('');
}}
function draw() {{
  var q = document.getElementById('q').value.toLowerCase(), list = document.getElementById('list');
  list.innerHTML = '';
  notes.forEach(function(n, i) {{
    if (q && (n.title + ' ' + n.text).toLowerCase().indexOf(q) < 0) return;
    var d = document.createElement('div'); d.textContent = n.title;
    if (i == cur) d.className = 'on';
    d.onclick = function() {{ cur = i; draw(); }}; list.appendChild(d);
  }});
  document.getElementById('view').innerHTML = notes.length
    ? md(notes[cur].text) + '<p class="hint">Read-only view. Edit in Tools ▸ Quick note, then reload this page.</p>'
    : '<p id="empty">No notes yet. Create one from Tools ▸ Quick note.</p>';
}}
document.getElementById('q').oninput = draw; draw();
</script></body></html>"""


def render_version(store) -> str:
    """frame://version — app + Chromium version + active flags.

    Chromium version diambil via `navigator.userAgent` di JS karena
    QtWebEngine tidak expose API Python untuk itu.
    """
    import os
    import platform
    import sys

    from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR

    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    flag_list = sorted(f for f in flags.split() if f.startswith("--"))
    theme = store.settings.get("theme", "dark")
    c = THEMES.get(theme, THEMES["dark"])

    flag_rows = "".join(
        f"<tr><td><code>{html_mod.escape(f)}</code></td></tr>"
        for f in flag_list
    ) or "<tr><td><em>none</em></td></tr>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Frame · Version</title>
<style>
  body {{
    font-family: -apple-system, 'Segoe UI', system-ui, sans-serif;
    background: {c['bg']}; color: {c['text']};
    max-width: 720px; margin: 0 auto; padding: 48px 24px;
    line-height: 1.55;
  }}
  h1 {{ font-size: 24px; margin: 0 0 24px 0; letter-spacing: -0.5px; }}
  h1 span {{ color: {c['accent']}; }}
  h2 {{
    font-size: 13px; font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.5px; color: {c['muted']};
    margin: 28px 0 10px 0;
  }}
  table {{
    width: 100%; border-collapse: collapse;
    background: {c['bg_light']}; border: 1px solid {c['border']};
    border-radius: 10px; overflow: hidden;
  }}
  td {{
    padding: 9px 14px; border-bottom: 1px solid {c['border']};
    font-size: 13px; vertical-align: top;
  }}
  tr:last-child td {{ border-bottom: none; }}
  td:first-child {{ width: 40%; color: {c['muted']}; }}
  code {{
    font-family: ui-monospace, Menlo, Consolas, monospace;
    font-size: 12px;
    background: {c['bg']}; padding: 2px 6px; border-radius: 4px;
    word-break: break-all;
  }}
  .hint {{ color: {c['muted']}; font-size: 12px; margin-top: 24px; }}
</style>
</head>
<body>
  <h1>Frame<span>.</span> version</h1>

  <h2>Application</h2>
  <table>
    <tr><td>Python</td><td>{sys.version.split()[0]}</td></tr>
    <tr><td>Platform</td><td>{platform.system()} {platform.release()}</td></tr>
    <tr><td>Qt</td><td>{QT_VERSION_STR}</td></tr>
    <tr><td>PyQt6</td><td>{PYQT_VERSION_STR}</td></tr>
  </table>

  <h2>Chromium (from user agent)</h2>
  <table>
    <tr><td>Version</td><td><span id="chrome-ver">&hellip;</span></td></tr>
    <tr><td>Full user agent</td><td><code id="ua">&hellip;</code></td></tr>
  </table>

  <h2>Chromium flags (active)</h2>
  <table>{flag_rows}</table>

  <script>
    (function() {{
      var ua = navigator.userAgent;
      var uaEl = document.getElementById('ua');
      if (uaEl) uaEl.textContent = ua;
      var m = ua.match(/Chrom(e|ium)\\/([\\d.]+)/);
      var verEl = document.getElementById('chrome-ver');
      if (verEl && m && m[2]) verEl.textContent = m[2];
    }})();
  </script>
</body>
</html>"""


# ══════════════════════════════════════════════════════════════════════
#  Scheme handler
# ══════════════════════════════════════════════════════════════════════
class InternalSchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, store, parent=None) -> None:
        super().__init__(parent)
        self.store = store

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        host = job.requestUrl().host()
        if host == "newtab":
            body = render_newtab(self.store)
        elif host == "version":
            body = render_version(self.store)
        elif host == "notes":
            body = render_notes(self.store)
        else:
            body = (
                "<html><body style='font-family:sans-serif;padding:48px;'>"
                "<h2>404</h2>"
                "<p>Internal page not found.</p></body></html>"
            )
        buf = QBuffer(job)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        buf.write(body.encode("utf-8"))
        buf.close()
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(b"text/html", buf)