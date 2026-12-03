"""Gerçek Chromium ile parolalı giriş (PHASE3-ASAMA2 §2 seçenek 3; karar 2026-12-03). `pytest -m
browser`; Playwright yoksa atlanır (CI'da worker-deep imajında). Gerçek ağa çıkılmaz: sayfalar
127.0.0.1'deki yerel sunucudan, test allowlist'iyle gelir.

Farklı yapılar (AGENTS §17a): sunucu oturumu + httpOnly çerez (düz HTML formu), SPA + localStorage
token + `/api/me` isteği (Supabase benzeri), Türkçe alan adları + tipsiz düğme + sessionStorage,
iki adımlı form (önce e-posta), e-postayla gelen doğrulama kodu (tek alan ve tek haneli kutular).
Yanlış pozitifler: parola alanı olmayan sayfa, yanlış parola, girişten sonra kupon kodu alanı olan
panel (kod istenmez). Kapsam: sayfa kaynakları başka host'tan yüklenebilir ama giriş isteği kapsam
dışı host'a gidemez.
"""

import pytest

from launchcheck.active.auth.browser_login import PlaywrightLoginDriver
from launchcheck.active.auth.login import (
    LOGIN_CAPTCHA,
    LOGIN_CODE_TIMEOUT,
    LOGIN_FORM_NOT_FOUND,
    LOGIN_HOST_NOT_VERIFIED,
    PASSWORD_LOGIN_REJECTED,
    LoginArtifacts,
    LoginSecret,
)
from launchcheck.deep.browser.launcher import BrowserLimits
from launchcheck.security.ssrf import UrlGuard
from tests.deep.browser.servers import LocalHttpServer, Route

pytestmark = pytest.mark.browser
playwright = pytest.importorskip("playwright")

UA = "LaunchCheckBot/1.0 (+https://launchcheck.example/bot)"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0LWEifQ.dGFyYXlpY2ktaW16YXNpLTEyMzQ1Njc4"
PASSWORD = "Test-Parola-123!"
CODE = "482913"


def guard() -> UrlGuard:
    async def resolve(host: str, port: int) -> list[str]:
        if host not in ("site.test", "kurban.test"):
            raise OSError("NXDOMAIN")
        return ["127.0.0.1"]

    return UrlGuard(resolver=resolve)  # type: ignore[arg-type]


class Codes:
    """Sahte kullanıcı: istenirse doğrulama kodunu verir; kaç kez sorulduğunu sayar."""

    def __init__(self, code: str | None = CODE) -> None:
        self.code = code
        self.asked = 0

    async def __call__(self) -> str | None:
        self.asked += 1
        return self.code


async def login(
    server: LocalHttpServer, path: str = "/login", codes: Codes | None = None
) -> LoginArtifacts:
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
    return await driver.login(secret, codes or Codes())


def first_lines(server: LocalHttpServer) -> list[bytes]:
    return [r.split(b"\r\n")[0] for r in server.requests]


FORM = b"""<!doctype html><title>Giris</title>
<script src="http://kurban.test:PORT/cdn.js"></script>
<form method="post" action="/session">
  <label>E-posta <input type="email" name="email"></label>
  <label>Parola <input type="password" name="password"></label>
  <button type="submit">Giris yap</button>
</form>"""


async def test_server_session_with_httponly_cookie() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(FORM.replace(b"PORT", str(server.port).encode()))
        server.routes["/cdn.js"] = Route(b"window.cdn = 1;", "text/javascript")
        server.routes["/session"] = Route(
            b"",
            status=302,
            headers={
                "Location": "/panel",
                "Set-Cookie": "sid=sunucu-oturumu-abcdef; HttpOnly; Path=/",
            },
        )
        server.routes["/panel"] = Route(b"<title>Panel</title><p>Hos geldin</p>")
        codes = Codes()
        artifacts = await login(server, codes=codes)
        lines = first_lines(server)
    cookies = {c["name"]: c for c in artifacts.cookies}
    assert cookies["sid"]["value"] == "sunucu-oturumu-abcdef" and cookies["sid"]["httpOnly"]
    assert b"POST /session HTTP/1.1" in lines
    assert b"GET /cdn.js HTTP/1.1" in lines  # sayfa kaynağı başka host'tan yüklenebilir
    assert artifacts.error is None and codes.asked == 0
    panel = [r for r in artifacts.requests if r.url.endswith("/panel")]
    assert panel and panel[0].document and "sid=sunucu-oturumu-abcdef" in panel[0].headers["cookie"]


async def test_login_post_to_unverified_host_is_blocked() -> None:
    async with LocalHttpServer() as server:
        form = FORM.replace(b"PORT", str(server.port).encode()).replace(
            b'action="/session"', f'action="http://kurban.test:{server.port}/session"'.encode()
        )
        server.routes["/login"] = Route(form)
        artifacts = await login(server)
        lines = first_lines(server)
    assert b"POST /session HTTP/1.1" not in lines
    assert artifacts.error == LOGIN_HOST_NOT_VERIFIED
    assert artifacts.blocked_hosts == ["kurban.test"]


SPA = b"""<!doctype html><title>Uygulama</title>
<div id="app"><form id="f"><input type="email" id="email"><input type="password" id="pw">
<button type="submit">Sign in</button></form></div>
<script>
async function me() {
  const raw = localStorage.getItem("sb-abc-auth-token");
  if (!raw) return;
  const t = JSON.parse(raw).access_token;
  await fetch("/api/me", { headers: { Authorization: "Bearer " + t, apikey: "anon-key-123" } });
}
document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await fetch("/auth/v1/token", { method: "POST" });
  const d = await r.json();
  localStorage.setItem("sb-abc-auth-token", JSON.stringify({ access_token: d.access_token,
    refresh_token: "yenileme-tokeni-alinmamali-123" }));
  document.getElementById("f").remove();
  me();
});
me();
</script>"""


async def test_spa_token_and_authed_api_request() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(SPA)
        server.routes["/"] = Route(SPA)
        server.routes["/auth/v1/token"] = Route(
            f'{{"access_token": "{JWT}"}}'.encode(), "application/json"
        )
        server.routes["/api/me"] = Route(b'{"id": "test-a"}', "application/json")
        artifacts = await login(server)
    assert artifacts.tokens == [JWT]
    me = [r for r in artifacts.requests if r.url.endswith("/api/me")]
    assert me and me[0].json and me[0].status == 200
    assert me[0].headers["authorization"] == f"Bearer {JWT}"
    assert me[0].headers["apikey"] == "anon-key-123"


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
    assert artifacts.tokens == [JWT]


TWO_STEP = f"""<!doctype html><title>Sign in</title>
<form id="s"><input type="email" name="identifier"><button type="submit">Continue</button></form>
<script>
const f = document.getElementById("s");
f.addEventListener("submit", (e) => {{
  e.preventDefault();
  if (!document.getElementById("pw")) {{
    f.querySelector("input").readOnly = true;
    const p = document.createElement("input"); p.type = "password"; p.id = "pw";
    f.insertBefore(p, f.querySelector("button"));
    return;
  }}
  localStorage.setItem("token", "{JWT}");
  f.remove();
}});
</script>""".encode()


async def test_two_step_email_then_password() -> None:
    async with LocalHttpServer({"/login": Route(TWO_STEP)}) as server:
        artifacts = await login(server)
    assert artifacts.error is None and artifacts.tokens == [JWT]


OTP = f"""<!doctype html><title>Giris</title>
<div id="box"><form id="f"><input type="email"><input type="password">
<button type="submit">Giris</button></form></div>
<script>
const box = document.getElementById("box");
document.getElementById("f").addEventListener("submit", (e) => {{
  e.preventDefault();
  box.innerHTML = '<p>E-postana gelen dogrulama kodunu gir</p>' + FIELDS +
    '<button id="ok">Dogrula</button>';
  document.getElementById("ok").addEventListener("click", () => {{
    const code = [...box.querySelectorAll("input")].map((i) => i.value).join("");
    if (code === "{CODE}") {{ localStorage.setItem("token", "{JWT}"); box.innerHTML = "Panel"; }}
    else {{ box.querySelector("p").textContent = "Kod hatali, tekrar dene"; }}
  }});
}});
</script>"""
SINGLE = '\'<input name="otp" inputmode="numeric" autocomplete="one-time-code">\''
SPLIT = "'" + '<input maxlength="1">' * 6 + "'"


@pytest.mark.parametrize("fields", [SINGLE, SPLIT], ids=["tek-alan", "kutular"])
async def test_verification_code_is_asked_and_entered(fields: str) -> None:
    page = OTP.replace("FIELDS", fields).encode()
    async with LocalHttpServer({"/login": Route(page)}) as server:
        codes = Codes()
        artifacts = await login(server, codes=codes)
    assert codes.asked == 1
    assert artifacts.error is None and artifacts.tokens == [JWT]


async def test_verification_code_not_given_in_time() -> None:
    page = OTP.replace("FIELDS", SINGLE).encode()
    async with LocalHttpServer({"/login": Route(page)}) as server:
        artifacts = await login(server, codes=Codes(None))
    assert artifacts.error == LOGIN_CODE_TIMEOUT and artifacts.tokens == []


async def test_wrong_verification_code_is_rejected() -> None:
    page = OTP.replace("FIELDS", SINGLE).encode()
    async with LocalHttpServer({"/login": Route(page)}) as server:
        artifacts = await login(server, codes=Codes("000000"))
    assert artifacts.error == PASSWORD_LOGIN_REJECTED and artifacts.tokens == []


COUPON_PANEL = b"""<!doctype html><title>Giris</title>
<form method="post" action="/session"><input type="email"><input type="password">
<button type="submit">Giris</button></form>"""
PANEL = b"""<!doctype html><title>Panel</title><h1>Siparislerim</h1>
<label>Kupon kodu <input name="coupon_code" inputmode="numeric"></label>
<p>Indirim kodunu girerek kazan</p>"""


async def test_coupon_code_field_after_login_is_not_a_verification_step() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(COUPON_PANEL)
        server.routes["/session"] = Route(
            b"", status=302, headers={"Location": "/panel", "Set-Cookie": "sid=abcdefgh; Path=/"}
        )
        server.routes["/panel"] = Route(PANEL)
        codes = Codes()
        artifacts = await login(server, codes=codes)
    assert codes.asked == 0 and artifacts.error is None


async def test_page_without_password_field() -> None:
    page = b"<!doctype html><title>Ana sayfa</title><a href='/login'>Giris</a>"
    async with LocalHttpServer({"/": Route(page)}) as server:
        artifacts = await login(server, "/")
    assert artifacts.error == LOGIN_FORM_NOT_FOUND


async def test_wrong_password_is_rejected() -> None:
    async with LocalHttpServer() as server:
        form = FORM.replace(b"PORT", str(server.port).encode())
        server.routes["/login"] = Route(form)
        server.routes["/session"] = Route(form, status=401)  # form tekrar, oturum yok
        artifacts = await login(server)
    assert artifacts.tokens == []
    assert artifacts.error == PASSWORD_LOGIN_REJECTED


CAPTCHA = b"""<!doctype html><title>Giris</title>
<form method="post" action="/session"><input type="email"><input type="password">
<div class="g-recaptcha" data-sitekey="x"></div><button type="submit">Giris</button></form>"""


async def test_captcha_blocks_login() -> None:
    async with LocalHttpServer() as server:
        server.routes["/login"] = Route(CAPTCHA)
        server.routes["/session"] = Route(CAPTCHA, status=400)
        artifacts = await login(server)
    assert artifacts.error == LOGIN_CAPTCHA
