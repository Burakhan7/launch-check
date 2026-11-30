"""A1.4 injection paketi (§9, düzeltme 5): zararsız sinyalle kanıt. Her test için 3 farklı yapı +
yanlış pozitifler; giden HİÇBİR payload'ın tablo okumadığı/veri değiştirmediği ayrıca kanıtlanır."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from urllib.parse import unquote

import httpx
import pytest

from launchcheck.active.context import ActiveContext
from launchcheck.active.discovery import Discovery
from launchcheck.active.model import ActiveCheck
from launchcheck.active.mutation.guard import MemoryMutationLog, MutationGuard
from launchcheck.active.packs.generic.injection import (
    ALL_PAYLOADS,
    FORBIDDEN_TOKENS,
    InjCommand,
    InjNosql,
    InjSql,
    InjSsti,
)
from launchcheck.active.results import NotApplicable
from launchcheck.checks.base import Finding
from launchcheck.config import get_settings
from launchcheck.deep.events import MemoryEventSink
from tests.active.helpers import SCAN_ID, SITE, make_client

SLEEP = 0.3
Handler = Callable[[httpx.Request], Awaitable[httpx.Response]]
ROW = {"id": 1, "name": "Kalem", "price": 5, "description": "Mavi tükenmez kalem, 0.7 mm uç"}


@pytest.fixture(autouse=True)
def short_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_injection_sleep_s", SLEEP)


async def run(
    check: type[ActiveCheck], handler: Handler, params: dict[str, list[str]] | None = None
) -> tuple[list[Finding], ActiveContext, list[httpx.Request]]:
    client, recorder, _ = make_client(handler)
    ctx = ActiveContext(
        scan_id=SCAN_ID,
        scope=client.scope,
        level="A",
        fingerprint={},
        client=client,
        mutations=MutationGuard(
            client, MemoryMutationLog(), SCAN_ID, allowed_kinds=frozenset(), dry_run=False
        ),
        events=MemoryEventSink(),
        discovery=Discovery(
            endpoints=[SITE + p for p in (params or {})],
            params={SITE + p: v for p, v in (params or {}).items()},
        ),
    )
    ctx.current_check = check.id
    findings = await check().run(ctx)
    for request in recorder.requests:
        assert request.method == "GET"
        sent = unquote(str(request.url.query)).lower()
        assert not any(token in sent for token in FORBIDDEN_TOKENS), sent
    assert ctx.untested_parts[check.id] == ["post_injection"]
    return findings, ctx, recorder.requests


def value(request: httpx.Request, name: str) -> str:
    return request.url.params.get(name, "")


def rows(n: int) -> httpx.Response:
    return httpx.Response(200, json=[ROW] * n)


# --- SQL


async def mysql_quoted(request: httpx.Request) -> httpx.Response:
    """Express + MySQL: WHERE category = '<v>'. Tırnaklı bağlam."""
    v = value(request, "category")
    if "'7'='8" in v:
        return rows(0)
    if "@@version_comment" in v:
        return rows(3)  # MySQL: ifade doğru
    if any(x in v for x in ("version()", "@@SERVERNAME", "sqlite_version")):
        return httpx.Response(500, text="error")
    if v == "1" or "'7'='7" in v:
        return rows(3)
    return rows(0)


async def postgres_numeric(request: httpx.Request) -> httpx.Response:
    """PHP + PostgreSQL: WHERE id = <v>. Sayısal bağlam."""
    v = value(request, "id")
    if v.endswith("7=8"):
        return httpx.Response(404, text="Bulunamadı")
    if "version() LIKE" in v:
        return rows(1)
    if v in ("1", "1 AND 7=7"):
        return rows(1)
    return httpx.Response(400, text="hatalı id")


async def mssql_time(request: httpx.Request) -> httpx.Response:
    """Laravel + SQL Server: ham sorgu, hep aynı yanıt ama WAITFOR çalışıyor (kör)."""
    v = value(request, "id")
    if re.search(r"WAITFOR DELAY '0:0:[1-9]", v):
        await asyncio.sleep(get_settings().phase3_injection_sleep_s + 0.1)
    return rows(1)


@pytest.mark.parametrize(
    ("handler", "params", "method", "dbms"),
    [
        (mysql_quoted, {"/api/products": ["category"]}, "boolean", "MySQL/MariaDB"),
        (postgres_numeric, {"/item.php": ["id"]}, "boolean", "PostgreSQL"),
        (mssql_time, {"/api/report": ["id"]}, "time", None),
    ],
)
async def test_sql_positive(
    handler: Handler,
    params: dict[str, list[str]],
    method: str,
    dbms: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if handler is mssql_time:
        monkeypatch.setattr(get_settings(), "phase3_injection_sleep_s", 1.0)
    findings, _, _ = await run(InjSql, handler, params)
    (finding,) = findings
    assert finding.evidence["method"] == method and finding.evidence["dbms"] == dbms
    assert finding.evidence["param"] == next(iter(params.values()))[0]


async def search_page(request: httpx.Request) -> httpx.Response:
    """Arama sayfası girdiyi sayfaya yazıyor (yansıma); sorguya karışmıyor."""
    v = value(request, "q")
    return httpx.Response(200, text=f"<h1>Arama: {v}</h1>" + "<p>sonuç</p>" * 40)


async def slow_everything(request: httpx.Request) -> httpx.Response:
    await asyncio.sleep(SLEEP + 0.1)  # her yanıt yavaş: gecikme sinyali değil
    return rows(1)


async def jittery(request: httpx.Request) -> httpx.Response:
    """Her yanıtta değişen reklam/zaman damgası (uzunluk küçük oynar)."""
    stamp = str(len(request.url.query) % 7)
    return httpx.Response(200, text="<p>içerik</p>" * 50 + stamp)


@pytest.mark.parametrize("handler", [search_page, slow_everything, jittery])
async def test_sql_false_positives(handler: Handler) -> None:
    findings, _, _ = await run(InjSql, handler, {"/search": ["q"]})
    assert findings == []


async def test_injection_not_applicable_when_nothing_answers() -> None:
    async def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(NotApplicable):
        await run(InjSql, broken)


# --- NoSQL


def mongo(param: str, leak: int) -> Handler:
    async def handler(request: httpx.Request) -> httpx.Response:
        query = unquote(str(request.url.query))
        if f"{param}[$ne]" in query:
            return rows(leak)  # operatör sorguyu "eşleşmeyen her şey"e çevirdi
        return rows(0) if value(request, param).startswith("lc_none_") else rows(1)

    return handler


@pytest.mark.parametrize(
    ("param", "path"),
    [("user", "/api/users"), ("token", "/api/invites"), ("slug", "/api/posts")],
)
async def test_nosql_positive(param: str, path: str) -> None:
    findings, _, _ = await run(InjNosql, mongo(param, 5), {path: [param]})
    (finding,) = findings
    assert finding.evidence["param"] == param and finding.evidence["records"] == 5


async def test_nosql_false_positives() -> None:
    async def ignores(request: httpx.Request) -> httpx.Response:
        return rows(0)

    async def featured(request: httpx.Request) -> httpx.Response:
        return rows(4)  # her aramada aynı öne çıkan liste

    for h in (ignores, featured):
        findings, _, _ = await run(InjNosql, h, {"/api/search": ["q"]})
        assert findings == []


# --- Komut


def shell(separator: str) -> Handler:
    async def handler(request: httpx.Request) -> httpx.Response:
        v = value(request, "host")
        match = re.search(re.escape(separator) + r"\s*sleep ([\d.]+)", v)
        if match and float(match.group(1)) > 0:
            await asyncio.sleep(get_settings().phase3_injection_sleep_s + 0.1)
        return httpx.Response(200, text="PING ok")

    return handler


@pytest.mark.parametrize(
    "separator", [";", "|", "$("]
)  # PHP shell_exec, Python os.popen, Node exec
async def test_command_positive(separator: str) -> None:
    findings, _, _ = await run(InjCommand, shell(separator), {"/api/ping": ["host"]})
    (finding,) = findings
    assert finding.evidence["method"] == "time" and finding.evidence["param"] == "host"


@pytest.mark.parametrize("handler", [slow_everything, search_page])
async def test_command_false_positives(handler: Handler) -> None:
    findings, _, _ = await run(InjCommand, handler, {"/api/ping": ["host"]})
    assert findings == []


# --- SSTI

ENGINES = {
    "jinja2": re.compile(r"\{\{(\d+)\*(\d+)\}\}"),
    "freemarker": re.compile(r"\$\{(\d+)\*(\d+)\}"),
    "erb": re.compile(r"<%= (\d+)\*(\d+) %>"),
}


def template(engine: str) -> Handler:
    async def handler(request: httpx.Request) -> httpx.Response:
        v = value(request, "name")
        rendered = ENGINES[engine].sub(lambda m: str(int(m.group(1)) * int(m.group(2))), v)
        return httpx.Response(200, text=f"<p>Merhaba {rendered}</p>")

    return handler


@pytest.mark.parametrize("engine", list(ENGINES))
async def test_ssti_positive(engine: str) -> None:
    findings, _, _ = await run(InjSsti, template(engine), {"/hello": ["name"]})
    (finding,) = findings
    assert finding.evidence["method"] == "evaluation"


async def literal(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=f"<p>Merhaba {value(request, 'name')}</p>")  # olduğu gibi


async def has_49(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200, text="<p>Fiyat 49 TL, 56 adet stokta</p>"
    )  # sayılar doğal olarak geçiyor


@pytest.mark.parametrize("handler", [literal, has_49])
async def test_ssti_false_positives(handler: Handler) -> None:
    findings, _, _ = await run(InjSsti, handler, {"/hello": ["name"]})
    assert findings == []


# --- güvenlik: payload'lar


def test_no_payload_reads_tables_or_changes_data() -> None:
    assert ALL_PAYLOADS
    for payload in ALL_PAYLOADS:
        lowered = payload.lower()
        assert not any(token in lowered for token in FORBIDDEN_TOKENS), payload
    assert not any(
        re.search(r"\b(users?|accounts?|passwords?|information_schema)\b", p.lower())
        for p in ALL_PAYLOADS
    )


async def test_targets_capped_and_shared_between_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "phase3_injection_max_targets", 2)
    params = {"/a": ["x", "y", "z"], "/b": ["w"]}
    _findings, ctx, requests = await run(InjSsti, literal, params)
    from launchcheck.active.packs.generic.injection import TARGETS_KEY

    assert len(ctx.cache[TARGETS_KEY]) == 2
    before = len(requests)
    ctx.current_check = InjSql.id
    await InjSql().run(ctx)  # taban istekleri tekrar atılmaz
    assert ctx.cache[TARGETS_KEY] and before > 0


async def test_nosql_endpoint_ignoring_unknown_param_is_not_injection() -> None:
    """`q[$ne]`'yi tanımayıp "q yok" gibi varsayılan listeyi döndüren arama ucu (A1.10 ön
    doğrulamasında bulunan yanlış pozitif)."""

    async def default_list(request: httpx.Request) -> httpx.Response:
        q = value(request, "q")
        return rows(0) if q.startswith("lc_none_") else rows(1 if q else 4)

    findings, _, _ = await run(InjNosql, default_list, {"/api/search": ["q"]})
    assert findings == []
