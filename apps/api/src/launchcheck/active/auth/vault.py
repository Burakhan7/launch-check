"""Kimlik bilgisi kasası (PHASE3-ASAMA2 §3) — Faz 3'ün en hassas kodu.

- **Zarf şifreleme:** her tarama için rastgele bir veri anahtarı (DEK, AES-256-GCM) oturumları
  şifreler; DEK de `.env`'deki ana anahtarla (KEK, `LC_PHASE3_SESSION_VAULT_KEY`) şifrelenir. İkisi
  de tarama kimliğine bağlıdır (AAD): bir taramanın kasası başka taramada açılamaz. Redis dökümü tek
  başına işe yaramaz; KEK repoda ve Redis'te yok.
- **Kısa ömür:** Redis anahtarı `LC_PHASE3_SESSION_MAX_TTL_S` ile kendiliğinden düşer; orkestratör
  tarama sonunda (başarı/hata/iptal: `finally`) ayrıca siler ve silindiğini doğrular.
- **Parola yok:** kasaya yalnızca oturum (başlık/çerez) girer. Parolayla giriş (B2.2) token'a
  çevrildikten sonra parola atılır; bu modül parola kabul etmez.
- **Görünmezlik:** `Credential`/`AuthSession` repr'inde değer yok; `redact` kanıttan ve rapordan
  oturum değerlerini ham ve maskeli biçimleriyle tamamen siler (maskeli bile görünmez).
"""

import base64
import binascii
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from launchcheck.checks.shared.masking import mask_secret

logger = logging.getLogger(__name__)
VAULT_KEY_PREFIX = "lc:p3:vault:"
KEY_BYTES = 32
NONCE_BYTES = 12
FORMAT_VERSION = 1
REDACTED = "[oturum gizlendi]"
# Kanıtta bundan kısa parçalar aranmaz (ör. "a=1" çerezi her metinde geçebilir)
MIN_REDACT_LEN = 8
Account = Literal["a", "b"]
ACCOUNTS: tuple[Account, ...] = ("a", "b")
CredentialKind = Literal["header", "cookie"]


class VaultError(Exception):
    """Kasa açılamadı/yazılamadı. Mesajında asla oturum değeri yoktur."""


class VaultRedis(Protocol):
    async def get(self, key: str) -> Any: ...
    async def set(self, key: str, value: str, ex: int | None = None) -> Any: ...
    async def delete(self, *keys: str) -> Any: ...


@dataclass(frozen=True)
class Credential:
    """Tek bir oturum parçası: `Authorization: Bearer …` başlığı ya da `sb-…=…` çerezi.
    `origin`: değerin gönderilebileceği TEK origin (kapsam kilidi; çerez gibi origin'e bağlı)."""

    kind: CredentialKind
    name: str
    value: str = field(repr=False)
    origin: str

    def to_json(self) -> dict[str, str]:
        return {"kind": self.kind, "name": self.name, "value": self.value, "origin": self.origin}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Credential":
        kind = data["kind"]
        if kind not in ("header", "cookie"):
            raise VaultError("bilinmeyen oturum türü")
        return cls(kind, str(data["name"]), str(data["value"]), str(data["origin"]))


@dataclass(frozen=True)
class AuthSession:
    account: Account
    credentials: tuple[Credential, ...]

    def for_origin(self, origin: str) -> tuple[dict[str, str], dict[str, str]]:
        """(başlıklar, çerezler): yalnızca bu origin'e bağlı parçalar."""
        mine = [c for c in self.credentials if c.origin == origin]
        return (
            {c.name: c.value for c in mine if c.kind == "header"},
            {c.name: c.value for c in mine if c.kind == "cookie"},
        )

    @property
    def origins(self) -> frozenset[str]:
        return frozenset(c.origin for c in self.credentials)

    def secret_values(self) -> list[str]:
        out: list[str] = []
        for c in self.credentials:
            out.append(c.value)
            scheme, _, token = c.value.partition(" ")
            if token and scheme.lower() in ("bearer", "token", "basic"):
                out.append(token)
        return out


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    default = {"http": 80, "https": 443}.get(parts.scheme)
    port = parts.port
    host = parts.hostname or ""
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default else "")


def parse_vault_key(raw: str) -> bytes:
    """`.env` değeri: 32 baytın base64'ü (`openssl rand -base64 32`)."""
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VaultError("kasa anahtarı base64 değil") from exc
    if len(key) != KEY_BYTES:
        raise VaultError("kasa anahtarı 32 bayt olmalı")
    return key


def _seal(key: bytes, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    nonce = os.urandom(NONCE_BYTES)
    return nonce, AESGCM(key).encrypt(nonce, plaintext, aad)


def _open(key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag:
        raise VaultError("kasa çözülemedi (anahtar ya da tarama uyuşmuyor)") from None


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _unb64(data: Any) -> bytes:
    return base64.b64decode(str(data))


class SessionVault:
    def __init__(self, redis: VaultRedis, master_key: bytes, max_ttl_s: int) -> None:
        if len(master_key) != KEY_BYTES:
            raise VaultError("kasa anahtarı 32 bayt olmalı")
        self._redis = redis
        self._kek = master_key
        self._ttl = max_ttl_s

    @staticmethod
    def key(scan_id: str) -> str:
        return VAULT_KEY_PREFIX + scan_id

    async def put_json(self, entry_id: str, data: Any, ttl_s: int | None = None) -> None:
        """Herhangi bir JSON yapısını zarf şifreli yazar (oturumlar, kısa ömürlü giriş bilgisi)."""
        aad = f"launchcheck-vault:{entry_id}".encode()
        dek = AESGCM.generate_key(bit_length=KEY_BYTES * 8)
        nonce, ciphertext = _seal(dek, json.dumps(data).encode(), aad)
        dek_nonce, wrapped = _seal(self._kek, dek, aad)
        envelope = {
            "v": FORMAT_VERSION,
            "dek": _b64(wrapped),
            "dek_nonce": _b64(dek_nonce),
            "nonce": _b64(nonce),
            "ct": _b64(ciphertext),
        }
        try:
            await self._redis.set(self.key(entry_id), json.dumps(envelope), ex=ttl_s or self._ttl)
        except Exception as exc:
            raise VaultError(f"kasa yazılamadı ({type(exc).__name__})") from None

    async def get_json(self, entry_id: str) -> Any:
        try:
            raw = await self._redis.get(self.key(entry_id))
        except Exception as exc:
            raise VaultError(f"kasa okunamadı ({type(exc).__name__})") from None
        if raw is None:
            return None
        aad = f"launchcheck-vault:{entry_id}".encode()
        try:
            envelope = json.loads(raw)
            if envelope.get("v") != FORMAT_VERSION:
                raise VaultError("bilinmeyen kasa biçimi")
            dek = _open(self._kek, _unb64(envelope["dek_nonce"]), _unb64(envelope["dek"]), aad)
            return json.loads(_open(dek, _unb64(envelope["nonce"]), _unb64(envelope["ct"]), aad))
        except VaultError:
            raise
        except (ValueError, KeyError, TypeError):
            raise VaultError("kasa bozuk") from None

    async def put(self, scan_id: str, sessions: dict[Account, AuthSession]) -> None:
        await self.put_json(
            scan_id, {acc: [c.to_json() for c in s.credentials] for acc, s in sessions.items()}
        )

    async def get(self, scan_id: str) -> dict[Account, AuthSession]:
        data = await self.get_json(scan_id)
        if not isinstance(data, dict):
            return {}
        sessions: dict[Account, AuthSession] = {}
        try:
            for account in ACCOUNTS:
                creds = data.get(account)
                if creds:
                    sessions[account] = AuthSession(
                        account, tuple(Credential.from_json(c) for c in creds)
                    )
        except (KeyError, TypeError):
            raise VaultError("kasa bozuk") from None
        return sessions

    async def destroy(self, scan_id: str) -> bool:
        """Siler ve silindiğini doğrular (imha doğrulaması). Silinemezse False: çağıran loglar,
        anahtar yine de en geç TTL ile düşer."""
        try:
            await self._redis.delete(self.key(scan_id))
            return await self._redis.get(self.key(scan_id)) is None
        except Exception:
            return False


def redaction_terms(sessions: dict[Account, AuthSession]) -> list[str]:
    """Kanıttan silinecek parçalar: her değer ve token'ın ham + maskeli (`mask_secret`) hâli.
    Uzundan kısaya: önce bütün başlık değeri, sonra içindeki token."""
    terms: set[str] = set()
    for session in sessions.values():
        for value in session.secret_values():
            if len(value) >= MIN_REDACT_LEN:
                terms.add(value)
                terms.add(mask_secret(value))
    return sorted(terms, key=len, reverse=True)


def redact(value: Any, terms: list[str]) -> Any:
    """Yapıyı (dict/list/str) derinlemesine dolaşıp oturum parçalarını `REDACTED` yapar."""
    if not terms:
        return value
    if isinstance(value, str):
        for term in terms:
            if term in value:
                value = value.replace(term, REDACTED)
        return value
    if isinstance(value, dict):
        return {k: redact(v, terms) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v, terms) for v in value]
    return value


def make_vault(redis: VaultRedis | None, raw_key: str, max_ttl_s: int) -> SessionVault | None:
    """Anahtar yoksa ya da geçersizse None: Seviye B testleri "oturum doğrulanamadı" olur. Geçersiz
    anahtar loglanır (değeri değil); dağıtımda scripts/check-env.sh yakalar."""
    if redis is None or not raw_key.strip():
        return None
    try:
        return SessionVault(redis, parse_vault_key(raw_key), max_ttl_s)
    except VaultError as exc:
        logger.error("Faz 3 oturum kasası anahtarı geçersiz: %s", exc)
        return None
