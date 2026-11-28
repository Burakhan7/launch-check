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
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.audit import AuditLog, AuditSink, AuditWriteError, DbAuditSink
from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.client import ActiveClient, Pacer, open_http
from launchcheck.active.engine.health import TargetHealth
from launchcheck.active.engine.killswitch import AbortRedis, KillSwitch
from launchcheck.active.errors import AbortReason, ScanAborted
from launchcheck.active.model import ActiveCheck, ActiveRegistry
from launchcheck.active.mutation.cleanup import Orphan, run_cleanup
from launchcheck.active.mutation.guard import DbMutationLog, MutationGuard, MutationLogSink
from launchcheck.active.ownership.scope import Scope
from launchcheck.active.ownership.verify import reverify
from launchcheck.checks.base import Finding, TargetType
from launchcheck.config import Settings
from launchcheck.db.models import (
    FindingRow,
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


class SkipReason:
    NOT_APPLICABLE = "not_applicable"
    APPLIES_WHEN_ERROR = "applies_when_error"
    LEVEL_B_NOT_ALLOWED = "level_b_not_allowed"
    MUTATION_CONSENT_MISSING = "mutation_consent_missing"


@dataclass
class Selection:
    run: list[ActiveCheck] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)


def select_checks(
    checks: list[ActiveCheck], ctx: ActiveContext, allow_mutations: bool
) -> Selection:
    out = Selection()
    for check in checks:
        if check.level == "B" and "B" not in ctx.level:
            out.skipped[check.id] = SkipReason.LEVEL_B_NOT_ALLOWED
            continue
        if check.mutates and not allow_mutations:
            out.skipped[check.id] = SkipReason.MUTATION_CONSENT_MISSING
            continue
        try:
            applies = check.applies_when(ctx)
        except Exception as exc:
            logger.warning("applies_when hata: %s (%s)", check.id, type(exc).__name__)
            out.skipped[check.id] = SkipReason.APPLIES_WHEN_ERROR
            continue
        if applies:
            out.run.append(check)
        else:
            out.skipped[check.id] = SkipReason.NOT_APPLICABLE
    return out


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
    failed: list[str] = field(default_factory=list)
    ran: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    orphans: list[Orphan] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    abort: AbortReason | None = None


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
    ) -> None:
        self._sm = sessionmaker
        self._s = settings
        self._dns = dns
        self._registry = registry
        self._http_factory = http_factory
        self._redis = redis
        self._audit_sink = audit_sink or (lambda sid: DbAuditSink(sessionmaker, sid))
        self._mutation_log = mutation_log or (lambda sid: DbMutationLog(sessionmaker, sid))
        self._events = events or (lambda sid: DbEventSink(sessionmaker, sid))
        self._dry_run = dry_run

    async def run(self, scan_id: uuid.UUID) -> ScanStatus | None:
        scan, verification, fingerprint = await self._start(scan_id)
        if scan is None:
            return None
        events = self._events(scan_id)
        audit = AuditLog(self._audit_sink(scan_id))
        killswitch = KillSwitch(str(scan_id), self._redis)
        state = RunState()
        await events.emit(MODULE, "active.event.started")
        try:
            await self._execute(scan, verification, fingerprint, audit, killswitch, events, state)
        except ScanAborted as exc:
            state.abort = exc.reason
        except AuditWriteError:
            state.abort = AbortReason.ERROR
        except Exception as exc:
            logger.error("Faz 3 taraması hata verdi (%s)", type(exc).__name__)
            state.abort = AbortReason.ERROR
        if state.abort is None and killswitch.reason is not None:
            state.abort = killswitch.reason
        await events.emit(
            MODULE,
            "active.event.aborted" if state.abort else "active.event.finished",
            **({"reason": state.abort.value} if state.abort else {}),
        )
        return await self._finish(scan_id, audit, state)

    async def _start(
        self, scan_id: uuid.UUID
    ) -> tuple[Scan | None, OwnershipVerification | None, dict[str, Any]]:
        async with self._sm() as session:
            scan = await session.get(Scan, scan_id)
            if scan is None or scan.phase != 3 or scan.status != ScanStatus.QUEUED:
                return None, None, {}
            scan.status = ScanStatus.RUNNING
            scan.started_at = utcnow()
            await session.commit()
            verification = (
                await session.get(OwnershipVerification, scan.ownership_id)
                if scan.ownership_id
                else None
            )
            fingerprint = await _fingerprint(session, scan.target_label)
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
        reason = await reverify(verification, self._dns, s.phase3_ownership_ttl_h, audit.dns)
        if reason is not None:
            raise ScanAborted(reason)
        scope = Scope.from_json(scan.scope)
        if verification is None or {str(o) for o in scope.origins} != {verification.origin}:
            # Kapsam, doğrulanan origin'den başka bir şey içeremez
            raise ScanAborted(AbortReason.OWNERSHIP_REVOKED)
        await events.emit(MODULE, "active.event.ownership_ok")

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
            allow_mutations = bool((scan.options or {}).get("allow_mutations"))
            guard = MutationGuard(
                client,
                self._mutation_log(scan.id),
                str(scan.id),
                allowed=allow_mutations,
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
            )
            selection = select_checks(self._registry.all(), ctx, allow_mutations)
            state.skipped = selection.skipped
            watchdog = asyncio.create_task(self._watchdog(killswitch, verification, audit, budget))
            try:
                async with asyncio.timeout(budget.remaining_s()):
                    await self._run_checks(selection.run, ctx, killswitch, events, state)
            except TimeoutError as exc:
                raise ScanAborted(AbortReason.TIMEOUT) from exc
            finally:
                watchdog.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watchdog
                # Her yolda: oluşturulan test kayıtlarını geri al ve doğrula
                state.orphans = await run_cleanup(guard)
                state.plan = guard.plan.to_json()
                if state.orphans:
                    await events.emit(MODULE, "active.event.orphans", count=len(state.orphans))

    async def _run_checks(
        self,
        checks: list[ActiveCheck],
        ctx: ActiveContext,
        killswitch: KillSwitch,
        events: EventSink,
        state: RunState,
    ) -> None:
        errors = 0
        for check in checks:
            await killswitch.check()
            await events.emit(MODULE, "active.event.check_started", check=check.id)
            try:
                found = await check.run(ctx)
            except (ScanAborted, AuditWriteError):
                raise
            except Exception as exc:
                logger.warning("Faz 3 check başarısız: %s (%s)", check.id, type(exc).__name__)
                state.failed.append(check.id)
                errors += 1
                if errors >= self._s.phase3_max_check_errors:
                    raise ScanAborted(AbortReason.TOO_MANY_ERRORS) from exc
                continue
            state.ran.append(check.id)
            state.findings += [(check, f) for f in found if f.check_id == check.id]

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
                        verification, self._dns, self._s.phase3_ownership_ttl_h, audit.dns
                    )
                except AuditWriteError:
                    reason = AbortReason.ERROR
                if reason is not None:
                    killswitch.trip(reason)

    async def _finish(self, scan_id: uuid.UUID, audit: AuditLog, state: RunState) -> ScanStatus:
        status = ScanStatus.FAILED if state.abort == AbortReason.ERROR else ScanStatus.DONE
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
                        evidence=finding.evidence,
                        source_phase=3,
                        module=check.pack,
                    )
                )
            scan.meta = {
                **(scan.meta or {}),
                "phase3": {
                    "audit": audit.summary(),
                    "checks": {"ran": state.ran, "failed": state.failed, "skipped": state.skipped},
                    "orphans": [o.to_json() for o in state.orphans],
                    "dry_run_plan": state.plan,
                },
            }
            scan.abort_reason = state.abort.value if state.abort else None
            scan.error_code = "phase3_error" if status == ScanStatus.FAILED else None
            scan.status = status
            scan.finished_at = utcnow()
            await session.commit()
        return status


async def _fingerprint(session: AsyncSession, origin: str) -> dict[str, Any]:
    """Aynı origin'in en son tamamlanmış Faz 1/2 taramasının tespitleri (paket seçimi için).
    Yoksa boş: jenerik paket yine çalışır."""
    scan = await session.scalar(
        select(Scan)
        .where(
            Scan.target_label == origin,
            Scan.target_type == TargetType.WEB,
            Scan.phase.in_([1, 2]),
            Scan.status == ScanStatus.DONE,
        )
        .order_by(Scan.phase.desc(), Scan.finished_at.desc())
        .limit(1)
    )
    if scan is None:
        return {}
    meta = scan.meta or {}
    return {
        "source_scan_id": str(scan.id),
        "source_phase": scan.phase,
        "platform": meta.get("platform"),
        "framework": meta.get("framework"),
        "detected": {k: v for k, v in meta.items() if k in ("supabase", "firebase", "backends")},
    }
