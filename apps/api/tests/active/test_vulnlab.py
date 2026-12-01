"""A1.10 ön doğrulaması: jenerik paketin TAMAMI, açıkları taklit eden demo sitenin (deploy/vuln-site)
iki yüzüne karşı, süreç içinde (ASGI taşıması, ağ yok) çalışır.

- `vuln.` yüzü: taklit edilen her açık bulunmalı.
- `secure.` yüzü: HİÇBİR bulgu çıkmamalı (yanlış pozitif yok).
Ayrıca yazma testlerinden sonra hiçbir yetim test kaydı kalmamalı.
"""

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from launchcheck.active.audit import AuditLog, MemoryAuditSink
from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import discover
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.client import ActiveClient, Pacer
from launchcheck.active.engine.health import TargetHealth
from launchcheck.active.engine.killswitch import KillSwitch
from launchcheck.active.model import load_active_packs
from launchcheck.active.mutation.cleanup import run_cleanup
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.ownership.scope import Scope
from launchcheck.active.results import CheckOutcomeSignal
from launchcheck.config import get_settings
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, UA, NoSleep

APP_PATH = Path(__file__).resolve().parents[4] / "deploy" / "vuln-site" / "app.py"
# Taklit edilmeyen ya da bu ortamda doğrulanamayanlar: Host başlığı (Caddy yönlendirir),
# SSRF (kanarya yalnızca sunucuda)
NOT_SIMULATED = {"active.generic.host_header_injection", "active.generic.ssrf"}


def _load_app() -> Any:
    if str(APP_PATH.parent) not in sys.path:  # app.py yanındaki demo_app'i içe aktarır
        sys.path.insert(0, str(APP_PATH.parent))
    spec = importlib.util.spec_from_file_location("vuln_site_app", APP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_injection_sleep_s", 0.3)


async def scan_face(face: str) -> tuple[dict[str, str], list[Any], MemoryMutationLog]:
    origin = f"https://{face}.sonoyun.space"
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=_load_app()), follow_redirects=False)
    client = ActiveClient(
        http=http,
        scope=Scope([origin]),
        scan_id=SCAN_ID,
        user_agent=UA,
        budget=Budget(3000, 50 * 1024 * 1024, 600),
        health=TargetHealth(50, 100.0),
        killswitch=KillSwitch(SCAN_ID),
        audit=AuditLog(MemoryAuditSink()),
        pacer=Pacer(10_000, 1, sleep=NoSleep()),
        max_connections=4,
        max_response_bytes=1024 * 1024,
    )
    log = MemoryMutationLog()
    guard = MutationGuard(
        client, log, SCAN_ID, allowed_kinds=frozenset({"baas", "api"}), dry_run=False
    )
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        site_origin=origin,
    )
    ctx.discovery = await discover(client, origin, 10, 40)
    statuses: dict[str, str] = {}
    findings = []
    for check in load_active_packs().all():
        if check.pack != "generic":
            continue
        ctx.current_check = check.id
        try:
            found = await check.run(ctx)
        except CheckOutcomeSignal as signal:
            statuses[check.id] = signal.status.value
            continue
        statuses[check.id] = "vulnerable" if found else "safe"
        findings += found
    orphans = await run_cleanup(guard)
    assert orphans == [], orphans
    await http.aclose()
    return statuses, findings, log


async def test_vuln_face_every_simulated_hole_is_found() -> None:
    statuses, findings, log = await scan_face("vuln")
    expected = {
        c.id for c in load_active_packs().all() if c.pack == "generic" and c.id not in NOT_SIMULATED
    }
    missing = sorted(cid for cid in expected if statuses.get(cid) != "vulnerable")
    assert missing == [], {cid: statuses.get(cid) for cid in missing}
    assert all(row["status"] == "done" for row in log.rows.values())  # sentinel'ler temizlendi
    sql = next(f for f in findings if f.check_id == "active.generic.inj_sql")
    assert sql.evidence["dbms"] == "PostgreSQL"


async def test_secure_face_has_no_false_positives() -> None:
    statuses, findings, _ = await scan_face("secure")
    vulnerable = {cid: s for cid, s in statuses.items() if s == "vulnerable"}
    assert vulnerable == {}, json.dumps([f.evidence for f in findings], ensure_ascii=False)[:2000]
