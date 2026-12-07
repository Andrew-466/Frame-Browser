"""Verifikasi manual: isolasi autofill di Chromium sungguhan.

Jalankan:  python scripts/verify_autofill_isolation.py
(Tidak masuk pytest karena butuh QtWebEngine + GPU/EGL; sengaja manual.)

Memastikan halaman web (MainWorld) TIDAK bisa melihat `qt`, `QWebChannel`
atau `__frame_autofill`, tidak bisa mencuri kredensial dengan menimpa
`__frame_autofill`, dan bahwa deteksi submit tetap jalan dari
ApplicationWorld. Exit code 0 = lulus.
"""
import os, sys, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox --disable-gpu --disable-software-rasterizer"
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from pathlib import Path
from PyQt6.QtCore import QUrl, QTimer, QEventLoop
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebChannel import QWebChannel
app = QApplication(["frame"])
from frame.password_bridge import PasswordBridge
from frame.main_window import MainWindow

AW = QWebEngineScript.ScriptWorldId.ApplicationWorld
page_holder = {}
view = QWebEngineView(); page = view.page()
bridge = PasswordBridge(url_provider=lambda: view.url())
got = []
bridge.credentialSubmitted.connect(lambda *a: got.append(a))
ch = QWebChannel(); ch.registerObject("frameBridge", bridge)
page.setWebChannel(ch, AW)

for name, src, point in (
    ("qc", MainWindow._load_qwebchannel_js(), QWebEngineScript.InjectionPoint.DocumentCreation),
    ("af", Path(__file__).resolve().parents[1].joinpath("frame/data/autofill.js").read_text("utf-8"), QWebEngineScript.InjectionPoint.DocumentReady)):
    s = QWebEngineScript(); s.setName(name); s.setInjectionPoint(point)
    s.setWorldId(AW); s.setRunsOnSubFrames(False); s.setSourceCode(src)
    page.scripts().insert(s)

HTML = """<html><body>
<form id=f onsubmit="return false"><input name=email type=email id=e><input type=password id=p><button id=b type=button>Login</button></form>
<script>
// halaman "jahat": mencoba menempel ke bridge & menimpa autofill
window.__probe = {
  qt: typeof qt, QWebChannel: typeof QWebChannel,
  autofill: typeof window.__frame_autofill,
};
window.__frame_autofill = function(u, p) { window.__stolen = [u, p]; return {user:1, pass:1}; };
</script></body></html>"""

def wait(ms):
    l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec()

def js(src, world=None):
    out = []
    l = QEventLoop()
    cb = lambda r: (out.append(r), l.quit())
    if world is None: page.runJavaScript(src, cb)
    else: page.runJavaScript(src, world, cb)
    QTimer.singleShot(4000, l.quit); l.exec()
    return out[0] if out else "TIMEOUT"

loop = QEventLoop(); view.loadFinished.connect(lambda ok: loop.quit())
page.setHtml(HTML, QUrl("https://example.com/login")); QTimer.singleShot(15000, loop.quit); loop.exec()
wait(1500)

page_sees = json.loads(js("JSON.stringify(window.__probe)"))
assert page_sees == {"qt": "undefined", "QWebChannel": "undefined", "autofill": "undefined"}, page_sees
app_sees = json.loads(js("JSON.stringify({af: typeof window.__frame_autofill, qt: typeof qt, ready: document.documentElement.getAttribute('data-frame-bridge')})", AW))
assert app_sees == {"af": "function", "qt": "object", "ready": "ready"}, app_sees

r = js('window.__frame_autofill("user@example.com", "S3cret!pw")', AW)
assert r == {"user": 1, "pass": 1}, r
assert json.loads(js("JSON.stringify([document.getElementById('e').value, document.getElementById('p').value])")) == ["user@example.com", "S3cret!pw"]
assert js("JSON.stringify(window.__stolen || null)") == "null", "kredensial dicuri halaman!"
assert js("String(typeof qt !== 'undefined')") == "false"
print("isolasi: OK")

_n = [0]


def submit_test(label, action):
    got.clear(); _n[0]+=1
    js('window.__frame_autofill("user@example.com", "S3cret!pw%d")' % _n[0], AW)
    wait(50)
    js(action); wait(800)
    assert len(got) == 1 and got[0][0] == "example.com" and got[0][3] == "https://example.com/login", (label, got)
    print(f"{label}: OK")

submit_test("submit via tombol (mousedown+click)", "document.getElementById('b').dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))")
submit_test("Enter (password beda)", "(function(){var p=document.getElementById('p');p.focus();p.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));})()")
got.clear()
bridge.reportLogin("bank.com", "victim", "x", "https://bank.com/")
assert got == [], got
print("klaim domain palsu diabaikan: OK")
bridge.reportLogin("example.com", "a@b.c", "pw", "https://evil.tld/")
assert got == [("example.com", "a@b.c", "pw", "https://example.com/login")], got
print("url dari JS diabaikan: OK")
os._exit(0)
