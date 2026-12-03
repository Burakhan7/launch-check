"""Başlıksız tarayıcıyla parolalı giriş (PHASE3-ASAMA2 §2 seçenek 3; karar 2026-12-03). Yalnızca
worker-deep imajında çalışır (Playwright + Chromium).

Faz 2'nin güvenli tarayıcı oturumu kullanılır (tüm trafik SSRF korumalı egress proxy'den, Chromium
ad çözemez, pop-up/indirme/izin/service worker yok). Faz 2'nin "forma yazma" yasağı burada geçerli
değildir: yalnızca sahipliği doğrulanmış sitede, kullanıcının kendi test hesabı için, onun
isteğiyle. Kapsam: GET/HEAD/OPTIONS her herkese açık adrese (normal ziyaretçi gibi sayfa kaynakları
yüklenir); veri gönderen istekler yalnızca `LoginSecret.in_scope` host'larına, diğerleri engellenir
ve kaydedilir (kullanıcıya "şu backend'i doğrula" denir).

Form bulma genel sinyallerle (site yapısına bağlı değil, AGENTS §17a):
- parola: görünür `input[type=password]`
- kullanıcı adı: aynı formdaki görünür `type=email` / `autocomplete=username|email` / ad-kimlik
  özniteliğinde mail, user, login, eposta, kullanici; yoksa formdaki ilk görünür metin alanı
- iki adımlı form: parola alanı yoksa önce e-posta yazılıp ilerlenir, parola alanı beklenir
- gönderme: formdaki görünür gönder düğmesi; yoksa alanda Enter
- doğrulama kodu: girişten sonra `autocomplete=one-time-code` ya da adı/kimliği kod/otp/verif
  içeren alan (kupon/posta kodu değil) + sayfada kod/doğrulama/2FA metni, veya tek haneli kutular
  (≥4). Kod kullanıcıdan istenir (`wait_code`), tarayıcı bekler.
Giriş sonrası: sitenin ana sayfası da açılır (uygulama açılışta kullanıcı bilgisini ister). Sayfanın
oturumla attığı istekler (fetch/xhr/sayfa; yalnızca oturum başlıkları), bookmarklet'in AYNI koduyla
token adayları ve tarayıcı çerezleri (httpOnly dahil) toplanır.
"""

import asyncio
import contextlib
import json
import re
from typing import Any
from urllib.parse import unquote, urlsplit

from launchcheck.active.auth.helper import _SOURCE as BOOKMARKLET_SOURCE
from launchcheck.active.auth.login import (
    AUTH_HEADER_RE,
    LOGIN_CAPTCHA,
    LOGIN_CODE_TIMEOUT,
    LOGIN_FORM_NOT_FOUND,
    LOGIN_HOST_NOT_VERIFIED,
    MAX_CAPTURED,
    PASSWORD_LOGIN_REJECTED,
    CapturedRequest,
    CodeWaiter,
    LoginArtifacts,
    LoginSecret,
)
from launchcheck.active.auth.vault import origin_of
from launchcheck.deep.browser.launcher import BrowserLimits, BrowserSession
from launchcheck.security.ssrf import UrlGuard

USERNAME_STRICT = (
    "input[type=email]",
    "input[autocomplete=username]",
    "input[autocomplete=email]",
    "input[name*=mail i]",
    "input[id*=mail i]",
    "input[name*=user i]",
    "input[id*=user i]",
    "input[name*=login i]",
    "input[name*=kullanici i]",
    "input[name*=eposta i]",
)
USERNAME_SELECTORS = (*USERNAME_STRICT, "input[type=text]", "input:not([type])")
SUBMIT_SELECTORS = ("button[type=submit]", "input[type=submit]", "button:not([type])")
PASSWORD_FIELD = "input[type=password]:visible"  # noqa: S105 (CSS seçici)
CODE_SELECTORS = (
    "input[autocomplete=one-time-code]",
    "input[name*=otp i]",
    "input[id*=otp i]",
    "input[name*=code i]",
    "input[id*=code i]",
    "input[name*=kod i]",
    "input[id*=kod i]",
    "input[name*=verif i]",
    "input[id*=verif i]",
    "input[inputmode=numeric]",
)
# Kod alanı sanılmaması gerekenler: kupon, indirim, posta kodu, ülke/telefon kodu
NOT_CODE_RE = re.compile(r"(coupon|promo|kupon|indirim|zip|postal|posta|country|ulke|phone|tel)")
CODE_TEXT_RE = re.compile(
    r"(code|kod|verif|doğrula|dogrula|one[- ]time|2fa|two[- ]factor|iki adım|tek kullanımlık|"
    r"otp|sms|authenticator)",
    re.IGNORECASE,
)
CAPTCHA_SELECTORS = (
    "iframe[src*=recaptcha]",
    "iframe[src*=hcaptcha]",
    "iframe[src*='challenges.cloudflare.com']",
    ".g-recaptcha",
    ".h-captcha",
    ".cf-turnstile",
)
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CAPTURE_TYPES = frozenset({"fetch", "xhr", "document"})
MIN_SPLIT_BOXES = 4
SETTLE_POLL_S = 0.5
CAPTURE_TIMEOUT_S = 3.0
# Sayfada çalışan bookmarklet: window.open'ı yakalayıp adresi döndürür (yeni sekme açılmaz)
CAPTURE = (
    "() => new Promise((resolve) => { window.open = (u) => { resolve(u); return null; };\n"
    + BOOKMARKLET_SOURCE.replace('"__HELPER_URL__', '"https://launchcheck.invalid/')
    + "\n})"
)


class _Recorder:
    """Kapsam dışına veri gönderen istekleri engeller; girişten sonraki istekleri kaydeder."""

    def __init__(self, secret: LoginSecret) -> None:
        self._secret = secret
        self.blocked: list[str] = []
        self.captured: list[CapturedRequest] = []
        self.capturing = False
        self._tasks: set[asyncio.Task[None]] = set()

    async def route(self, route: Any) -> None:
        request = route.request
        host = (urlsplit(request.url).hostname or "").lower()
        if request.method in SAFE_METHODS or self._secret.in_scope(host):
            await route.continue_()
            return
        if host not in self.blocked:
            self.blocked.append(host)
        await route.abort()

    def on_response(self, response: Any) -> None:
        if not self.capturing or len(self.captured) + len(self._tasks) >= MAX_CAPTURED:
            return
        if response.request.resource_type not in CAPTURE_TYPES:
            return
        task = asyncio.ensure_future(self._record(response))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _record(self, response: Any) -> None:
        with contextlib.suppress(Exception):
            request = response.request
            headers = await request.all_headers()
            kept = {
                k: v
                for k, v in headers.items()
                if k.lower() in ("authorization", "cookie") or AUTH_HEADER_RE.search(k)
            }
            ctype = (await response.all_headers()).get("content-type", "").lower()
            self.captured.append(
                CapturedRequest(
                    request.method,
                    request.url,
                    response.status,
                    json="json" in ctype,
                    document=request.resource_type == "document",
                    headers=kept,
                )
            )

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)


class PlaywrightLoginDriver:
    def __init__(
        self,
        guard: UrlGuard,
        user_agent: str,
        limits: BrowserLimits,
        settle_s: float = 10.0,
        allow: frozenset[tuple[str, int]] = frozenset(),
    ) -> None:
        """`allow`: YALNIZCA testlerde (127.0.0.1'deki yerel sunucu; bkz. EgressProxy)."""
        self._guard = guard
        self._ua = user_agent
        self._limits = limits
        self._settle_s = settle_s
        self._allow = allow

    async def login(self, secret: LoginSecret, wait_code: CodeWaiter) -> LoginArtifacts:
        recorder = _Recorder(secret)
        async with BrowserSession.open(
            self._guard, self._ua, self._limits, allow=self._allow
        ) as session:
            await session.context.route("**/*", recorder.route)
            page = await session.new_page()
            page.on("response", recorder.on_response)
            await _goto(page, secret.login_url)
            error, tokens = await self._submit_credentials(page, secret, recorder)
            if error is None and not tokens:
                # Token çıktıysa giriş tamam; yoksa site doğrulama kodu istiyor olabilir
                error = await self._maybe_code(page, wait_code)
            if error is None:
                # Uygulama açılışta kullanıcı bilgisini ister: ana sayfa da açılır (yakalanır)
                await _goto(page, origin_of(secret.login_url) + "/")
            tokens = await _tokens(page)
            cookies = await session.context.cookies()
            await recorder.drain()
        if error is None and recorder.blocked and not tokens and not _authed(recorder):
            error = LOGIN_HOST_NOT_VERIFIED
        return LoginArtifacts(
            tokens=tokens,
            cookies=[dict(c) for c in cookies],
            requests=recorder.captured,
            blocked_hosts=recorder.blocked,
            error=error,
        )

    async def _submit_credentials(
        self, page: Any, secret: LoginSecret, recorder: _Recorder
    ) -> tuple[str | None, list[str]]:
        error = await self._fill(page, secret, recorder)
        if error is not None:
            return error, []
        tokens = await self._settle(page, PASSWORD_FIELD)
        if tokens or await page.locator(PASSWORD_FIELD).count() == 0:
            return None, tokens
        if await _captcha(page):
            return LOGIN_CAPTCHA, []
        if recorder.blocked:
            return LOGIN_HOST_NOT_VERIFIED, []
        return PASSWORD_LOGIN_REJECTED, []

    async def _fill(self, page: Any, secret: LoginSecret, recorder: _Recorder) -> str | None:
        """Formu doldurup gönderir. Hata kodu ya da None (gönderildi)."""
        two_step = False
        password = page.locator(PASSWORD_FIELD).first
        if await password.count() == 0:
            two_step = True
            # İki adımlı form: önce e-posta, sonra parola ekranı
            first = await _username(page.locator("body"), USERNAME_STRICT)
            if first is None:
                return LOGIN_CAPTCHA if await _captcha(page) else LOGIN_FORM_NOT_FOUND
            await first.fill(secret.email)
            await _submit(page.locator("body"), first)
            if not await self._wait_for(page, PASSWORD_FIELD):
                return LOGIN_CAPTCHA if await _captcha(page) else LOGIN_FORM_NOT_FOUND
            password = page.locator(PASSWORD_FIELD).first
        form = password.locator("xpath=ancestor::form[1]")
        scope = form if await form.count() else page.locator("body")
        username = await _username(scope, USERNAME_SELECTORS)
        if username is None and not two_step:
            return LOGIN_FORM_NOT_FOUND
        if username is not None and not await username.input_value():
            await username.fill(secret.email)
        await password.fill(secret.password)
        recorder.capturing = True
        await _submit(scope, password)
        return None

    async def _maybe_code(self, page: Any, wait_code: CodeWaiter) -> str | None:
        """Site doğrulama kodu istiyorsa kullanıcıdan alır ve girer."""
        field = await _code_field(page)
        if field is None:
            return None
        code = await wait_code()
        if not code:
            return LOGIN_CODE_TIMEOUT
        if field == "split":
            boxes = page.locator("input[maxlength='1']:visible")
            for i, char in enumerate(code[: await boxes.count()]):
                await boxes.nth(i).fill(char)
            last = boxes.nth(min(len(code), await boxes.count()) - 1)
            await _submit(page.locator("body"), last)
        else:
            await field.fill(code)
            form = field.locator("xpath=ancestor::form[1]")
            await _submit(form if await form.count() else page.locator("body"), field)
        await self._settle(page, None)
        if await _code_field(page) is not None:
            return PASSWORD_LOGIN_REJECTED
        return None

    async def _wait_for(self, page: Any, selector: str) -> bool:
        deadline = asyncio.get_running_loop().time() + self._settle_s
        while asyncio.get_running_loop().time() < deadline:
            if await page.locator(selector).count():
                return True
            await asyncio.sleep(SETTLE_POLL_S)
        return False

    async def _settle(self, page: Any, gone_selector: str | None) -> list[str]:
        """Giriş isteği bitene kadar bekler: token bulunması ya da alanın kaybolması (alan
        verilmezse yalnızca ağın durulması). Çerezler ayrıca context'ten alınır."""
        deadline = asyncio.get_running_loop().time() + self._settle_s
        while True:
            with contextlib.suppress(Exception):
                await page.wait_for_load_state("networkidle", timeout=2000)
            # Önce formun durumu, SONRA token'lar: SPA token'ı yazıp formu aynı anda kaldırırsa
            # tersi sırada eski (boş) okuma ile çıkılırdı
            gone = gone_selector is None or await page.locator(gone_selector).count() == 0
            tokens = await _tokens(page)
            if tokens or gone or asyncio.get_running_loop().time() >= deadline:
                return tokens
            await asyncio.sleep(SETTLE_POLL_S)


async def _goto(page: Any, url: str) -> None:
    with contextlib.suppress(Exception):
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle", timeout=5000)


async def _username(scope: Any, selectors: tuple[str, ...]) -> Any:
    for selector in selectors:
        candidate = scope.locator(f"{selector}:visible").first
        if await candidate.count():
            return candidate
    return None


async def _submit(scope: Any, field: Any) -> None:
    for selector in SUBMIT_SELECTORS:
        button = scope.locator(f"{selector}:visible").first
        if await button.count():
            with contextlib.suppress(Exception):
                await button.click()
                return
            break
    with contextlib.suppress(Exception):
        await field.press("Enter")


async def _tokens(page: Any) -> list[str]:
    with contextlib.suppress(Exception):
        # Hata sayfasında (ör. engellenen gönderim) betik hiç yanıt vermeyebilir: süre sınırı
        url = await asyncio.wait_for(page.evaluate(CAPTURE), CAPTURE_TIMEOUT_S)
        data = json.loads(unquote(str(url).split("#", 1)[1]))
        return [t for t in data.get("tokens", []) if isinstance(t, str)]
    return []


async def _captcha(page: Any) -> bool:
    for selector in CAPTCHA_SELECTORS:
        with contextlib.suppress(Exception):
            if await page.locator(selector).count():
                return True
    return False


async def _code_field(page: Any) -> Any:
    """Doğrulama kodu alanı (locator), tek haneli kutular ("split") ya da None."""
    if await page.locator("input[maxlength='1']:visible").count() >= MIN_SPLIT_BOXES:
        return "split"
    with contextlib.suppress(Exception):
        text = await page.locator("body").inner_text()
        for selector in CODE_SELECTORS:
            fields = page.locator(f"{selector}:visible")
            for i in range(await fields.count()):
                field = fields.nth(i)
                values = [await field.get_attribute(a) for a in ("name", "id", "placeholder")]
                attrs = " ".join(v or "" for v in values).lower()
                if NOT_CODE_RE.search(attrs):
                    continue
                one_time = (await field.get_attribute("autocomplete") or "") == "one-time-code"
                if one_time or CODE_TEXT_RE.search(text):
                    return field
    return None


def _authed(recorder: _Recorder) -> bool:
    return any(r.has_credentials and 200 <= r.status < 300 for r in recorder.captured)
