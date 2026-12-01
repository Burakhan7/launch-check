"""B2.8 ön doğrulaması: Seviye B'nin TAMAMI, taklit demo uygulamanın (deploy/vuln-site/demo_app.py)
iki yüzüne karşı, süreç içinde (ASGI, ağ yok): kurulumdaki oturum doğrulaması → kimlik doğrulamalı
keşif → bütün B testleri (okuma + yazma; "API yazma" onaylı) → temizlik.

- `vuln.`: her B testi açık bulmalı.
- `secure.`: hiçbir B testi açık bulmamalı (yanlış pozitif yok).
- İki yüzde de: yetim yok, demo veri ilk hâlinde (her değişiklik geri alındı).
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from launchcheck.active.audit import AuditLog, MemoryAuditSink
from launchcheck.active.auth.discovery import AccountDiscovery
from launchcheck.active.auth.setup import parse_credentials, validate_session
from launchcheck.active.auth.vault import AuthSession
from launchcheck.active.context import ActiveContext, SessionState
from launchcheck.active.discovery import discover
from launchcheck.active.engine.budget import Budget
from launchcheck.active.engine.client import ActiveClient, Pacer, no_cookie_jar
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

SITE_DIR = Path(__file__).resolve().parents[4] / "deploy" / "vuln-site"
B_CHECKS = {
    "active.authz.idor_read",
    "active.authz.idor_write",
    "active.authz.privilege_escalation",
    "active.authz.mass_assignment",
    "active.authz.paywall_bypass",
    "active.authz.session_not_invalidated",
    "active.jwt.tampered_identity",
}


def _load() -> tuple[Any, Any]:
    if str(SITE_DIR) not in sys.path:
        sys.path.insert(0, str(SITE_DIR))
    spec = importlib.util.spec_from_file_location("vuln_site_app_b", SITE_DIR / "app.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import demo_app

    return module.app, demo_app


async def login(http: httpx.AsyncClient, origin: str, email: str, password: str) -> str:
    response = await http.post(
        f"{origin}/app/api/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200
    assert "httponly" in response.headers["set-cookie"].lower()
    return str(response.json()["access_token"])


async def scan_face(face: str) -> tuple[dict[str, str], Any]:
    app, demo = _load()
    origin = f"https://{face}.sonoyun.space"
    # Üretimdeki gibi çerez saklamayan istemci (girişin httpOnly çerezi oturumsuz isteğe karışmasın)
    http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), follow_redirects=False, cookies=no_cookie_jar()
    )
    await http.post(f"{origin}/app/api/reset")
    check_url = f"{origin}/app/api/me"
    sessions: dict[str, AuthSession] = {}
    for account, email, password in (
        ("a", "demo-a@example.test", "demo-a-parola"),
        ("b", "demo-b@example.test", "demo-b-parola"),
    ):
        token = await login(http, origin, email, password)
        session = AuthSession(account, parse_credentials(origin, token, None, None))  # type: ignore[arg-type]

        async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
            r = await http.get(url, headers=headers)
            return r.status_code, r.text

        assert await validate_session(get, check_url, session) is None  # kurulum el sıkışması
        sessions[account] = session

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
    guard = MutationGuard(
        client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset({"api"}), dry_run=False
    )
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A+B",
        fingerprint={},
        client=client,
        mutations=guard,
        events=MemoryEventSink(),
        site_origin=origin,
        write_kinds=frozenset({"api"}),
    )
    ctx.sessions = sessions  # type: ignore[assignment]
    ctx.session_state = {a: SessionState.VALID for a in sessions}  # type: ignore[misc]
    ctx.check_url = check_url
    ctx.discovery = await discover(client, origin, 10, 40)
    s = get_settings()
    finder = AccountDiscovery(
        {a: ctx.authed(a) for a in sessions},  # type: ignore[arg-type]
        sessions,  # type: ignore[arg-type]
        site_origin=origin,
        check_url=check_url,
        endpoints=ctx.discovery.endpoints,
        supabase=[],
        owner_fields=s.phase3_owner_fields,
        unsafe_words=s.phase3_auth_unsafe_path_words,
        max_endpoints=s.phase3_auth_discovery_max_endpoints,
        max_items=s.phase3_auth_discovery_max_items,
        max_scripts=10,
        plan_fields=s.phase3_plan_fields,
        free_values=s.phase3_free_plan_values,
    )
    views = await finder.run()
    await finder.verify_items(views)
    ctx.account_views = views  # type: ignore[assignment]
    statuses: dict[str, str] = {}
    checks = sorted(
        (c for c in load_active_packs().all() if c.id in B_CHECKS), key=lambda c: (c.order, c.id)
    )
    for check in checks:
        ctx.current_check = check.id
        try:
            found = await check.run(ctx)
        except CheckOutcomeSignal as signal:
            statuses[check.id] = signal.status.value
            continue
        statuses[check.id] = "vulnerable" if found else "safe"
    assert await run_cleanup(guard) == []
    assert demo.NOTES == demo.SEED_NOTES and demo.PROFILES == demo.SEED_PROFILES  # geri alındı
    await http.aclose()
    return statuses, views


@pytest.fixture(autouse=True)
def _reset_demo_state() -> Any:
    yield
    if "demo_app" in sys.modules:
        sys.modules["demo_app"].REVOKED.clear()


async def test_vuln_face_every_b_check_finds_its_hole() -> None:
    statuses, views = await scan_face("vuln")
    assert {v.user_id for v in views.values()} == {"user-a", "user-b"}
    assert all(views[a].free_plan is True for a in views)
    missing = {cid: statuses.get(cid) for cid in B_CHECKS if statuses.get(cid) != "vulnerable"}
    assert missing == {}


async def test_secure_face_has_no_b_false_positives() -> None:
    statuses, views = await scan_face("secure")
    assert all(len(v.resources) >= 2 for v in views.values())  # not + profil keşfedildi
    vulnerable = {cid: s for cid, s in statuses.items() if s == "vulnerable"}
    assert vulnerable == {}
    assert statuses["active.authz.idor_read"] == "safe"  # gerçekten denendi, atlanmadı
