"""Kimlik doğrulamalı keşif ve iki hesap (PHASE3-ASAMA2 §4, §6.1).

Her geçerli oturumla:
1. **Canlılık:** doğrulama adresi oturumla yeniden istenir; artık giriş yapılmamış gibi dönüyorsa
   oturum "süresi doldu" olur (kurulumdan taramaya kadar düşmüş olabilir).
2. **Kimlik:** hesabın kullanıcı kimliği token'ın `sub`/`user_id`/`uid` alanından (imza doğrulanmaz,
   yalnızca okunur) ya da doğrulama adresinin JSON yanıtından.
3. **Uçlar:** oturumsuz keşfin uçları + oturum siteye bağlıysa giriş yapmış hâlde yeniden keşif.
   Yalnızca GET; çıkış/silme gibi yollar (`LC_PHASE3_AUTH_UNSAFE_PATH_WORDS`) HİÇ çağrılmaz.
4. **Kayıtlar:** JSON liste dönen uçlardaki nesnelerin kimlikleri; her kaydın tekil adresi
   (`<koleksiyon>/<id>`, Supabase'te `?<id>=eq.<id>`) aynı oturumla doğrulanır.

**"Kendi kaydı" kuralı (§6.1, gerçek müşteri verisine dokunmamak için):** bir kayıt bir hesabın
ancak şu durumda kendi kaydıdır:
- sahip alanı (`user_id`, `owner_id`… `LC_PHASE3_OWNER_FIELDS`) hesabın kimliğine eşitse, ya da
- sahip alanı yoksa: iki hesap da koleksiyonu listeledi ve kayıt YALNIZCA bu hesabın listesinde,
  ya da kaydın kimliği hesabın kendi kimliği (profil kaydı).
İki hesabın da gördüğü kayıtlar ortak/herkese açık sayılır, hiçbir testte kullanılmaz. Liste
herkesin verisini döndürüyorsa sahipsiz kayıtların hepsi iki hesapta da görünür → hiçbiri seçilmez.

Değerler saklanmaz: yalnızca kimlik, alan ADLARI ve adresler (bellekte; rapora sayılar girer).
"""

import base64
import contextlib
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from launchcheck.active.auth.client import AuthedClient
from launchcheck.active.auth.vault import ACCOUNTS, Account, AuthSession, origin_of
from launchcheck.active.discovery import SupabaseProject, discover
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError

logger = logging.getLogger(__name__)

ID_FIELDS = ("id", "uuid", "_id")
USER_ID_CLAIMS = ("sub", "user_id", "uid", "id")
LIST_WRAPPERS = ("data", "items", "results", "rows", "records", "list")
ResourceKind = Literal["rest", "supabase"]


@dataclass(frozen=True)
class OwnedResource:
    kind: ResourceKind
    collection: str  # liste adresi (Supabase'te tablo uç adresi)
    item_url: str  # tekil kaydın adresi
    resource_id: str
    id_field: str
    owner_field: str | None
    fields: tuple[str, ...]  # yalnızca alan ADLARI (mass assignment / yetki testleri için)
    # Kayda erişirken gereken herkese açık başlıklar (Supabase `apikey`); repr'de yok
    headers: tuple[tuple[str, str], ...] = field(default=(), repr=False)


@dataclass
class AccountView:
    account: Account
    user_id: str | None = None
    # Planı: True = açıkça ücretsiz, False = ücretli, None = anlaşılamadı (paywall testi için)
    free_plan: bool | None = None
    endpoints: list[str] = field(default_factory=list)  # oturumla 2xx dönen GET uçları
    resources: list[OwnedResource] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "user_id_known": self.user_id is not None,
            "plan_known": self.free_plan is not None,
            "endpoints": len(self.endpoints),
            "resources": len(self.resources),
        }


@dataclass
class _Listing:
    """Bir hesabın bir koleksiyonda gördükleri (ham satırlar yalnızca bu fonksiyonun ömründe)."""

    kind: ResourceKind
    collection: str
    rows: list[dict[str, Any]]
    item_url: Any  # (id_field, id) → adres
    headers: dict[str, str]


def _norm(name: str) -> str:
    return name.lower().replace("_", "").replace("-", "")


def jwt_user_id(session: AuthSession) -> str | None:
    """Oturumdaki JWT'nin kullanıcı kimliği (imza doğrulanmaz; yalnızca okunur)."""
    for value in session.secret_values():
        parts = value.split(".")
        if len(parts) != 3:
            continue
        with contextlib.suppress(ValueError, json.JSONDecodeError):
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
            if isinstance(payload, dict):
                for claim in USER_ID_CLAIMS:
                    if isinstance(payload.get(claim), str | int) and str(payload[claim]):
                        return str(payload[claim])
    return None


def _json(response: ActiveResponse) -> Any:
    if not 200 <= response.status < 300:
        return None
    try:
        return json.loads(response.body)
    except ValueError:
        return None


def json_user_id(data: Any) -> str | None:
    """`/api/me` benzeri yanıttan kullanıcı kimliği: kökte ya da `user`/`data` altında."""
    for node in (
        data,
        *(data.get(k) for k in ("user", "data", "profile") if isinstance(data, dict)),
    ):
        if isinstance(node, dict):
            for key in ("id", "user_id", "uid", "sub"):
                if isinstance(node.get(key), str | int) and str(node[key]):
                    return str(node[key])
    return None


def rows_of(data: Any) -> list[dict[str, Any]]:
    """Liste ya da `{data: [...]}` gibi sarılı liste → kimliği olan nesneler."""
    if isinstance(data, dict):
        for key in LIST_WRAPPERS:
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict) and _id_field(r) is not None]


def plan_state(data: Any, plan_fields: list[str], free_values: list[str]) -> bool | None:
    """`/api/me` yanıtından plan: True açıkça ücretsiz, False ücretli, None anlaşılamadı. Kök ya da
    `user`/`data`/`profile`/`subscription` altında; boolean alanlar (`is_pro`) da okunur."""
    wanted = {_norm(f) for f in plan_fields}
    free = {v.lower() for v in free_values}
    nodes = [data]
    if isinstance(data, dict):
        nodes += [data.get(k) for k in ("user", "data", "profile", "subscription", "account")]
    for node in nodes:
        if not isinstance(node, dict):
            continue
        for key, value in node.items():
            if _norm(key) not in wanted:
                continue
            if isinstance(value, bool):
                return not value  # is_pro: false → ücretsiz
            if value is None:
                return True
            if isinstance(value, str | int):
                return str(value).strip().lower() in free
            if isinstance(value, dict):
                inner = value.get("name") or value.get("status") or value.get("tier")
                if isinstance(inner, str):
                    return inner.strip().lower() in free
    return None


def records_of(data: Any) -> list[dict[str, Any]]:
    """Tekil kayıt yanıtı: düz nesne, `{data: {...}}` gibi sarılı nesne ya da liste."""
    if isinstance(data, dict):
        if _id_field(data) is not None:
            return [data]
        for key in (*LIST_WRAPPERS, "item", "record", "result"):
            inner = data.get(key)
            if isinstance(inner, dict) and _id_field(inner) is not None:
                return [inner]
    return rows_of(data)


def _id_field(row: dict[str, Any]) -> str | None:
    return next((k for k in ID_FIELDS if isinstance(row.get(k), str | int) and str(row[k])), None)


def _owner_field(row: dict[str, Any], owner_fields: list[str]) -> str | None:
    wanted = {_norm(f) for f in owner_fields}
    return next((k for k in row if _norm(k) in wanted and isinstance(row[k], str | int)), None)


def is_unsafe_path(url: str, words: list[str]) -> bool:
    path = urlsplit(url).path.lower()
    return any(w in path for w in words)


class AccountDiscovery:
    def __init__(
        self,
        clients: dict[Account, AuthedClient],
        sessions: dict[Account, AuthSession],
        *,
        site_origin: str,
        check_url: str | None,
        endpoints: list[str],
        supabase: list[SupabaseProject],
        owner_fields: list[str],
        unsafe_words: list[str],
        max_endpoints: int,
        max_items: int,
        max_scripts: int,
        plan_fields: list[str] | None = None,
        free_values: list[str] | None = None,
    ) -> None:
        self._plan_fields = plan_fields or []
        self._free_values = free_values or []
        self._clients = clients
        self._sessions = sessions
        self._site = site_origin
        self._check_url = check_url
        self._endpoints = endpoints
        self._supabase = supabase
        self._owner_fields = owner_fields
        self._unsafe = unsafe_words
        self._max_endpoints = max_endpoints
        self._max_items = max_items
        self._max_scripts = max_scripts

    async def alive(self, account: Account) -> bool:
        """Doğrulama adresi oturumla hâlâ açılıyor mu (kurulumdan bu yana düşmüş olabilir)."""
        if not self._check_url:
            return True
        try:
            response = await self._clients[account].get(self._check_url)
        except (ActiveRequestError, OutOfScopeError):
            return True  # ağ hatası oturumun düştüğünü göstermez
        return not (response.status in (401, 403) or 300 <= response.status < 400)

    async def run(self) -> dict[Account, AccountView]:
        views = {a: AccountView(a) for a in self._clients}
        listings: dict[Account, dict[str, _Listing]] = {}
        for account, client in self._clients.items():
            view = views[account]
            me = await self._me(client)
            view.user_id = jwt_user_id(self._sessions[account]) or json_user_id(me)
            view.free_plan = plan_state(me, self._plan_fields, self._free_values)
            listings[account] = await self._collect(client, view)
        self._assign(views, listings)
        return views

    async def _me(self, client: AuthedClient) -> Any:
        if not self._check_url:
            return None
        with contextlib.suppress(ActiveRequestError, OutOfScopeError):
            return _json(await client.get(self._check_url))
        return None

    def _candidate_endpoints(self, extra: list[str], client: AuthedClient) -> list[str]:
        out: list[str] = []
        for url in [*self._endpoints, *extra]:
            if (
                url not in out
                and "{" not in url
                and origin_of(url) in client.origins
                and not is_unsafe_path(url, self._unsafe)
            ):
                out.append(url)
        return out[: self._max_endpoints]

    async def _collect(self, client: AuthedClient, view: AccountView) -> dict[str, _Listing]:
        listings: dict[str, _Listing] = {}
        extra: list[str] = []
        if self._site in client.origins:
            # Giriş yapınca açılan sayfalar/scriptler başka uçlar gösterebilir
            authed = await discover(client, self._site, self._max_scripts, self._max_endpoints)  # type: ignore[arg-type]
            extra = authed.endpoints
        for url in self._candidate_endpoints(extra, client):
            try:
                response = await client.get(url)
            except (ActiveRequestError, OutOfScopeError):
                continue
            if not 200 <= response.status < 300:
                continue
            view.endpoints.append(url)
            rows = rows_of(_json(response))
            if rows:
                base = url.split("?", 1)[0].rstrip("/")
                listings[url] = _Listing(
                    "rest", url, rows, lambda f, i, b=base: f"{b}/{quote(str(i), safe='')}", {}
                )
        for project in self._supabase:
            if project.url not in client.origins:
                continue
            headers = {"apikey": project.anon_key} if project.anon_key else {}
            for table in project.tables[: self._max_endpoints]:
                url = f"{project.url}/rest/v1/{quote(table)}?select=*&limit={self._max_items * 4}"
                try:
                    response = await client.get(url, headers=headers)
                except (ActiveRequestError, OutOfScopeError):
                    continue
                rows = rows_of(_json(response))
                if 200 <= response.status < 300:
                    view.endpoints.append(url)
                if rows:
                    base = f"{project.url}/rest/v1/{quote(table)}"
                    listings[url] = _Listing(
                        "supabase",
                        url,
                        rows,
                        lambda f, i, b=base: f"{b}?{f}=eq.{quote(str(i), safe='')}&select=*",
                        headers,
                    )
        return listings

    def _assign(
        self, views: dict[Account, AccountView], listings: dict[Account, dict[str, _Listing]]
    ) -> None:
        both = len(listings) == len(ACCOUNTS)
        for account, mine in listings.items():
            other = next((listings[a] for a in listings if a != account), {})
            user_id = views[account].user_id
            for url, listing in mine.items():
                theirs = (
                    {str(r[_id_field(r)]) for r in other[url].rows}  # type: ignore[index]
                    if url in other
                    else None
                )
                chosen = []
                for row in listing.rows:
                    id_field = _id_field(row)
                    assert id_field is not None
                    rid = str(row[id_field])
                    owner = _owner_field(row, self._owner_fields)
                    if owner is not None:
                        own = user_id is not None and str(row[owner]) == user_id
                    elif rid == user_id:
                        own = True  # profil kaydı
                    else:
                        own = both and theirs is not None and rid not in theirs
                    if own:
                        chosen.append((row, id_field, rid, owner))
                for row, id_field, rid, owner in chosen[: self._max_items]:
                    views[account].resources.append(
                        OwnedResource(
                            listing.kind,
                            url,
                            listing.item_url(id_field, rid),
                            rid,
                            id_field,
                            owner,
                            tuple(sorted(row)),
                            tuple(listing.headers.items()),
                        )
                    )

    async def verify_items(self, views: dict[Account, AccountView]) -> None:
        """Her kaydın tekil adresi aynı oturumla açılıyor ve o kaydı döndürüyor mu; açılmayan
        adres (ör. REST'te `/notes/<id>` yok) testlerde kullanılmaz."""
        for account, view in views.items():
            client = self._clients[account]
            kept = []
            for resource in view.resources:
                headers = dict(resource.headers)
                try:
                    response = await client.get(resource.item_url, headers=headers)
                except (ActiveRequestError, OutOfScopeError):
                    continue
                found = records_of(_json(response))
                if any(str(r.get(resource.id_field)) == resource.resource_id for r in found):
                    kept.append(resource)
            view.resources = kept
