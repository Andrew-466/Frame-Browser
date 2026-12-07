import base64

from frame import totp

# RFC 6238 Appendix B (SHA-1, kunci "12345678901234567890"), 8 digit -> ambil 6 terakhir.
KEY = base64.b32encode(b"12345678901234567890").decode()


def test_rfc_vectors():
    assert totp.code(KEY, 59, digits=8) == "94287082"
    assert totp.code(KEY, 1111111109, digits=8) == "07081804"
    assert totp.code(KEY, 59) == "287082"


def test_parse():
    assert totp.parse_secret("gezd gnbv-gy3t") == "GEZDGNBVGY3T"
    assert totp.parse_secret(f"otpauth://totp/a:b?secret={KEY}&issuer=a") == KEY
    assert totp.parse_secret("not base32 !!") == ""
    assert totp.parse_secret("") == ""


def test_left():
    assert totp.seconds_left(60) == 30 and totp.seconds_left(89) == 1
