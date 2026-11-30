"""B2.2c: e-posta + parolayla giriş — parola asla kalıcı değil, iş argümanında yok, tek kullanımlık
kasa girdisi, deneme sınırı, sahte sürücüyle akış (PHASE3-ASAMA2 §2 seçenek 3, §3, §10)."""

import json
import time
from typing import Any

import pytest
from httpx import AsyncClient

from launchcheck.active.auth.login import (
    LOGIN_FORM_NOT_FOUND,
    PASSWORD_LOGIN_EXPIRED,
    PASSWORD_LOGIN_FAILED,
    LoginArtifacts,
    LoginSecret,
    candidates_from,
    login_secret_id,
    run_password_login,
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
    def __init__(self, artifacts: LoginArtifacts | Exception) -> None:
        self.artifacts = artifacts
        self.seen: list[LoginSecret] = []

    async def login(self, secret: LoginSecret) -> LoginArtifacts:
        self.seen.append(LoginSecret(secret.login_url, secret.email, "***", list(secret.hosts)))
        if isinstance(self.artifacts, Exception):
            raise self.artifacts
        return self.artifacts


async def prepared(redis: FakeRedis) -> tuple[SetupStore, str]:
    store = store_for(redis)
    meta = await store.create("dogrulama-1", f"{SITE}/api/me")
    await store_login_secret(
        store,
        meta.setup_id,
        "a",
        LoginSecret(f"{SITE}/login", "test-a@siten.com", PASSWORD, ["siten.com"]),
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
    state = await run_password_login(store, driver, token_getter(good), sid, "a")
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
    state = await run_password_login(store, FakeDriver(artifacts), token_getter(JWT), sid, "a")
    meta = await store.load(sid)
    assert state == "invalid" and meta is not None and meta.accounts["a"].error == error
    assert not any("login-" in k for k in redis.values)  # parola girdisi her durumda silindi
    assert PASSWORD not in caplog.text


async def test_missing_secret_is_expired() -> None:
    redis = FakeRedis()
    store = store_for(redis)
    meta = await store.create("dogrulama-1", f"{SITE}/api/me")
    state = await run_password_login(
        store, FakeDriver(LoginArtifacts()), token_getter(JWT), meta.setup_id, "a"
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
