"""Faz 3 orkestratörü (§8.2).

Akış: sahipliği yeniden doğrula → kapsamı kur → uygulanabilir testleri seç → sırayla, bütçe/sağlık/
iptal denetimi altında çalıştır → bulguları yaz. Her durumda (başarı, hata, iptal) `finally`'de
mutation telafisi çalışır ve yetimler raporlanır.

**Aşama 0'da kayıtlı Faz 3 testi sıfırdır**: tarama, sahiplik DNS kontrolü dışında hedefe hiçbir
istek atmadan "done" ile biter (denetim logunda yalnızca `DNS` satırı; testli).

Bu modül Faz 2'nin rakip/referans tarama kodunu (`deep.benchmark`, `deep.orchestrator`,
collector'lar) import etmez ve çağırmaz (tests/active/test_phase_separation.py).
"""

import asyncio
import contextlib
import dataclasses
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.audit import AuditLog, AuditSink, AuditWriteError, DbAuditSink
from launchcheck.active.auth.client import SessionInjectingClient
from launchcheck.active.auth.discovery import AccountDiscovery
from launchcheck.active.auth.setup import same_site_origin
from launchcheck.active.auth.vault import SessionVault, VaultError, redact, redaction_terms
from launchcheck.active.backends import (
    KEY_REQUIRED,
    PROOF_MISSING,
    TOKEN_MISMATCH,
    UNREACHABLE,
    backend_scope,
    check_firebase,
    check_supabase,
)
from launchcheck.active.context import ActiveContext, SessionState
from launchcheck.active.discovery import (
    FirebaseProject,
    apk_endpoint_urls,
    discover,
    passive_endpoint_urls,
)
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.canary import CanaryStore
from launchcheck.active.engine.client import ActiveClient, Pacer, open_http
from launchcheck.active.engine.health import TargetHealth
from launchcheck.active.engine.killswitch import AbortRedis, KillSwitch
from launchcheck.active.errors import AbortReason, ScanAborted
from launchcheck.active.linked_apk import latest_passive_scan, linked_apk, web_endpoints
from launchcheck.active.model import ActiveCheck, ActiveRegistry
from launchcheck.active.mutation.cleanup import Orphan, run_cleanup
from launchcheck.active.mutation.guard import DbMutationLog, MutationGuard, MutationLogSink
from launchcheck.active.ownership.challenge import aware
from launchcheck.active.ownership.http_proof import HTTP_METHODS, META_MAX_BYTES, ProofGet
from launchcheck.active.ownership.scope import Scope, parse_origin
from launchcheck.active.ownership.verify import reverify
from launchcheck.active.pgsafe import pg_json
from launchcheck.active.results import (
    CheckOutcomeSignal,
    CheckResult,
    CheckStatus,
    NotApplicableReason,
    SkipReason,
    group_results,
)
from launchcheck.active.scoring import summarize
from launchcheck.active.surface import build_surface, discovery_view
from launchcheck.checks.base import Finding, TargetType
from launchcheck.checks.shared.domains import is_shared_hosting, registered_domain
from launchcheck.config import Settings
from launchcheck.db.models import (
    ActiveAudit,
    BackendVerification,
    FindingRow,
    OwnershipStatus,
    OwnershipVerification,
    Scan,
    ScanStatus,
    utcnow,
)
from launchcheck.deep.browser.egress_proxy import EgressProxy
from launchcheck.deep.events import DbEventSink, EventSink
from launchcheck.deep.external.dns import DnsClient
from launchcheck.security.ssrf import UrlGuard

logger = logging.getLogger(__name__)
MODULE = "active"
WATCHDOG_TICK_S = 1.0

HttpFactory = Callable[[Scope], AbstractAsyncContextManager[httpx.AsyncClient]]


BACKEND_SKIP = {
    KEY_REQUIRED: SkipReason.BACKEND_KEY_NOT_FOUND,
    PROOF_MISSING: SkipReason.BACKEND_PROOF_FAILED,
    TOKEN_MISMATCH: SkipReason.BACKEND_PROOF_FAILED,
    UNREACHABLE: SkipReason.BACKEND_PROOF_FAILED,
}
WRITE_SKIP = {
    "baas": SkipReason.BAAS_WRITE_CONSENT_MISSING,
    "api": SkipReason.API_WRITE_CONSENT_MISSING,
}


def _backend_scope_sets(
    site: str, backends: list[tuple[str, str]]
) -> tuple[set[str], set[tuple[str, str]]]:
    origins, paths = {site}, set()
    for kind, ref in backends:
        try:
            extra_origins, extra_paths = backend_scope(kind, ref)
        except Exception as exc:  # bozuk kayıt: kapsama hiçbir şey eklemez
            logger.warning("geçersiz backend kaydı yok sayıldı (%s)", type(exc).__name__)
            continue
        origins |= set(extra_origins)
        # Scope önekleri "/" ile biter; karşılaştırma aynı biçimde
        paths |= {(o, p if p.endswith("/") else p + "/") for o, p in extra_paths}
    return origins, paths


def needs_discovery(checks: list[ActiveCheck], level: str) -> bool:
    """Seviye nedeniyle elenmeyecek en az bir test varsa keşif yapılır (atıl taramada yapılmaz)."""
    return any(c.level != "B" or "B" in level for c in checks)


def select_checks(
    checks: list[ActiveCheck], ctx: ActiveContext
) -> tuple[list[ActiveCheck], dict[str, CheckResult]]:
    """Çalışacak testler + çalışmayacakların durumu. Sıra önemli: teknoloji yoksa "uygulanamaz"
    ("atlandı" değil); varsa ama onay/backend kanıtı yoksa "atlandı"."""
    run: list[ActiveCheck] = []
    results: dict[str, CheckResult] = {}
    for check in checks:
        if check.level == "B" and "B" not in ctx.level:
            results[check.id] = CheckResult(
                check.pack, CheckStatus.SKIPPED, SkipReason.LEVEL_B_NOT_ALLOWED
            )
            continue
        try:
            applies = check.applies_when(ctx)
        except Exception as exc:
            logger.warning("applies_when hata: %s (%s)", check.id, type(exc).__name__)
            results[check.id] = CheckResult(
                check.pack, CheckStatus.NOT_APPLICABLE, NotApplicableReason.APPLIES_WHEN_ERROR
            )
            continue
        if not applies:
            # Teknoloji sunucuda görünmüyor ama bağlı APK onu kullanıyor (ör. Firebase): "yok"
            # demek yanlış olur; projeyi ayrıca doğrulaması gerektiği söylenir.
            in_app = check.pack in ((ctx.fingerprint or {}).get("apk") or {}).get("backends", [])
            results[check.id] = CheckResult(
                check.pack,
                CheckStatus.NOT_APPLICABLE,
                NotApplicableReason.TECH_IN_APP_ONLY
                if in_app
                else NotApplicableReason.TECH_NOT_DETECTED,
            )
        elif check.requires_backend and check.requires_backend not in ctx.verified_backends:
            reason = BACKEND_SKIP.get(
                ctx.backend_status.get(check.requires_backend, ""),
                SkipReason.BACKEND_OWNERSHIP_MISSING,
            )
            results[check.id] = CheckResult(check.pack, CheckStatus.SKIPPED, reason)
        elif (skip := session_skip(check, ctx)) is not None:
            results[check.id] = CheckResult(check.pack, CheckStatus.SKIPPED, skip)
        elif check.write_kind is not None and check.write_kind not in ctx.write_kinds:
            results[check.id] = CheckResult(
                check.pack, CheckStatus.SKIPPED, WRITE_SKIP[check.write_kind]
            )
        else:
            run.append(check)
    return run, results


def proxied_http(settings: Settings, guard: UrlGuard) -> HttpFactory:
    """Üretim: tarama başına yerel egress proxy (SSRF + kapsam filtresi) + ona bağlı httpx
    istemcisi."""

    @contextlib.asynccontextmanager
    async def factory(scope: Scope) -> AsyncIterator[httpx.AsyncClient]:
        proxy = EgressProxy(
            guard, settings.phase3_max_total_bytes, host_filter=scope.allows_host_port
        )
        async with (
            proxy,
            open_http(
                proxy.port,
                settings.phase3_connect_timeout_s,
                settings.phase3_request_timeout_s,
                settings.phase3_max_connections,
            ) as http,
        ):
            yield http

    return factory


@dataclass
class RunState:
    findings: list[tuple[ActiveCheck, Finding]] = field(default_factory=list)
    results: dict[str, CheckResult] = field(default_factory=dict)
    discovery: dict[str, Any] = field(default_factory=dict)
    orphans: list[Orphan] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    abort: AbortReason | None = None
    # Seviye B: kanıttan silinecek oturum parçaları (yalnızca bellekte) ve kasa imha sonucu
    redact_terms: list[str] = field(default_factory=list, repr=False)
    vault: str = "none"  # none | destroyed | destroy_failed
    levels: dict[str, str] = field(default_factory=dict)  # test → "A"/"B" (rapor B bölümü)
    # Harita kurucusunun girdisi (anahtar yok). _execute sonunda dolar.
    surface_input: dict[str, Any] | None = None


VAULT_NONE, VAULT_DESTROYED, VAULT_DESTROY_FAILED = "none", "destroyed", "destroy_failed"


def session_skip(check: ActiveCheck, ctx: ActiveContext) -> SkipReason | None:
    """Seviye B testinin oturum koşulu (§2.1, §2.3, §2.4). None: çalışabilir."""
    if check.level != "B":
        return None
    if ctx.b_skipped_by_user:
        return SkipReason.B_SKIPPED_BY_USER
    valid = len(ctx.valid_accounts())
    if valid >= check.accounts:
        return None
    if any(state == SessionState.EXPIRED for state in ctx.session_state.values()):
        return SkipReason.SESSION_EXPIRED
    if valid == 1 and check.accounts == 2:
        return SkipReason.TWO_SESSIONS_REQUIRED
    return SkipReason.SESSION_NOT_VERIFIED


class ActiveOrchestrator:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        dns: DnsClient,
        registry: ActiveRegistry,
        http_factory: HttpFactory,
        redis: AbortRedis | None = None,
        audit_sink: Callable[[uuid.UUID], AuditSink] | None = None,
        mutation_log: Callable[[uuid.UUID], MutationLogSink] | None = None,
        events: Callable[[uuid.UUID], EventSink] | None = None,
        dry_run: bool = False,
        vault: SessionVault | None = None,
    ) -> None:
        self._sm = sessionmaker
        self._vault = vault
        self._s = settings
        self._dns = dns
        self._registry = registry
        self._http_factory = http_factory
        self._redis = redis
        self._audit_sink = audit_sink or (lambda sid: DbAuditSink(sessionmaker, sid))
        self._mutation_log = mutation_log or (lambda sid: DbMutationLog(sessionmaker, sid))
        self._events = events or (lambda sid: DbEventSink(sessionmaker, sid))
        self._dry_run = dry_run
        self._backends: list[BackendVerification] = []

    async def run(self, scan_id: uuid.UUID) -> ScanStatus | None:
        scan, verification, fingerprint = await self._start(scan_id)
        if scan is None:
            return None
        events = self._events(scan_id)
        audit = AuditLog(self._audit_sink(scan_id))
        killswitch = KillSwitch(str(scan_id), self._redis)
        state = RunState()
        try:
            await events.emit(MODULE, "active.event.started")
            await self._execute(scan, verification, fingerprint, audit, killswitch, events, state)
        except ScanAborted as exc:
            state.abort = exc.reason
        except AuditWriteError:
            state.abort = AbortReason.ERROR
        except Exception as exc:
            logger.error("Faz 3 taraması hata verdi (%s)", type(exc).__name__)
            state.abort = AbortReason.ERROR
        finally:
            # Her yolda (başarı/hata/iptal, worker iptali dahil): kasa imha edilir ve doğrulanır
            state.vault = await self._destroy_vault(scan_id)
        if state.abort is None and killswitch.reason is not None:
            state.abort = killswitch.reason
        await events.emit(
            MODULE,
            "active.event.aborted" if state.abort else "active.event.finished",
            **({"reason": state.abort.value} if state.abort else {}),
        )
        return await self._finish(scan_id, audit, state)

    async def _save_progress(self, scan_id: uuid.UUID, progress: dict[str, Any]) -> None:
        """Müşterinin gördüğü ilerleme (aşama, kaçıncı test). Yazılamazsa tarama durmaz: ilerleme
        yardımcıdır, sonuç değildir. Test kimliği dışında hedefe dair bir şey yazılmaz."""
        try:
            async with self._sm() as session:
                scan = await session.get(Scan, scan_id)
                if scan is not None:
                    scan.progress = progress
                    await session.commit()
        except Exception as exc:
            logger.warning("Faz 3 ilerlemesi yazılamadı (%s)", type(exc).__name__)

    async def _destroy_vault(self, scan_id: uuid.UUID) -> str:
        if self._vault is None:
            return VAULT_NONE
        if await self._vault.destroy(str(scan_id)):
            return VAULT_DESTROYED
        logger.error("Faz 3 oturum kasası imha doğrulanamadı; anahtar TTL ile düşecek")
        return VAULT_DESTROY_FAILED

    async def _load_sessions(self, scan: Scan, ctx: ActiveContext, state: RunState) -> None:
        """Seviye B: kasadan oturumları açar. Kapsam dışı bir origin'e bağlı oturum hiç kullanılmaz
        (geçersiz sayılır). Durumlar kurulum doğrulamasından (B2.2) gelir."""
        options = scan.options or {}
        ctx.b_skipped_by_user = bool(options.get("b_skipped"))
        if ctx.b_skipped_by_user or self._vault is None:
            return
        try:
            sessions = await self._vault.get(str(scan.id))
        except VaultError as exc:
            logger.warning("Faz 3 oturum kasası açılamadı (%s)", type(exc).__name__)
            sessions = {}
        states = options.get("sessions") or {}
        for account, session in sessions.items():
            in_scope = all(ctx.scope.contains(parse_origin(o)) for o in session.origins)
            known = states.get(account, SessionState.VALID.value)
            valid = in_scope and known == SessionState.VALID.value
            ctx.session_state[account] = SessionState.VALID if valid else SessionState.INVALID
            if valid:
                ctx.sessions[account] = session
        state.redact_terms = redaction_terms(sessions)

    async def _start(
        self, scan_id: uuid.UUID
    ) -> tuple[Scan | None, OwnershipVerification | None, dict[str, Any]]:
        async with self._sm() as session:
            scan = await session.get(Scan, scan_id)
            if scan is None or scan.phase != 3 or scan.status != ScanStatus.QUEUED:
                return None, None, {}
            scan.status = ScanStatus.RUNNING
            scan.started_at = utcnow()
            scan.progress = {"stage": "ownership"}
            await session.commit()
            verification = (
                await session.get(OwnershipVerification, scan.ownership_id)
                if scan.ownership_id
                else None
            )
            fingerprint = await _fingerprint(session, scan.target_label)
            ids = [uuid.UUID(b["id"]) for b in (scan.options or {}).get("backends") or []]
            rows = (
                (
                    await session.scalars(
                        select(BackendVerification).where(BackendVerification.id.in_(ids))
                    )
                ).all()
                if ids
                else []
            )
            # Tarama başında hâlâ geçerli olan kanıtlar (kayıt silinmiş/süresi dolmuş olanlar düşer)
            self._backends = [
                b
                for b in rows
                if b.status == OwnershipStatus.VERIFIED and aware(b.expires_at) > utcnow()
            ]
            return scan, verification, fingerprint

    async def _execute(
        self,
        scan: Scan,
        verification: OwnershipVerification | None,
        fingerprint: dict[str, Any],
        audit: AuditLog,
        killswitch: KillSwitch,
        events: EventSink,
        state: RunState,
    ) -> None:
        s = self._s
        await killswitch.check()  # kuyruktayken iptal edildiyse hedefe hiç dokunma
        reason = await reverify(
            verification,
            self._dns,
            s.phase3_ownership_ttl_h,
            audit.dns,
            self._ownership_get(verification, audit),
        )
        if reason is not None:
            raise ScanAborted(reason)
        scope = Scope.from_json(scan.scope)
        if verification is None:
            raise ScanAborted(AbortReason.OWNERSHIP_REVOKED)
        listed = _backend_scope_sets(
            verification.origin,
            [
                (str(b.get("kind")), str(b.get("ref")))
                for b in (scan.options or {}).get("backends") or []
            ],
        )
        current = (
            {str(o) for o in scope.origins},
            {(str(o), p) for o, p in scope.paths},
        )
        # Onay anında eklenen, doğrulanmış alan adının alt alan adları (girişte oturumun gittiği
        # API host'ları): DNS sahipliği her taramada yeniden doğrulandığı için kapsamda kalır
        same_site = {o for o in current[0] if same_site_origin(o, verification.subdomain_root)}
        listed[0].update(same_site)
        if (
            verification.origin not in current[0]
            or not current[0] <= listed[0]
            or not current[1] <= listed[1]
        ):
            # Kapsam yalnızca doğrulanmış site + onay anında kanıtlı backend'ler olabilir
            raise ScanAborted(AbortReason.OWNERSHIP_REVOKED)
        # Tarama başında hâlâ geçerli backend kanıtları; kanıtı düşen backend kapsamdan da çıkar
        allowed = _backend_scope_sets(
            verification.origin, [(b.kind, b.ref) for b in self._backends]
        )
        allowed[0].update(same_site)
        scope = Scope(
            sorted(current[0] & allowed[0]),
            sorted(current[1] & allowed[1]),
        )
        await events.emit(MODULE, "active.event.ownership_ok")
        await self._save_progress(scan.id, {"stage": "discovery"})

        budget = Budget(s.phase3_max_requests, s.phase3_max_total_bytes, s.phase3_scan_timeout_s)
        health = TargetHealth(s.phase3_unhealthy_5xx_streak, s.phase3_latency_backoff_factor)
        async with self._http_factory(scope) as http:
            client = ActiveClient(
                http=http,
                scope=scope,
                scan_id=str(scan.id),
                user_agent=s.bot_user_agent,
                budget=budget,
                health=health,
                killswitch=killswitch,
                audit=audit,
                pacer=Pacer(s.phase3_rps, s.phase3_min_rps),
                max_connections=s.phase3_max_connections,
                max_response_bytes=s.phase3_max_response_bytes,
            )
            options = scan.options or {}
            write_kinds = frozenset(
                kind for kind in ("baas", "api") if options.get(f"write_{kind}")
            )
            guard = MutationGuard(
                client,
                self._mutation_log(scan.id),
                str(scan.id),
                allowed_kinds=write_kinds,
                dry_run=self._dry_run,
            )
            ctx = ActiveContext(
                scan_id=str(scan.id),
                scope=scope,
                level=scan.level or "A",
                fingerprint=fingerprint,
                client=client,
                mutations=guard,
                events=events,
                write_kinds=write_kinds,
                site_origin=verification.origin,
                canary=(
                    CanaryStore(self._redis, s.phase3_canary_domain)  # type: ignore[arg-type]
                    if s.phase3_canary_domain and self._redis is not None
                    else None
                ),
            )
            if "B" in ctx.level:
                ctx.check_url = options.get("check_url")
                await self._load_sessions(scan, ctx, state)
            # A taramasında B testleri hiç yok (rapor dahil); A+B'de B'ler oturuma göre çalışır
            candidates = [c for c in self._registry.all() if c.level == "A" or "B" in ctx.level]
            if options.get("b_only"):
                # B ücretsiz tekrarı (B2.7): A zaten koştu; yalnızca giriş yapmış testler
                candidates = [c for c in candidates if c.level == "B"]
            state.levels = {c.id: c.level for c in candidates}
            state.results = {
                c.id: CheckResult(c.pack, CheckStatus.SKIPPED, SkipReason.SCAN_STOPPED)
                for c in candidates
            }
            watchdog = asyncio.create_task(self._watchdog(killswitch, verification, audit, budget))
            try:
                async with asyncio.timeout(budget.remaining_s()):
                    if needs_discovery(candidates, ctx.level):
                        ctx.discovery = await discover(
                            client,
                            ctx.site_origin,
                            s.phase3_discovery_max_scripts,
                            s.phase3_discovery_max_endpoints,
                        )
                        apk_urls = apk_endpoint_urls(
                            list((fingerprint.get("apk") or {}).get("paths") or []),
                            ctx.site_origin,
                            s.phase3_auth_unsafe_path_words,
                            s.phase3_discovery_max_endpoints,
                        )
                        web_urls, offsite_hosts = passive_endpoint_urls(
                            list(fingerprint.get("web") or []),
                            ctx.site_origin,
                            client.scope.is_in_scope,
                            site_registrable(ctx.site_origin),
                            s.phase3_auth_unsafe_path_words,
                            s.phase3_discovery_max_endpoints,
                        )
                        seeded = len(apk_urls) + len(web_urls)
                        ctx.discovery.endpoints = list(
                            dict.fromkeys(ctx.discovery.endpoints + apk_urls + web_urls)
                        )[: max(s.phase3_discovery_max_endpoints, seeded)]
                        await self._verify_backends(ctx)
                        state.discovery = {
                            **ctx.discovery.summary(),
                            "backends": dict(ctx.backend_status),
                            "apk_endpoints": len(apk_urls),
                            "web_endpoints": len(web_urls),
                            "offsite_hosts": offsite_hosts,
                        }
                        if "B" in ctx.level and ctx.valid_accounts():
                            accounts = await self._discover_accounts(ctx, scan)
                            state.discovery["accounts"] = accounts
                    to_run, decided = select_checks(candidates, ctx)
                    to_run.sort(key=lambda c: (c.order, c.id))
                    state.results.update(decided)
                    await self._run_checks(to_run, ctx, killswitch, events, state)
                    if "B" in ctx.level and not options.get("b_only"):
                        await self._rerun_authed(to_run, ctx, killswitch, state)
            except TimeoutError as exc:
                raise ScanAborted(AbortReason.TIMEOUT) from exc
            finally:
                watchdog.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watchdog
                await self._save_progress(scan.id, {"stage": "cleanup"})
                # Her yolda: oluşturulan test kayıtlarını geri al ve doğrula
                state.orphans = await run_cleanup(guard)
                state.plan = guard.plan.to_json()
                state.surface_input = {
                    "site_origin": ctx.site_origin,
                    "discovery": discovery_view(ctx.discovery),
                    "backend_status": dict(ctx.backend_status),
                    "verified_backends": sorted(ctx.verified_backends),
                    "untested_parts": {k: list(v) for k, v in ctx.untested_parts.items()},
                }
                if state.orphans:
                    await events.emit(MODULE, "active.event.orphans", count=len(state.orphans))

    async def _discover_accounts(self, ctx: ActiveContext, scan: Scan) -> dict[str, Any]:
        """Seviye B (§4): her geçerli oturumla canlılık, kimlik, uçlar ve KENDİ kayıtları.
        Düşmüş oturum burada "süresi doldu" olur; özet yalnızca sayılardır."""
        s = self._s
        clients = {a: ctx.authed(a) for a in ctx.valid_accounts()}
        finder = AccountDiscovery(
            clients,
            {a: ctx.sessions[a] for a in clients},
            site_origin=ctx.site_origin,
            check_url=ctx.check_url,
            endpoints=ctx.discovery.endpoints,
            supabase=ctx.supabase,
            owner_fields=s.phase3_owner_fields,
            unsafe_words=s.phase3_auth_unsafe_path_words,
            max_endpoints=s.phase3_auth_discovery_max_endpoints,
            max_items=s.phase3_auth_discovery_max_items,
            max_scripts=s.phase3_discovery_max_scripts,
            plan_fields=s.phase3_plan_fields,
            free_values=s.phase3_free_plan_values,
        )
        for account in list(clients):
            if not await finder.alive(account):
                ctx.session_state[account] = SessionState.EXPIRED
                del clients[account]
        views = await finder.run()
        await finder.verify_items(views)
        ctx.account_views = views
        return {
            a: views[a].summary() if a in views else {"state": ctx.session_state[a].value}
            for a in ctx.session_state
        }

    async def _verify_backends(self, ctx: ActiveContext) -> None:
        """Vendor backend kanıtını tarama başında yeniden kontrol eder (anahtar keşiften, bellekte).
        Tutmayan backend'in testleri "atlandı" olur."""
        function = self._s.phase3_supabase_verify_function

        async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
            response = await ctx.client.get(url, headers=headers)
            return response.status, response.text()

        verified: set[str] = set()
        for backend in self._backends:
            if backend.kind == "firebase":
                error = await check_firebase(
                    get, backend.ref, self._s.phase3_firebase_proof_path, backend.token
                )
                if error is None:
                    verified.add("firebase")
                    found = next(
                        (p for p in ctx.discovery.firebase if p.project_id == backend.ref), None
                    )
                    ctx.firebase.append(found or FirebaseProject(backend.ref))
                    ctx.backend_status["firebase"] = "verified"
                elif ctx.backend_status.get("firebase") != "verified":
                    ctx.backend_status["firebase"] = error
                continue
            if backend.kind != "supabase":
                continue
            project = next((p for p in ctx.discovery.supabase if p.ref == backend.ref), None)
            key = project.anon_key if project else None
            error = await check_supabase(get, backend.origin, key, function, backend.token)
            if error is None and project is not None:
                verified.add("supabase")
                ctx.supabase.append(project)
                ctx.backend_status["supabase"] = "verified"
            elif ctx.backend_status.get("supabase") != "verified":
                ctx.backend_status["supabase"] = error or KEY_REQUIRED
        ctx.verified_backends = frozenset(verified)

    async def _run_checks(
        self,
        checks: list[ActiveCheck],
        ctx: ActiveContext,
        killswitch: KillSwitch,
        events: EventSink,
        state: RunState,
    ) -> None:
        errors = 0
        total = len(checks)
        for index, check in enumerate(checks):
            await killswitch.check()
            await self._save_progress(
                uuid.UUID(ctx.scan_id),
                {
                    "stage": "checks",
                    "done": index,
                    "total": total,
                    "current": check.id,
                    "pack": check.pack,
                },
            )
            if (skip := session_skip(check, ctx)) is not None:
                # Oturum tarama sırasında düştü: yeniden sorulmaz, kalan B testleri atlanır (§2.3)
                state.results[check.id] = CheckResult(check.pack, CheckStatus.SKIPPED, skip)
                continue
            await events.emit(MODULE, "active.event.check_started", check=check.id)
            ctx.current_check = check.id
            result = CheckResult(check.pack, CheckStatus.SAFE)
            try:
                found = [f for f in await check.run(ctx) if f.check_id == check.id]
            except CheckOutcomeSignal as signal:
                result.status, result.reason = signal.status, signal.reason
                found = []
            except (ScanAborted, AuditWriteError):
                raise
            except Exception as exc:
                logger.warning("Faz 3 check başarısız: %s (%s)", check.id, type(exc).__name__)
                result.status, result.reason = CheckStatus.ERROR, type(exc).__name__
                found = []
                errors += 1
                if errors >= self._s.phase3_max_check_errors:
                    state.results[check.id] = result
                    raise ScanAborted(AbortReason.TOO_MANY_ERRORS) from exc
            finally:
                result.untested = ctx.untested_parts.get(check.id, [])
                ctx.current_check = None
            if found:
                result.status, result.findings = CheckStatus.VULNERABLE, len(found)
            state.results[check.id] = result
            state.findings += [(check, f) for f in found]

    async def _rerun_authed(
        self,
        checks: list[ActiveCheck],
        ctx: ActiveContext,
        killswitch: KillSwitch,
        state: RunState,
    ) -> None:
        """B2.6: işaretli A testleri giriş yapmış hâlde, giriş yapınca bulunan uçlar da eklenerek
        tekrar koşar. Yalnızca oturumsuz turda OLMAYAN bulgular eklenir (`as_account`). Hata ya da
        "uygulanamaz" tekrar turunda sonucu değiştirmez."""
        valid = ctx.valid_accounts()
        if not valid:
            return
        account = valid[0]
        endpoints = list(
            dict.fromkeys(
                [u for a in valid if a in ctx.account_views for u in ctx.account_views[a].endpoints]
                + ctx.discovery.endpoints
            )
        )
        authed = dataclasses.replace(
            ctx,
            client=SessionInjectingClient(ctx.client, ctx.sessions[account]),  # type: ignore[arg-type]
            discovery=dataclasses.replace(ctx.discovery, endpoints=endpoints),
            untested_parts={},
        )
        reruns = [
            c
            for c in checks
            if c.authed_rerun
            and (r := state.results.get(c.id)) is not None
            and r.status in (CheckStatus.SAFE, CheckStatus.VULNERABLE)
        ]
        for index, check in enumerate(reruns):
            result = state.results[check.id]
            await killswitch.check()
            await self._save_progress(
                uuid.UUID(ctx.scan_id),
                {
                    "stage": "authed",
                    "done": index,
                    "total": len(reruns),
                    "current": check.id,
                    "pack": check.pack,
                },
            )
            authed.current_check = check.id
            try:
                found = [f for f in await check.run(authed) if f.check_id == check.id]
            except CheckOutcomeSignal:
                continue
            except (ScanAborted, AuditWriteError):
                raise
            except Exception as exc:
                logger.warning("oturumlu tekrar başarısız: %s (%s)", check.id, type(exc).__name__)
                continue
            seen = {_finding_key(f) for c, f in state.findings if c.id == check.id}
            new = [f for f in found if _finding_key(f) not in seen]
            for finding in new:
                finding.evidence["as_account"] = account
                state.findings.append((check, finding))
            if new:
                result.status = CheckStatus.VULNERABLE
                result.findings += len(new)
                result.authed_findings = len(new)

    def _ownership_get(
        self, verification: OwnershipVerification | None, audit: AuditLog
    ) -> ProofGet | None:
        """Dosya/meta etiketiyle kanıtlanmış sahiplik için yeniden kontrol isteği: taramanın
        egress proxy'si (SSRF + kapsam = yalnızca doğrulanmış origin) üzerinden, yönlendirmesiz,
        denetim kaydına yazılarak. DNS yönteminde None."""
        if verification is None or verification.method not in HTTP_METHODS:
            return None
        factory, origin, user_agent = (
            self._http_factory,
            verification.origin,
            self._s.bot_user_agent,
        )

        async def get(url: str) -> tuple[int, str, str | None]:
            started = time.monotonic()
            async with factory(Scope([origin])) as http:
                response = await http.get(
                    url, headers={"User-Agent": user_agent}, follow_redirects=False
                )
            content = response.content[:META_MAX_BYTES]
            await audit.http(
                "GET",
                url,
                response.status_code,
                int((time.monotonic() - started) * 1000),
                len(response.content),
            )
            text = content.decode(response.encoding or "utf-8", errors="replace")
            return response.status_code, text, response.headers.get("location")

        return get

    async def _watchdog(
        self,
        killswitch: KillSwitch,
        verification: OwnershipVerification | None,
        audit: AuditLog,
        budget: Budget,
    ) -> None:
        """Kullanıcı iptali, süre ve uzun taramada periyodik sahiplik kontrolü."""
        last_check = time.monotonic()
        while not killswitch.tripped:
            await asyncio.sleep(WATCHDOG_TICK_S)
            await killswitch.poll()
            if budget.remaining_s() <= 0:
                killswitch.trip(AbortReason.TIMEOUT)
            if time.monotonic() - last_check >= self._s.phase3_reverify_interval_s:
                last_check = time.monotonic()
                try:
                    reason = await reverify(
                        verification,
                        self._dns,
                        self._s.phase3_ownership_ttl_h,
                        audit.dns,
                        self._ownership_get(verification, audit),
                    )
                except AuditWriteError:
                    reason = AbortReason.ERROR
                if reason is not None:
                    killswitch.trip(reason)

    async def _finish(self, scan_id: uuid.UUID, audit: AuditLog, state: RunState) -> ScanStatus:
        status = ScanStatus.FAILED if state.abort == AbortReason.ERROR else ScanStatus.DONE
        summary = summarize(
            (f.severity for _, f in state.findings),
            self._s.phase3_score_penalties,
            self._s.phase3_score_critical_cap,
        )
        # Kapsam: hiç uç bulunamadıysa "açık bulunmadı" güvenli demek değildir (rapor başlığı)
        if state.discovery:  # keşif çalıştıysa (atıl taramada yok)
            summary["endpoints"] = int(state.discovery.get("endpoints") or 0)
            summary["apk_endpoints"] = int(state.discovery.get("apk_endpoints") or 0)
            summary["web_endpoints"] = int(state.discovery.get("web_endpoints") or 0)
            # Aynı alan adının doğrulanmamış host'ları: istek atılmadı, ayrıca doğrulanmalı
            summary["offsite_hosts"] = list(state.discovery.get("offsite_hosts") or [])
        async with self._sm() as session:
            scan = await session.get(Scan, scan_id)
            assert scan is not None
            for check, finding in state.findings:
                session.add(
                    FindingRow(
                        scan_id=scan_id,
                        check_id=finding.check_id,
                        severity=finding.severity,
                        category=finding.category,
                        evidence=pg_json(redact(finding.evidence, state.redact_terms)),
                        source_phase=3,
                        module=check.pack,
                    )
                )
            raw = state.surface_input or {}
            audit_rows = (
                await session.scalars(select(ActiveAudit).where(ActiveAudit.scan_id == scan_id))
            ).all()
            surface = build_surface(
                mode="active",
                site_origin=str(raw.get("site_origin") or scan.target_label),
                discovery=raw.get("discovery"),
                findings=[finding for _, finding in state.findings],
                audit=[
                    {"method": row.method, "url_template": row.url_template, "status": row.status}
                    for row in audit_rows
                ],
                results=state.results,
                backend_status=raw.get("backend_status"),
                verified_backends=raw.get("verified_backends") or [],
                untested_parts=raw.get("untested_parts"),
                second_hosts=await _latest_second_hosts(session, scan.target_label),
            ).to_json()
            scan.meta = {
                **(scan.meta or {}),
                "phase3": pg_json(
                    redact(
                        {
                            "surface": surface,
                            "audit": audit.summary(),
                            "results": {
                                cid: {
                                    **r.to_json(),
                                    **({"level": "B"} if state.levels.get(cid) == "B" else {}),
                                }
                                for cid, r in sorted(state.results.items())
                            },
                            "groups": group_results(state.results),
                            "summary": summary,
                            "discovery": state.discovery,
                            "orphans": [o.to_json() for o in state.orphans],
                            "dry_run_plan": state.plan,
                            "vault": state.vault,
                        },
                        state.redact_terms,
                    )
                ),
            }
            scan.score = summary["score"]
            scan.abort_reason = state.abort.value if state.abort else None
            scan.error_code = "phase3_error" if status == ScanStatus.FAILED else None
            scan.status = status
            scan.finished_at = utcnow()
            await session.commit()
        return status


async def _latest_second_hosts(session: AsyncSession, origin: str) -> list[Any]:
    """Faz 2 raporundaki ikinci adres satırları. Yalnızca okunur; o host'a istek gitmez."""
    scan = await session.scalar(
        select(Scan)
        .where(
            Scan.target_label == origin,
            Scan.target_type == TargetType.WEB,
            Scan.phase == 2,
            Scan.status == ScanStatus.DONE,
        )
        .order_by(Scan.finished_at.desc())
        .limit(1)
    )
    if scan is None:
        return []
    hosts = (scan.meta or {}).get("second_hosts")
    return list(hosts) if isinstance(hosts, list) else []


async def _fingerprint(session: AsyncSession, origin: str) -> dict[str, Any]:
    """Aynı origin'in en son tamamlanmış Faz 1/2 taramasının tespitleri (paket seçimi için).
    Yoksa boş: jenerik paket yine çalışır."""
    scan = await latest_passive_scan(session, origin)
    if scan is None:
        return {}
    meta = scan.meta or {}
    out: dict[str, Any] = {
        "source_scan_id": str(scan.id),
        "source_phase": scan.phase,
        "platform": meta.get("platform"),
        "framework": meta.get("framework"),
        "detected": {k: v for k, v in meta.items() if k in ("supabase", "firebase", "backends")},
    }
    apk = await linked_apk(session, scan, origin)
    if apk:
        out["apk"] = apk
    web = web_endpoints(meta)
    if web:
        out["web"] = web
    return out


def site_registrable(origin: str) -> str:
    """Kapsam dışı uçları ayırmak için sitenin alan adı. Ortak barındırmada (x.vercel.app) host'un
    kendisi: aynı platformdaki başka uygulamalar "senin alan adın" sayılmaz."""
    host = (urlsplit(origin).hostname or "").lower()
    return host if is_shared_hosting(host) else registered_domain(host)


def _finding_key(finding: Finding) -> str:
    """Aynı açığın iki turda iki kez sayılmaması için: yol/parametre/yöntem/tür."""
    evidence = finding.evidence
    return json.dumps(
        {k: evidence.get(k) for k in ("path", "param", "method", "kinds", "url") if k in evidence},
        sort_keys=True,
        default=str,
    )
