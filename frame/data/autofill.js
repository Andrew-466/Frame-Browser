// Frame password autofill + submit detection.
// - Autofill: dipicu oleh Python via window.__frame_autofill(user, pass).
// - Submit detection: 4 trigger (submit / click / mousedown / Enter) +
//   buffer capture untuk SPA yang clear field sebelum submit.

(function() {
    "use strict";

    // ══════════════════════════════════════════════════════════
    //  1. AUTOFILL
    // ══════════════════════════════════════════════════════════
    function isVisible(el) {
        if (!el) return false;
        var style = window.getComputedStyle(el);
        if (style.display === "none" || style.visibility === "hidden")
            return false;
        if (parseFloat(style.opacity) === 0) return false;
        var rect = el.getBoundingClientRect();
        // Field 1x1 px / tersembunyi di balik ukuran nol biasanya jebakan
        // (honeypot) — jangan diisi.
        if (rect.width < 4 || rect.height < 4) return false;
        // Diposisikan di luar layar (mis. left:-9999px / top:-9999px).
        // Batas kanan/bawah sengaja tidak dicek: form panjang wajar
        // berada di bawah lipatan dan bisa di-scroll.
        var sx = window.pageXOffset || 0, sy = window.pageYOffset || 0;
        if (rect.right + sx <= 0 || rect.bottom + sy <= 0) return false;
        // Opacity 0 pada leluhur (opacity tidak diwariskan ke computed
        // style anak, jadi telusuri ke atas).
        for (var p = el.parentElement; p; p = p.parentElement) {
            var ps = window.getComputedStyle(p);
            if (ps.display === "none" || ps.visibility === "hidden" ||
                parseFloat(ps.opacity) === 0) return false;
        }
        return true;
    }

    function findLoginFields() {
        var all = document.querySelectorAll("input");
        var userFields = [];
        var passFields = [];
        for (var i = 0; i < all.length; i++) {
            var el = all[i];
            if (!isVisible(el)) continue;
            if (el.disabled || el.readOnly) continue;

            var t = (el.type || "text").toLowerCase();
            var name = (el.name || "").toLowerCase();
            var id = (el.id || "").toLowerCase();
            var autocomplete = (el.autocomplete || "").toLowerCase();
            var placeholder = (el.placeholder || "").toLowerCase();

            if (t === "password") {
                passFields.push(el);
                continue;
            }
            if (t === "email" || t === "text" || t === "tel") {
                if (autocomplete === "username" || autocomplete === "email" ||
                    name.indexOf("user") !== -1 ||
                    name.indexOf("email") !== -1 ||
                    name.indexOf("login") !== -1 ||
                    id.indexOf("user") !== -1 ||
                    id.indexOf("email") !== -1 ||
                    id.indexOf("login") !== -1 ||
                    placeholder.indexOf("user") !== -1 ||
                    placeholder.indexOf("email") !== -1) {
                    userFields.push(el);
                }
            }
        }
        return { user: userFields, pass: passFields };
    }

    function setValue(el, value) {
        if (el.value === value) return false;
        var proto = Object.getPrototypeOf(el);
        var desc = Object.getOwnPropertyDescriptor(proto, "value");
        if (desc && desc.set) {
            desc.set.call(el, value);
        } else {
            el.value = value;
        }
        try {
            el.dispatchEvent(new Event("input", { bubbles: true }));
            el.dispatchEvent(new Event("change", { bubbles: true }));
        } catch (e) {}
        try {
            el.dispatchEvent(new FocusEvent("focus", { bubbles: true }));
            el.dispatchEvent(new FocusEvent("blur", { bubbles: true }));
        } catch (e) {}
        return true;
    }

    window.__frame_autofill = function(username, password) {
        try {
            var fields = findLoginFields();
            var filled = { user: 0, pass: 0 };
            if (username && fields.user.length > 0) {
                for (var i = 0; i < fields.user.length; i++) {
                    if (setValue(fields.user[i], username)) filled.user++;
                }
            }
            if (password && fields.pass.length > 0) {
                for (var j = 0; j < fields.pass.length; j++) {
                    if (setValue(fields.pass[j], password)) filled.pass++;
                }
            }
            return filled;
        } catch (e) {
            return { error: String(e) };
        }
    };

    document.documentElement.setAttribute("data-frame-pwmgr", "ready");

    // ══════════════════════════════════════════════════════════
    //  2. QWEBCHANNEL SETUP
    // ══════════════════════════════════════════════════════════
    var bridge = null;
    var _creating = false;

    function setupChannel() {
        if (bridge !== null) return;
        if (_creating) return;
        if (typeof QWebChannel === "undefined") return;
        if (typeof qt === "undefined" || !qt.webChannelTransport) return;

        _creating = true;
        try {
            new QWebChannel(qt.webChannelTransport, function(channel) {
                bridge = channel.objects.frameBridge;
                if (bridge) {
                    document.documentElement.setAttribute(
                        "data-frame-bridge", "ready"
                    );
                }
            });
        } catch (e) {
            _creating = false;
        }
    }

    [0, 50, 100, 200, 400, 800, 1500, 2500, 4000].forEach(function(d) {
        setTimeout(setupChannel, d);
    });

    var _poll_count = 0;
    var _poll = setInterval(function() {
        _poll_count++;
        if (bridge !== null || _poll_count > 20) {
            clearInterval(_poll);
            return;
        }
        setupChannel();
    }, 500);

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", setupChannel);
    } else {
        setupChannel();
    }

    // ══════════════════════════════════════════════════════════
    //  3. CAPTURE BUFFER — SPA sering clear field sebelum submit
    // ══════════════════════════════════════════════════════════
    var _captured = { user: "", pass: "" };

    function _captureFromEvent(e) {
        try {
            var el = e.target;
            if (!el) return;
            var t = (el.type || "").toLowerCase();
            if (t === "password" && el.value) {
                _captured.pass = el.value;
            } else if ((t === "text" || t === "email" || t === "tel")
                    && el.value && el.value.indexOf("@") !== -1) {
                _captured.user = el.value;
            }
        } catch (err) {}
    }

    document.addEventListener("input", _captureFromEvent, true);
    document.addEventListener("keyup", _captureFromEvent, true);
    document.addEventListener("change", _captureFromEvent, true);

    // ══════════════════════════════════════════════════════════
    //  4. SUBMIT DETECTION (4 triggers)
    // ══════════════════════════════════════════════════════════
    var _last_report = { pwd: "", time: 0 };

    function _try_report(context) {
        try {
            if (!bridge || !bridge.reportLogin) return;

            var passFields = document.querySelectorAll(
                'input[type="password"]'
            );

            var password = "";
            var passEl = null;
            for (var i = 0; i < passFields.length; i++) {
                if (passFields[i].value) {
                    password = passFields[i].value;
                    passEl = passFields[i];
                    break;
                }
            }

            if (!password) {
                password = _captured.pass;
            }
            if (!password) return;
            if (password.length > 512) return;

            var now = Date.now();
            if (_last_report.pwd === password &&
                (now - _last_report.time) < 5000) {
                return;
            }

            var username = "";
            var allInputs = document.querySelectorAll("input");
            for (var j = 0; j < allInputs.length; j++) {
                var el = allInputs[j];
                if (passEl !== null && el === passEl) break;
                var t = (el.type || "text").toLowerCase();
                if ((t === "text" || t === "email" || t === "tel")
                        && el.value && el.value.indexOf("@") !== -1) {
                    username = el.value;
                    break;
                }
            }

            if (!username) {
                username = _captured.user;
            }

            var domain = location.hostname || "";
            if (!domain) return;

            _last_report.pwd = password;
            _last_report.time = now;

            bridge.reportLogin(domain, username, password, location.href);
        } catch (err) {}
    }

    // Trigger 1: form submit klasik
    document.addEventListener("submit", function(e) {
        _try_report("submit");
    }, true);

    // Trigger 2: mousedown — lebih awal dari click, capture sebelum
    // SPA clear field
    document.addEventListener("mousedown", function(e) {
        try {
            var t = e.target;
            if (!t) return;
            var el = t;
            for (var i = 0; i < 6 && el; i++) {
                var tag = (el.tagName || "").toLowerCase();
                var role = (el.getAttribute && el.getAttribute("role")) || "";
                if (tag === "button" || role === "button") {
                    setTimeout(function() { _try_report("mousedown"); }, 0);
                    return;
                }
                el = el.parentElement;
            }
        } catch (err) {}
    }, true);

    // Trigger 3: click — fallback untuk yang tidak trigger mousedown
    document.addEventListener("click", function(e) {
        try {
            var t = e.target;
            if (!t) return;
            var el = t;
            for (var i = 0; i < 6 && el; i++) {
                var tag = (el.tagName || "").toLowerCase();
                var role = (el.getAttribute && el.getAttribute("role")) || "";
                var type = (el.getAttribute && el.getAttribute("type")) || "";
                if (tag === "button" || tag === "input" ||
                    role === "button" || type === "submit") {
                    setTimeout(function() { _try_report("click"); }, 0);
                    return;
                }
                el = el.parentElement;
            }
        } catch (err) {}
    }, true);

    // Trigger 4: Enter key di field password
    document.addEventListener("keydown", function(e) {
        if (e.key !== "Enter") return;
        try {
            var el = document.activeElement;
            if (!el) return;
            var t = (el.type || "").toLowerCase();
            if (t === "password") {
                setTimeout(function() { _try_report("enter"); }, 0);
            }
        } catch (err) {}
    }, true);


    // ══════════════════════════════════════════════════════════
    //  5. FOKUS KOLOM LOGIN -> kotak pilihan akun (dirender Frame)
    // ══════════════════════════════════════════════════════════
    // Hanya posisi kolom yang dilaporkan; isi kolom tidak pernah dikirim.
    function _isLoginField(el) {
        if (!el || el.tagName !== "INPUT" || el.disabled || el.readOnly) return false;
        var f = findLoginFields();
        return f.user.indexOf(el) !== -1 || f.pass.indexOf(el) !== -1;
    }

    document.addEventListener("focusin", function(e) {
        try {
            if (!bridge || !bridge.reportFieldFocus) return;
            if (!_isLoginField(e.target)) return;
            var r = e.target.getBoundingClientRect();
            bridge.reportFieldFocus(r.left, r.top, r.width, r.height);
        } catch (err) {}
    }, true);

    function _fieldBlur() {
        try { if (bridge && bridge.reportFieldBlur) bridge.reportFieldBlur(); } catch (err) {}
    }
    document.addEventListener("focusout", function(e) {
        if (_isLoginField(e.target)) _fieldBlur();
    }, true);
    document.addEventListener("keydown", function(e) {
        if (e.key === "Escape" || e.key === "Enter") _fieldBlur();
    }, true);
    window.addEventListener("scroll", _fieldBlur, true);
    window.addEventListener("resize", _fieldBlur);

})();
