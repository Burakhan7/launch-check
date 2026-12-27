"""B2.2a: Seviye B kurulum el sıkışması — token yapıştırma, oturum doğrulama, tekrar/atla, A+B
taramasına tek kullanımlık devir (PHASE3-ASAMA2 §2.1, §2.2, §10 "Kurulum akışı")."""

import base64
import json
import os
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.auth.setup import (
    CHECK_URL_NOT_PROTECTED,
    CHECK_URL_OUT_OF_SCOPE,
    CHECK_URL_UNREACHABLE,
    CREDENTIALS_INVALID,
    SESSION_REJECTED,
    SetupError,
    check_url_in_scope,
    parse_credentials,
    validate_session,
)
from launchcheck.active.auth.vault import AuthSession, SessionVault, parse_vault_key
from launchcheck.config import get_settings
from launchcheck.db.models import Scan
from launchcheck.main import app
from tests.active.test_phase3_api import (  # noqa: F401 (fixture)
    p3,
    serve_proof,
    start,
    verified_id,
)
from tests.conftest import FakeRedis

SM = async_sessionmaker[AsyncSession]
SITE = "https://siten.com"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLWEtMTIzNDUifQ.c2lnbmF0dXJlLWEtZGVnZXJpLTEyMzQ1Njc4"
VAULT_KEY = base64.b64encode(os.urandom(32)).decode()


# --- yapıştırılan oturumu okuma


@pytest.mark.parametrize(
    ("authorization", "cookie", "expected"),
    [
        (JWT, None, [("header", "Authorization", f"Bearer {JWT}")]),  # şemasız JWT
        (f"Authorization: Bearer {JWT}", None, [("header", "Authorization", f"Bearer {JWT}")]),
        (
            None,
            "Cookie: sid=abc123def456; theme=dark",
            [("cookie", "sid", "abc123def456"), ("cookie", "theme", "dark")],
        ),
        (
            "Token opaque-api-token-1234",
            None,
            [("header", "Authorization", "Token opaque-api-token-1234")],
        ),
    ],
)
def test_parse_credentials(
    authorization: str | None, cookie: str | None, expected: list[Any]
) -> None:
    creds = parse_credentials(SITE, authorization, cookie, None)
    assert [(c.kind, c.name, c.value) for c in creds] == expected
    assert all(c.origin == SITE for c in creds)


@pytest.mark.parametrize(
    "kwargs",
    [
        {},  # hiçbir şey yok
        {"headers": {"Host": "kurban.com"}},  # taşıma başlığı
        {"headers": {"X-LaunchCheck-Scan": "x"}},  # kimliğimizi gizleme
        {"authorization": "Bearer abc\r\nX-Evil: 1"},  # başlık enjeksiyonu
        {"cookie": "bozuk-cerez-satiri"},
        {"headers": {f"X-H{i}": "v" for i in range(11)}},  # çok fazla parça
    ],
)
def test_parse_credentials_rejects(kwargs: dict[str, Any]) -> None:
    with pytest.raises(SetupError) as info:
        parse_credentials(
            SITE, kwargs.get("authorization"), kwargs.get("cookie"), kwargs.get("headers")
        )
    assert info.value.code == CREDENTIALS_INVALID


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        (f"{SITE}/api/me", True),
        ("https://abcdefghijklmnopqrst.supabase.co/auth/v1/user", True),  # kanıtlı backend
        ("http://siten.com/api/me", False),  # https değil
        ("https://kurban.com/api/me", False),
        ("https://user:pw@siten.com/api/me", False),
    ],
)
def test_check_url_scope(url: str, ok: bool) -> None:
    allowed = [SITE, "https://abcdefghijklmnopqrst.supabase.co"]
    if ok:
        assert check_url_in_scope(url, allowed).startswith("https://")
    else:
        with pytest.raises(SetupError) as info:
            check_url_in_scope(url, allowed)
        assert info.value.code == CHECK_URL_OUT_OF_SCOPE


# --- oturum doğrulama (§2.2): oturumlu ve oturumsuz karşılaştırma


def getter(anon: int, authed: int, seen: list[dict[str, str]] | None = None) -> Any:
    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        if seen is not None:
            seen.append(dict(headers))
        return (authed if headers else anon), "{}"

    return get


def jwt_session(origin: str = SITE) -> AuthSession:
    return AuthSession("a", parse_credentials(origin, JWT, None, None))


@pytest.mark.parametrize(
    ("anon", "authed"),
    [
        (401, 200),  # Express/Next.js API: /api/me
        (302, 200),  # sunucu tarafı oturum: /dashboard girişe yönlendirir
        (403, 200),  # Supabase /auth/v1/user
    ],
)
async def test_valid_session(anon: int, authed: int) -> None:
    seen: list[dict[str, str]] = []
    assert (
        await validate_session(getter(anon, authed, seen), f"{SITE}/api/me", jwt_session()) is None
    )
    assert seen[0] == {} and seen[1]["Authorization"] == f"Bearer {JWT}"


@pytest.mark.parametrize(
    ("anon", "authed", "error"),
    [
        (200, 200, CHECK_URL_NOT_PROTECTED),  # her yola index.html dönen SPA
        (401, 401, SESSION_REJECTED),  # süresi dolmuş token
        (302, 302, SESSION_REJECTED),  # oturumla da girişe yönlendiriyor
        (401, 500, CHECK_URL_UNREACHABLE),
    ],
)
async def test_invalid_session(anon: int, authed: int, error: str) -> None:
    assert await validate_session(getter(anon, authed), f"{SITE}/api/me", jwt_session()) == error


async def test_unreachable_check_url() -> None:
    async def boom(url: str, headers: dict[str, str]) -> tuple[int, str]:
        raise ConnectionError(f"bağlantı yok {headers}")

    assert await validate_session(boom, f"{SITE}/api/me", jwt_session()) == CHECK_URL_UNREACHABLE


# --- API akışı


@pytest.fixture
async def b3(
    p3: AsyncClient,  # noqa: F811 (içe aktarılan fixture)
    monkeypatch: pytest.MonkeyPatch,
    fake_redis: FakeRedis,
) -> AsyncIterator[AsyncClient]:
    settings = get_settings()
    monkeypatch.setattr(settings, "phase3_session_vault_key", VAULT_KEY)
    monkeypatch.setattr(settings, "phase3_tier_ab_enabled", True)
    saved = app.state.phase3_backend_get if hasattr(app.state, "phase3_backend_get") else None
    app.state.phase3_backend_get = getter(401, 200)
    yield p3
    app.state.phase3_backend_get = saved


def set_getter(get: Callable[..., Any]) -> None:
    app.state.phase3_backend_get = get


async def setup(c: AsyncClient, vid: str, url: str = f"{SITE}/api/me") -> dict[str, Any]:
    response = await c.post(
        "/api/phase3/sessions/start", json={"verification_id": vid, "check_url": url}
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


async def paste(c: AsyncClient, setup_id: str, account: str = "a", **body: Any) -> Any:
    return await c.post(
        f"/api/phase3/sessions/{setup_id}/token",
        json={"account": account, "authorization": JWT, **body},
    )


def no_secret_anywhere(redis: FakeRedis, *texts: str) -> None:
    blob = json.dumps(redis.values) + "".join(texts)
    assert JWT not in blob and JWT[:20] not in blob


async def test_file_ownership_does_not_cover_subdomains(
    b3: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dosyayla kanıtlanan siten.com için api.siten.com doğrulama adresi olamaz (DNS'te olur)."""
    data = await start(b3)
    serve_proof(monkeypatch, {data["http_file"]["url"]: (200, data["http_file"]["content"])})
    vid = data["verification_id"]
    check = await b3.post("/api/phase3/verify/check", json={"verification_id": vid})
    assert check.json()["method"] == "http_file"
    response = await b3.post(
        "/api/phase3/sessions/start",
        json={"verification_id": vid, "check_url": "https://api.siten.com/me"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "check_url_out_of_scope"
    same_host = await b3.post(
        "/api/phase3/sessions/start",
        json={"verification_id": vid, "check_url": "https://siten.com/api/me"},
    )
    assert same_host.status_code == 201, same_host.text


async def test_check_url_must_be_on_verified_site(b3: AsyncClient) -> None:
    vid = await verified_id(b3)
    response = await b3.post(
        "/api/phase3/sessions/start",
        json={"verification_id": vid, "check_url": "https://kurban.com/api/me"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == CHECK_URL_OUT_OF_SCOPE


async def test_paste_validate_retry_and_scan(
    b3: AsyncClient, fake_redis: FakeRedis, sessionmaker: SM
) -> None:
    vid = await verified_id(b3)
    data = await setup(b3, vid)
    sid = data["setup_id"]
    assert data["accounts"]["a"]["state"] == "pending"

    set_getter(getter(401, 401))  # süresi dolmuş token
    bad = await paste(b3, sid)
    assert bad.status_code == 200
    account = bad.json()["accounts"]["a"]
    assert account["state"] == "invalid" and account["error"] == SESSION_REJECTED
    assert account["error_text"]  # kullanıcıya ne yapacağı söylenir
    no_secret_anywhere(fake_redis, bad.text)

    # Geçerli oturum yokken tarama açılmaz: tekrar dene / başka yöntem / atla
    early = await b3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "level": "A+B", "session_setup_id": sid},
    )
    assert early.status_code == 409 and early.json()["error"]["code"] == "sessions_not_ready"

    set_getter(getter(401, 200))  # tekrar dene
    good = await paste(b3, sid)
    assert good.json()["accounts"]["a"] == {
        "state": "valid",
        "method": "token",
        "error": None,
        "error_text": None,
        "detail": None,
        "since": None,
    }
    no_secret_anywhere(fake_redis, good.text)

    response = await b3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "level": "A+B", "session_setup_id": sid},
    )
    assert response.status_code == 202, response.text
    scan_id = response.json()["scan_id"]
    async with sessionmaker() as s:
        scan = await s.get(Scan, uuid.UUID(scan_id))
        assert scan is not None and scan.level == "A+B"
        assert scan.options["sessions"] == {"a": "valid"} and scan.options["b_skipped"] is False
        assert JWT not in json.dumps(scan.options)
    vault = SessionVault(fake_redis, parse_vault_key(VAULT_KEY), 1800)
    sessions = await vault.get(scan_id)
    assert sessions["a"].credentials[0].value == f"Bearer {JWT}"
    # Tek kullanımlık: kurulum kasası ve metası silindi, ikinci tarama açılamaz
    assert not any("setup" in k for k in fake_redis.values)
    again = await b3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "level": "A+B", "session_setup_id": sid},
    )
    assert again.status_code == 404


async def test_skip_completes_as_a_with_b_bypassed(
    b3: AsyncClient, fake_redis: FakeRedis, sessionmaker: SM
) -> None:
    vid = await verified_id(b3)
    sid = (await setup(b3, vid))["setup_id"]
    await paste(b3, sid)  # geçerli oturum verildi ama kullanıcı yine de atlıyor
    skipped = await b3.post(f"/api/phase3/sessions/{sid}/skip")
    assert skipped.json()["skipped"] is True
    assert not any(k.startswith("lc:p3:vault:") for k in fake_redis.values)  # oturum hemen imha
    response = await b3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "level": "A+B", "session_setup_id": sid},
    )
    assert response.status_code == 202
    async with sessionmaker() as s:
        scan = await s.get(Scan, uuid.UUID(response.json()["scan_id"]))
        assert scan is not None and scan.options["b_skipped"] is True
    assert not any(k.startswith("lc:p3:vault:") for k in fake_redis.values)


async def test_a_level_never_asks_for_session(b3: AsyncClient, fake_redis: FakeRedis) -> None:
    vid = await verified_id(b3)
    response = await b3.post("/api/phase3/scans", json={"verification_id": vid, "consent": True})
    assert response.status_code == 202
    assert not any(k.startswith(("lc:p3:vault:", "lc:p3:setup:")) for k in fake_redis.values)


async def test_ab_requires_setup_and_matching_site(b3: AsyncClient) -> None:
    vid = await verified_id(b3)
    response = await b3.post(
        "/api/phase3/scans", json={"verification_id": vid, "consent": True, "level": "A+B"}
    )
    assert response.json()["error"]["code"] == "session_setup_required"
    response = await b3.post(
        "/api/phase3/scans",
        json={
            "verification_id": vid,
            "consent": True,
            "level": "A+B",
            "session_setup_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 404


async def test_tier_disabled(b3: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_tier_ab_enabled", False)
    vid = await verified_id(b3)
    response = await b3.post(
        "/api/phase3/sessions/start", json={"verification_id": vid, "check_url": f"{SITE}/api/me"}
    )
    assert response.json()["error"]["code"] == "level_not_available"


# --- yardımcı kod (bookmarklet, §2 seçenek 2)

OUR = "http://localhost:3000"  # public_base_url (testte yardımcı sayfanın origin'i)


def test_bookmarklet_is_readable_and_url_escaped() -> None:
    from urllib.parse import unquote

    from launchcheck.active.auth.helper import bookmarklet

    code = bookmarklet('https://sonoyun.space/tr/phase3/helper?s=x&a=a"+alert(1)+"')
    assert code.startswith("javascript:")
    source = unquote(code.removeprefix("javascript:"))
    assert '\\"+alert(1)+\\"' in source  # tırnak kodu bozamaz
    assert "window.open(" in source and "fetch(" not in source  # CSP connect-src'ye takılmaz
    assert "//" not in source.split("\n")[0]  # yorum satırları girmez


def token_getter(good: str) -> Any:
    """Yalnızca `good` token'ıyla (ya da sid çereziyle) giriş yapılmış sayılır."""

    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        auth = headers.get("Authorization", "")
        cookie = headers.get("Cookie", "")
        return (200 if good in (auth.removeprefix("Bearer "), cookie) else 401), "{}"

    return get


async def helper(c: AsyncClient, sid: str, caller: str | None = OUR, **body: Any) -> Any:
    payload = {"account": "a", "origin": SITE, "tokens": [], "cookie": "", **body}
    headers = {"Origin": caller} if caller else {}
    return await c.post(f"/api/phase3/sessions/{sid}/helper", json=payload, headers=headers)


async def test_setup_offers_bookmarklets(b3: AsyncClient) -> None:
    data = await setup(b3, await verified_id(b3))
    assert set(data["helper"]) == {"a", "b"}
    assert data["setup_id"] in data["helper"]["a"] and data["helper"]["a"].startswith("javascript:")


@pytest.mark.parametrize(
    ("body", "good"),
    [
        ({"tokens": ["eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.anon-anahtar-imzasi", JWT]}, JWT),
        ({"tokens": [JWT]}, JWT),  # Supabase sb-*-auth-token / Firebase idToken
        ({"tokens": [], "cookie": "sid=okunabilir-oturum-cerezi"}, "sid=okunabilir-oturum-cerezi"),
    ],
)
async def test_helper_picks_working_candidate(
    b3: AsyncClient, fake_redis: FakeRedis, body: dict[str, Any], good: str
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    set_getter(token_getter(good))
    response = await helper(b3, sid, **body)
    account = response.json()["accounts"]["a"]
    assert account["state"] == "valid" and account["method"] == "helper"
    no_secret_anywhere(fake_redis, response.text)


async def test_helper_without_readable_token_redirects_to_other_methods(b3: AsyncClient) -> None:
    """httpOnly çerez: JS hiçbir şey okuyamaz → token yapıştırma / e-posta + parola önerilir."""
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    set_getter(token_getter("sid=httponly-oturum-cerezi"))  # JS bu çerezi göremez
    account = (await helper(b3, sid, tokens=[], cookie="theme=dark")).json()["accounts"]["a"]
    assert account["state"] == "invalid"
    account = (await helper(b3, sid, tokens=[], cookie="")).json()["accounts"]["a"]
    assert account["error"] == "helper_no_token"
    assert "httpOnly" in account["error_text"]


async def test_helper_must_come_from_our_page_and_verified_site(b3: AsyncClient) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    for caller in (None, "https://kurban.com", SITE):
        response = await helper(b3, sid, caller=caller, tokens=[JWT])
        assert response.status_code == 403
    wrong = await helper(b3, sid, tokens=[JWT], origin="https://baska.com")
    assert wrong.json()["accounts"]["a"]["error"] == "helper_wrong_site"


# --- doğrulama adresi isteğe bağlı (parolalı girişte otomatik bulunur; karar 2026-12-03)


async def test_setup_without_check_url_and_advanced_methods_need_it(b3: AsyncClient) -> None:
    vid = await verified_id(b3)
    started = await b3.post("/api/phase3/sessions/start", json={"verification_id": vid})
    assert started.status_code == 201, started.text
    sid = started.json()["setup_id"]
    assert started.json()["check_url"] == ""
    token = await paste(b3, sid)
    assert token.status_code == 400
    assert token.json()["error"]["code"] == "check_url_required"
    set_url = f"/api/phase3/sessions/{sid}/check-url"
    outside = await b3.post(set_url, json={"check_url": "https://kurban.com/api/me"})
    assert outside.status_code == 400
    suffix = await b3.post(set_url, json={"check_url": "https://evil-siten.com/api/me"})
    assert suffix.status_code == 400
    sub = await b3.post(set_url, json={"check_url": "https://api.siten.com/v1/me"})
    assert sub.status_code == 200 and sub.json()["check_url"] == "https://api.siten.com/v1/me"
    set_getter(getter(401, 200))
    good = await paste(b3, sid)
    assert good.json()["accounts"]["a"]["state"] == "valid"
    # Adres değişirse önceki adresle doğrulanmış oturum düşer
    changed = await b3.post(set_url, json={"check_url": f"{SITE}/api/me"})
    assert changed.json()["accounts"]["a"]["state"] == "pending"


async def test_scan_scope_gets_session_subdomain_only(
    b3: AsyncClient, fake_redis: FakeRedis, sessionmaker: SM
) -> None:
    vid = await verified_id(b3)
    sid = (await setup(b3, vid, "https://api.siten.com/v1/me"))["setup_id"]
    set_getter(getter(401, 200))
    assert (await paste(b3, sid)).json()["accounts"]["a"]["state"] == "valid"
    response = await b3.post(
        "/api/phase3/scans",
        json={"verification_id": vid, "consent": True, "level": "A+B", "session_setup_id": sid},
    )
    assert response.status_code == 202, response.text
    async with sessionmaker() as s:
        scan = await s.get(Scan, uuid.UUID(response.json()["scan_id"]))
        assert scan is not None
        assert sorted(scan.scope["origins"]) == ["https://api.siten.com", SITE]
