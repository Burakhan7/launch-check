"""Seviye B kurulum el sıkışması (PHASE3-ASAMA2 §2.1, §2.2): tarama BAŞLAMADAN oturum
toplanır, doğrulanır, gerekirse tekrar/başka yöntem/atla seçilir. Tarama başladıktan sonra hiçbir
şey sorulmaz.

- Kurulum, doğrulanmış bir siteye (`verification_id`) bağlıdır. Kimliği tahmin edilemez (UUID4) ve
  yalnızca kurulum süresince (`LC_PHASE3_SESSION_MAX_TTL_S`) yaşar.
- Oturumlar ayrı bir kasa girdisinde (`setup-<id>`) şifreli durur; meta (Redis) yalnızca durumları
  taşır, hiçbir oturum değeri içermez.
- Doğrulama adresi (`check_url`) kullanıcının verdiği, giriş yapmışken açılan bir adrestir (ör.
  `/api/me`). Origin'i doğrulanmış site ya da sahipliği kanıtlanmış bir backend olmalıdır; oturum
  YALNIZCA bu origin'e bağlanır (kapsam kilidi).
- Doğrulama (§2.2): aynı adrese oturumlu ve oturumsuz birer GET. Oturumlu 2xx VE oturumsuz
  401/403/3xx (girişe yönlendirme) → geçerli. Oturumsuz da 2xx dönüyorsa adres korumalı değildir
  (ör. her yola index.html dönen SPA): oturum kanıtlanamaz, kullanıcıdan API adresi istenir.
- Tarama açılırken kurulum TEK KULLANIMLIK devredilir: oturumlar tarama kasasına taşınır, kurulum
  kasası ve metası silinir.
"""

import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from launchcheck.active.auth.client import session_headers
from launchcheck.active.auth.vault import (
    ACCOUNTS,
    Account,
    AuthSession,
    Credential,
    SessionVault,
    VaultRedis,
    origin_of,
)

SETUP_KEY_PREFIX = "lc:p3:setup:"
Method = Literal["token", "helper", "password"]
METHODS: tuple[Method, ...] = ("token", "helper", "password")
# (status, gövde başı) döndüren SSRF korumalı, yönlendirme izlemeyen GET (active.backends.Getter)
Getter = Callable[[str, dict[str, str]], Awaitable[tuple[int, str]]]

MAX_CREDENTIALS = 10
MAX_VALUE_CHARS = 8192
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,64}$")
COOKIE_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}$")
# Taşıma ve kimlik başlıkları oturum olarak kabul edilmez (isteği bozar ya da kimliğimizi gizler)
FORBIDDEN_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "proxy-authorization",
        "user-agent",
        "x-launchcheck-scan",
        "cookie",
    }
)
JWT_LIKE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")

# Hata kodları (i18n phase3_session_errors)
SESSION_REJECTED = "session_rejected"  # oturumlu istek de reddedildi
CHECK_URL_NOT_PROTECTED = "check_url_not_protected"  # oturumsuz da açılıyor
CHECK_URL_UNREACHABLE = "check_url_unreachable"
CREDENTIALS_INVALID = "credentials_invalid"
CHECK_URL_OUT_OF_SCOPE = "check_url_out_of_scope"


class SetupError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class AccountStatus:
    state: str = "pending"  # pending | valid | invalid
    method: str | None = None
    error: str | None = None


@dataclass
class SetupMeta:
    setup_id: str
    verification_id: str
    check_url: str
    accounts: dict[str, AccountStatus] = field(default_factory=dict)
    skipped: bool = False

    @property
    def origin(self) -> str:
        return origin_of(self.check_url)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: Any) -> "SetupMeta":
        data = json.loads(raw)
        accounts = {k: AccountStatus(**v) for k, v in (data.pop("accounts") or {}).items()}
        return cls(**data, accounts=accounts)

    def public(self) -> dict[str, Any]:
        return {
            "setup_id": self.setup_id,
            "check_url": self.check_url,
            "skipped": self.skipped,
            "accounts": {a: asdict(self.accounts.get(a, AccountStatus())) for a in ACCOUNTS},
        }


def check_url_in_scope(check_url: str, allowed_origins: list[str]) -> str:
    """Doğrulama adresini normalleştirir; origin'i izinli değilse hata."""
    url = check_url.strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise SetupError(CHECK_URL_OUT_OF_SCOPE)
    if origin_of(url) not in {origin_of(o) for o in allowed_origins}:
        raise SetupError(CHECK_URL_OUT_OF_SCOPE)
    return url.split("#", 1)[0]


def parse_credentials(
    origin: str,
    authorization: str | None,
    cookie: str | None,
    headers: dict[str, str] | None,
) -> tuple[Credential, ...]:
    """Kullanıcının yapıştırdığı oturum (§2 seçenek 1) → origin'e bağlı parçalar. Şemasız JWT
    `Bearer` sayılır. Çerez satırı `a=b; c=d` biçiminde parçalanır."""
    creds: list[Credential] = []
    if authorization and authorization.strip():
        value = authorization.strip()
        if value.lower().startswith("authorization:"):
            value = value.split(":", 1)[1].strip()
        if JWT_LIKE.match(value):
            value = f"Bearer {value}"
        creds.append(Credential("header", "Authorization", value, origin))
    if cookie and cookie.strip():
        raw = cookie.strip()
        if raw.lower().startswith("cookie:"):
            raw = raw.split(":", 1)[1]
        for part in raw.split(";"):
            name, sep, value = part.strip().partition("=")
            if not sep or not COOKIE_NAME_RE.match(name.strip()):
                raise SetupError(CREDENTIALS_INVALID)
            creds.append(Credential("cookie", name.strip(), value.strip(), origin))
    for name, value in (headers or {}).items():
        lowered = name.strip().lower()
        if (
            not HEADER_NAME_RE.match(name.strip())
            or lowered in FORBIDDEN_HEADERS
            or lowered == "authorization"
        ):
            raise SetupError(CREDENTIALS_INVALID)
        creds.append(Credential("header", name.strip(), value.strip(), origin))
    if not creds or len(creds) > MAX_CREDENTIALS:
        raise SetupError(CREDENTIALS_INVALID)
    if any(
        not c.value or len(c.value) > MAX_VALUE_CHARS or any(ch in c.value for ch in "\r\n\x00")
        for c in creds
    ):
        raise SetupError(CREDENTIALS_INVALID)
    return tuple(creds)


async def validate_session(get: Getter, check_url: str, session: AuthSession) -> str | None:
    """§2.2: None → oturum geçerli; aksi hâlde hata kodu."""
    try:
        anonymous, _ = await get(check_url, {})
        authed, _ = await get(check_url, session_headers(session, check_url))
    except Exception:
        return CHECK_URL_UNREACHABLE
    if authed in (401, 403) or 300 <= authed < 400:
        return SESSION_REJECTED
    if not 200 <= authed < 300:
        return CHECK_URL_UNREACHABLE
    if anonymous in (401, 403) or 300 <= anonymous < 400:
        return None
    return CHECK_URL_NOT_PROTECTED


class SetupStore:
    def __init__(self, redis: VaultRedis, vault: SessionVault, ttl_s: int) -> None:
        self._redis = redis
        self._vault = vault
        self._ttl = ttl_s

    @property
    def vault(self) -> SessionVault:
        return self._vault

    @staticmethod
    def _key(setup_id: str) -> str:
        return SETUP_KEY_PREFIX + setup_id

    @staticmethod
    def _vault_id(setup_id: str) -> str:
        return f"setup-{setup_id}"

    async def create(self, verification_id: str, check_url: str) -> SetupMeta:
        meta = SetupMeta(str(uuid.uuid4()), verification_id, check_url)
        await self._save(meta)
        return meta

    async def load(self, setup_id: str) -> SetupMeta | None:
        try:
            uuid.UUID(setup_id)
        except ValueError:
            return None
        raw = await self._redis.get(self._key(setup_id))
        return SetupMeta.from_json(raw) if raw else None

    async def _save(self, meta: SetupMeta) -> None:
        await self._redis.set(self._key(meta.setup_id), meta.to_json(), ex=self._ttl)

    async def submit(
        self,
        meta: SetupMeta,
        account: Account,
        method: Method,
        creds: tuple[Credential, ...],
        get: Getter,
    ) -> AccountStatus:
        """Oturumu doğrular; geçerliyse kurulum kasasına ekler (aynı hesabın eskisinin yerine)."""
        session = AuthSession(account, creds)
        error = await validate_session(get, meta.check_url, session)
        status = AccountStatus("valid" if error is None else "invalid", method, error)
        sessions = await self._vault.get(self._vault_id(meta.setup_id))
        sessions.pop(account, None)
        if error is None:
            sessions[account] = session
        if sessions:
            await self._vault.put(self._vault_id(meta.setup_id), sessions)
        else:
            await self._vault.destroy(self._vault_id(meta.setup_id))
        meta.accounts[account] = status
        meta.skipped = False
        await self._save(meta)
        return status

    async def skip(self, meta: SetupMeta) -> None:
        """§2.1 (c): giriş testleri atlanır; toplanan oturumlar hemen imha edilir."""
        await self._vault.destroy(self._vault_id(meta.setup_id))
        meta.skipped = True
        await self._save(meta)

    async def claim(
        self, setup_id: str, verification_id: str
    ) -> tuple[SetupMeta, dict[Account, AuthSession]] | None:
        """Tarama açılırken: kurulumu tek kullanımlık alır (meta + oturumlar), ikisini de siler."""
        meta = await self.load(setup_id)
        if meta is None or meta.verification_id != verification_id:
            return None
        sessions = {} if meta.skipped else await self._vault.get(self._vault_id(setup_id))
        await self._vault.destroy(self._vault_id(setup_id))
        await self._redis.delete(self._key(setup_id))
        return meta, sessions

    async def discard(self, setup_id: str) -> None:
        await self._vault.destroy(self._vault_id(setup_id))
        await self._redis.delete(self._key(setup_id))
