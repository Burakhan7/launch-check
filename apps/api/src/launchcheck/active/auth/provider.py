"""Seviye B: sağlayıcı girişi (mobil uygulamalar için). Uygulama Firebase Auth ya da Supabase Auth
ile e-posta + parola kullanıyorsa, kullanıcı test hesabının e-postasını ve parolasını verir; giriş
token'ını sağlayıcının resmi giriş API'siyle biz alırız. Web giriş sayfası olmayan uygulamalarda
tarayıcıyla giriş ve yardımcı kod çalışmaz; kullanıcının token kopyalaması da zordur.

Kapsam kilidine tek, dar istisna: yalnızca şu iki adrese, yalnızca bu giriş isteği:
- Firebase: `https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword`
- Supabase: `https://<proje>.supabase.co/auth/v1/token?grant_type=password`
Başka host'a, yönlendirmeye ya da kullanıcı verdiği bir adrese istek atılmaz. Adresleri biz kurarız;
kullanıcı yalnızca herkese açık yapılandırmayı (Firebase Web API anahtarı / Supabase proje adresi ve
anon anahtarı) verir.

Parola yalnızca bu istekte kullanılır: hiçbir yere yazılmaz, loglanmaz, hata metnine girmez. Dönen
token, tokenı yapıştırma yöntemindeki gibi doğrulanmış sunucuya bağlanır ve aynı kasada durur.
"""

import json
import re
from collections.abc import Awaitable, Callable
from typing import Literal
from urllib.parse import urlsplit

Provider = Literal["firebase", "supabase"]
# (status, gövde) döndüren SSRF korumalı, yönlendirme izlemeyen POST
Poster = Callable[[str, dict[str, str], bytes], Awaitable[tuple[int, str]]]

FIREBASE_SIGN_IN = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
FIREBASE_HOST = "identitytoolkit.googleapis.com"
SUPABASE_SUFFIX = ".supabase.co"
FIREBASE_KEY_RE = re.compile(r"^AIza[0-9A-Za-z_-]{35}$")
SUPABASE_URL_RE = re.compile(r"^https://([a-z0-9]{20})\.supabase\.co/?$")
SUPABASE_KEY_RE = re.compile(
    r"^(?:eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|sb_publishable_[A-Za-z0-9_-]{20,})$"
)

PROVIDER_CONFIG_INVALID = "provider_config_invalid"
PROVIDER_LOGIN_REJECTED = "provider_login_rejected"
PROVIDER_UNREACHABLE = "provider_unreachable"
# Projede e-posta + parola girişi kapalı (ör. sadece Google ile giriş): token yapıştırma önerilir
PROVIDER_PASSWORD_DISABLED = "provider_password_disabled"  # noqa: S105 (hata kodu, sır değil)
# Anahtar Google Cloud'da uygulamaya kısıtlı (Android/iOS uygulaması, web sitesi, IP): sunucudan
# gelen giriş reddedilir. Parola denenmemiştir, deneme hakkından düşmez.
PROVIDER_KEY_RESTRICTED = "provider_key_restricted"
PROVIDER_ATTEMPTS_EXCEEDED = "provider_attempts_exceeded"
# Google'ın kısıtlı anahtar için verdiği nedenler (error.details[].reason)
_RESTRICTED_REASONS = frozenset(
    {
        "API_KEY_ANDROID_APP_BLOCKED",
        "API_KEY_IOS_APP_BLOCKED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "API_KEY_IP_ADDRESS_BLOCKED",
        "API_KEY_SERVICE_BLOCKED",
    }
)


class ProviderError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def is_provider_host(host: str) -> bool:
    """Giriş isteğinin gidebileceği tek host'lar (kapsam istisnası)."""
    host = host.lower().rstrip(".")
    return host == FIREBASE_HOST or (
        host.endswith(SUPABASE_SUFFIX) and bool(re.fullmatch(r"[a-z0-9]{20}\.supabase\.co", host))
    )


def sign_in_request(
    provider: Provider,
    *,
    api_key: str | None,
    project_url: str | None,
    email: str,
    password: str,
) -> tuple[str, dict[str, str], bytes]:
    """Sağlayıcının giriş isteği (adres, başlıklar, gövde). Yapılandırma biçimi bozuksa hata."""
    email = email.strip()
    if not email or not password:
        raise ProviderError(PROVIDER_CONFIG_INVALID)
    if provider == "firebase":
        key = (api_key or "").strip()
        if not FIREBASE_KEY_RE.match(key):
            raise ProviderError(PROVIDER_CONFIG_INVALID)
        body = {"email": email, "password": password, "returnSecureToken": True}
        return (
            f"{FIREBASE_SIGN_IN}?key={key}",
            {"Content-Type": "application/json"},
            json.dumps(body).encode(),
        )
    match = SUPABASE_URL_RE.match((project_url or "").strip())
    key = (api_key or "").strip()
    if not match or not SUPABASE_KEY_RE.match(key):
        raise ProviderError(PROVIDER_CONFIG_INVALID)
    return (
        f"https://{match.group(1)}{SUPABASE_SUFFIX}/auth/v1/token?grant_type=password",
        {"Content-Type": "application/json", "apikey": key},
        json.dumps({"email": email, "password": password}).encode(),
    )


def _error_message(text: str) -> str:
    try:
        data = json.loads(text)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    if isinstance(error, dict):  # Firebase: {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}}
        return str(error.get("message") or "")
    parts = (data.get("error_code"), data.get("msg"), data.get("message"), error)
    return " ".join(str(p) for p in parts if p)


def _reasons(text: str) -> set[str]:
    """Google hata gövdesindeki `error.details[].reason` değerleri."""
    try:
        data = json.loads(text)
    except ValueError:
        return set()
    error = data.get("error") if isinstance(data, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    if not isinstance(details, list):
        return set()
    return {str(d.get("reason")) for d in details if isinstance(d, dict) and d.get("reason")}


def _token_from(provider: Provider, status: int, text: str) -> str:
    if status in (400, 401, 403):
        message = _error_message(text).upper().replace("_", " ")
        if _reasons(text) & _RESTRICTED_REASONS or (
            "ARE BLOCKED" in message and ("APPLICATION" in message or "REFERER" in message)
        ):
            raise ProviderError(PROVIDER_KEY_RESTRICTED)
        if "OPERATION NOT ALLOWED" in message or "PASSWORD LOGIN DISABLED" in message:
            raise ProviderError(PROVIDER_PASSWORD_DISABLED)
        if "API KEY" in message:
            raise ProviderError(PROVIDER_CONFIG_INVALID)
        raise ProviderError(PROVIDER_LOGIN_REJECTED)
    if not 200 <= status < 300:
        raise ProviderError(PROVIDER_UNREACHABLE)
    try:
        data = json.loads(text)
    except ValueError:
        raise ProviderError(PROVIDER_UNREACHABLE) from None
    field = "idToken" if provider == "firebase" else "access_token"
    token = data.get(field) if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise ProviderError(PROVIDER_UNREACHABLE)
    return token


async def provider_token(
    post: Poster,
    provider: Provider,
    *,
    api_key: str | None,
    project_url: str | None,
    email: str,
    password: str,
) -> str:
    """Test hesabıyla giriş yapar, oturum token'ını döndürür (değer hiçbir yere yazılmaz)."""
    url, headers, body = sign_in_request(
        provider, api_key=api_key, project_url=project_url, email=email, password=password
    )
    if not is_provider_host(urlsplit(url).hostname or ""):  # savunma: adresi biz kurduk
        raise ProviderError(PROVIDER_CONFIG_INVALID)
    try:
        status, text = await post(url, headers, body)
    except Exception:
        raise ProviderError(PROVIDER_UNREACHABLE) from None
    return _token_from(provider, status, text)
