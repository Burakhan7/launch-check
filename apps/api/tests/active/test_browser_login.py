"""B2.2c gerçek Chromium ile parolalı giriş (PHASE3-ASAMA2 §2 seçenek 3). `pytest -m browser`;
Playwright yoksa atlanır (CI'da worker-deep imajında). Gerçek ağa çıkılmaz: sayfalar 127.0.0.1'deki
yerel sunucudan, test allowlist'iyle gelir.

Üç farklı yapı (AGENTS §17a): sunucu oturumu + httpOnly çerez (düz HTML formu), SPA + localStorage
token (Supabase benzeri), Türkçe alan adları + tipsiz düğme + sessionStorage. İki yanlış pozitif:
parola alanı olmayan sayfa, yanlış parola (oturum çıkmaz). Ayrıca kapsam kilidi: sayfanın kapsam
dışı host'a isteği engellenir.
"""

import pytest

from launchcheck.active.auth.browser_login import PlaywrightLoginDriver
from launchcheck.active.auth.login import LOGIN_FORM_NOT_FOUND, LoginSecret
from launchcheck.deep.browser.launcher import BrowserLimits
from launchcheck.security.ssrf import UrlGuard
from tests.deep.browser.servers import LocalHttpServer, Route

pytestmark = pytest.mark.browser
playwright = pytest.importorskip("playwright")

UA = "LaunchCheckBot/1.0 (+https://launchcheck.example/bot)"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0LWEifQ.dGFyYXlpY2ktaW16YXNpLTEyMzQ1Njc4"
PASSWORD = "Test-Parola-123!"  # noqa: S105 (test değeri)


def guard() -> UrlGuard:
    async def resolve(host: str, port: int) -> list[str]:
        if host not in ("site.test", "kurban.test"):
            raise OSError("NXDOMAIN")
        return ["127.0.0.1"]

    return UrlGuard(resolver=resolve)  # type: ignore[arg-type]


async def login(server: LocalHttpServer, path: str = "/login") -> object:
    driver = PlaywrightLoginDriver(
        guard(),
        UA,
        BrowserLimits(page_timeout_s=10),
        settle_s=3,
        allow=frozenset({("127.0.0.1", server.port)}),
    )
    secret = LoginSecret(
        f"http://site.test:{server.port}{path}",
        "test-a@siten.com",
        PASSWORD,
        [f"site.test:{server.port}"],  # kurban.test kapsam dışı
    )
    return await driver.login(secret)


FORM = b"""<!doctype html><title>Giris</title>
<script src="http://kurban.test:PORT/evil.js"></script>
<form method="post" action="/session">
  <label>E-posta <input type="email" name="email"></label>
  <label>Parola <input type="password" name="password"></label>
  <button type="submit">Giris yap</button>
</form>"""


async def test_server_session_with_httponly_cookie() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(FORM.replace(b"PORT", str(server.port).encode()))
        server.routes["/session"] = Route(
            b"",
            status=302,
            headers={
                "Location": "/panel",
                "Set-Cookie": "sid=sunucu-oturumu-abcdef; HttpOnly; Path=/",
            },
        )
        server.routes["/panel"] = Route(b"<title>Panel</title><p>Hos geldin</p>")
        artifacts = await login(server)
        requests = [r.split(b"\r\n")[0] for r in server.requests]
    cookies = {c["name"]: c for c in artifacts.cookies}  # type: ignore[attr-defined]
    assert cookies["sid"]["value"] == "sunucu-oturumu-abcdef" and cookies["sid"]["httpOnly"]
    assert b"POST /session HTTP/1.1" in requests
    assert not any(b"evil.js" in r for r in requests)  # kapsam dışı host'a gidilmedi


SPA = f"""<!doctype html><title>Uygulama</title>
<form id="f"><input type="email" id="email"><input type="password" id="pw">
<button type="submit">Sign in</button></form>
<script>
document.getElementById("f").addEventListener("submit", async (e) => {{
  e.preventDefault();
  const r = await fetch("/auth/v1/token", {{ method: "POST" }});
  const d = await r.json();
  localStorage.setItem("sb-abc-auth-token", JSON.stringify({{ access_token: d.access_token,
    refresh_token: "yenileme-tokeni-alinmamali-123" }}));
  document.getElementById("f").remove();
}});
</script>""".encode()


async def test_spa_token_in_local_storage() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(SPA)
        server.routes["/auth/v1/token"] = Route(
            f'{{"access_token": "{JWT}"}}'.encode(), "application/json"
        )
        artifacts = await login(server)
    assert artifacts.tokens == [JWT]  # type: ignore[attr-defined]


TR_FORM = f"""<!doctype html><title>Oturum ac</title>
<form id="g"><input name="kullanici_adi"><input type="password" name="sifre">
<button>Oturum ac</button></form>
<script>
document.getElementById("g").addEventListener("submit", (e) => {{
  e.preventDefault();
  sessionStorage.setItem("token", "{JWT}");
  document.getElementById("g").style.display = "none";
}});
</script>""".encode()


async def test_turkish_fields_untyped_button_session_storage() -> None:
    async with LocalHttpServer({"/giris": Route(TR_FORM)}) as server:
        artifacts = await login(server, "/giris")
    assert artifacts.tokens == [JWT]  # type: ignore[attr-defined]


async def test_page_without_password_field() -> None:
    page = b"<!doctype html><title>Ana sayfa</title><a href='/login'>Giris</a>"
    async with LocalHttpServer({"/": Route(page)}) as server:
        artifacts = await login(server, "/")
    assert artifacts.error == LOGIN_FORM_NOT_FOUND  # type: ignore[attr-defined]


async def test_wrong_password_yields_no_session() -> None:
    async with LocalHttpServer() as server:
        form = FORM.replace(b"PORT", str(server.port).encode())
        server.routes["/login"] = Route(form)
        server.routes["/session"] = Route(form, status=401)  # form tekrar, oturum yok
        artifacts = await login(server)
    assert artifacts.tokens == [] and artifacts.cookies == []  # type: ignore[attr-defined]
    assert artifacts.error is None  # type: ignore[attr-defined]
