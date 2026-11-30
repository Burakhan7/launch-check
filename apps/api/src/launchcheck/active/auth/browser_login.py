"""Başlıksız tarayıcıyla parolalı giriş (PHASE3-ASAMA2 §2 seçenek 3). Yalnızca worker-deep
imajında çalışır (Playwright + Chromium).

Faz 2'nin güvenli tarayıcı oturumu kullanılır (tüm trafik egress proxy'den, Chromium ad çözemez,
pop-up/indirme/izin yok) ve proxy'ye Faz 3 kapsam filtresi eklenir: tarayıcı yalnızca
`LoginSecret.hosts`'a (443) gidebilir. Faz 2'nin "forma yazma" yasağı burada geçerli değildir:
yalnızca sahipliği doğrulanmış sitede, kullanıcının kendi test hesabı için, onun isteğiyle.

Form bulma genel sinyallerle (site yapısına bağlı değil, AGENTS §17a):
- parola: görünür `input[type=password]`
- kullanıcı adı: aynı formdaki görünür `type=email` / `autocomplete=username|email` / ad-kimlik
  özniteliğinde mail, user, login, eposta, kullanici; yoksa formdaki ilk görünür metin alanı
- gönderme: formdaki görünür gönder düğmesi; yoksa parola alanında Enter
Giriş sonrası: bookmarklet'in AYNI kodu sayfada çalıştırılır (window.open yakalanır) → token
adayları; tarayıcı çerezleri (httpOnly dahil) context'ten.
"""

import asyncio
import contextlib
import json
from typing import Any
from urllib.parse import unquote

from launchcheck.active.auth.helper import _SOURCE as BOOKMARKLET_SOURCE
from launchcheck.active.auth.login import (
    LOGIN_FORM_NOT_FOUND,
    LoginArtifacts,
    LoginSecret,
)
from launchcheck.deep.browser.launcher import BrowserLimits, BrowserSession
from launchcheck.security.ssrf import UrlGuard

USERNAME_SELECTORS = (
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
    "input[type=text]",
    "input:not([type])",
)
SUBMIT_SELECTORS = ("button[type=submit]", "input[type=submit]", "button:not([type])")
SETTLE_POLL_S = 0.5
# Sayfada çalışan bookmarklet: window.open'ı yakalayıp adresi döndürür (yeni sekme açılmaz)
CAPTURE = (
    "() => new Promise((resolve) => { window.open = (u) => { resolve(u); return null; };\n"
    + BOOKMARKLET_SOURCE.replace('"__HELPER_URL__', '"https://launchcheck.invalid/')
    + "\n})"
)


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

    async def login(self, secret: LoginSecret) -> LoginArtifacts:
        allowed = {_host_port(h) for h in secret.hosts}

        def in_scope(host: str, port: int) -> bool:
            return (host.lower().rstrip("."), port) in allowed

        async with BrowserSession.open(
            self._guard, self._ua, self._limits, allow=self._allow, host_filter=in_scope
        ) as session:
            page = await session.new_page()
            with contextlib.suppress(Exception):
                await page.goto(secret.login_url, wait_until="domcontentloaded")
                await page.wait_for_load_state("networkidle", timeout=5000)
            password = page.locator("input[type=password]:visible").first
            if await password.count() == 0:
                return LoginArtifacts(error=LOGIN_FORM_NOT_FOUND)
            form = password.locator("xpath=ancestor::form[1]")
            scope = form if await form.count() else page.locator("body")
            username = None
            for selector in USERNAME_SELECTORS:
                candidate = scope.locator(f"{selector}:visible").first
                if await candidate.count():
                    username = candidate
                    break
            if username is None:
                return LoginArtifacts(error=LOGIN_FORM_NOT_FOUND)
            await username.fill(secret.email)
            await password.fill(secret.password)
            submitted = False
            for selector in SUBMIT_SELECTORS:
                button = scope.locator(f"{selector}:visible").first
                if await button.count():
                    with contextlib.suppress(Exception):
                        await button.click()
                        submitted = True
                    break
            if not submitted:
                await password.press("Enter")
            tokens = await self._settle(page)
            cookies = await session.context.cookies()
            return LoginArtifacts(tokens=tokens, cookies=[dict(c) for c in cookies])

    async def _settle(self, page: Any) -> list[str]:
        """Giriş isteği bitene kadar bekler: token bulunması ya da parola alanının kaybolması.
        Çerezler (httpOnly dahil) ayrıca context'ten alınır."""
        deadline = asyncio.get_running_loop().time() + self._settle_s
        tokens: list[str] = []
        while True:
            with contextlib.suppress(Exception):
                await page.wait_for_load_state("networkidle", timeout=2000)
            # Önce formun durumu, SONRA token'lar: SPA token'ı yazıp formu aynı anda kaldırırsa
            # tersi sırada eski (boş) okuma ile çıkılırdı
            gone = await page.locator("input[type=password]:visible").count() == 0
            with contextlib.suppress(Exception):
                url = await page.evaluate(CAPTURE)
                data = json.loads(unquote(str(url).split("#", 1)[1]))
                tokens = [t for t in data.get("tokens", []) if isinstance(t, str)]
            if tokens or gone or asyncio.get_running_loop().time() >= deadline:
                return tokens
            await asyncio.sleep(SETTLE_POLL_S)


def _host_port(entry: str) -> tuple[str, int]:
    """`siten.com` → 443; testteki yerel sunucu için `127.0.0.1:8765`."""
    host, sep, port = entry.lower().rpartition(":")
    if sep and port.isdigit():
        return host, int(port)
    return entry.lower(), 443
