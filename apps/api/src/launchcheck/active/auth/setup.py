"""Seviye B kurulum el sıkışması (PHASE3-ASAMA2 §2.1, §2.2): tarama BAŞLAMADAN oturum
toplanır, doğrulanır, gerekirse tekrar/başka yöntem/atla seçilir. Tarama başladıktan sonra hiçbir
şey sorulmaz.

- Kurulum, doğrulanmış bir siteye (`verification_id`) bağlıdır. Kimliği tahmin edilemez (UUID4) ve
  yalnızca kurulum süresince (`LC_PHASE3_SESSION_MAX_TTL_S`) yaşar.
- Oturumlar ayrı bir kasa girdisinde (`setup-<id>`) şifreli durur; meta (Redis) yalnızca durumları
  taşır, hiçbir oturum değeri içermez.
- Doğrulama adresi (`check_url`), giriş yapmışken açılan bir adrestir (ör. `/api/me`). Parolalı
  girişte kullanıcıya sorulmaz: sayfanın kendi isteklerinden bulunur (login.py) ve ilk geçerli
  hesapla kurulumda saklanır. Token/yardımcı kod gibi gelişmiş yöntemlerde kullanıcı verir.
  Origin'i doğrulanmış alan adı (ya da alt alan adı) veya sahipliği kanıtlanmış bir backend
  olmalıdır; oturum parçaları YALNIZCA kendi origin'lerine bağlanır (kapsam kilidi).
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
from launchcheck.active.auth.user_url import url_for_session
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
Method = Literal["token", "helper", "password", "provider"]
METHODS: tuple[Method, ...] = ("token", "helper", "password", "provider")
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
# Token/yardımcı kod için doğrulama adresi gerekir (parolalı girişte otomatik bulunur)
CHECK_URL_REQUIRED = "check_url_required"
# Adreste {uid} var ama oturumda kullanıcı kimliği okunamadı (JWT değil): adres kurulamaz
CHECK_URL_UID_UNKNOWN = "check_url_uid_unknown"
# Web giriş formunda parola hiç yazılmadan biten sonuçlar (ör. sayfada giriş alanı yok): deneme
# hakkından düşmez. Değer login.LOGIN_FORM_NOT_FOUND ile aynı (login bu modülü içe aktarıyor).
NO_PASSWORD_TYPED = frozenset({"login_form_not_found"})
# Yardımcı kod JS ile okunabilir token bulamadı (httpOnly çerez): diğer seçeneklere yönlendir
HELPER_NO_TOKEN = "helper_no_token"  # noqa: S105 (hata kodu, sır değil)
# Yardımcı kod doğrulanmış sitenin değil başka bir sitenin sekmesinde çalıştırıldı
HELPER_WRONG_SITE = "helper_wrong_site"


class SetupError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class AccountStatus:
    # pending | working (parolayla giriş sürüyor) | code_required (doğrulama kodu bekleniyor)
    # | valid | invalid
    state: str = "pending"
    method: str | None = None
    error: str | None = None
    detail: str | None = None  # hataya ek bilgi (ör. engellenen backend host'u); sır içermez
    since: float | None = None  # working başlangıcı (epoch sn); takılan işi zaman aşımı sayar
    password_attempts: int = 0  # web giriş formunda parola deneme sayısı (kötüye kullanım sınırı)
    # Mobil uygulama (Firebase/Supabase) girişinde ayrı sayaç: web formunda alan bulunamaması
    # mobil yöntemin hakkını yemesin (iki yolun parolası farklı yere gider)
    provider_attempts: int = 0


@dataclass
class SetupMeta:
    setup_id: str
    verification_id: str
    check_url: str = ""
    accounts: dict[str, AccountStatus] = field(default_factory=dict)
    skipped: bool = False
    site_origin: str = ""
    # Sunucuyu kullanan mobil uygulamada (bağlı APK taraması) görülen giriş servisleri: kurulum
    # ekranı bunlarla mobil yöntemi öne alır. Yalnızca varlık bilgisi, anahtar yok.
    mobile_backends: list[str] = field(default_factory=list)

    @property
    def origin(self) -> str:
        return origin_of(self.check_url) if self.check_url else self.site_origin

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
            "mobile_backends": list(self.mobile_backends),
            "accounts": {
                a: {
                    k: v
                    for k, v in asdict(self.accounts.get(a, AccountStatus())).items()
                    if k in ("state", "method", "error", "detail", "since")
                }
                for a in ACCOUNTS
            },
        }


def same_site(host: str, registrable: str) -> bool:
    """Doğrulanmış kayıtlı alan adı ya da alt alan adı (DNS sahibi alt alan adlarının da
    sahibidir). Sonek benzerliği yetmez: `evil-siten.com` ≠ `siten.com`."""
    host = host.lower().rstrip(".")
    reg = registrable.lower().rstrip(".")
    return bool(reg) and (host == reg or host.endswith("." + reg))


def same_site_origin(origin: str, registrable: str) -> bool:
    """https, varsayılan port ve doğrulanmış alan adının kendisi/alt alan adı."""
    parts = urlsplit(origin)
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and same_site(parts.hostname or "", registrable)
    )


def check_url_in_scope(check_url: str, allowed_origins: list[str], registrable: str = "") -> str:
    """Doğrulama adresini normalleştirir; origin'i izinli değilse hata. `registrable` verilirse
    o alan adının https (443) alt alan adları da izinlidir."""
    url = check_url.strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise SetupError(CHECK_URL_OUT_OF_SCOPE)
    sub = same_site(parts.hostname, registrable) and parts.port in (None, 443)
    if not sub and origin_of(url) not in {origin_of(o) for o in allowed_origins}:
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


def _logged_out(status: int) -> bool:
    return status in (401, 403) or 300 <= status < 400


async def validate_first(
    get: Getter, check_url: str, sessions: list[AuthSession]
) -> tuple[AuthSession | None, str | None]:
    """§2.2: adayları sırayla dener; ilk geçerli oturumu döndürür. Oturumsuz istek adres başına bir
    kez atılır: adres oturumsuz da açılıyorsa hiçbir aday kanıtlanamaz. Adreste `{uid}` varsa her
    aday kendi kullanıcı kimliğiyle doldurulmuş adreste denenir."""
    error = SESSION_REJECTED
    anonymous_ok: set[str] = set()
    for session in sessions:
        url = url_for_session(check_url, session)
        if url is None:
            error = CHECK_URL_UID_UNKNOWN
            continue
        if url not in anonymous_ok:
            try:
                anonymous, _ = await get(url, {})
            except Exception:
                return None, CHECK_URL_UNREACHABLE
            if not _logged_out(anonymous):
                return None, CHECK_URL_UNREACHABLE if anonymous >= 500 else CHECK_URL_NOT_PROTECTED
            anonymous_ok.add(url)
        try:
            authed, _ = await get(url, session_headers(session, url))
        except Exception:
            error = CHECK_URL_UNREACHABLE
            continue
        if 200 <= authed < 300:
            return session, None
        error = SESSION_REJECTED if _logged_out(authed) else CHECK_URL_UNREACHABLE
    return None, error


async def validate_session(get: Getter, check_url: str, session: AuthSession) -> str | None:
    """§2.2: None → oturum geçerli; aksi hâlde hata kodu."""
    return (await validate_first(get, check_url, [session]))[1]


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

    async def create(
        self,
        verification_id: str,
        check_url: str = "",
        site_origin: str = "",
        mobile_backends: list[str] | None = None,
    ) -> SetupMeta:
        meta = SetupMeta(
            str(uuid.uuid4()),
            verification_id,
            check_url,
            site_origin=site_origin,
            mobile_backends=list(mobile_backends or []),
        )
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

    @staticmethod
    def _counts(meta: SetupMeta, account: Account) -> dict[str, int]:
        """Hesabın deneme sayaçları; her durum değişikliği bunları taşır."""
        previous = meta.accounts.get(account, AccountStatus())
        return {
            "password_attempts": previous.password_attempts,
            "provider_attempts": previous.provider_attempts,
        }

    async def submit(
        self,
        meta: SetupMeta,
        account: Account,
        method: Method,
        candidates: list[tuple[Credential, ...]],
        get: Getter,
        empty_error: str = HELPER_NO_TOKEN,
        password_attempts: int | None = None,
        provider_attempts: int | None = None,
    ) -> AccountStatus:
        """Adayları doğrular; ilk geçerliyi kurulum kasasına ekler (aynı hesabın eskisinin yerine).
        Aday yoksa (yardımcı kod httpOnly çerezi okuyamaz) `helper_no_token` ile geçersiz."""
        sessions_in = [AuthSession(account, creds) for creds in candidates]
        if sessions_in:
            valid, error = await validate_first(get, meta.check_url, sessions_in)
        else:
            valid, error = None, empty_error
        counts = self._counts(meta, account)
        if password_attempts is not None:
            counts["password_attempts"] = password_attempts
        if provider_attempts is not None:
            counts["provider_attempts"] = provider_attempts
        status = AccountStatus("valid" if valid else "invalid", method, error, **counts)
        await self._record(meta, account, status, valid)
        return status

    async def _record(
        self,
        meta: SetupMeta,
        account: Account,
        status: AccountStatus,
        valid: AuthSession | None,
    ) -> None:
        """Hesabın SON denemesi geçerlidir: başarısız deneme önceki oturumu da düşürür (durum ile
        kasa hep tutarlı; kullanıcı ekranda gördüğüyle taranır)."""
        sessions = await self._vault.get(self._vault_id(meta.setup_id))
        sessions.pop(account, None)
        if valid is not None:
            sessions[account] = valid
        if sessions:
            await self._vault.put(self._vault_id(meta.setup_id), sessions)
        else:
            await self._vault.destroy(self._vault_id(meta.setup_id))
        meta.accounts[account] = status
        meta.skipped = False
        await self._save(meta)

    async def mark_invalid(
        self,
        meta: SetupMeta,
        account: Account,
        method: Method,
        error: str,
        detail: str | None = None,
    ) -> None:
        """Doğrulamaya hiç gelmeden geçersiz (ör. yanlış sitede çalışan yardımcı kod). Web
        formunda giriş alanı hiç bulunamadıysa parola yazılmamıştır: deneme hakkı geri verilir."""
        counts = self._counts(meta, account)
        if method == "password" and error in NO_PASSWORD_TYPED:
            counts["password_attempts"] = max(0, counts["password_attempts"] - 1)
        status = AccountStatus("invalid", method, error, detail, **counts)
        await self._record(meta, account, status, None)

    async def mark_working(
        self, meta: SetupMeta, account: Account, now: float, count: bool = True
    ) -> None:
        """Parolayla giriş kuyruğa alındı (`count`: deneme sayılır) ya da doğrulama kodu geldi,
        giriş sürüyor. Hesabın önceki oturumu düşer (son deneme kazanır)."""
        counts = self._counts(meta, account)
        counts["password_attempts"] += int(count)
        status = AccountStatus("working", "password", None, since=now, **counts)
        await self._record(meta, account, status, None)

    async def mark_code_required(self, meta: SetupMeta, account: Account, now: float) -> None:
        """Site doğrulama kodu istedi; tarayıcı kullanıcının kodu yazmasını bekliyor."""
        status = AccountStatus(
            "code_required", "password", None, since=now, **self._counts(meta, account)
        )
        await self._record(meta, account, status, None)

    async def accept(
        self, meta: SetupMeta, account: Account, method: Method, session: AuthSession, url: str
    ) -> AccountStatus:
        """Doğrulanmış oturum; doğrulama adresi henüz yoksa bu adres kurulumun adresi olur
        (diğer hesap da aynı adresle doğrulanır, tarama da onu kullanır)."""
        if not meta.check_url:
            meta.check_url = url
        status = AccountStatus("valid", method, None, **self._counts(meta, account))
        await self._record(meta, account, status, session)
        return status

    async def set_check_url(self, meta: SetupMeta, url: str) -> None:
        """Gelişmiş yöntemler için kullanıcının verdiği adres. Adres değişince önceki adresle
        doğrulanmış oturumlar geçerliliğini korumaz: hepsi düşer. Eski hata da düşer: ekranda
        yeni adresle yapılmamış bir denemenin sonucu kalmasın."""
        if url == meta.check_url:
            return
        meta.check_url = url
        await self._vault.destroy(self._vault_id(meta.setup_id))
        for account, status in list(meta.accounts.items()):
            if status.state in ("valid", "invalid"):
                meta.accounts[account] = AccountStatus(**self._counts(meta, account))
        await self._save(meta)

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

    async def session_origins(self, setup_id: str) -> set[str]:
        """Kurulumdaki oturumların bağlı olduğu origin'ler (değer içermez); tarama kapsamı için."""
        sessions = await self._vault.get(self._vault_id(setup_id))
        return {o for s in sessions.values() for o in s.origins}

    async def discard(self, setup_id: str) -> None:
        await self._vault.destroy(self._vault_id(setup_id))
        await self._redis.delete(self._key(setup_id))
