"""Hesap başına deneme sayaçları: web giriş formu ve mobil uygulama girişi ayrı sayılır; web
formunda giriş alanı hiç bulunamadıysa parola yazılmamıştır, hak geri verilir. Doğrulama adresi
değişince eski hata ekranda kalmaz."""

from launchcheck.active.auth.setup import AccountStatus
from tests.active.helpers import SITE
from tests.active.test_password_login import store_for
from tests.conftest import FakeRedis


async def test_form_not_found_gives_the_attempt_back() -> None:
    store = store_for(FakeRedis())
    meta = await store.create("dogrulama-1", "", SITE)
    await store.mark_working(meta, "a", 1.0)
    assert meta.accounts["a"].password_attempts == 1
    await store.mark_invalid(meta, "a", "password", "login_form_not_found")
    assert meta.accounts["a"].password_attempts == 0
    await store.mark_working(meta, "a", 2.0)
    await store.mark_invalid(meta, "a", "password", "password_login_failed")
    assert meta.accounts["a"].password_attempts == 1


async def test_web_and_provider_attempts_are_separate_and_kept() -> None:
    store = store_for(FakeRedis())
    meta = await store.create("dogrulama-1", f"{SITE}/api/me", SITE)
    for i in range(3):
        await store.mark_working(meta, "a", float(i))
    await store.submit(meta, "a", "provider", [], None, empty_error="x", provider_attempts=1)  # type: ignore[arg-type]
    status = meta.accounts["a"]
    assert (status.password_attempts, status.provider_attempts) == (3, 1)
    await store.mark_working(meta, "a", 9.0, count=False)
    assert meta.accounts["a"].provider_attempts == 1


async def test_new_check_url_clears_an_old_error() -> None:
    store = store_for(FakeRedis())
    meta = await store.create("dogrulama-1", "", SITE)
    await store.mark_invalid(meta, "a", "password", "login_form_not_found")
    await store.set_check_url(meta, f"{SITE}/api/me")
    assert meta.accounts["a"] == AccountStatus()


async def test_mobile_backends_are_public() -> None:
    store = store_for(FakeRedis())
    meta = await store.create("dogrulama-1", "", SITE, ["firebase"])
    loaded = await store.load(meta.setup_id)
    assert loaded is not None and loaded.public()["mobile_backends"] == ["firebase"]
