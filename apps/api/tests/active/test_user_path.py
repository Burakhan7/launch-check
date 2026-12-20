"""Kullanıcı kimliği yolda olan doğrulama adresi (`/wardrobe/items/{uid}`): her hesabın adresi
kendi JWT kimliğiyle doldurulur; B'nin A'nın adresini açıp açamadığı (yoldaki kimlikle IDOR)
denenir. Yanlış pozitifler: sahip kontrolü var, API yoldaki kimliği yok sayıyor, veri yok."""

from typing import Any

import httpx
import pytest

from launchcheck.active.auth.setup import (
    CHECK_URL_NOT_PROTECTED,
    CHECK_URL_UID_UNKNOWN,
    validate_first,
)
from launchcheck.active.auth.user_url import fill_user, has_user_placeholder, url_for_session
from launchcheck.active.auth.vault import AuthSession, Credential
from launchcheck.active.packs.authz import IdorRead
from tests.active.helpers import SITE
from tests.active.test_authz_pack import (
    make_ctx,
    run,
    session,
    verified_sub,
    views_with,
)

TEMPLATE = f"{SITE}/wardrobe/items/{{userId}}"


def test_placeholder_is_filled_with_the_token_identity() -> None:
    assert has_user_placeholder(TEMPLATE)
    assert not has_user_placeholder(f"{SITE}/api/me")
    assert url_for_session(TEMPLATE, session("a")) == f"{SITE}/wardrobe/items/user-a"
    assert fill_user(f"{SITE}/u/{{uid}}/x", "a/b") == f"{SITE}/u/a%2Fb/x"
    opaque = AuthSession("a", (Credential("header", "Authorization", "Bearer opak", SITE),))
    assert url_for_session(TEMPLATE, opaque) is None
    assert url_for_session(f"{SITE}/api/me", opaque) == f"{SITE}/api/me"


async def test_each_session_is_checked_on_its_own_address() -> None:
    seen: list[str] = []

    async def get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        seen.append(url)
        if not headers:
            return 401, "{}"
        return (200 if url.endswith("/user-b") else 403), "{}"

    valid, error = await validate_first(get, TEMPLATE, [session("b")])
    assert valid is not None and error is None
    assert seen == [f"{SITE}/wardrobe/items/user-b"] * 2


async def test_unknown_identity_and_open_address_are_named() -> None:
    opaque = AuthSession("a", (Credential("header", "Authorization", "Bearer opak", SITE),))

    async def open_get(url: str, headers: dict[str, str]) -> tuple[int, str]:
        return 200, "{}"

    assert (await validate_first(open_get, TEMPLATE, [opaque]))[1] == CHECK_URL_UID_UNKNOWN
    assert (await validate_first(open_get, TEMPLATE, [session("a")]))[1] == (
        CHECK_URL_NOT_PROTECTED
    )


def wardrobe_app(*, owner_check: bool, ignore_path: bool = False, empty: bool = False) -> Any:
    items = {"user-a": [{"id": "i1", "name": "ceket"}], "user-b": [{"id": "i2", "name": "etek"}]}

    def app(request: httpx.Request) -> httpx.Response:
        who = verified_sub(request)
        if who is None:
            return httpx.Response(401)
        owner = request.url.path.rsplit("/", 1)[1]
        if ignore_path:
            owner = who
        if owner_check and owner != who:
            return httpx.Response(403)
        return httpx.Response(200, json=[] if empty else items.get(owner, []))

    return app


VIEWS = views_with({"a": [], "b": []})


async def test_user_path_idor_is_found() -> None:
    ctx, _ = make_ctx(wardrobe_app(owner_check=False), views=VIEWS, check_url=TEMPLATE)
    findings = await run(IdorRead, ctx)
    assert isinstance(findings, list) and len(findings) == 2
    evidence = findings[0].evidence
    assert evidence["collection"] == "/wardrobe/items/{userId}"
    assert evidence["fields"] == ["id", "name"]
    assert "ceket" not in str(evidence) and "etek" not in str(evidence)


@pytest.mark.parametrize(
    "app",
    [
        wardrobe_app(owner_check=True),  # sahip kontrolü var: 403
        wardrobe_app(owner_check=False, ignore_path=True),  # yolu yok sayıp kendi verisini döndürür
        wardrobe_app(owner_check=False, empty=True),  # veri yok: kanıt değil
    ],
)
async def test_user_path_false_positives(app: Any) -> None:
    ctx, _ = make_ctx(app, views=VIEWS, check_url=TEMPLATE)
    assert await run(IdorRead, ctx) == []
