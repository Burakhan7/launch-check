"""Oturumlu istemci (PHASE3-ASAMA2 §3, §5): Seviye B testleri bir hesabın oturumuyla buradan
istek atar.

Kapsam kilidi token'a da uygulanır, iki katmanda:
1. Oturum parçası yalnızca bağlı olduğu origin'e eklenir (`Credential.origin`). Başka bir origin'e
   oturumlu istek istenirse istek HİÇ gönderilmez (`OutOfScopeError`), oturumsuz da gönderilmez:
   test sessizce yanlış sonuç üretmesin.
2. İstek yine `ActiveClient`'tan geçer: tarama kapsamı, egress proxy, bütçe, denetim logu aynen.

Oturum değerleri denetim loguna girmez (yalnızca URL şablonu yazılır) ve kanıttan `vault.redact`
ile silinir. Yazma istekleri mutation guard'dan geçer; `headers_for` onlara başlığı verir.
"""

from collections.abc import Mapping
from typing import Any

from launchcheck.active.auth.vault import Account, AuthSession, origin_of
from launchcheck.active.engine.client import ActiveClient, ActiveResponse
from launchcheck.active.errors import OutOfScopeError
from launchcheck.active.ownership.scope import Scope


def session_headers(
    session: AuthSession, url: str, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Bu URL'ye gidecek oturum başlıkları (+ `extra`). Oturumun bağlı olmadığı origin →
    `OutOfScopeError`. Testin verdiği `Authorization`/`Cookie` oturumunkini EZEMEZ."""
    origin = origin_of(url)
    if origin not in session.origins:
        raise OutOfScopeError(origin)
    headers, cookies = session.for_origin(origin)
    own = {h.lower() for h in headers}
    out = {k: v for k, v in (extra or {}).items() if k.lower() not in own and k.lower() != "cookie"}
    out.update(headers)
    if cookies:
        out["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return out


class AuthedClient:
    def __init__(self, client: ActiveClient, session: AuthSession) -> None:
        self._client = client
        self._session = session

    @property
    def account(self) -> Account:
        return self._session.account

    @property
    def scope(self) -> Scope:
        return self._client.scope

    @property
    def origins(self) -> frozenset[str]:
        """Oturumun gönderilebileceği origin'ler."""
        return self._session.origins

    def headers_for(self, url: str, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        return session_headers(self._session, url, extra)

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
    ) -> ActiveResponse:
        return await self._client.request(
            method, url, headers=self.headers_for(url, headers), params=params
        )

    async def get(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("GET", url, **kwargs)

    async def head(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("HEAD", url, **kwargs)


class SessionInjectingClient:
    """B2.6: Seviye A testlerini giriş yapmış hâlde tekrar koşmak için `ActiveClient` yerine geçer.
    Oturumun bağlı olduğu origin'lere giden OKUMA isteklerine oturum başlığını ekler; diğer
    origin'lere oturumsuz gider (oturum asla bağlı olmadığı yere gitmez). Yazma yolu (guard) ve
    diğer her şey alttaki istemciye aynen devredilir."""

    def __init__(self, client: ActiveClient, session: AuthSession) -> None:
        self._client = client
        self._session = session

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    @property
    def scope(self) -> Scope:
        return self._client.scope

    def _headers(self, url: str, headers: Mapping[str, str] | None) -> Mapping[str, str] | None:
        if origin_of(url) in self._session.origins:
            return session_headers(self._session, url, headers)
        return headers

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
    ) -> ActiveResponse:
        return await self._client.request(
            method, url, headers=self._headers(url, headers), params=params
        )

    async def get(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("GET", url, **kwargs)

    async def head(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("HEAD", url, **kwargs)

    async def options(self, url: str, **kwargs: Any) -> ActiveResponse:
        return await self.request("OPTIONS", url, **kwargs)
