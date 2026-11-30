"""E-posta + parola ile giriş (PHASE3-ASAMA2 §2 seçenek 3, §3): "en az güvenli" seçenek; her
durumda çalışır (httpOnly dahil).

Parola asla kalıcı değildir:
- API, giriş bilgisini (adres, e-posta, parola, tarayıcı kapsamı) kasaya `LOGIN_SECRET_TTL_S`
  ömürlü, şifreli bir girdi olarak yazar ve işi kuyruğa atar. DB'ye, loga, kuyruk argümanlarına
  (arq Redis'te açık saklar) parola GİRMEZ: iş yalnızca kurulum kimliği + hesabı taşır.
- İş girdiyi okur okumaz SİLER; parola yalnızca o işin belleğinde, tek bir giriş denemesi
  süresince yaşar. Sonrasında yalnızca doğrulanmış oturum (token/çerez) kurulum kasasına girer.
- Başlıksız tarayıcı yalnızca kapsamdaki host'lara gidebilir (doğrulanmış site + sahipliği
  kanıtlı backend'ler + kanıtlı Firebase'in kimlik uçları); egress proxy'nin `host_filter`'ı.
- Kötüye kullanım sınırı: hesap başına en fazla `LC_PHASE3_PASSWORD_MAX_ATTEMPTS` deneme (araç
  parola tahmini için kullanılamasın).

Tarayıcıya özgü kısım `browser_login.py`'de (yalnızca worker-deep imajında Playwright var); bu
modül ondan bağımsızdır ve sahte sürücüyle test edilir.
"""

import contextlib
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

from launchcheck.active.auth.setup import (
    Getter,
    SetupError,
    SetupStore,
    parse_credentials,
)
from launchcheck.active.auth.vault import Account, Credential, VaultError

logger = logging.getLogger(__name__)

LOGIN_SECRET_TTL_S = 300
MIN_TOKEN_CHARS = 20  # bookmarklet ile aynı alt sınır
# Hata kodları (i18n phase3_session_errors)
PASSWORD_LOGIN_FAILED = "password_login_failed"  # noqa: S105 (hata kodu, sır değil)
LOGIN_FORM_NOT_FOUND = "login_form_not_found"
PASSWORD_LOGIN_EXPIRED = "password_login_expired"  # noqa: S105
PASSWORD_LOGIN_TIMEOUT = "password_login_timeout"  # noqa: S105
PASSWORD_ATTEMPTS_EXCEEDED = "password_attempts_exceeded"  # noqa: S105
# Firebase Auth JS SDK'sının giriş uçları: yalnızca sahipliği kanıtlı Firebase projesi varsa
FIREBASE_AUTH_HOSTS = ("identitytoolkit.googleapis.com", "securetoken.googleapis.com")


def login_secret_id(setup_id: str, account: str) -> str:
    return f"login-{setup_id}-{account}"


@dataclass
class LoginSecret:
    login_url: str
    email: str = field(repr=False)
    password: str = field(repr=False)
    # Tarayıcının gidebileceği host'lar (kapsam kilidi); 443 dışı port yok
    hosts: list[str] = field(default_factory=list)


@dataclass
class LoginArtifacts:
    """Girişten sonra toplananlar: JS'in okuyabildiği token adayları + tarayıcının çerezleri
    (httpOnly dahil). `error`: form bulunamadı vb."""

    tokens: list[str] = field(default_factory=list, repr=False)
    cookies: list[dict[str, Any]] = field(default_factory=list, repr=False)
    error: str | None = None


class LoginDriver(Protocol):
    async def login(self, secret: LoginSecret) -> LoginArtifacts: ...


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
        str(data["login_url"]), str(data["email"]), str(data["password"]), list(data["hosts"])
    )


def _cookie_matches(cookie: dict[str, Any], host: str) -> bool:
    domain = str(cookie.get("domain") or "").lstrip(".").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def candidates_from(artifacts: LoginArtifacts, origin: str) -> list[tuple[Credential, ...]]:
    """Token adayları (`Bearer`) + doğrulama origin'inin çerezleri (tek set)."""
    out: list[tuple[Credential, ...]] = []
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


async def run_password_login(
    store: SetupStore, driver: LoginDriver, get: Getter, setup_id: str, account: Account
) -> str | None:
    """Worker işi. Dönüş: hesabın son durumu (log için; değer içermez)."""
    meta = await store.load(setup_id)
    secret = await take_login_secret(store, setup_id, account)
    if meta is None:
        return None
    if secret is None:
        await store.mark_invalid(meta, account, "password", PASSWORD_LOGIN_EXPIRED)
        return "invalid"
    try:
        artifacts = await driver.login(secret)
    except Exception as exc:
        logger.warning("Faz 3 parolayla giriş başarısız (%s)", type(exc).__name__)
        artifacts = LoginArtifacts(error=PASSWORD_LOGIN_FAILED)
    finally:
        secret.password = ""
        del secret
    if artifacts.error:
        await store.mark_invalid(meta, account, "password", artifacts.error)
        return "invalid"
    status = await store.submit(
        meta,
        account,
        "password",
        candidates_from(artifacts, meta.origin),
        get,
        empty_error=PASSWORD_LOGIN_FAILED,
    )
    return status.state
