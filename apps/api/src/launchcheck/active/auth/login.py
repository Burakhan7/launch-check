"""E-posta + parola ile giriş (PHASE3-ASAMA2 §2 seçenek 3, §3). Varsayılan yöntem: kullanıcı
yalnızca giriş sayfasını, e-postayı ve parolayı verir; gerisini biz yaparız (karar 2026-12-03).

Parola asla kalıcı değildir:
- API, giriş bilgisini (adres, e-posta, parola, kapsam) kasaya `LOGIN_SECRET_TTL_S` ömürlü,
  şifreli bir girdi olarak yazar ve işi kuyruğa atar. DB'ye, loga, kuyruk argümanlarına (arq
  Redis'te açık saklar) parola GİRMEZ: iş yalnızca kurulum kimliği + hesabı taşır.
- İş girdiyi okur okumaz SİLER; parola yalnızca o işin belleğinde, tek bir giriş denemesi
  süresince yaşar. Sonrasında yalnızca doğrulanmış oturum (token/çerez) kurulum kasasına girer.
- Doğrulama kodu (e-posta/SMS ile gelen, iki adımlı giriş) de aynı biçimde: kullanıcı yazar, API
  kasaya kısa ömürlü yazar, iş okur ve siler. Tarayıcı bu sırada açık bekler.

Kapsam (tarayıcı): sayfa her herkese açık adresten GET ile kaynak yükleyebilir (normal bir
ziyaretçi gibi; CDN, yazı tipi). Veri gönderen istekler (POST vb.) yalnızca kapsamdaki host'lara
gider: doğrulanmış alan adı ve alt alan adları (DNS sahibi alt alan adlarının da sahibidir) +
sahipliği kanıtlı backend'ler + kanıtlı Firebase'in kimlik uçları. Kapsam dışına giden bir giriş
isteği engellenir ve kullanıcıya hangi backend'i doğrulaması gerektiği söylenir.

Oturumu ve doğrulama adresini kullanıcıya sormayız: girişten sonra sayfanın kendi attığı,
oturum taşıyan GET isteklerini (ör. `/api/me`, giriş sonrası açılan panel) kaydederiz. Oturum bu
isteklerin taşıdığı başlık/çerezlerdir; doğrulama adresi de bu isteklerden, oturumsuz istekte
kapalı (401/403/yönlendirme) olan ilkidir.

Kötüye kullanım sınırı: hesap başına en fazla `LC_PHASE3_PASSWORD_MAX_ATTEMPTS` deneme (araç parola
tahmini için kullanılamasın). Doğrulama kodu deneme sayılmaz.

Tarayıcıya özgü kısım `browser_login.py`'de (yalnızca worker-deep imajında Playwright var); bu
modül ondan bağımsızdır ve sahte sürücüyle test edilir.
"""

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

from launchcheck.active.auth.setup import (
    Getter,
    SetupError,
    SetupStore,
    parse_credentials,
    same_site,
    validate_first,
)
from launchcheck.active.auth.vault import Account, AuthSession, Credential, VaultError, origin_of

logger = logging.getLogger(__name__)

LOGIN_SECRET_TTL_S = 300
MIN_TOKEN_CHARS = 20  # bookmarklet ile aynı alt sınır
CODE_POLL_S = 1.0
MAX_CAPTURED = 80
# Hata kodları (i18n phase3_session_errors)
PASSWORD_LOGIN_FAILED = "password_login_failed"  # noqa: S105 (hata kodu, sır değil)
LOGIN_FORM_NOT_FOUND = "login_form_not_found"
PASSWORD_LOGIN_EXPIRED = "password_login_expired"  # noqa: S105
PASSWORD_LOGIN_TIMEOUT = "password_login_timeout"  # noqa: S105
PASSWORD_ATTEMPTS_EXCEEDED = "password_attempts_exceeded"  # noqa: S105
PASSWORD_LOGIN_REJECTED = "password_login_rejected"  # noqa: S105 (form yerinde kaldı)
LOGIN_CAPTCHA = "login_captcha"
LOGIN_CODE_TIMEOUT = "login_code_timeout"
LOGIN_HOST_NOT_VERIFIED = "login_host_not_verified"  # giriş isteği kapsam dışı host'a gitti
LOGIN_NO_CHECK_URL = "login_no_check_url"  # giriş oldu ama oturumu kanıtlayan istek yok
# Firebase Auth JS SDK'sının giriş uçları: yalnızca sahipliği kanıtlı Firebase projesi varsa
FIREBASE_AUTH_HOSTS = ("identitytoolkit.googleapis.com", "securetoken.googleapis.com")
# Oturum taşıyan özel başlıklar (Authorization ve Cookie dışında); ör. Supabase `apikey`
AUTH_HEADER_RE = re.compile(r"(token|auth|session|api-?key|csrf|xsrf)", re.IGNORECASE)
CODE_RE = re.compile(r"^[A-Za-z0-9-]{3,12}$")


def login_secret_id(setup_id: str, account: str) -> str:
    return f"login-{setup_id}-{account}"


def login_code_id(setup_id: str, account: str) -> str:
    return f"login-code-{setup_id}-{account}"


@dataclass
class LoginSecret:
    login_url: str
    email: str = field(repr=False)
    password: str = field(repr=False)
    # Veri gönderilebilen host'lar (kapsam kilidi); 443 dışı port yok
    hosts: list[str] = field(default_factory=list)
    # Doğrulanmış kayıtlı alan adı: kendisi ve alt alan adları da kapsamda
    registrable: str = ""

    def in_scope(self, host: str) -> bool:
        return host_in_scope(host, self.hosts, self.registrable)


def host_in_scope(host: str, hosts: list[str], registrable: str) -> bool:
    host = host.lower().rstrip(".")
    # Girdiler port taşıyabilir (testteki yerel sunucu `site.test:8765`); port proxy'de denetlenir
    names = {h.lower().rsplit(":", 1)[0] if h.count(":") == 1 else h.lower() for h in hosts}
    return host in names or same_site(host, registrable)


@dataclass
class CapturedRequest:
    """Girişten sonra sayfanın attığı bir istek. `headers` yalnızca oturum taşıyan başlıklar."""

    method: str
    url: str
    status: int
    json: bool = False
    document: bool = False
    headers: dict[str, str] = field(default_factory=dict, repr=False)

    @property
    def has_credentials(self) -> bool:
        return bool(self.headers)


@dataclass
class LoginArtifacts:
    """Girişten sonra toplananlar: JS'in okuyabildiği token adayları, tarayıcının çerezleri
    (httpOnly dahil) ve sayfanın oturumla attığı istekler. `error`: form bulunamadı vb.
    `blocked_hosts`: veri göndermek isteyip kapsam dışı olduğu için engellenen host'lar."""

    tokens: list[str] = field(default_factory=list, repr=False)
    cookies: list[dict[str, Any]] = field(default_factory=list, repr=False)
    requests: list[CapturedRequest] = field(default_factory=list, repr=False)
    blocked_hosts: list[str] = field(default_factory=list)
    error: str | None = None


# Doğrulama kodu bekleyen: kodu döndürür ya da süre dolunca None
CodeWaiter = Callable[[], Awaitable[str | None]]


class LoginDriver(Protocol):
    async def login(self, secret: LoginSecret, wait_code: CodeWaiter) -> LoginArtifacts: ...


def login_hosts(origins: list[str], firebase_verified: bool) -> list[str]:
    hosts = {urlsplit(o).hostname or "" for o in origins}
    if firebase_verified:
        hosts |= set(FIREBASE_AUTH_HOSTS)
    return sorted(h for h in hosts if h)


async def store_login_secret(
    store: SetupStore, setup_id: str, account: str, secret: LoginSecret
) -> None:
    await store.vault.put_json(
        login_secret_id(setup_id, account),
        {
            "login_url": secret.login_url,
            "email": secret.email,
            "password": secret.password,
            "hosts": secret.hosts,
            "registrable": secret.registrable,
        },
        ttl_s=LOGIN_SECRET_TTL_S,
    )


async def take_login_secret(store: SetupStore, setup_id: str, account: str) -> LoginSecret | None:
    """Okur ve HEMEN siler (tek kullanımlık). Okunamazsa da siler."""
    entry = login_secret_id(setup_id, account)
    try:
        data = await store.vault.get_json(entry)
    except VaultError:
        data = None
    finally:
        await store.vault.destroy(entry)
    if not isinstance(data, dict):
        return None
    return LoginSecret(
        str(data["login_url"]),
        str(data["email"]),
        str(data["password"]),
        list(data["hosts"]),
        str(data.get("registrable") or ""),
    )


def valid_code(code: str) -> bool:
    return bool(CODE_RE.match(code.strip()))


async def store_login_code(
    store: SetupStore, setup_id: str, account: str, code: str, ttl_s: int
) -> None:
    entry = login_code_id(setup_id, account)
    await store.vault.put_json(entry, {"code": code.strip()}, ttl_s=ttl_s)


async def take_login_code(store: SetupStore, setup_id: str, account: str) -> str | None:
    entry = login_code_id(setup_id, account)
    try:
        data = await store.vault.get_json(entry)
    except VaultError:
        return None
    if not isinstance(data, dict) or not data.get("code"):
        return None
    await store.vault.destroy(entry)
    return str(data["code"])


def _cookie_matches(cookie: dict[str, Any], host: str) -> bool:
    domain = str(cookie.get("domain") or "").lstrip(".").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def _request_credentials(request: CapturedRequest) -> tuple[Credential, ...]:
    origin = origin_of(request.url)
    authorization = None
    cookie = None
    extra: dict[str, str] = {}
    for name, value in request.headers.items():
        lowered = name.lower()
        if lowered == "authorization":
            authorization = value
        elif lowered == "cookie":
            cookie = value
        elif AUTH_HEADER_RE.search(lowered):
            extra[name] = value
    with contextlib.suppress(SetupError):
        return parse_credentials(origin, authorization, cookie, extra or None)
    # Tek bir bozuk parça (ör. alışılmadık çerez adı) tüm isteği düşürmesin: parça parça dene
    out: list[Credential] = []
    for auth, line, headers in ((authorization, None, None), (None, cookie, None)):
        if auth or line:
            with contextlib.suppress(SetupError):
                out += parse_credentials(origin, auth, line, headers)
    return tuple(out)


def session_from_requests(
    artifacts: LoginArtifacts, in_scope: Callable[[str], bool]
) -> tuple[Credential, ...]:
    """Sayfanın oturumla attığı kapsam içi isteklerin başlık/çerezleri, origin'e bağlı ve tekil.
    Aynı parça birden çok istekte varsa en son görülen değer kalır (yenilenmiş token)."""
    merged: dict[tuple[str, str, str], Credential] = {}
    for request in artifacts.requests:
        if not request.has_credentials or not in_scope(urlsplit(request.url).hostname or ""):
            continue
        for cred in _request_credentials(request):
            merged[(cred.kind, cred.name.lower(), cred.origin)] = cred
    return tuple(merged.values())


def candidates_from(
    artifacts: LoginArtifacts,
    origin: str,
    in_scope: Callable[[str], bool] | None = None,
) -> list[tuple[Credential, ...]]:
    """Oturum adayları, en güçlüden: sayfanın kendi isteklerindeki başlık/çerezler (tek set),
    JS'in okuyabildiği token'lar (`Bearer`), doğrulama origin'inin çerezleri."""
    out: list[tuple[Credential, ...]] = []
    if in_scope is not None:
        observed = session_from_requests(artifacts, in_scope)
        if observed:
            out.append(observed)
    for token in artifacts.tokens:
        if len(token) < MIN_TOKEN_CHARS:
            continue
        try:
            out.append(parse_credentials(origin, token, None, None))
        except SetupError:
            continue
    host = (urlsplit(origin).hostname or "").lower()
    jar = [c for c in artifacts.cookies if _cookie_matches(c, host)]
    if jar:
        line = "; ".join(f"{c['name']}={c['value']}" for c in jar if c.get("name"))
        with contextlib.suppress(SetupError):
            out.append(parse_credentials(origin, None, line, None))
    return out


def check_url_candidates(
    artifacts: LoginArtifacts,
    in_scope: Callable[[str], bool],
    identity_words: list[str],
    unsafe_words: list[str],
    limit: int,
) -> list[str]:
    """Oturumu kanıtlayabilecek adresler: sayfanın oturumla attığı, başarılı, kapsam içi GET'ler.
    Önce kullanıcı/hesap bilgisi döndüren JSON uçları, sonra diğer JSON'lar, sonra sayfalar.
    Çıkış/silme gibi yollar hiç denenmez (GET'le bile oturumu kapatabilir)."""
    scored: dict[str, int] = {}
    for order, request in enumerate(artifacts.requests):
        parts = urlsplit(request.url)
        path = parts.path.lower()
        if (
            request.method != "GET"
            or not 200 <= request.status < 300
            or not request.has_credentials
            or parts.scheme != "https"
            or not in_scope(parts.hostname or "")
            or not (request.json or request.document)
            or any(w in path for w in unsafe_words)
        ):
            continue
        url = request.url.split("#", 1)[0]
        identity = any(w in path for w in identity_words)
        score = (4 if request.json else 0) + (2 if identity else 0) - order / 1000
        scored[url] = max(score, scored.get(url, score))
    return sorted(scored, key=lambda u: -scored[u])[:limit]


@dataclass
class LoginPolicy:
    """Ayarlardan gelen sınırlar (config.py)."""

    code_wait_s: float
    identity_words: list[str]
    unsafe_words: list[str]
    max_candidates: int


def _code_waiter(store: SetupStore, setup_id: str, account: Account, wait_s: float) -> CodeWaiter:
    async def wait() -> str | None:
        meta = await store.load(setup_id)
        if meta is None:
            return None
        await store.mark_code_required(meta, account, time.time())
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            code = await take_login_code(store, setup_id, account)
            if code:
                fresh = await store.load(setup_id)
                if fresh is not None:
                    await store.mark_working(fresh, account, time.time(), count=False)
                return code
            await asyncio.sleep(CODE_POLL_S)
        return None

    return wait


async def run_password_login(
    store: SetupStore,
    driver: LoginDriver,
    get: Getter,
    setup_id: str,
    account: Account,
    policy: LoginPolicy,
) -> str | None:
    """Worker işi. Dönüş: hesabın son durumu (log için; değer içermez)."""
    meta = await store.load(setup_id)
    secret = await take_login_secret(store, setup_id, account)
    if meta is None:
        return None
    if secret is None:
        await store.mark_invalid(meta, account, "password", PASSWORD_LOGIN_EXPIRED)
        return "invalid"
    in_scope = secret.in_scope
    try:
        artifacts = await driver.login(
            secret, _code_waiter(store, setup_id, account, policy.code_wait_s)
        )
    except Exception as exc:
        logger.warning("Faz 3 parolayla giriş başarısız (%s)", type(exc).__name__)
        artifacts = LoginArtifacts(error=PASSWORD_LOGIN_FAILED)
    finally:
        secret.password = ""
    site_origin = origin_of(secret.login_url)
    del secret
    # Kod beklerken diğer hesabın durumu değişmiş olabilir: güncel metayla devam
    meta = await store.load(setup_id) or meta
    if artifacts.error:
        detail = ", ".join(artifacts.blocked_hosts[:3]) or None
        await store.mark_invalid(meta, account, "password", artifacts.error, detail=detail)
        return "invalid"
    candidates = candidates_from(artifacts, meta.origin or site_origin, in_scope)
    if meta.check_url:
        urls = [meta.check_url]
    else:
        urls = check_url_candidates(
            artifacts, in_scope, policy.identity_words, policy.unsafe_words, policy.max_candidates
        )
    if not candidates or not urls:
        error = PASSWORD_LOGIN_FAILED if not candidates else LOGIN_NO_CHECK_URL
        await store.mark_invalid(meta, account, "password", error)
        return "invalid"
    sessions = [AuthSession(account, creds) for creds in candidates]
    error: str | None = None
    for url in urls:
        valid, error = await validate_first(get, url, sessions)
        if valid is not None:
            await store.accept(meta, account, "password", valid, url)
            return "valid"
    if not meta.check_url:
        error = LOGIN_NO_CHECK_URL
    await store.mark_invalid(meta, account, "password", error or PASSWORD_LOGIN_FAILED)
    return "invalid"
