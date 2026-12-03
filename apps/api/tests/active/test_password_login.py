"""B2.2c: e-posta + parolayla giriş — parola asla kalıcı değil, iş argümanında yok, tek kullanımlık
kasa girdisi, deneme sınırı, sahte sürücüyle akış (PHASE3-ASAMA2 §2 seçenek 3, §3, §10)."""

import asyncio
import json
import time
from typing import Any

import pytest
from httpx import AsyncClient

from launchcheck.active.auth.login import (
    LOGIN_CODE_TIMEOUT,
    LOGIN_FORM_NOT_FOUND,
    LOGIN_HOST_NOT_VERIFIED,
    LOGIN_NO_CHECK_URL,
    PASSWORD_LOGIN_EXPIRED,
    PASSWORD_LOGIN_FAILED,
    CapturedRequest,
    CodeWaiter,
    LoginArtifacts,
    LoginPolicy,
    LoginSecret,
    candidates_from,
    check_url_candidates,
    login_code_id,
    login_secret_id,
    run_password_login,
    store_login_code,
    store_login_secret,
)
from launchcheck.active.auth.setup import SetupStore
from launchcheck.active.auth.vault import SessionVault, parse_vault_key
from launchcheck.api.queue import DEEP_QUEUE, RUN_PHASE3_LOGIN_JOB
from launchcheck.config import get_settings
from tests.active.test_phase3_api import p3, verified_id  # noqa: F401 (fixture)
from tests.active.test_session_setup import (  # noqa: F401 (fixture)
    JWT,
    SITE,
    VAULT_KEY,
    b3,
    no_secret_anywhere,
    setup,
    token_getter,
)
from tests.conftest import FakeQueue, FakeRedis

PASSWORD = "Cok-Gizli-Parola-9137!"
CODE = "739104"
POLICY = LoginPolicy(
    code_wait_s=2.0,
    identity_words=get_settings().phase3_login_identity_path_words,
    unsafe_words=get_settings().phase3_auth_unsafe_path_words,
    max_candidates=6,
)


def store_for(redis: FakeRedis) -> SetupStore:
    return SetupStore(redis, SessionVault(redis, parse_vault_key(VAULT_KEY), 1800), 1800)


async def submit_password(c: AsyncClient, sid: str, **body: Any) -> Any:
    payload = {
        "account": "a",
        "login_url": f"{SITE}/login",
        "email": "test-a@siten.com",
        "password": PASSWORD,
        **body,
    }
    return await c.post(f"/api/phase3/sessions/{sid}/password", json=payload)


# --- API


async def test_password_never_stored_in_clear_or_job_args(
    b3: AsyncClient,  # noqa: F811
    fake_redis: FakeRedis,
    queue: FakeQueue,
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    response = await submit_password(b3, sid)
    assert response.status_code == 200, response.text
    assert response.json()["accounts"]["a"]["state"] == "working"
    blob = json.dumps(fake_redis.values) + response.text + repr(queue.jobs)
    assert PASSWORD not in blob and "test-a@siten.com" not in blob
    (job,) = [j for j in queue.jobs if j[0] == RUN_PHASE3_LOGIN_JOB]
    assert job[1] == (sid, "a")  # yalnızca kurulum kimliği + hesap
    assert job[2]["_queue_name"] == DEEP_QUEUE
    # Kasada şifreli ve kısa ömürlü; içerik çözülünce doğru
    secret = await store_for(fake_redis).vault.get_json(login_secret_id(sid, "a"))
    assert secret["password"] == PASSWORD and secret["hosts"] == ["siten.com"]
    assert fake_redis.ttls[SessionVault.key(login_secret_id(sid, "a"))] == 300


async def test_login_url_must_be_on_verified_site(b3: AsyncClient) -> None:  # noqa: F811
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    response = await submit_password(b3, sid, login_url="https://kurban.com/login")
    assert response.status_code == 400


async def test_password_attempts_are_limited(b3: AsyncClient) -> None:  # noqa: F811
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    limit = get_settings().phase3_password_max_attempts
    for _ in range(limit):
        assert (await submit_password(b3, sid)).status_code == 200
    blocked = await submit_password(b3, sid)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "password_attempts_exceeded"
    # Diğer hesabın hakkı ayrı
    assert (await submit_password(b3, sid, account="b")).status_code == 200


async def test_stuck_login_is_reported_as_timeout(
    b3: AsyncClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    await submit_password(b3, sid)
    later = time.time() + get_settings().phase3_login_timeout_s + 1
    monkeypatch.setattr("launchcheck.api.routes.phase3.time.time", lambda: later)
    account = (await b3.get(f"/api/phase3/sessions/{sid}")).json()["accounts"]["a"]
    assert account["state"] == "invalid" and account["error"] == "password_login_timeout"
    assert account["error_text"]


# --- iş (worker) akışı, sahte sürücü


class FakeDriver:
    """`ask_code`: site doğrulama kodu istiyormuş gibi kullanıcıdan kod bekler."""

    def __init__(self, artifacts: LoginArtifacts | Exception, ask_code: bool = False) -> None:
        self.artifacts = artifacts
        self.ask_code = ask_code
        self.code: str | None = None
        self.seen: list[LoginSecret] = []

    async def login(self, secret: LoginSecret, wait_code: CodeWaiter) -> LoginArtifacts:
        self.seen.append(
            LoginSecret(
                secret.login_url, secret.email, "***", list(secret.hosts), secret.registrable
            )
        )
        if self.ask_code:
            self.code = await wait_code()
            if self.code is None:
                return LoginArtifacts(error=LOGIN_CODE_TIMEOUT)
        if isinstance(self.artifacts, Exception):
            raise self.artifacts
        return self.artifacts


async def prepared(redis: FakeRedis, check_url: str = f"{SITE}/api/me") -> tuple[SetupStore, str]:
    store = store_for(redis)
    meta = await store.create("dogrulama-1", check_url, SITE)
    await store_login_secret(
        store,
        meta.setup_id,
        "a",
        LoginSecret(f"{SITE}/login", "test-a@siten.com", PASSWORD, ["siten.com"], "siten.com"),
    )
    return store, meta.setup_id


def httponly(name: str, value: str, domain: str = "siten.com") -> dict[str, Any]:
    return {"name": name, "value": value, "domain": domain, "httpOnly": True, "path": "/"}


@pytest.mark.parametrize(
    ("artifacts", "good"),
    [
        (LoginArtifacts(tokens=[JWT]), JWT),  # Supabase/Firebase: localStorage token
        (
            LoginArtifacts(cookies=[httponly("sid", "sunucu-oturumu-123456")]),
            "sid=sunucu-oturumu-123456",
        ),
        (  # alt alan adı çerezi (.siten.com) + başka sitenin çerezi elenir
            LoginArtifacts(
                cookies=[
                    httponly("sid", "sunucu-oturumu-123456", ".siten.com"),
                    httponly("_ga", "takip", "google.com"),
                ]
            ),
            "sid=sunucu-oturumu-123456",
        ),
    ],
)
async def test_login_produces_valid_session(artifacts: LoginArtifacts, good: str) -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis)
    driver = FakeDriver(artifacts)
    state = await run_password_login(store, driver, token_getter(good), sid, "a", POLICY)
    assert state == "valid"
    assert driver.seen[0].hosts == ["siten.com"]
    meta = await store.load(sid)
    assert meta is not None and meta.accounts["a"].method == "password"
    assert login_secret_id(sid, "a") not in json.dumps(list(redis.values))  # tek kullanımlık
    assert PASSWORD not in json.dumps(redis.values)


@pytest.mark.parametrize(
    ("artifacts", "error"),
    [
        (LoginArtifacts(error=LOGIN_FORM_NOT_FOUND), LOGIN_FORM_NOT_FOUND),
        (LoginArtifacts(), PASSWORD_LOGIN_FAILED),  # yanlış parola: oturum yok
        (RuntimeError(f"tarayıcı çöktü {PASSWORD}"), PASSWORD_LOGIN_FAILED),
    ],
)
async def test_login_failures_consume_secret(
    artifacts: LoginArtifacts | Exception, error: str, caplog: pytest.LogCaptureFixture
) -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis)
    state = await run_password_login(
        store, FakeDriver(artifacts), token_getter(JWT), sid, "a", POLICY
    )
    meta = await store.load(sid)
    assert state == "invalid" and meta is not None and meta.accounts["a"].error == error
    assert not any("login-" in k for k in redis.values)  # parola girdisi her durumda silindi
    assert PASSWORD not in caplog.text


async def test_missing_secret_is_expired() -> None:
    redis = FakeRedis()
    store = store_for(redis)
    meta = await store.create("dogrulama-1", f"{SITE}/api/me")
    state = await run_password_login(
        store, FakeDriver(LoginArtifacts()), token_getter(JWT), meta.setup_id, "a", POLICY
    )
    loaded = await store.load(meta.setup_id)
    assert state == "invalid" and loaded is not None
    assert loaded.accounts["a"].error == PASSWORD_LOGIN_EXPIRED


def test_candidates_keep_only_check_origin_cookies() -> None:
    artifacts = LoginArtifacts(
        tokens=["kisa", JWT], cookies=[httponly("a", "1", "baska.com"), httponly("s", "v-123")]
    )
    candidates = candidates_from(artifacts, SITE)
    assert [[c.value for c in creds] for creds in candidates] == [[f"Bearer {JWT}"], ["v-123"]]


# --- doğrulama adresi ve oturum, sayfanın kendi isteklerinden (karar 2026-12-03)


def req(url: str, status: int = 200, json_: bool = True, **headers: str) -> CapturedRequest:
    return CapturedRequest("GET", url, status, json=json_, document=not json_, headers=headers)


def site_getter(protected: set[str], good: str) -> Any:
    """`protected` adresler oturumsuz 401; diğerleri herkese açık (SPA index.html gibi)."""

    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        auth = headers.get("Authorization", "").removeprefix("Bearer ")
        cookie = headers.get("Cookie", "")
        if url not in protected:
            return 200, "<html>"
        return (200 if good in (auth, cookie) or good in cookie else 401), "{}"

    return get


def in_site(host: str) -> bool:
    return host == "siten.com" or host.endswith(".siten.com")


async def test_check_url_found_from_page_requests_skipping_public_spa_routes() -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis, check_url="")
    artifacts = LoginArtifacts(
        requests=[
            req(f"{SITE}/dashboard", json_=False, cookie="pref=koyu"),  # SPA: herkese 200
            req(f"{SITE}/api/settings", Authorization=f"Bearer {JWT}"),  # herkese açık JSON
            req(f"{SITE}/api/user", Authorization=f"Bearer {JWT}"),
        ]
    )
    getter = site_getter({f"{SITE}/api/user"}, JWT)
    state = await run_password_login(store, FakeDriver(artifacts), getter, sid, "a", POLICY)
    meta = await store.load(sid)
    assert state == "valid" and meta is not None
    assert meta.check_url == f"{SITE}/api/user"  # B hesabı ve tarama da bu adresi kullanır


async def test_api_on_subdomain_binds_session_to_that_origin() -> None:
    """Railway/Render gibi ayrı API sunucusu, alan adının alt alan adındaysa (api.siten.com)."""
    redis = FakeRedis()
    store, sid = await prepared(redis, check_url="")
    api = "https://api.siten.com"
    artifacts = LoginArtifacts(
        requests=[req(f"{api}/v1/me", Authorization=f"Bearer {JWT}", **{"x-api-key": "k-123"})]
    )
    getter = site_getter({f"{api}/v1/me"}, JWT)
    assert (
        await run_password_login(store, FakeDriver(artifacts), getter, sid, "a", POLICY) == "valid"
    )
    meta = await store.load(sid)
    sessions = await store.vault.get(f"setup-{sid}")
    assert meta is not None and meta.check_url == f"{api}/v1/me"
    assert sessions["a"].origins == frozenset({api})
    assert {c.name for c in sessions["a"].credentials} == {"Authorization", "x-api-key"}
    assert await store.session_origins(sid) == {api}


def test_candidates_ignore_other_sites_logout_and_failed_requests() -> None:
    artifacts = LoginArtifacts(
        requests=[
            req("https://kurban.com/api/me", Authorization="Bearer x" * 5),  # başka site
            req(f"{SITE}/api/logout", Authorization=f"Bearer {JWT}"),  # oturumu kapatır
            req(f"{SITE}/api/me", status=500, Authorization=f"Bearer {JWT}"),
            req(f"{SITE}/api/profile"),  # oturum taşımıyor
            CapturedRequest("POST", f"{SITE}/api/me", 200, json=True, headers={"cookie": "a=b"}),
            req(f"http://{SITE.removeprefix('https://')}/api/me", cookie="sid=1"),  # https değil
            req("https://evil-siten.com/api/me", cookie="sid=1"),  # sonek benzerliği
        ]
    )
    assert (
        check_url_candidates(artifacts, in_site, POLICY.identity_words, POLICY.unsafe_words, 6)
        == []
    )


def test_candidates_prefer_identity_json_then_pages() -> None:
    artifacts = LoginArtifacts(
        requests=[
            req(f"{SITE}/hesabim/siparisler", json_=False, cookie="sid=1"),
            req(f"{SITE}/api/orders", cookie="sid=1"),
            req(f"{SITE}/api/auth/session", cookie="sid=1"),
        ]
    )
    urls = check_url_candidates(artifacts, in_site, POLICY.identity_words, POLICY.unsafe_words, 6)
    assert urls == [f"{SITE}/api/auth/session", f"{SITE}/api/orders", f"{SITE}/hesabim/siparisler"]


async def test_no_provable_address_is_reported() -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis, check_url="")
    artifacts = LoginArtifacts(requests=[req(f"{SITE}/panel", json_=False, cookie="sid=s-1234")])
    getter = site_getter(set(), "s-1234")  # her şey herkese açık
    state = await run_password_login(store, FakeDriver(artifacts), getter, sid, "a", POLICY)
    meta = await store.load(sid)
    assert state == "invalid" and meta is not None
    assert meta.accounts["a"].error == LOGIN_NO_CHECK_URL and meta.check_url == ""


async def test_unverified_backend_is_named() -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis, check_url="")
    artifacts = LoginArtifacts(error=LOGIN_HOST_NOT_VERIFIED, blocked_hosts=["abc.supabase.co"])
    await run_password_login(store, FakeDriver(artifacts), token_getter(JWT), sid, "a", POLICY)
    meta = await store.load(sid)
    assert meta is not None and meta.accounts["a"].error == LOGIN_HOST_NOT_VERIFIED
    assert meta.accounts["a"].detail == "abc.supabase.co"


# --- doğrulama kodu


async def test_verification_code_is_passed_through_vault_once() -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis)
    driver = FakeDriver(LoginArtifacts(tokens=[JWT]), ask_code=True)

    async def user_types_code() -> None:
        for _ in range(100):
            meta = await store.load(sid)
            if (
                meta is not None
                and meta.accounts.get("a")
                and meta.accounts["a"].state == "code_required"
            ):
                await store_login_code(store, sid, "a", CODE, 60)
                return
            await asyncio.sleep(0.02)

    typing = asyncio.create_task(user_types_code())
    state = await run_password_login(store, driver, token_getter(JWT), sid, "a", POLICY)
    await typing
    assert driver.code == CODE and state == "valid"
    assert SessionVault.key(login_code_id(sid, "a")) not in redis.values  # tek kullanımlık
    assert CODE not in json.dumps(redis.values)
    meta = await store.load(sid)
    assert meta is not None and meta.accounts["a"].password_attempts == 0  # kod deneme sayılmaz


async def test_verification_code_wait_times_out() -> None:
    redis = FakeRedis()
    store, sid = await prepared(redis)
    driver = FakeDriver(LoginArtifacts(tokens=[JWT]), ask_code=True)
    quick = LoginPolicy(0.1, POLICY.identity_words, POLICY.unsafe_words, 6)
    state = await run_password_login(store, driver, token_getter(JWT), sid, "a", quick)
    meta = await store.load(sid)
    assert state == "invalid" and meta is not None
    assert meta.accounts["a"].error == LOGIN_CODE_TIMEOUT


async def test_code_endpoint_only_when_asked(
    b3: AsyncClient,  # noqa: F811
    fake_redis: FakeRedis,
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    url = f"/api/phase3/sessions/{sid}/code"
    early = await b3.post(url, json={"account": "a", "code": CODE})
    assert early.status_code == 409
    store = store_for(fake_redis)
    meta = await store.load(sid)
    assert meta is not None
    await store.mark_code_required(meta, "a", time.time())
    shown = (await b3.get(f"/api/phase3/sessions/{sid}")).json()["accounts"]["a"]
    assert shown["state"] == "code_required"
    bad = await b3.post(url, json={"account": "a", "code": "12 34;"})
    assert bad.status_code == 400
    ok = await b3.post(url, json={"account": "a", "code": CODE})
    assert ok.status_code == 200
    assert CODE not in json.dumps(fake_redis.values) + ok.text
    assert (await store.vault.get_json(login_code_id(sid, "a"))) == {"code": CODE}


async def test_waiting_for_code_too_long_is_timeout(
    b3: AsyncClient,  # noqa: F811
    fake_redis: FakeRedis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    store = store_for(fake_redis)
    meta = await store.load(sid)
    assert meta is not None
    await store.mark_code_required(meta, "a", time.time())
    later = time.time() + get_settings().phase3_login_code_wait_s + 61
    monkeypatch.setattr("launchcheck.api.routes.phase3.time.time", lambda: later)
    account = (await b3.get(f"/api/phase3/sessions/{sid}")).json()["accounts"]["a"]
    assert account["state"] == "invalid" and account["error"] == "password_login_timeout"


async def test_secret_carries_registrable_domain(
    b3: AsyncClient,  # noqa: F811
    fake_redis: FakeRedis,
) -> None:
    sid = (await setup(b3, await verified_id(b3)))["setup_id"]
    await submit_password(b3, sid, login_url="https://auth.siten.com/login")  # alt alan adı
    secret = await store_for(fake_redis).vault.get_json(login_secret_id(sid, "a"))
    assert secret["registrable"] == "siten.com"
    assert secret["login_url"] == "https://auth.siten.com/login"
