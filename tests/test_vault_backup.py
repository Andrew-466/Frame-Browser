import pytest

pytest.importorskip("argon2")
from frame.vault import Credential, Vault, VaultError


def _vault(tmp_path, name):
    v = Vault(tmp_path / name, None)
    v.create("password123")
    return v


def test_backup_roundtrip_and_merge(tmp_path):
    a = _vault(tmp_path, "a.json")
    a.add(Credential("github.com", "andi", "pw1", totp="JBSWY3DPEHPK3PXP"))
    a.add(Credential("x.com", "andi", "pw2"))
    f = tmp_path / "b.framebak"
    assert a.export_backup(f, "backup-pass") == 2
    assert b"pw1" not in f.read_bytes() and b"JBSWY3DP" not in f.read_bytes()

    b = _vault(tmp_path, "b.json")
    b.add(Credential("x.com", "andi", "lokal"))          # sudah ada: tidak ditimpa
    assert b.import_backup(f, "backup-pass") == (1, 1)
    got = {(c.domain, c.password, c.totp) for c in b.all_credentials()}
    assert ("github.com", "pw1", "JBSWY3DPEHPK3PXP") in got and ("x.com", "lokal", "") in got


def test_backup_wrong_password_and_garbage(tmp_path):
    a = _vault(tmp_path, "a.json")
    a.add(Credential("x.com", "u", "p"))
    f = tmp_path / "b.framebak"
    a.export_backup(f, "backup-pass")
    with pytest.raises(VaultError):
        a.import_backup(f, "salah-password")
    junk = tmp_path / "j"
    junk.write_text("{}")
    with pytest.raises(VaultError):
        a.import_backup(junk, "backup-pass")
    with pytest.raises(VaultError):
        a.export_backup(tmp_path / "c", "pendek")
