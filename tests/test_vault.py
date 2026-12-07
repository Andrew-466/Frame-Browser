"""Uji Vault — mode perangkat (DPAPI), mode master password, migrasi."""
from __future__ import annotations

import json
import sys

import pytest

from frame import vault as vault_mod
from frame.dpapi import ProtectorError
from frame.vault import Credential, Vault, VaultError, VaultLocked


class FakeProtector:
    """Pengganti DPAPI untuk tes lintas-platform (XOR bukan enkripsi asli)."""

    def __init__(self, tag: bytes = b"A") -> None:
        self.tag = tag

    def protect(self, data: bytes) -> bytes:
        return self.tag + bytes(b ^ 0x5A for b in data)

    def unprotect(self, blob: bytes) -> bytes:
        if blob[:1] != self.tag:
            raise ProtectorError("akun lain")
        return bytes(b ^ 0x5A for b in blob[1:])


@pytest.fixture(autouse=True)
def _fast_kdf(monkeypatch):
    monkeypatch.setattr(vault_mod, "ARGON2_MEMORY_COST", 1024)
    monkeypatch.setattr(vault_mod, "ARGON2_TIME_COST", 1)


def _cred(user="u", pw="p", domain="example.com") -> Credential:
    return Credential(domain=domain, username=user, password=pw)


# ── Mode perangkat ───────────────────────────────────────────────────
def test_device_create_and_auto_unlock(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create()
    v.add(_cred())
    assert v.protection == "device"

    v2 = Vault(p, FakeProtector())
    assert not v2.is_unlocked
    assert v2.auto_unlock() is True
    assert v2.all_credentials()[0].password == "p"


def test_device_file_is_encrypted(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create()
    v.add(_cred(pw="rahasia-banget"))
    assert "rahasia-banget" not in p.read_text("utf-8")


def test_device_vault_from_other_account_fails_cleanly(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector(b"A"))
    v.create()
    v.add(_cred())

    other = Vault(p, FakeProtector(b"B"))
    assert other.auto_unlock() is False          # tidak crash
    assert not other.is_unlocked
    with pytest.raises(VaultError):
        other.unlock()


def test_device_mode_unavailable_raises(tmp_path):
    v = Vault(tmp_path / "vault.json", None)
    assert not v.can_use_device_key
    with pytest.raises(VaultError):
        v.create()


def test_create_refuses_to_overwrite(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create()
    v.add(_cred())
    with pytest.raises(VaultError):
        Vault(p, FakeProtector()).create()
    assert Vault(p, FakeProtector()).auto_unlock()  # data masih utuh


# ── Mode master password ─────────────────────────────────────────────
def test_password_roundtrip_and_wrong_password(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    v.add(_cred())

    v2 = Vault(p, FakeProtector())
    assert v2.peek_protection() == "password"
    assert v2.auto_unlock() is False             # tidak auto-unlock
    assert v2.unlock("salah-salah") is False
    assert v2.unlock("password-kuat-1") is True
    assert v2.count == 1


def test_short_password_rejected(tmp_path):
    with pytest.raises(VaultError):
        Vault(tmp_path / "vault.json", FakeProtector()).create("abc")


# ── Ganti mode ───────────────────────────────────────────────────────
def test_switch_password_to_device_and_back(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    v.add(_cred())

    v.switch_to_device()
    v2 = Vault(p, FakeProtector())
    assert v2.auto_unlock() and v2.count == 1
    assert "kdf" not in json.loads(p.read_text("utf-8"))

    v2.switch_to_password("password-baru-2")
    v3 = Vault(p, FakeProtector())
    assert v3.unlock("password-baru-2") and v3.count == 1


def test_switch_requires_unlocked(tmp_path):
    v = Vault(tmp_path / "vault.json", FakeProtector())
    v.create()
    v.lock()
    with pytest.raises(VaultLocked):
        v.switch_to_password("password-baru-2")


def test_change_master_password(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    v.change_master_password("password-kuat-1", "password-baru-2")
    assert Vault(p, FakeProtector()).unlock("password-baru-2")
    with pytest.raises(VaultError):
        v.change_master_password("salah-salah", "password-baru-3")


# ── Kompatibilitas & ketahanan ───────────────────────────────────────
def test_v1_vault_still_opens(tmp_path):
    """Vault format lama (tanpa 'protection', tanpa 'id') tetap terbaca."""
    import base64, secrets
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = secrets.token_bytes(16)
    key = Vault._derive_key("password-kuat-1", salt)
    nonce = secrets.token_bytes(12)
    payload = {"credentials": [
        {"domain": "a.com", "username": "u", "password": "p",
         "url": "", "title": "", "notes": "", "created": 1.0, "updated": 1.0,
         "field_masa_depan": "diabaikan"},
    ], "created": 1.0, "updated": 1.0}
    ct = AESGCM(key).encrypt(nonce, json.dumps(payload).encode(), None)
    env = {"version": 1, "kdf": {"algorithm": "argon2id",
           "salt": base64.b64encode(salt).decode()},
           "nonce": base64.b64encode(nonce).decode(),
           "ciphertext": base64.b64encode(ct).decode()}
    p = tmp_path / "vault.json"
    p.write_text(json.dumps(env), "utf-8")

    v = Vault(p, FakeProtector())
    assert v.unlock("password-kuat-1")
    c = v.all_credentials()[0]
    assert c.domain == "a.com" and c.id            # id dibuat otomatis


def test_update_and_remove_by_id_with_duplicate_domain_user(tmp_path):
    v = Vault(tmp_path / "vault.json", FakeProtector())
    v.create()
    v.add(_cred(pw="pertama"))
    v.add(_cred(pw="kedua"))                     # domain+user sama
    second = v.all_credentials()[1]
    idx = v.index_of(second.id)
    assert idx == 1
    v.remove(idx)
    assert [c.password for c in v.all_credentials()] == ["pertama"]


def test_corrupt_vault_raises_vaulterror(tmp_path):
    p = tmp_path / "vault.json"
    p.write_text("{bukan json", "utf-8")
    with pytest.raises(VaultError):
        Vault(p, FakeProtector()).unlock("x")
    p.write_text('{"nonce": "%%%"}', "utf-8")
    with pytest.raises(VaultError):
        Vault(p, FakeProtector()).unlock("x")


def test_tampered_ciphertext_detected(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create()
    v.add(_cred())
    env = json.loads(p.read_text("utf-8"))
    ct = bytearray(__import__("base64").b64decode(env["ciphertext"]))
    ct[0] ^= 1
    env["ciphertext"] = __import__("base64").b64encode(bytes(ct)).decode()
    p.write_text(json.dumps(env), "utf-8")
    with pytest.raises(VaultError):
        Vault(p, FakeProtector()).unlock()


def test_failed_save_leaves_no_tmp_and_keeps_old_file(tmp_path, monkeypatch):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create()
    v.add(_cred())
    before = p.read_text("utf-8")

    def boom(*a, **k):
        raise OSError("disk penuh")
    monkeypatch.setattr(vault_mod.os, "fsync", boom)
    with pytest.raises(VaultError):
        v.add(_cred(user="lain"))
    assert p.read_text("utf-8") == before
    assert not list(tmp_path.glob("*.tmp"))


# ── DPAPI asli (hanya di runner Windows) ─────────────────────────────
@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI hanya di Windows")
def test_real_dpapi_roundtrip(tmp_path):
    from frame.dpapi import default_protector
    prot = default_protector()
    assert prot is not None
    blob = prot.protect(b"kunci-rahasia-32-byte-panjangnya!")
    assert b"kunci-rahasia" not in blob
    assert prot.unprotect(blob) == b"kunci-rahasia-32-byte-panjangnya!"

    p = tmp_path / "vault.json"
    v = Vault(p)
    v.create()
    v.add(_cred())
    assert Vault(p).auto_unlock()


# ── Parameter KDF dari file, izin file ───────────────────────────────
def test_kdf_params_from_file_are_used_and_persisted(tmp_path, monkeypatch):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    v.add(_cred())

    # Konstanta default berubah (mis. versi baru) — vault lama harus
    # tetap terbuka karena parameter dibaca dari file.
    monkeypatch.setattr(vault_mod, "ARGON2_MEMORY_COST", 2048)
    monkeypatch.setattr(vault_mod, "ARGON2_TIME_COST", 2)

    v2 = Vault(p, FakeProtector())
    assert v2.unlock("password-kuat-1")
    v2.add(_cred(user="u2"))            # simpan ulang: parameter lama dipertahankan
    env = json.loads(p.read_text("utf-8"))
    assert env["kdf"]["memory"] == 1024 and env["kdf"]["time"] == 1

    # Ganti password → parameter default terbaru dipakai.
    v2.change_master_password("password-kuat-1", "password-baru-2")
    env = json.loads(p.read_text("utf-8"))
    assert env["kdf"]["memory"] == 2048 and env["kdf"]["time"] == 2


@pytest.mark.parametrize("field,value", [
    ("memory", 10**9), ("memory", 0), ("time", 10**6),
    ("parallelism", 1000), ("time", "3"), ("memory", True),
])
def test_malicious_kdf_params_rejected(tmp_path, field, value):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    env = json.loads(p.read_text("utf-8"))
    env["kdf"][field] = value
    p.write_text(json.dumps(env), "utf-8")
    with pytest.raises(VaultError):
        Vault(p, FakeProtector()).unlock("password-kuat-1")


@pytest.mark.skipif(sys.platform == "win32", reason="izin POSIX")
def test_vault_file_is_owner_only(tmp_path):
    p = tmp_path / "vault.json"
    v = Vault(p, FakeProtector())
    v.create("password-kuat-1")
    assert (p.stat().st_mode & 0o777) == 0o600
