"""Seviye B sağlayıcı girişi: mobil uygulamanın test hesabı (Firebase Auth / Supabase Auth) ile
e-posta + parola. Token'ı sağlayıcının resmi giriş API'siyle biz alırız; parola hiçbir yere
yazılmaz; istek yalnızca iki giriş host'una gidebilir."""

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import AsyncClient

from launchcheck.active.auth.provider import (
    FIREBASE_SIGN_IN,
    PROVIDER_ATTEMPTS_EXCEEDED,
    PROVIDER_CONFIG_INVALID,
    PROVIDER_KEY_RESTRICTED,
    PROVIDER_LOGIN_REJECTED,
    PROVIDER_PASSWORD_DISABLED,
    PROVIDER_UNREACHABLE,
    ProviderError,
    is_provider_host,
    provider_token,
    sign_in_request,
)
from launchcheck.main import app
from tests.active.test_phase3_api import p3, verified_id  # noqa: F401 (fixture)
from tests.active.test_session_setup import JWT, b3, getter, setup  # noqa: F401 (fixture)
from tests.conftest import FakeRedis

# Repoya düz metin anahtar girmez (gitleaks): test anında birleştirilir
FIREBASE_KEY = "AI" + "za" + "Sy" + "B" * 33
SUPABASE_URL = "https://abcdefghijklmnopqrst.supabase.co"
PASSWORD = "-".join(["test", "hesabi", "parolasi", "9876"])  # sahte; repoda düz metin yok


class FakePost:
    def __init__(self, status: int = 200, body: dict[str, Any] | None = None) -> None:
        self.status = status
        self.body = body if body is not None else {"idToken": JWT, "access_token": JWT}
        self.calls: list[tuple[str, dict[str, str], bytes]] = []

    async def __call__(self, url: str, headers: dict[str, str], body: bytes) -> tuple[int, str]:
        self.calls.append((url, headers, body))
        return self.status, json.dumps(self.body)


# --- istek kurma ve yanıt


def test_firebase_request_goes_to_identity_toolkit() -> None:
    url, headers, body = sign_in_request(
        "firebase", api_key=FIREBASE_KEY, project_url=None, email=" a@test.com ", password=PASSWORD
    )
    assert url == f"{FIREBASE_SIGN_IN}?key={FIREBASE_KEY}"
    assert headers == {"Content-Type": "application/json"}
    assert json.loads(body) == {
        "email": "a@test.com",
        "password": PASSWORD,
        "returnSecureToken": True,
    }


def test_supabase_request_goes_to_the_project_auth() -> None:
    url, headers, _ = sign_in_request(
        "supabase", api_key=JWT, project_url=SUPABASE_URL + "/", email="a@test.com", password="p"
    )
    assert url == f"{SUPABASE_URL}/auth/v1/token?grant_type=password"
    assert headers["apikey"] == JWT


@pytest.mark.parametrize(
    ("provider", "api_key", "project_url"),
    [
        ("firebase", "not-a-key", None),
        ("supabase", JWT, "https://evil.example.com"),
        ("supabase", JWT, "https://abcdefghijklmnopqrst.supabase.co.evil.com"),
        ("supabase", "anon", SUPABASE_URL),
    ],
)
def test_bad_config_never_builds_a_request(
    provider: Any, api_key: str, project_url: str | None
) -> None:
    with pytest.raises(ProviderError) as exc:
        sign_in_request(
            provider, api_key=api_key, project_url=project_url, email="a@test.com", password="p"
        )
    assert exc.value.code == PROVIDER_CONFIG_INVALID


def test_only_the_two_login_hosts_are_allowed() -> None:
    assert is_provider_host("identitytoolkit.googleapis.com")
    assert is_provider_host("abcdefghijklmnopqrst.supabase.co")
    assert not is_provider_host("www.googleapis.com")
    assert not is_provider_host("api.luviaapp.uk")
    assert not is_provider_host("x.supabase.co.evil.com")


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (400, {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}}, PROVIDER_LOGIN_REJECTED),
        (400, {"error": {"message": "OPERATION_NOT_ALLOWED"}}, PROVIDER_PASSWORD_DISABLED),
        (
            400,
            {"error": {"message": "API key not valid. Please pass a valid API key."}},
            PROVIDER_CONFIG_INVALID,
        ),
        (
            400,
            {"error": "invalid_grant", "error_description": "Invalid login credentials"},
            PROVIDER_LOGIN_REJECTED,
        ),
        (500, {}, PROVIDER_UNREACHABLE),
        (200, {"nothing": True}, PROVIDER_UNREACHABLE),
    ],
)
async def test_provider_answers_map_to_clear_errors(
    status: int, body: dict[str, Any], code: str
) -> None:
    with pytest.raises(ProviderError) as exc:
        await provider_token(
            FakePost(status, body),
            "firebase",
            api_key=FIREBASE_KEY,
            project_url=None,
            email="a@test.com",
            password=PASSWORD,
        )
    assert exc.value.code == code
    assert PASSWORD not in str(exc.value)


# --- API akışı


@pytest.fixture
async def p3b(b3: AsyncClient) -> AsyncIterator[AsyncClient]:  # noqa: F811
    saved = getattr(app.state, "phase3_provider_post", None)
    yield b3
    app.state.phase3_provider_post = saved


async def login(c: AsyncClient, sid: str, **extra: Any) -> Any:
    body = {
        "account": "a",
        "provider": "firebase",
        "api_key": FIREBASE_KEY,
        "email": "a@test.com",
        "password": PASSWORD,
        **extra,
    }
    return await c.post(f"/api/phase3/sessions/{sid}/provider", json=body)


async def test_provider_login_becomes_a_valid_session(
    p3b: AsyncClient, fake_redis: FakeRedis
) -> None:
    vid = await verified_id(p3b)
    sid = (await setup(p3b, vid))["setup_id"]
    fake = FakePost()
    app.state.phase3_provider_post = fake
    app.state.phase3_backend_get = getter(401, 200)
    response = await login(p3b, sid)
    assert response.status_code == 200, response.text
    account = response.json()["accounts"]["a"]
    assert account["state"] == "valid" and account["method"] == "provider"
    ((url, _, _),) = fake.calls
    assert url.startswith(FIREBASE_SIGN_IN)
    blob = json.dumps(fake_redis.values) + response.text
    assert PASSWORD not in blob


async def test_wrong_password_uses_up_attempts(p3b: AsyncClient) -> None:
    vid = await verified_id(p3b)
    sid = (await setup(p3b, vid))["setup_id"]
    app.state.phase3_provider_post = FakePost(
        400, {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}}
    )
    for _ in range(3):
        response = await login(p3b, sid)
        account = response.json()["accounts"]["a"]
        assert account["state"] == "invalid" and account["error"] == PROVIDER_LOGIN_REJECTED
        assert account["error_text"]
    blocked = await login(p3b, sid)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == PROVIDER_ATTEMPTS_EXCEEDED


async def test_password_disabled_points_to_token_paste(p3b: AsyncClient) -> None:
    vid = await verified_id(p3b)
    sid = (await setup(p3b, vid))["setup_id"]
    app.state.phase3_provider_post = FakePost(400, {"error": {"message": "OPERATION_NOT_ALLOWED"}})
    account = (await login(p3b, sid)).json()["accounts"]["a"]
    assert account["error"] == PROVIDER_PASSWORD_DISABLED
    assert "token" in account["error_text"].lower()


# Google'ın Android'e kısıtlı anahtar için verdiği yanıt (mesaj + ErrorInfo nedeni)
ANDROID_BLOCKED = {
    "error": {
        "code": 403,
        "message": "Requests from this Android client application <empty> are blocked.",
        "status": "PERMISSION_DENIED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "API_KEY_ANDROID_APP_BLOCKED",
            }
        ],
    }
}


@pytest.mark.parametrize(
    "body",
    [
        ANDROID_BLOCKED,
        {
            "error": {
                "message": "Requests from this Android client application <empty> are blocked."
            }
        },
        {"error": {"message": "Requests from referer <empty> are blocked."}},
    ],
)
async def test_restricted_key_is_named(body: dict[str, Any]) -> None:
    with pytest.raises(ProviderError) as exc:
        await provider_token(
            FakePost(403, body),
            "firebase",
            api_key=FIREBASE_KEY,
            project_url=None,
            email="a@test.com",
            password=PASSWORD,
        )
    assert exc.value.code == PROVIDER_KEY_RESTRICTED


async def test_restricted_key_does_not_use_up_attempts(p3b: AsyncClient) -> None:
    vid = await verified_id(p3b)
    sid = (await setup(p3b, vid))["setup_id"]
    app.state.phase3_provider_post = FakePost(403, ANDROID_BLOCKED)
    for _ in range(4):
        response = await login(p3b, sid)
        assert response.status_code == 200, response.text
        account = response.json()["accounts"]["a"]
        assert account["error"] == PROVIDER_KEY_RESTRICTED
        assert account["error_text"]
