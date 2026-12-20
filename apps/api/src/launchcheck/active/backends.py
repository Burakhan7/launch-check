"""Vendor backend sahiplik kanıtı (Aşama 1, düzeltme 1).

İstek, doğrulanmış site origin'ine VEYA sahipliği ayrıca kanıtlanmış bir backend'e gidebilir. Okuma
dahil her vendor testi bu kanıtı ister: "sitenin kodunda geçiyor" yetmez (saldırgan kendi
doğruladığı siteye kurbanın Supabase adresini ve herkese açık anon key'ini koyabilir).

**Supabase:** Kullanıcı tek bir SQL ile token'ı döndüren bir fonksiyon oluşturur. Biz fonksiyonu GET
ile çağırırız (PostgREST GET'i salt okunur transaction'da çalıştırır). Fonksiyon oluşturmak DDL /
servis rolü yetkisi ister; anon key'li saldırgan RLS açık olsa bile yapamaz. Kanıt kurulumda bir kez
alınır ve her tarama başında yeniden kontrol edilir (anahtar bellekte, keşiften).
"""

import json
import re
import secrets
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from launchcheck.active.errors import ScanAborted
from launchcheck.db.models import BackendVerification, OwnershipStatus, utcnow

TOKEN_PREFIX = "lc_backend_"  # noqa: S105 (sır değil: kullanıcının projesine koyduğu değer)
SUPABASE_REF_RE = re.compile(r"^[a-z0-9]{20}$")
FIREBASE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{3,38}[a-z0-9]$")
KINDS = ("supabase", "firebase")

# Hata kodları (API ve tarama başı)
PROOF_MISSING = "backend_proof_missing"
TOKEN_MISMATCH = "backend_token_mismatch"  # noqa: S105 (hata kodu)
UNREACHABLE = "backend_unreachable"
KEY_REQUIRED = "anon_key_required"

Getter = Callable[[str, dict[str, str]], Awaitable[tuple[int, str]]]


class BackendError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def backend_origin(kind: str, ref: str) -> str:
    if kind == "supabase":
        if not SUPABASE_REF_RE.match(ref):
            raise BackendError("invalid_backend_ref")
        return f"https://{ref}.supabase.co"
    if kind == "firebase":
        if not FIREBASE_ID_RE.match(ref):
            raise BackendError("invalid_backend_ref")
        return f"https://{ref}.web.app"  # kanıt kanalı: Firebase Hosting (A1.7)
    raise BackendError("invalid_backend_kind")


def new_backend_verification(
    ownership_id: Any, kind: str, ref: str, ttl_h: int
) -> BackendVerification:
    now = utcnow()
    return BackendVerification(
        ownership_id=ownership_id,
        kind=kind,
        ref=ref,
        origin=backend_origin(kind, ref),
        token=TOKEN_PREFIX + secrets.token_urlsafe(24),
        status=OwnershipStatus.PENDING,
        created_at=now,
        expires_at=now + timedelta(hours=ttl_h),
    )


def supabase_sql(token: str, function: str) -> str:
    """Kullanıcının Supabase SQL Editor'de bir kez çalıştıracağı komut. Token yalnızca
    [A-Za-z0-9_-] içerir (SQL literali güvenli). Fonksiyon veri okumaz, sadece token döndürür."""
    return (
        f"create or replace function public.{function}() returns text\n"
        f"language sql stable security invoker\n"
        f"as $$ select '{token}'::text $$;\n"
        f"grant execute on function public.{function}() to anon;"
    )


def supabase_headers(key: str) -> dict[str, str]:
    """Anon/publishable anahtar başlıkları. Değer yalnızca bellekte; kanıtta maskelenir."""
    headers = {"apikey": key}
    if key.startswith("eyJ"):  # eski JWT anon key: Authorization da gerekir
        headers["Authorization"] = f"Bearer {key}"
    return headers


def supabase_proof_url(origin: str, function: str) -> str:
    return f"{origin}/rest/v1/rpc/{function}"


async def check_supabase(
    get: Getter, origin: str, key: str | None, function: str, token: str
) -> str | None:
    """None: kanıt doğru. Aksi hâlde hata kodu."""
    if not key:
        return KEY_REQUIRED
    try:
        status, body = await get(supabase_proof_url(origin, function), supabase_headers(key))
    except ScanAborted:
        raise  # iptal/bütçe: kanıt hatası değil, tarama durmalı
    except Exception:  # bağlantı/zaman aşımı/SSRF engeli: kanıt alınamadı
        return UNREACHABLE
    if status in (404, 400) or status >= 500:
        return PROOF_MISSING if status in (404, 400) else UNREACHABLE
    if status != 200:
        return PROOF_MISSING
    try:
        value = json.loads(body)
    except ValueError:
        return TOKEN_MISMATCH
    return None if value == token else TOKEN_MISMATCH


def guarded_getter(guard: Any, timeout_s: float) -> Getter:
    """API sürecinden kanıt okumak için: Faz 1'in SSRF korumalı taşıması, yönlendirme takip edilmez.
    Yanıtın en fazla 4 KB'ı okunur."""
    import httpx

    from launchcheck.security.ssrf import GuardedTransport

    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        async with httpx.AsyncClient(
            transport=GuardedTransport(guard), timeout=timeout_s, follow_redirects=False
        ) as client:
            response = await client.get(url, headers=headers)
            return response.status_code, response.text[:4096]

    return get


def guarded_poster(guard: Any, timeout_s: float) -> Callable[..., Awaitable[tuple[int, str]]]:
    """Seviye B sağlayıcı girişi (active.auth.provider) için: SSRF korumalı, yönlendirmesiz POST.
    Yalnızca Firebase Auth / Supabase Auth giriş host'larına gider (kapsam istisnası); başka host
    istenirse istek hiç atılmaz. Yanıtın en fazla 64 KB'ı okunur."""
    import httpx

    from launchcheck.active.auth.provider import is_provider_host
    from launchcheck.security.ssrf import GuardedTransport

    async def post(url: str, headers: dict[str, str], body: bytes) -> tuple[int, str]:
        if not is_provider_host(urlsplit(url).hostname or ""):
            raise ValueError("provider_host_not_allowed")
        async with httpx.AsyncClient(
            transport=GuardedTransport(guard), timeout=timeout_s, follow_redirects=False
        ) as client:
            response = await client.post(url, headers=headers, content=body)
            return response.status_code, response.text[:65536]

    return post


# --- Firebase (A1.7): kanıt kanalı Firebase Hosting (veri katmanından BAĞIMSIZ, düzeltme 1)

# RTDB bölgeleri (firebasedatabase.app); us-central1 firebaseio.com'dadır
RTDB_REGIONS = ("europe-west1", "asia-southeast1")
IDENTITY_TOOLKIT = (
    "https://www.googleapis.com",
    "/identitytoolkit/v3/relyingparty/getProjectConfig/",
)


def firebase_proof_urls(ref: str, path: str) -> list[str]:
    """Kanıt dosyası yalnızca projenin Hosting alan adlarında aranır (<id>.web.app,
    <id>.firebaseapp.com; yalnızca proje sahibi deploy edebilir). RTDB/Firestore'a token
    yazdırılmaz: açık DB'ye saldırgan da yazabilir, kanıt dairesel olurdu."""
    return [f"https://{ref}.web.app{path}", f"https://{ref}.firebaseapp.com{path}"]


def backend_scope(kind: str, ref: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Bir backend'in kapsama giren (origin'ler, (origin, yol öneki)) girdileri. Firebase'de
    yalnızca adı proje kimliğine bağlı kaynaklar girer: başka projenin RTDB'si/bucket'ı dışarıda."""
    origin = backend_origin(kind, ref)
    if kind == "supabase":
        return [origin], []
    origins = [
        f"https://{ref}.web.app",
        f"https://{ref}.firebaseapp.com",
        f"https://{ref}-default-rtdb.firebaseio.com",
        f"https://{ref}.firebaseio.com",
        *(f"https://{ref}-default-rtdb.{region}.firebasedatabase.app" for region in RTDB_REGIONS),
    ]
    paths = [
        ("https://firestore.googleapis.com", f"/v1/projects/{ref}/"),
        ("https://firebasestorage.googleapis.com", f"/v0/b/{ref}.appspot.com/"),
        ("https://firebasestorage.googleapis.com", f"/v0/b/{ref}.firebasestorage.app/"),
        IDENTITY_TOOLKIT,
    ]
    return origins, paths


async def check_firebase(get: Getter, ref: str, path: str, token: str) -> str | None:
    """None: Hosting'deki dosya tam olarak token'ı içeriyor. SPA yönlendirmesi (her yola index.html)
    token içermediği için kanıt sayılmaz."""
    last = PROOF_MISSING
    for url in firebase_proof_urls(ref, path):
        try:
            status, body = await get(url, {})
        except ScanAborted:
            raise
        except Exception:
            last = UNREACHABLE
            continue
        if status == 200 and body.strip() == token:
            return None
        if status == 200:
            last = TOKEN_MISMATCH
    return last
