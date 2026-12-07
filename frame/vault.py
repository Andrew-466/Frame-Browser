from __future__ import annotations

import base64
import json
import os
import secrets
import time
import uuid
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .core import log
from .dpapi import Protector, ProtectorError, default_protector


# Argon2id parameters — OWASP 2024 recommendation
ARGON2_TIME_COST = 3
ARGON2_MEMORY_COST = 65536   # 64 MB
ARGON2_PARALLELISM = 4
ARGON2_HASH_LEN = 32
ARGON2_SALT_LEN = 16

NONCE_LEN = 12
KEY_LEN = 32
VAULT_VERSION = 2

# Cara kunci vault dilindungi:
#   "device"   — kunci acak dibungkus Windows DPAPI. Tanpa master
#                password; vault terbuka otomatis untuk akun Windows ini.
#   "password" — kunci diturunkan dari master password (Argon2id).
PROTECTION_DEVICE = "device"
PROTECTION_PASSWORD = "password"

# Batas wajar untuk parameter KDF yang dibaca dari file vault. File vault
# tidak dipercaya: tanpa batas, file jahat bisa memaksa Argon2 memakai
# memori/CPU tak terbatas (DoS) saat unlock.
_KDF_LIMITS = {
    "time": (1, 20),
    "memory": (8, 1_048_576),      # KiB, maks 1 GiB
    "parallelism": (1, 16),
}

_UNSET = object()


class VaultLocked(Exception):
    pass


class VaultError(Exception):
    pass


@dataclass
class Credential:
    domain: str
    username: str
    password: str
    url: str = ""
    title: str = ""
    notes: str = ""
    totp: str = ""      # kunci 2FA (Base32), ikut terenkripsi bersama vault
    created: float = 0.0
    updated: float = 0.0
    id: str = ""


_CRED_FIELDS = {f.name for f in fields(Credential)}


def _b64e(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.b64decode(s, validate=True)


class Vault:
    """Encrypted credential vault (AES-256-GCM)."""

    def __init__(self, path: Path, protector: Protector | None | object = _UNSET) -> None:
        self.path = path
        self._protector: Protector | None = (
            default_protector() if protector is _UNSET else protector  # type: ignore[assignment]
        )
        self._key: bytes | None = None
        self._protection: str | None = None
        self._salt: bytes = b""          # mode password
        self._kdf: dict[str, int] | None = None  # None = parameter default
        self._wrapped_key: bytes = b""   # mode device
        self._credentials: list[Credential] = []
        self._created: float = 0.0
        self._updated: float = 0.0

    # ── State ──────────────────────────────────────────────────────
    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def is_unlocked(self) -> bool:
        return self._key is not None

    @property
    def count(self) -> int:
        return len(self._credentials)

    @property
    def can_use_device_key(self) -> bool:
        """True kalau platform mendukung mode perangkat (DPAPI)."""
        return self._protector is not None

    @property
    def protection(self) -> str | None:
        """Mode perlindungan vault: 'device', 'password', atau None."""
        if self._protection is not None:
            return self._protection
        return self.peek_protection()

    def peek_protection(self) -> str | None:
        """Baca mode dari file tanpa membuka vault. None kalau tidak ada."""
        if not self.path.exists():
            return None
        try:
            env = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if env.get("protection") == PROTECTION_DEVICE:
            return PROTECTION_DEVICE
        return PROTECTION_PASSWORD  # v1 tidak punya field ini

    def lock(self) -> None:
        self._key = None
        self._credentials = []

    # ── Create / Unlock ────────────────────────────────────────────
    def create(self, master_password: str | None = None) -> None:
        """Buat vault baru.

        `master_password=None` → mode perangkat (DPAPI, tanpa password).
        """
        if self.path.exists():
            raise VaultError("Vault sudah ada")

        if master_password is None:
            key, salt, wrapped = self._new_device_key()
            protection = PROTECTION_DEVICE
        else:
            self._check_password(master_password)
            salt = secrets.token_bytes(ARGON2_SALT_LEN)
            key = self._derive_key(master_password, salt)
            wrapped = b""
            protection = PROTECTION_PASSWORD

        self._key = key
        self._protection = protection
        self._salt = salt
        self._wrapped_key = wrapped
        self._credentials = []
        self._created = time.time()
        self._updated = self._created
        self._save()
        log.info("Vault dibuat (%s): %s", protection, self.path)

    def unlock(self, master_password: str | None = None) -> bool:
        """Buka vault.

        Mode password: return True/False sesuai password.
        Mode perangkat: `master_password` diabaikan; VaultError kalau
        vault tidak bisa dibuka di akun Windows ini.
        """
        env = self._read_envelope()
        protection = (
            PROTECTION_DEVICE
            if env.get("protection") == PROTECTION_DEVICE
            else PROTECTION_PASSWORD
        )

        kdf: dict[str, int] | None = None
        try:
            nonce = _b64d(env.get("nonce", ""))
            ct = _b64d(env.get("ciphertext", ""))
            if protection == PROTECTION_DEVICE:
                wrapped = _b64d(env.get("wrapped_key", ""))
                salt = b""
            else:
                salt = _b64d((env.get("kdf") or {}).get("salt", ""))
                wrapped = b""
                kdf = self._read_kdf_params(env.get("kdf") or {})
        except (ValueError, TypeError) as exc:
            raise VaultError(f"Vault korup: {exc}")

        if not nonce or not ct or not (wrapped or salt):
            raise VaultError("Vault korup: data tidak lengkap")

        if protection == PROTECTION_DEVICE:
            if self._protector is None:
                raise VaultError(
                    "Vault ini terikat ke akun Windows, "
                    "tidak bisa dibuka di platform ini"
                )
            try:
                key = self._protector.unprotect(wrapped)
            except ProtectorError as exc:
                raise VaultError(
                    "Vault ini terikat ke akun/komputer Windows lain "
                    f"dan tidak bisa dibuka di sini ({exc})"
                )
        else:
            if master_password is None:
                return False
            key = self._derive_key(master_password, salt, kdf)

        try:
            plaintext = AESGCM(key).decrypt(nonce, ct, None)
        except Exception:
            # GCM gagal = password salah ATAU ciphertext diubah
            if protection == PROTECTION_DEVICE:
                raise VaultError("Vault rusak atau telah diubah")
            return False

        try:
            payload = json.loads(plaintext.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise VaultError(f"Vault korup: {exc}")

        creds: list[Credential] = []
        for raw in payload.get("credentials", []):
            if not isinstance(raw, dict):
                continue
            # Abaikan field tak dikenal (vault dari versi lebih baru)
            c = Credential(**{k: v for k, v in raw.items() if k in _CRED_FIELDS})
            if not c.id:
                c.id = uuid.uuid4().hex
            creds.append(c)

        self._key = key
        self._protection = protection
        self._salt = salt
        self._wrapped_key = wrapped
        self._kdf = kdf if protection == PROTECTION_PASSWORD else None
        self._credentials = creds
        self._created = payload.get("created", 0.0)
        self._updated = payload.get("updated", 0.0)
        log.info("Vault unlocked (%s, %d credentials)", protection, len(creds))
        return True

    def auto_unlock(self) -> bool:
        """Buka otomatis kalau mode perangkat. Return status unlocked."""
        if self.is_unlocked:
            return True
        if self.peek_protection() != PROTECTION_DEVICE:
            return False
        try:
            return self.unlock()
        except VaultError as exc:
            log.warning("Auto-unlock vault gagal: %s", exc)
            return False

    # ── Ganti mode perlindungan ────────────────────────────────────
    def switch_to_device(self) -> None:
        """Ganti dari master password ke mode perangkat (vault harus terbuka)."""
        self._ensure_unlocked()
        key, salt, wrapped = self._new_device_key()
        self._commit_protection(PROTECTION_DEVICE, key, salt, wrapped)
        log.info("Vault beralih ke mode perangkat")

    def switch_to_password(self, new_password: str) -> None:
        """Ganti dari mode perangkat ke master password (vault harus terbuka)."""
        self._ensure_unlocked()
        self._check_password(new_password)
        salt = secrets.token_bytes(ARGON2_SALT_LEN)
        key = self._derive_key(new_password, salt)
        # kdf=None → pakai parameter default terbaru
        self._commit_protection(PROTECTION_PASSWORD, key, salt, b"")
        log.info("Vault beralih ke master password")

    def change_master_password(self, old: str, new: str) -> None:
        if self.protection != PROTECTION_PASSWORD:
            raise VaultError("Vault tidak memakai master password")
        if not self.unlock(old):
            raise VaultError("Password lama salah")
        self.switch_to_password(new)
        log.info("Master password diubah")

    def _commit_protection(
        self, protection: str, key: bytes, salt: bytes, wrapped: bytes
    ) -> None:
        old = (self._key, self._protection, self._salt,
               self._wrapped_key, self._kdf)
        self._key, self._protection = key, protection
        self._salt, self._wrapped_key = salt, wrapped
        self._kdf = None  # selalu parameter default terbaru
        try:
            self._save()
        except VaultError:
            (self._key, self._protection, self._salt,
             self._wrapped_key, self._kdf) = old
            raise

    # ── Credentials ────────────────────────────────────────────────
    def all_credentials(self) -> list[Credential]:
        self._ensure_unlocked()
        return list(self._credentials)

    def index_of(self, cred_id: str) -> int:
        """Index credential berdasarkan id unik, -1 kalau tidak ada."""
        self._ensure_unlocked()
        for i, c in enumerate(self._credentials):
            if c.id == cred_id:
                return i
        return -1

    def add(self, cred: Credential) -> None:
        self._ensure_unlocked()
        now = time.time()
        cred.id = cred.id or uuid.uuid4().hex
        cred.created = now
        cred.updated = now
        self._credentials.append(cred)
        self._updated = now
        self._save()

    def update(self, index: int, cred: Credential) -> None:
        self._ensure_unlocked()
        if not (0 <= index < len(self._credentials)):
            raise VaultError("Index tidak valid")
        cred.id = self._credentials[index].id
        cred.created = self._credentials[index].created
        cred.updated = time.time()
        self._credentials[index] = cred
        self._updated = cred.updated
        self._save()

    def remove(self, index: int) -> None:
        self._ensure_unlocked()
        if not (0 <= index < len(self._credentials)):
            raise VaultError("Index tidak valid")
        self._credentials.pop(index)
        self._updated = time.time()
        self._save()

    # ── Internal ───────────────────────────────────────────────────
    def _ensure_unlocked(self) -> None:
        if not self.is_unlocked:
            raise VaultLocked("Vault terkunci")

    @staticmethod
    def _check_password(pw: str) -> None:
        if not pw:
            raise VaultError("Master password tidak boleh kosong")
        if len(pw) < 8:
            raise VaultError("Master password minimal 8 karakter")

    def _new_device_key(self) -> tuple[bytes, bytes, bytes]:
        if self._protector is None:
            raise VaultError(
                "Mode perangkat hanya tersedia di Windows. "
                "Gunakan master password."
            )
        key = secrets.token_bytes(KEY_LEN)
        try:
            wrapped = self._protector.protect(key)
        except ProtectorError as exc:
            raise VaultError(f"Gagal melindungi kunci dengan Windows: {exc}")
        return key, b"", wrapped

    # ── Cadangan terenkripsi ───────────────────────────────────────
    BACKUP_FORMAT = "frame-backup"

    def export_backup(self, path: Path, password: str) -> int:
        """Tulis semua credential ke file cadangan terenkripsi (Argon2id + AES-GCM) yang
        dilindungi `password` (bebas, tidak harus sama dengan master password). -> jumlah."""
        self._ensure_unlocked()
        self._check_password(password)
        salt = secrets.token_bytes(ARGON2_SALT_LEN)
        key = self._derive_key(password, salt)
        nonce = secrets.token_bytes(NONCE_LEN)
        plain = json.dumps(
            {"credentials": [asdict(c) for c in self._credentials]}, ensure_ascii=False
        ).encode("utf-8")
        env = {
            "format": self.BACKUP_FORMAT, "version": 1,
            "kdf": {"algorithm": "argon2id", "time": ARGON2_TIME_COST,
                    "memory": ARGON2_MEMORY_COST, "parallelism": ARGON2_PARALLELISM,
                    "salt": _b64e(salt)},
            "nonce": _b64e(nonce),
            "ciphertext": _b64e(AESGCM(key).encrypt(nonce, plain, None)),
        }
        path = Path(path)
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(env, indent=2), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise VaultError(f"Gagal menulis cadangan: {exc}")
        return len(self._credentials)

    def import_backup(self, path: Path, password: str) -> tuple[int, int]:
        """Gabungkan cadangan ke vault ini. Domain+username yang sudah ada dilewati
        (data di vault tidak ditimpa). -> (ditambahkan, dilewati)."""
        self._ensure_unlocked()
        try:
            env = json.loads(Path(path).read_text("utf-8"))
            if not isinstance(env, dict) or env.get("format") != self.BACKUP_FORMAT:
                raise ValueError("bukan file cadangan Frame")
            salt = _b64d((env.get("kdf") or {}).get("salt", ""))
            params = self._read_kdf_params(env.get("kdf") or {})
            nonce, ct = _b64d(env.get("nonce", "")), _b64d(env.get("ciphertext", ""))
        except (OSError, ValueError, TypeError) as exc:
            raise VaultError(f"File cadangan tidak valid: {exc}")
        try:
            plain = AESGCM(self._derive_key(password, salt, params)).decrypt(nonce, ct, None)
            raws = json.loads(plain.decode("utf-8")).get("credentials", [])
        except Exception:
            raise VaultError("Password cadangan salah atau file rusak.")
        have = {(c.domain.lower(), c.username) for c in self._credentials}
        added = skipped = 0
        for raw in raws:
            if not isinstance(raw, dict):
                continue
            c = Credential(**{k: x for k, x in raw.items() if k in _CRED_FIELDS})
            if not c.domain or (c.domain.lower(), c.username) in have:
                skipped += 1
                continue
            c.id = uuid.uuid4().hex
            self._credentials.append(c)
            have.add((c.domain.lower(), c.username))
            added += 1
        if added:
            self._updated = time.time()
            self._save()
        return added, skipped

    def _read_envelope(self) -> dict:
        if not self.path.exists():
            raise VaultError("Vault belum dibuat")
        try:
            env = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError) as exc:
            raise VaultError(f"Gagal baca vault: {exc}")
        if not isinstance(env, dict):
            raise VaultError("Vault korup: format tidak dikenal")
        return env

    @staticmethod
    def _read_kdf_params(kdf: dict) -> dict[str, int]:
        """Baca parameter Argon2 dari envelope; tolak nilai di luar batas."""
        defaults = {
            "time": ARGON2_TIME_COST,
            "memory": ARGON2_MEMORY_COST,
            "parallelism": ARGON2_PARALLELISM,
        }
        out: dict[str, int] = {}
        for name, default in defaults.items():
            val = kdf.get(name, default)
            lo, hi = _KDF_LIMITS[name]
            if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
                raise VaultError(f"Vault korup: parameter KDF '{name}' tidak valid")
            out[name] = val
        return out

    @staticmethod
    def _derive_key(
        password: str, salt: bytes, params: dict[str, int] | None = None
    ) -> bytes:
        p = params or {
            "time": ARGON2_TIME_COST,
            "memory": ARGON2_MEMORY_COST,
            "parallelism": ARGON2_PARALLELISM,
        }
        return hash_secret_raw(
            secret=password.encode("utf-8"),
            salt=salt,
            time_cost=p["time"],
            memory_cost=p["memory"],
            parallelism=p["parallelism"],
            hash_len=ARGON2_HASH_LEN,
            type=Type.ID,
        )

    def _save(self) -> None:
        if self._key is None or self._protection is None:
            raise VaultLocked("Vault terkunci")
        payload = {
            "credentials": [asdict(c) for c in self._credentials],
            "created": self._created,
            "updated": self._updated,
        }
        plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        nonce = secrets.token_bytes(NONCE_LEN)
        ct = AESGCM(self._key).encrypt(nonce, plaintext, None)

        envelope: dict = {
            "version": VAULT_VERSION,
            "protection": self._protection,
        }
        if self._protection == PROTECTION_DEVICE:
            envelope["wrapped_key"] = _b64e(self._wrapped_key)
        else:
            p = self._kdf or {
                "time": ARGON2_TIME_COST,
                "memory": ARGON2_MEMORY_COST,
                "parallelism": ARGON2_PARALLELISM,
            }
            envelope["kdf"] = {
                "algorithm": "argon2id",
                "time": p["time"],
                "memory": p["memory"],
                "parallelism": p["parallelism"],
                "salt": _b64e(self._salt),
            }
        envelope["nonce"] = _b64e(nonce)
        envelope["ciphertext"] = _b64e(ct)

        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            # 0600: hanya pemilik yang boleh membaca (berlaku di POSIX;
            # di Windows argumen mode diabaikan, akses diatur ACL profil).
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(envelope, indent=2))
                f.flush()
                os.fsync(f.fileno())
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            tmp.replace(self.path)
        except OSError as exc:
            log.error("Gagal simpan vault: %s", exc)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise VaultError(f"Gagal simpan vault: {exc}")
