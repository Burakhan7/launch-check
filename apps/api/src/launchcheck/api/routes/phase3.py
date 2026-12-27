"""Faz 3 uçları (docs/PHASE3-ASAMA0.md §10). `LC_PHASE3_ENABLED=false` iken hepsi 404.

Ön koşullar sırasıyla: onay (`consent_required`), doğrulanmış sahiplik (`ownership_required`),
sahiplik süresi (`ownership_expired`), seviye (Aşama 0'da yalnızca "A"). Onay kaydı değiştirilemez
ve taramadan ÖNCE yazılır; kayıt yazılamazsa tarama açılmaz.
"""

import contextlib
import logging
import time
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from launchcheck.active.auth.helper import MAX_HELPER_TOKEN_CHARS, bookmarklet, helper_page_url
from launchcheck.active.auth.login import (
    PASSWORD_ATTEMPTS_EXCEEDED,
    PASSWORD_LOGIN_TIMEOUT,
    LoginSecret,
    login_hosts,
    login_secret_id,
    store_login_code,
    store_login_secret,
    valid_code,
)
from launchcheck.active.auth.provider import (
    PROVIDER_ATTEMPTS_EXCEEDED,
    PROVIDER_LOGIN_REJECTED,
    Poster,
    ProviderError,
    provider_token,
)
from launchcheck.active.auth.report import b_summary
from launchcheck.active.auth.setup import (
    CHECK_URL_REQUIRED,
    HELPER_WRONG_SITE,
    SetupError,
    SetupMeta,
    SetupStore,
    check_url_in_scope,
    parse_credentials,
    same_site_origin,
)
from launchcheck.active.auth.vault import AuthSession, VaultError, make_vault
from launchcheck.active.backends import (
    BackendError,
    Getter,
    backend_scope,
    check_firebase,
    check_supabase,
    firebase_proof_urls,
    new_backend_verification,
    supabase_sql,
)
from launchcheck.active.consent import (
    LEVEL_A,
    LEVEL_AB,
    ConsentUnavailableError,
    consent_text,
    new_consent_record,
)
from launchcheck.active.context import SessionState
from launchcheck.active.engine.killswitch import request_abort
from launchcheck.active.linked_apk import linked_apk_backends
from launchcheck.active.ownership.challenge import (
    ChallengeError,
    aware,
    dns_available,
    dns_record,
    http_file,
    meta_tag,
    network_hash,
    new_verification,
    normalized_origin,
)
from launchcheck.active.ownership.http_proof import ProofGet
from launchcheck.active.ownership.verify import (
    is_ownership_valid,
    ownership_expires_at,
    renew,
    verify,
)
from launchcheck.api.deps import client_ip, enforce_rate_limit, get_url_guard
from launchcheck.api.errors import ApiError
from launchcheck.api.partner import find_partner, join_report_surface
from launchcheck.api.queue import (
    ACTIVE_QUEUE,
    DEEP_QUEUE,
    RUN_ACTIVE_SCAN_JOB,
    RUN_PHASE3_LOGIN_JOB,
    JobQueue,
    get_queue,
)
from launchcheck.api.schemas import (
    AbortResult,
    ActiveScanOut,
    ActiveScanRequest,
    BackendCheckRequest,
    BackendCheckResult,
    BackendInstructions,
    BackendStarted,
    BackendStartRequest,
    ConsentTextOut,
    DnsRecordOut,
    EventOut,
    EventsResponse,
    HelperSubmit,
    HttpFileOut,
    MetaTagOut,
    PasswordLoginRequest,
    ProviderLoginRequest,
    RetryBRequest,
    SessionCheckUrlRequest,
    SessionCodeRequest,
    SessionSetupOut,
    SessionSetupStart,
    SessionTokenRequest,
    VerifyCheckRequest,
    VerifyCheckResult,
    VerifyStarted,
    VerifyStartRequest,
    WriteOptionOut,
)
from launchcheck.checks.base import TargetType
from launchcheck.config import get_settings
from launchcheck.db.models import (
    ActiveAudit,
    BackendVerification,
    FindingRow,
    MutationLog,
    OwnershipStatus,
    OwnershipVerification,
    Scan,
    ScanEvent,
    ScanStatus,
    utcnow,
)
from launchcheck.db.session import get_session
from launchcheck.deep.external.dns import DnsClient
from launchcheck.i18n import event_text, finding_text, load_catalog, normalize_lang
from launchcheck.security.ssrf import UrlGuard

logger = logging.getLogger(__name__)
DAY_S = 86400
HOUR_S = 3600


def require_enabled() -> None:
    if not get_settings().phase3_enabled:
        raise ApiError("not_found", 404)


router = APIRouter(prefix="/phase3", tags=["phase3"], dependencies=[Depends(require_enabled)])
SessionDep = Annotated[AsyncSession, Depends(get_session)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
GuardDep = Annotated[UrlGuard, Depends(get_url_guard)]


def get_dns(request: Request) -> DnsClient:
    dns: DnsClient = request.app.state.phase3_dns
    return dns


DnsDep = Annotated[DnsClient, Depends(get_dns)]


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ApiError("not_found", 404) from exc


# --- sahiplik


@router.post("/verify/start", status_code=201, response_model=VerifyStarted)
async def verify_start(
    body: VerifyStartRequest, request: Request, session: SessionDep, guard: GuardDep
) -> VerifyStarted:
    settings = get_settings()
    try:
        origin, registrable = await normalized_origin(body.origin, guard)
    except ChallengeError as exc:
        status = 403 if exc.code == "origin_blocked" else 400
        raise ApiError(exc.code, status) from exc
    await enforce_rate_limit(
        request, "p3verify", settings.rate_limit_phase3_verify_per_day, DAY_S, "rate_limited"
    )
    network = network_hash(client_ip(request), settings.phase3_consent_ip_salt)
    verification = await _reusable(
        session, body.previous_verification_id, origin, network, settings.report_retention_days
    )
    if verification is None:
        verification = new_verification(origin, registrable, settings.phase3_verify_ttl_h)
        session.add(verification)
    elif not is_ownership_valid(verification, settings.phase3_ownership_ttl_h):
        renew(verification, settings.phase3_verify_ttl_h)
    if network is not None:
        # Son girilen ağ: o ağdaki başka bir tarayıcı da bu kaydı bulur
        verification.network_hash = network
    await session.commit()
    record = dns_record(verification)
    verified = verification.status == OwnershipStatus.VERIFIED
    with_dns = dns_available(origin)
    file, meta = http_file(verification), meta_tag(verification)
    return VerifyStarted(
        verification_id=verification.id,
        origin=origin,
        dns_record=(
            DnsRecordOut(host=record.host, type=record.type, value=record.value)
            if with_dns
            else None
        ),
        dns_available=with_dns,
        http_file=HttpFileOut(url=file.url, path=file.path, content=file.content),
        meta_tag=MetaTagOut(name=meta.name, content=meta.content, html=meta.html),
        expires_at=verification.expires_at,
        status=verification.status,
        method=verification.method if verified else None,
        ownership_expires_at=ownership_expires_at(verification, settings.phase3_ownership_ttl_h),
    )


async def _reusable(
    session: AsyncSession,
    previous: uuid.UUID | None,
    origin: str,
    network: str | None,
    retention_days: int,
) -> OwnershipVerification | None:
    """Aynı adres için önceki doğrulama: önce bu tarayıcıda saklanan kimlik, yoksa aynı ağdan
    (başka tarayıcı/cihaz) son bir haftada başlatılmış kayıt (doğrulanmışı önce). Başka adresin ya
    da başka ağın kaydı verilmez: sitede duran herkese açık token tek başına sahiplik kanıtlamaz."""
    if previous is not None:
        verification = await session.get(OwnershipVerification, previous)
        if verification is not None and verification.origin == origin:
            return verification
    if network is None:
        return None
    since = utcnow() - timedelta(days=retention_days)
    verified_first = case((OwnershipVerification.status == OwnershipStatus.VERIFIED, 0), else_=1)
    query = (
        select(OwnershipVerification)
        .where(
            OwnershipVerification.origin == origin,
            OwnershipVerification.network_hash == network,
            OwnershipVerification.created_at > since,
        )
        .order_by(verified_first, OwnershipVerification.created_at.desc())
        .limit(1)
    )
    return (await session.execute(query)).scalars().first()


def get_proof_getter(request: Request) -> ProofGet | None:
    """Dosya/meta etiketi kanıtı için SSRF korumalı GET. Yoksa (ör. testte) yalnızca DNS denenir."""
    return getattr(request.app.state, "phase3_proof_get", None)


ProofGetDep = Annotated[ProofGet | None, Depends(get_proof_getter)]


@router.post("/verify/check", response_model=VerifyCheckResult)
async def verify_check(
    body: VerifyCheckRequest,
    request: Request,
    session: SessionDep,
    dns: DnsDep,
    proof_get: ProofGetDep,
) -> VerifyCheckResult:
    settings = get_settings()
    verification = await session.get(OwnershipVerification, body.verification_id)
    if verification is None:
        raise ApiError("not_found", 404)
    await enforce_rate_limit(
        request,
        "p3checkv",
        settings.rate_limit_phase3_check_per_verification_per_hour,
        HOUR_S,
        "rate_limited",
        key=str(verification.id),
    )
    await enforce_rate_limit(
        request, "p3check", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    errors: dict[str, str] = {}
    found: dict[str, str] = {}
    error = await verify(verification, dns, proof_get, errors, found)
    await session.commit()
    verified = verification.status == OwnershipStatus.VERIFIED
    return VerifyCheckResult(
        status=verification.status,
        error=error,
        errors=errors,
        found=found,
        method=verification.method if verified else None,
        ownership_expires_at=ownership_expires_at(verification, settings.phase3_ownership_ttl_h),
    )


# --- vendor backend sahipliği (Aşama 1, düzeltme 1)


def get_backend_getter(request: Request) -> Getter:
    getter: Getter = request.app.state.phase3_backend_get
    return getter


GetterDep = Annotated[Getter, Depends(get_backend_getter)]


def get_provider_poster(request: Request) -> Poster:
    poster: Poster = request.app.state.phase3_provider_post
    return poster


PosterDep = Annotated[Poster, Depends(get_provider_poster)]


def get_setup_store(request: Request) -> SetupStore:
    """Seviye B kurulumu: A+B katmanı kapalıysa ya da kasa anahtarı yoksa kullanılamaz."""
    s = get_settings()
    redis = getattr(request.app.state, "redis", None)
    vault = make_vault(redis, s.phase3_session_vault_key, s.phase3_session_max_ttl_s)
    if not s.phase3_tier_ab_enabled or vault is None or redis is None:
        raise ApiError("level_not_available", 400)
    return SetupStore(redis, vault, s.phase3_session_max_ttl_s)


StoreDep = Annotated[SetupStore, Depends(get_setup_store)]


async def _verified_site(
    session: AsyncSession, verification_id: uuid.UUID
) -> OwnershipVerification:
    site = await session.get(OwnershipVerification, verification_id)
    if site is None or site.status != OwnershipStatus.VERIFIED:
        raise ApiError("ownership_required", 403)
    if not is_ownership_valid(site, get_settings().phase3_ownership_ttl_h):
        raise ApiError("ownership_expired", 403)
    return site


@router.post("/backends/start", status_code=201, response_model=BackendStarted)
async def backend_start(
    body: BackendStartRequest, request: Request, session: SessionDep
) -> BackendStarted:
    """Önce site sahipliği; backend kanıtı ona bağlanır. Aşama 1'de Supabase (Firebase A1.7)."""
    settings = get_settings()
    site = await _verified_site(session, body.verification_id)
    if body.kind not in ("supabase", "firebase"):
        raise ApiError("invalid_backend_kind", 400)
    await enforce_rate_limit(
        request, "p3verify", settings.rate_limit_phase3_verify_per_day, DAY_S, "rate_limited"
    )
    try:
        backend = new_backend_verification(
            site.id, body.kind, body.ref.strip().lower(), settings.phase3_ownership_ttl_h
        )
    except BackendError as exc:
        raise ApiError(exc.code, 400) from exc
    session.add(backend)
    await session.commit()
    function = settings.phase3_supabase_verify_function
    if backend.kind == "supabase":
        instructions = BackendInstructions(
            function=function, sql=supabase_sql(backend.token, function)
        )
    else:  # Firebase Hosting'e deploy edilecek dosya (veri katmanından bağımsız kanıt)
        instructions = BackendInstructions(
            proof_url=firebase_proof_urls(backend.ref, settings.phase3_firebase_proof_path)[0],
            proof_value=backend.token,
        )
    return BackendStarted(
        backend_verification_id=backend.id,
        kind=backend.kind,
        ref=backend.ref,
        origin=backend.origin,
        instructions=instructions,
        expires_at=backend.expires_at,
    )


@router.post("/backends/check", response_model=BackendCheckResult)
async def backend_check(
    body: BackendCheckRequest, request: Request, session: SessionDep, get: GetterDep
) -> BackendCheckResult:
    settings = get_settings()
    backend = await session.get(BackendVerification, body.backend_verification_id)
    if backend is None:
        raise ApiError("not_found", 404)
    await enforce_rate_limit(
        request, "p3check", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    if backend.status == OwnershipStatus.VERIFIED:
        return BackendCheckResult(status=backend.status)
    if aware(backend.expires_at) < utcnow():
        backend.status = OwnershipStatus.EXPIRED
        await session.commit()
        return BackendCheckResult(status=backend.status, error="expired")
    if backend.kind == "firebase":
        error = await check_firebase(
            get, backend.ref, settings.phase3_firebase_proof_path, backend.token
        )
    else:
        error = await check_supabase(
            get,
            backend.origin,
            body.anon_key,
            settings.phase3_supabase_verify_function,
            backend.token,
        )
    if error is None:
        backend.status = OwnershipStatus.VERIFIED
        backend.verified_at = utcnow()
        await session.commit()
    return BackendCheckResult(status=backend.status, error=error)


# --- Seviye B kurulumu (PHASE3-ASAMA2 §2): tarama ÖNCESİ oturum toplama ve doğrulama


async def _session_origins(session: AsyncSession, site: OwnershipVerification) -> list[str]:
    """Oturumun bağlanabileceği origin'ler: doğrulanmış site + sahipliği kanıtlı backend'ler."""
    rows = (
        await session.scalars(
            select(BackendVerification).where(
                BackendVerification.ownership_id == site.id,
                BackendVerification.status == OwnershipStatus.VERIFIED,
            )
        )
    ).all()
    origins = [site.origin]
    for backend in rows:
        if aware(backend.expires_at) > utcnow():
            extra, paths = backend_scope(backend.kind, backend.ref)
            origins += extra + [o for o, _ in paths]
    return origins


def helper_origins() -> list[str]:
    """Yardımcı sayfanın (bookmarklet'in açtığı) bulunduğu, kendi origin'lerimiz."""
    s = get_settings()
    return [o.rstrip("/") for o in (s.phase3_helper_allowed_origins or [s.public_base_url])]


def _setup_out(meta: SetupMeta, lang: str) -> SessionSetupOut:
    lang = normalize_lang(lang)
    texts = load_catalog(lang).get("phase3_session_errors") or {}
    data = meta.public()
    s = get_settings()
    limits = {
        "working": s.phase3_login_timeout_s,
        # Kod bekleyen tarayıcı bu süre sonunda kendisi vazgeçer; payla birlikte
        "code_required": s.phase3_login_code_wait_s + 60,
    }
    for status in data["accounts"].values():
        # Kuyrukta/tarayıcıda takılan parolalı giriş: kullanıcı beklemede kalmasın
        limit = limits.get(status["state"])
        if limit is not None and (status["since"] or 0) < time.time() - limit:
            status["state"], status["error"] = "invalid", PASSWORD_LOGIN_TIMEOUT
        status["error_text"] = texts.get(status["error"]) if status["error"] else None
    base = helper_origins()[0]
    data["helper"] = {
        a: bookmarklet(helper_page_url(base, lang, meta.setup_id, a)) for a in ("a", "b")
    }
    return SessionSetupOut(**data)


async def _setup(store: SetupStore, session: AsyncSession, setup_id: str) -> SetupMeta:
    meta = await store.load(setup_id)
    if meta is None:
        raise ApiError("session_setup_not_found", 404)
    await _verified_site(session, uuid.UUID(meta.verification_id))
    return meta


@router.post("/sessions/start", status_code=201, response_model=SessionSetupOut)
async def session_setup_start(
    body: SessionSetupStart,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    settings = get_settings()
    site = await _verified_site(session, body.verification_id)
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    url = ""
    if body.check_url and body.check_url.strip():
        try:
            url = check_url_in_scope(
                body.check_url, await _session_origins(session, site), site.subdomain_root
            )
        except SetupError as exc:
            raise ApiError(exc.code, 400) from None
    mobile = await linked_apk_backends(session, site.origin)
    return _setup_out(await store.create(str(site.id), url, site.origin, mobile), lang)


@router.post("/sessions/{setup_id}/check-url", response_model=SessionSetupOut)
async def session_setup_check_url(
    setup_id: str,
    body: SessionCheckUrlRequest,
    session: SessionDep,
    store: StoreDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """Gelişmiş yöntemler (token / yardımcı kod) için doğrulama adresi."""
    meta = await _setup(store, session, setup_id)
    site = await _verified_site(session, uuid.UUID(meta.verification_id))
    try:
        url = check_url_in_scope(
            body.check_url, await _session_origins(session, site), site.subdomain_root
        )
    except SetupError as exc:
        raise ApiError(exc.code, 400) from None
    await store.set_check_url(meta, url)
    return _setup_out(meta, lang)


@router.post("/sessions/{setup_id}/code", response_model=SessionSetupOut)
async def session_setup_code(
    setup_id: str,
    body: SessionCodeRequest,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """Parolalı girişte sitenin istediği doğrulama kodu: kasaya kısa ömürlü yazılır, girişi
    bekleyen iş okur ve siler. Değer hiçbir log/yanıtta görünmez."""
    settings = get_settings()
    meta = await _setup(store, session, setup_id)
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    status = meta.accounts.get(body.account)
    if status is None or status.state != "code_required":
        raise ApiError("login_code_not_expected", 409)
    code = body.code.get_secret_value()
    if not valid_code(code):
        raise ApiError("login_code_invalid", 400)
    await store_login_code(
        store, meta.setup_id, body.account, code, settings.phase3_login_code_wait_s
    )
    return _setup_out(meta, lang)


@router.get("/sessions/{setup_id}", response_model=SessionSetupOut)
async def session_setup_get(
    setup_id: str, session: SessionDep, store: StoreDep, lang: str = Query(default="tr")
) -> SessionSetupOut:
    return _setup_out(await _setup(store, session, setup_id), lang)


@router.post("/sessions/{setup_id}/token", response_model=SessionSetupOut)
async def session_setup_token(
    setup_id: str,
    body: SessionTokenRequest,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    get: GetterDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """§2 seçenek 1: yapıştırılan oturum. Değer hiçbir log/yanıtta görünmez; yalnızca durum
    döner."""
    settings = get_settings()
    meta = await _setup(store, session, setup_id)
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    if not meta.check_url:
        raise ApiError(CHECK_URL_REQUIRED, 400)
    try:
        creds = parse_credentials(meta.origin, body.authorization, body.cookie, body.headers)
    except SetupError as exc:
        raise ApiError(exc.code, 400) from None
    await store.submit(meta, body.account, "token", [creds], get)
    return _setup_out(meta, lang)


@router.post("/sessions/{setup_id}/helper", response_model=SessionSetupOut)
async def session_setup_helper(
    setup_id: str,
    body: HelperSubmit,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    get: GetterDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """§2 seçenek 2: bookmarklet'in bulduğu adaylar, yalnızca BİZİM yardımcı sayfamızdan (Origin
    başlığı). Bookmarklet doğrulanmış sitenin sekmesinde çalışmış olmalı. Aday değerleri hiçbir
    log/yanıtta görünmez."""
    settings = get_settings()
    caller = (request.headers.get("origin") or "").rstrip("/")
    if caller not in helper_origins():
        raise ApiError("helper_origin_not_allowed", 403)
    meta = await _setup(store, session, setup_id)
    site = await _verified_site(session, uuid.UUID(meta.verification_id))
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    if body.origin.rstrip("/") != site.origin:
        await store.mark_invalid(meta, body.account, "helper", HELPER_WRONG_SITE)
        return _setup_out(meta, lang)
    if not meta.check_url:
        await store.mark_invalid(meta, body.account, "helper", CHECK_URL_REQUIRED)
        return _setup_out(meta, lang)
    candidates = []
    for token in body.tokens:
        if 20 <= len(token) <= MAX_HELPER_TOKEN_CHARS:
            try:
                candidates.append(parse_credentials(meta.origin, token, None, None))
            except SetupError:
                continue
    if body.cookie and body.cookie.strip():
        with contextlib.suppress(SetupError):
            candidates.append(parse_credentials(meta.origin, None, body.cookie, None))
    await store.submit(meta, body.account, "helper", candidates, get)
    return _setup_out(meta, lang)


@router.post("/sessions/{setup_id}/password", response_model=SessionSetupOut)
async def session_setup_password(
    setup_id: str,
    body: PasswordLoginRequest,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    queue: QueueDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """§2 seçenek 3: parola şifreli, kısa ömürlü kasa girdisine yazılır; iş yalnızca kurulum
    kimliği + hesabı taşır. Giriş worker-deep'te başlıksız tarayıcıyla yapılır; sonuç yoklanır."""
    settings = get_settings()
    meta = await _setup(store, session, setup_id)
    site = await _verified_site(session, uuid.UUID(meta.verification_id))
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    previous = meta.accounts.get(body.account)
    if previous is not None and previous.password_attempts >= settings.phase3_password_max_attempts:
        raise ApiError(PASSWORD_ATTEMPTS_EXCEEDED, 429)
    try:
        login_url = check_url_in_scope(body.login_url, [site.origin], site.subdomain_root)
    except SetupError as exc:
        raise ApiError(exc.code, 400) from None
    origins = await _session_origins(session, site)
    firebase = any("firebase" in o or "googleapis" in o for o in origins)
    secret = LoginSecret(
        login_url,
        body.email.strip(),
        body.password.get_secret_value(),
        login_hosts(origins, firebase),
        site.subdomain_root,
    )
    await store_login_secret(store, meta.setup_id, body.account, secret)
    await store.mark_working(meta, body.account, time.time())
    try:
        await queue.enqueue_job(
            RUN_PHASE3_LOGIN_JOB,
            meta.setup_id,
            body.account,
            _queue_name=DEEP_QUEUE,
            _job_id=f"p3login:{meta.setup_id}:{body.account}:{uuid.uuid4().hex[:8]}",
        )
    except Exception as exc:
        logger.error("Faz 3 parolalı giriş kuyruğa eklenemedi (%s)", type(exc).__name__)
        await store.vault.destroy(login_secret_id(meta.setup_id, body.account))
        raise ApiError("queue_unavailable", 503) from None
    return _setup_out(meta, lang)


@router.post("/sessions/{setup_id}/provider", response_model=SessionSetupOut)
async def session_setup_provider(
    setup_id: str,
    body: ProviderLoginRequest,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    get: GetterDep,
    post: PosterDep,
    lang: str = Query(default="tr"),
) -> SessionSetupOut:
    """Mobil uygulama test hesabı (Firebase/Supabase Auth): token'ı sağlayıcının giriş API'siyle
    biz alırız, sonra yapıştırılan token gibi doğrulanmış sunucuya bağlanıp doğrulanır. Parola
    yalnızca bu istekte kullanılır; ne kasaya ne loga yazılır."""
    settings = get_settings()
    meta = await _setup(store, session, setup_id)
    await enforce_rate_limit(
        request, "p3session", settings.rate_limit_phase3_check_per_hour, HOUR_S, "rate_limited"
    )
    if not meta.check_url:
        raise ApiError(CHECK_URL_REQUIRED, 400)
    previous = meta.accounts.get(body.account)
    # Web giriş formundan ayrı sayaç: orada alan bulunamaması bu yolun hakkını yemez
    attempts = previous.provider_attempts if previous is not None else 0
    if attempts >= settings.phase3_password_max_attempts:
        raise ApiError(PROVIDER_ATTEMPTS_EXCEEDED, 429)
    try:
        token = await provider_token(
            post,
            body.provider,
            api_key=body.api_key,
            project_url=body.project_url,
            email=body.email,
            password=body.password.get_secret_value(),
        )
    except ProviderError as exc:
        # Yanlış parola deneme hakkından düşer; yapılandırma/ulaşım hatası düşmez
        used = attempts + 1 if exc.code == PROVIDER_LOGIN_REJECTED else attempts
        await store.submit(
            meta, body.account, "provider", [], get, empty_error=exc.code, provider_attempts=used
        )
        return _setup_out(meta, lang)
    try:
        creds = parse_credentials(meta.origin, f"Bearer {token}", None, None)
    except SetupError:
        creds = ()
    await store.submit(
        meta,
        body.account,
        "provider",
        [creds] if creds else [],
        get,
        empty_error=PROVIDER_LOGIN_REJECTED,
        provider_attempts=attempts,
    )
    return _setup_out(meta, lang)


@router.post("/sessions/{setup_id}/skip", response_model=SessionSetupOut)
async def session_setup_skip(
    setup_id: str, session: SessionDep, store: StoreDep, lang: str = Query(default="tr")
) -> SessionSetupOut:
    """§2.1 (c): giriş testlerini atla. Toplanan oturumlar hemen imha edilir."""
    meta = await _setup(store, session, setup_id)
    await store.skip(meta)
    return _setup_out(meta, lang)


# --- onay


@router.get("/consent", response_model=ConsentTextOut)
async def get_consent(lang: Annotated[str | None, Query(max_length=16)] = None) -> ConsentTextOut:
    try:
        text = consent_text(get_settings().phase3_consent_text_version, normalize_lang(lang))
    except ConsentUnavailableError as exc:
        raise ApiError("phase3_unavailable", 503) from exc
    settings = get_settings()
    catalog = load_catalog(normalize_lang(lang)).get("phase3_write_options") or {}
    defaults = {
        "write_baas": settings.phase3_write_baas_default,
        "write_api": settings.phase3_write_api_default,
    }
    options = [
        WriteOptionOut(
            key=key,
            label=str((catalog.get(key) or {}).get("label", key)),
            description=str((catalog.get(key) or {}).get("description", "")),
            default=default,
        )
        for key, default in defaults.items()
    ]
    return ConsentTextOut(
        version=text.version,
        title=text.title,
        body=text.body,
        accept=text.accept,
        write_options=options,
    )


# --- tarama


async def _waiting(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Scan)
            .where(Scan.phase == 3, Scan.status.in_([ScanStatus.QUEUED, ScanStatus.RUNNING]))
        )
        or 0
    )


@router.post("/scans", status_code=202)
async def create_scan(
    body: ActiveScanRequest, request: Request, session: SessionDep, queue: QueueDep
) -> dict[str, Any]:
    settings = get_settings()
    if not body.consent:
        raise ApiError("consent_required", 400)
    version = settings.phase3_consent_text_version
    if body.consent_text_version is not None and body.consent_text_version != version:
        # Kullanıcı eski bir metni okuyup onayladıysa yeni metni görmeli
        raise ApiError("consent_outdated", 409)
    verification = await session.get(OwnershipVerification, body.verification_id)
    if verification is None or verification.status != OwnershipStatus.VERIFIED:
        raise ApiError("ownership_required", 403)
    if not is_ownership_valid(verification, settings.phase3_ownership_ttl_h):
        raise ApiError("ownership_expired", 403)
    if body.level not in (LEVEL_A, LEVEL_AB):
        raise ApiError("level_not_available", 400)
    setup: SetupMeta | None = None
    store: SetupStore | None = None
    sessions: dict[Any, AuthSession] = {}
    if body.level == LEVEL_AB:
        store = get_setup_store(request)
        if body.session_setup_id is None:
            raise ApiError("session_setup_required", 400)
        setup = await store.load(str(body.session_setup_id))
        if setup is None or setup.verification_id != str(verification.id):
            raise ApiError("session_setup_not_found", 404)
        valid = [a for a, st in setup.accounts.items() if st.state == SessionState.VALID.value]
        if not setup.skipped and not valid:
            # Kullanıcı tekrar dener, başka yöntem seçer ya da açıkça "atla" der (§2.1)
            raise ApiError("sessions_not_ready", 409)
    if await _waiting(session) >= settings.phase3_queue_max:
        raise ApiError("queue_full", 503)
    await enforce_rate_limit(
        request, "p3scan", settings.rate_limit_phase3_scans_per_day, DAY_S, "rate_limited"
    )
    write_baas = settings.phase3_write_baas_default if body.write_baas is None else body.write_baas
    write_api = settings.phase3_write_api_default if body.write_api is None else body.write_api
    rows = (
        await session.scalars(
            select(BackendVerification).where(
                BackendVerification.ownership_id == verification.id,
                BackendVerification.status == OwnershipStatus.VERIFIED,
            )
        )
    ).all()
    backends = [b for b in rows if aware(b.expires_at) > utcnow()]
    origins = [verification.origin]
    paths: list[tuple[str, str]] = []
    for backend in backends:
        extra_origins, extra_paths = backend_scope(backend.kind, backend.ref)
        origins += extra_origins
        paths += extra_paths
    if store is not None and setup is not None and not setup.skipped:
        # Girişte oturumun gittiği alt alan adları (ör. api.siten.com): DNS sahibi alt alan
        # adlarının da sahibidir; yalnızca oturumun gerçekten kullanıldığı origin'ler eklenir
        try:
            seen = await store.session_origins(setup.setup_id)
        except VaultError:
            seen = set()
        origins += sorted(
            o for o in seen if o not in origins and same_site_origin(o, verification.subdomain_root)
        )
    try:
        consent = new_consent_record(
            origins,
            paths,
            body.level,
            version,
            write_baas,
            write_api,
            client_ip(request),
            settings.phase3_consent_ip_salt,
        )
    except ConsentUnavailableError as exc:
        logger.error("Faz 3 onayı kaydedilemiyor: tuz veya metin eksik")
        raise ApiError("phase3_unavailable", 503) from exc
    session.add(consent)
    await session.flush()
    scan = Scan(
        target_type=TargetType.WEB,
        target_label=verification.origin,
        status=ScanStatus.QUEUED,
        phase=3,
        scope=consent.scope,
        ownership_id=verification.id,
        consent_id=consent.id,
        level=body.level,
        options={
            "write_baas": write_baas,
            "write_api": write_api,
            # Sahipliği ayrıca kanıtlanmış vendor backend'leri (kapsamda; her tarama başında tekrar)
            "backends": [
                {"id": str(b.id), "kind": b.kind, "ref": b.ref, "origin": b.origin}
                for b in backends
            ],
        },
    )
    if store is not None and setup is not None:
        claimed = await store.claim(setup.setup_id, str(verification.id))
        if claimed is None:
            raise ApiError("session_setup_not_found", 404)
        meta, sessions = claimed
        scan.options = {
            **(scan.options or {}),
            "b_skipped": meta.skipped,
            "sessions": {a: st.state for a, st in meta.accounts.items()},
            # Kimlik doğrulamalı keşif oturumun canlılığını ve hesabın kimliğini bununla ölçer
            "check_url": meta.check_url,
        }
    session.add(scan)
    await session.flush()
    if store is not None and sessions:
        # Oturumlar tarama kasasına (tarama kimliğine bağlı); worker finally'de imha eder
        try:
            await store.vault.put(str(scan.id), sessions)
        except VaultError:
            raise ApiError("phase3_unavailable", 503) from None
    await session.commit()
    try:
        await queue.enqueue_job(
            RUN_ACTIVE_SCAN_JOB, str(scan.id), _job_id=str(scan.id), _queue_name=ACTIVE_QUEUE
        )
    except Exception as exc:
        logger.error("Faz 3 taraması kuyruğa eklenemedi (%s)", type(exc).__name__)
        scan.status = ScanStatus.FAILED
        scan.error_code = "queue_unavailable"
        await session.commit()
        raise ApiError("queue_unavailable", 503) from exc
    return {"scan_id": str(scan.id)}


async def _phase3_scan(session: AsyncSession, scan_id: str) -> Scan:
    scan = await session.get(Scan, _uuid(scan_id))
    if scan is None or scan.phase != 3:
        raise ApiError("not_found", 404)
    return scan


async def _audit_summary(session: AsyncSession, scan_id: uuid.UUID) -> dict[str, Any]:
    status_class = case(
        (ActiveAudit.status == 0, "none"),
        (ActiveAudit.status < 300, "2xx"),
        (ActiveAudit.status < 400, "3xx"),
        (ActiveAudit.status < 500, "4xx"),
        else_="5xx",
    )
    rows = (
        await session.execute(
            select(ActiveAudit.method, status_class, func.count())
            .where(ActiveAudit.scan_id == scan_id)
            .group_by(ActiveAudit.method, status_class)
        )
    ).all()
    by_method: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for method, klass, count in rows:
        by_method[method] = by_method.get(method, 0) + count
        by_status[klass] = by_status.get(klass, 0) + count
    return {"total": sum(by_method.values()), "by_method": by_method, "by_status": by_status}


async def _orphans(session: AsyncSession, scan: Scan) -> list[dict[str, Any]]:
    reported = ((scan.meta or {}).get("phase3") or {}).get("orphans")
    if reported is not None:
        return list(reported)
    if scan.status != ScanStatus.FAILED:
        return []
    # Worker çöktüyse telafi çalışmamış olabilir: bekleyen her kayıt yetim sayılır
    rows = (
        await session.scalars(
            select(MutationLog).where(
                MutationLog.scan_id == scan.id, MutationLog.cleanup_status != "done"
            )
        )
    ).all()
    return [
        {"sentinel": r.sentinel, "target_ref": r.target_ref, "record_id": None, "reason": "unknown"}
        for r in rows
    ]


async def _findings(session: AsyncSession, scan_id: uuid.UUID, lang: str) -> list[dict[str, Any]]:
    """Önem sırasıyla bulgular; metinler istenen dilde (escalation dahil). Kanıt zaten maskeli."""
    rows = (await session.scalars(select(FindingRow).where(FindingRow.scan_id == scan_id))).all()
    out = []
    for row in sorted(rows, key=lambda r: (r.severity.rank, r.check_id)):
        text = finding_text(row.check_id, lang)
        out.append(
            {
                "check_id": row.check_id,
                "pack": row.module,
                "severity": row.severity,
                "category": row.category,
                "title": text.title,
                "description": text.description,
                "why_it_matters": text.why_it_matters,
                "escalation": text.escalation,
                "fix_steps": text.fix_steps,
                "fix_prompt": text.fix_prompt,
                "evidence": row.evidence,
            }
        )
    return out


def _localized_results(raw: dict[str, Any], lang: str) -> dict[str, Any]:
    """Her test sonucuna başlık ve durum/neden/"test edilmedi" metinleri (seçilen dilde)."""
    catalog = load_catalog(lang)
    statuses = catalog.get("phase3_status") or {}
    reasons = catalog.get("phase3_reasons") or {}
    untested = catalog.get("phase3_untested") or {}
    out: dict[str, Any] = {}
    for check_id, result in raw.items():
        reason = result.get("reason")
        out[check_id] = {
            **result,
            "title": finding_text(check_id, lang).title,
            "status_text": str(statuses.get(result.get("status"), result.get("status"))),
            "reason_text": str(reasons.get(reason, "")) if reason else None,
            "untested_texts": [str(untested.get(u, u)) for u in result.get("untested") or []],
        }
    return out


async def _mutation_counts(session: AsyncSession, scan_id: uuid.UUID) -> dict[str, int]:
    rows = (
        await session.execute(
            select(MutationLog.cleanup_status, func.count())
            .where(MutationLog.scan_id == scan_id)
            .group_by(MutationLog.cleanup_status)
        )
    ).all()
    counts = {status: int(n) for status, n in rows}
    return {
        "created": sum(counts.values()),
        "cleaned": counts.get("done", 0),
        "failed": counts.get("failed", 0),
    }


async def _joined_phase3_surface(session: AsyncSession, scan: Scan, surface: object) -> object:
    """Faz 3 haritasına APK satırlarını ekler. APK host'una istek gitmez."""
    if not isinstance(surface, dict) or scan.status != ScanStatus.DONE:
        return surface
    base = await session.scalar(
        select(Scan)
        .where(
            Scan.target_label == scan.target_label,
            Scan.target_type == TargetType.WEB,
            Scan.phase.in_([1, 2]),
            Scan.status == ScanStatus.DONE,
        )
        .order_by(Scan.phase.desc(), Scan.finished_at.desc())
        .limit(1)
    )
    link_via = base
    if base is not None and base.phase == 2 and base.parent_scan_id:
        link_via = await session.get(Scan, base.parent_scan_id) or base
    found = await find_partner(session, scan, link_via)
    if found is None:
        return surface
    partner, partner_parent, partner_rows = found
    base_rows = []
    if base is not None:
        base_rows = list(
            (await session.scalars(select(FindingRow).where(FindingRow.scan_id == base.id))).all()
        )
    merged = join_report_surface(
        scan,
        base,
        base_rows,
        surface,
        partner,
        partner_parent,
        partner_rows,
        link_via,
    )
    return merged or surface


@router.get("/scans/{scan_id}", response_model=ActiveScanOut)
async def get_scan(
    scan_id: str,
    session: SessionDep,
    lang: Annotated[str | None, Query(max_length=16)] = None,
) -> ActiveScanOut:
    scan = await _phase3_scan(session, scan_id)
    phase3 = (scan.meta or {}).get("phase3") or {}
    return ActiveScanOut(
        scan_id=scan.id,
        status=scan.status,
        scope=scan.scope,
        level=scan.level,
        abort_reason=scan.abort_reason,
        progress=scan.progress,
        audit_summary=await _audit_summary(session, scan.id),
        checks=phase3.get("groups") or {},
        orphans=await _orphans(session, scan),
        abort_reason_text=(
            str(
                (load_catalog(normalize_lang(lang)).get("phase3_abort_reasons") or {}).get(
                    scan.abort_reason, scan.abort_reason
                )
            )
            if scan.abort_reason
            else None
        ),
        target_label=scan.target_label,
        mutations=await _mutation_counts(session, scan.id),
        results=_localized_results(phase3.get("results") or {}, normalize_lang(lang)),
        summary=phase3.get("summary") or {},
        findings=await _findings(session, scan.id, normalize_lang(lang)),
        surface=await _joined_phase3_surface(session, scan, phase3.get("surface")),
        level_b=_level_b(scan, phase3.get("results") or {}, normalize_lang(lang)),
        verification_id=scan.ownership_id,
        created_at=scan.created_at,
        finished_at=scan.finished_at,
    )


def _level_b(scan: Scan, results: dict[str, Any], lang: str) -> dict[str, Any] | None:
    summary = b_summary(
        level=scan.level,
        options=scan.options or {},
        results=results,
        status=str(scan.status),
        finished_at=aware(scan.finished_at) if scan.finished_at else None,
        now=utcnow(),
        retry_days=get_settings().phase3_b_free_retry_days,
    )
    if summary is not None:
        texts = load_catalog(lang).get("phase3_reasons") or {}
        summary["reason_texts"] = [str(texts.get(r, r)) for r in summary["reasons"]]
    return summary


@router.post("/scans/{scan_id}/retry-b", status_code=202)
async def retry_level_b(
    scan_id: str,
    body: RetryBRequest,
    request: Request,
    session: SessionDep,
    queue: QueueDep,
) -> dict[str, Any]:
    """§7.2: A+B'de B çalışmadıysa (ya da oturum yüzünden yarım kaldıysa) 7 gün içinde BİR kez,
    ücretsiz, yalnızca B testleriyle yeniden. Aynı onay kaydı ve kapsam; sahiplik hâlâ geçerli
    olmalı; yeni oturumlar yeni kurulumdan."""
    settings = get_settings()
    original = await _phase3_scan(session, scan_id)
    summary = _level_b(
        original, ((original.meta or {}).get("phase3") or {}).get("results") or {}, "tr"
    )
    if summary is None or not summary["retry"]["eligible"]:
        raise ApiError("retry_not_available", 409)
    verification = await _verified_site(session, original.ownership_id)  # type: ignore[arg-type]
    if await _waiting(session) >= settings.phase3_queue_max:
        raise ApiError("queue_full", 503)
    store = get_setup_store(request)
    setup = await store.load(str(body.session_setup_id))
    if setup is None or setup.verification_id != str(verification.id):
        raise ApiError("session_setup_not_found", 404)
    if setup.skipped or not any(st.state == "valid" for st in setup.accounts.values()):
        raise ApiError("sessions_not_ready", 409)
    claimed = await store.claim(setup.setup_id, str(verification.id))
    if claimed is None:
        raise ApiError("session_setup_not_found", 404)
    meta, sessions = claimed
    options = dict(original.options or {})
    scan = Scan(
        target_type=TargetType.WEB,
        target_label=original.target_label,
        status=ScanStatus.QUEUED,
        phase=3,
        scope=original.scope,
        ownership_id=original.ownership_id,
        consent_id=original.consent_id,
        level=original.level,
        options={
            **{k: options[k] for k in ("write_baas", "write_api", "backends") if k in options},
            "b_only": True,
            "retry_of": str(original.id),
            "b_skipped": False,
            "sessions": {a: st.state for a, st in meta.accounts.items()},
            "check_url": meta.check_url,
        },
    )
    session.add(scan)
    await session.flush()
    try:
        await store.vault.put(str(scan.id), sessions)
    except VaultError:
        raise ApiError("phase3_unavailable", 503) from None
    original.options = {**options, "b_retry_scan": str(scan.id)}
    await session.commit()
    try:
        await queue.enqueue_job(
            RUN_ACTIVE_SCAN_JOB, str(scan.id), _job_id=str(scan.id), _queue_name=ACTIVE_QUEUE
        )
    except Exception as exc:
        logger.error("Faz 3 B tekrarı kuyruğa eklenemedi (%s)", type(exc).__name__)
        scan.status = ScanStatus.FAILED
        scan.error_code = "queue_unavailable"
        await session.commit()
        raise ApiError("queue_unavailable", 503) from exc
    return {"scan_id": str(scan.id)}


@router.get("/scans/{scan_id}/events", response_model=EventsResponse)
async def get_events(
    scan_id: str,
    session: SessionDep,
    after: Annotated[int, Query(ge=0)] = 0,
    lang: Annotated[str | None, Query(max_length=16)] = None,
) -> EventsResponse:
    scan = await _phase3_scan(session, scan_id)
    lang = normalize_lang(lang)
    rows = (
        await session.scalars(
            select(ScanEvent)
            .where(ScanEvent.scan_id == scan.id, ScanEvent.id > after)
            .order_by(ScanEvent.id)
            .limit(get_settings().deep_events_page_size)
        )
    ).all()
    return EventsResponse(
        events=[
            EventOut(
                id=e.id,
                module=e.module,
                text=event_text(e.key, lang, e.params),
                created_at=e.created_at,
            )
            for e in rows
        ],
        status=scan.status,
    )


@router.post("/scans/{scan_id}/abort", status_code=202, response_model=AbortResult)
async def abort_scan(scan_id: str, request: Request, session: SessionDep) -> AbortResult:
    scan = await _phase3_scan(session, scan_id)
    if scan.status not in (ScanStatus.QUEUED, ScanStatus.RUNNING):
        raise ApiError("scan_not_running", 409)
    if scan.status == ScanStatus.QUEUED:
        # Worker henüz almadı: hedefe hiç istek gitmeden biter
        scan.status = ScanStatus.DONE
        scan.abort_reason = "user_abort"
        scan.finished_at = utcnow()
        await session.commit()
    try:
        await request_abort(request.app.state.redis, str(scan.id))
    except Exception as exc:
        if scan.status == ScanStatus.RUNNING:
            logger.error("iptal bayrağı yazılamadı (%s)", type(exc).__name__)
            raise ApiError("abort_unavailable", 503) from exc
    return AbortResult(status="aborted" if scan.status == ScanStatus.DONE else "aborting")
