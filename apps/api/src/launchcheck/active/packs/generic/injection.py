"""Injection testleri (docs/PHASE3-ASAMA1.md §9; düzeltme 5).

İlke: açığın VARLIĞINI zararsız sinyalle kanıtla ve dur.
- Yalnızca GET parametreleri (varsayılan). POST gövdesine injection bu sürümde denenmez; raporda
  `untested: post_injection` görünür. NoSQL login atlatma hiç denenmez.
- Payload'lar yalnızca koşul (`AND 1=1` / `AND 1=2`), gecikme (`SLEEP`, `pg_sleep`, `sleep`) ve
  aritmetik (`7*7`) içerir. Tablo adı, `UNION`, `INSERT/UPDATE/DELETE/DROP` YOK (testli:
  `FORBIDDEN_TOKENS`). Gerçek satır okunmaz/değiştirilmez.
- SQL'de "zararsız metadata": veritabanı türü birkaç doğru/yanlış sorgusuyla belirlenir (sürümü
  karakter karakter çıkarmak yüzlerce istek ister; yapılmaz).
- Zaman temelli sinyaller iki kez ve bir kontrol isteğiyle doğrulanır (ağ gecikmesi yanlış alarmı).
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar
from urllib.parse import urlencode

from launchcheck.active.context import ActiveContext
from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.evidence import capture
from launchcheck.active.model import register_active
from launchcheck.active.packs.generic._common import endpoints, json_body, root, safe_get
from launchcheck.active.packs.generic.exposure import GenericCheck
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Finding, Severity
from launchcheck.config import get_settings

TARGETS_KEY = "generic.injection.targets"
SIMILAR = 0.05  # aynı sayılan yanıt uzunluğu farkı
DIFFERENT = 0.15  # farklı sayılan yanıt uzunluğu farkı
# Hiçbir payload'da geçmemesi gereken (veri okuyan/değiştiren) SQL/komut parçaları
FORBIDDEN_TOKENS = ("union", "insert", "update ", "delete", "drop", "from ", "into ", "rm ", "cat ")


@dataclass(frozen=True)
class Target:
    url: str  # sorgusuz uç
    param: str


async def targets(ctx: ActiveContext) -> list[tuple[Target, ActiveResponse]]:
    """(uç, parametre) çiftleri ve `param=1` taban yanıtı. Önce koddan bilinen parametreler,
    yoksa yaygın adlar. Taban yanıtı 5xx olan aday elenir. Testler arasında paylaşılır."""
    if TARGETS_KEY in ctx.cache:
        cached: list[tuple[Target, ActiveResponse]] = ctx.cache[TARGETS_KEY]
        return cached
    settings = get_settings()
    candidates: list[Target] = []
    for url, names in ctx.discovery.params.items():
        if ctx.scope.is_in_scope(url):
            candidates += [Target(url, n) for n in names]
    for url in endpoints(ctx, 6):
        if url not in ctx.discovery.params:
            candidates += [Target(url, n) for n in settings.phase3_injection_default_params]
    candidates.append(Target(root(ctx) + "/", "q"))
    out: list[tuple[Target, ActiveResponse]] = []
    for target in list(dict.fromkeys(candidates)):
        if len(out) >= settings.phase3_injection_max_targets:
            break
        base = await send(ctx, target, "1")
        if base is not None and base.status < 500:
            out.append((target, base))
    ctx.cache[TARGETS_KEY] = out
    return out


async def send(ctx: ActiveContext, target: Target, value: str) -> ActiveResponse | None:
    return await safe_get(ctx, f"{target.url}?{urlencode({target.param: value})}")


def similar(a: ActiveResponse, b: ActiveResponse, tolerance: float = SIMILAR) -> bool:
    if a.status != b.status:
        return False
    la, lb = len(a.body), len(b.body)
    return abs(la - lb) <= max(la, lb, 1) * tolerance


def different(a: ActiveResponse, b: ActiveResponse) -> bool:
    return a.status != b.status or not similar(a, b, DIFFERENT)


class InjectionCheck(GenericCheck):
    default_severity: ClassVar[Severity] = Severity.CRITICAL
    authed_rerun: ClassVar[bool] = True

    async def _targets(self, ctx: ActiveContext) -> list[tuple[Target, ActiveResponse]]:
        ctx.untested("post_injection")
        found = await targets(ctx)
        if not found:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return found

    def _finding(
        self, target: Target, base: str, method: str, response: ActiveResponse, **extra: Any
    ) -> Finding:
        evidence = {
            "path": target.url.removeprefix(base) or "/",
            "param": target.param,
            "method": method,
            **extra,
            **capture(response, proof=f"{method} sinyali (veri okunmadı)"),
        }
        return self.finding(evidence)


async def delayed(
    ctx: ActiveContext, target: Target, slow: str, fast: str, base: ActiveResponse
) -> ActiveResponse | None:
    """Gecikme iki kez görülmeli ve gecikmesiz kontrol hızlı dönmeli."""
    sleep_ms = get_settings().phase3_injection_sleep_s * 1000
    threshold = base.elapsed_ms + sleep_ms * 0.8
    first = await send(ctx, target, slow)
    if first is None or first.elapsed_ms < threshold:
        return None
    control = await send(ctx, target, fast)
    if control is None or control.elapsed_ms >= threshold:
        return None  # her şey yavaş: ağ/hedef yavaşlığı, açık değil
    second = await send(ctx, target, slow)
    return second if second is not None and second.elapsed_ms >= threshold else None


def _sleep_s() -> str:
    return f"{get_settings().phase3_injection_sleep_s:g}"


# --- SQL

# (doğru, yanlış) koşul çiftleri: tırnaklı ve sayısal bağlam
BOOLEAN_PAIRS = (
    ("1' AND '7'='7", "1' AND '7'='8"),
    ("1 AND 7=7", "1 AND 7=8"),
    ('1" AND "7"="7', '1" AND "7"="8'),
)
# Veritabanı türü: sadece doğru/yanlış dönen, veri okumayan yerleşik ifadeler
DBMS_PROBES: dict[str, Callable[[str], str]] = {
    "PostgreSQL": lambda q: f"1{q} AND version() LIKE {q}PostgreSQL%{q}--",
    "MySQL/MariaDB": lambda q: f"1{q} AND @@version_comment IS NOT NULL AND {q}a{q}={q}a",
    "Microsoft SQL Server": lambda q: f"1{q} AND @@SERVERNAME=@@SERVERNAME AND {q}a{q}={q}a",
    "SQLite": lambda q: f"1{q} AND sqlite_version()=sqlite_version() AND {q}a{q}={q}a",
}


def sql_sleep_payloads() -> list[tuple[str, str]]:
    s = _sleep_s()
    return [
        (f"1' AND SLEEP({s}) AND '1'='1", "1' AND SLEEP(0) AND '1'='1"),
        (f"1 AND SLEEP({s})", "1 AND SLEEP(0)"),
        (f"1';SELECT pg_sleep({s})--", "1';SELECT pg_sleep(0)--"),
        (f"1;WAITFOR DELAY '0:0:{int(float(s))}'--", "1;WAITFOR DELAY '0:0:0'--"),
    ]


@register_active
class InjSql(InjectionCheck):
    id: ClassVar[str] = "active.generic.inj_sql"

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base_url = root(ctx)
        for target, base in await self._targets(ctx):
            hit = await self._boolean(ctx, target, base)
            if hit is not None:
                quote, response = hit
                dbms = await self._dbms(ctx, target, base, quote)
                return [self._finding(target, base_url, "boolean", response, dbms=dbms)]
            for slow, fast in sql_sleep_payloads():
                response = await delayed(ctx, target, slow, fast, base)
                if response is not None:
                    return [self._finding(target, base_url, "time", response, dbms=None)]
        return []

    @staticmethod
    async def _boolean(
        ctx: ActiveContext, target: Target, base: ActiveResponse
    ) -> tuple[str, ActiveResponse] | None:
        for true_v, false_v in BOOLEAN_PAIRS:
            true_r = await send(ctx, target, true_v)
            if true_r is None or not similar(true_r, base):
                continue
            false_r = await send(ctx, target, false_v)
            if false_r is None or not different(false_r, base):
                continue
            again = await send(ctx, target, true_v)  # kararlılık: doğru koşul yine tabanla aynı
            if again is not None and similar(again, base):
                quote = true_v[1] if true_v[1] in "'\"" else ""
                return quote, false_r
        return None

    @staticmethod
    async def _dbms(
        ctx: ActiveContext, target: Target, base: ActiveResponse, quote: str
    ) -> str | None:
        if not get_settings().phase3_injection_read_metadata:
            return None
        for name, probe in DBMS_PROBES.items():
            response = await send(ctx, target, probe(quote))
            if response is not None and similar(response, base):
                return name
        return None


# --- NoSQL (operatör enjeksiyonu; yalnızca GET sorgu dizesi, login atlatma YOK)


@register_active
class InjNosql(InjectionCheck):
    id: ClassVar[str] = "active.generic.inj_nosql"

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base_url = root(ctx)
        marker = f"lc_none_{secrets.token_hex(4)}"
        tag = secrets.token_hex(3)
        for target, _ in await self._targets(ctx):
            plain = await send(ctx, target, marker)  # hiçbir kayıtla eşleşmemeli
            url = f"{target.url}?{urlencode({f'{target.param}[$ne]': marker})}"
            operator = await safe_get(ctx, url)
            # Kontrol: parametre HİÇ verilmemiş gibi (ilgisiz ad). Bilinmeyen `q[$ne]`'yi yok sayıp
            # varsayılan listeyi döndüren uç (çok yaygın) operatörden etkilenmiş sayılmaz.
            absent = await safe_get(ctx, f"{target.url}?{urlencode({f'lc_{tag}': marker})}")
            if plain is None or operator is None or absent is None or operator.status != 200:
                continue
            plain_n, operator_n = _record_count(plain), _record_count(operator)
            absent_n = _record_count(absent)
            if operator_n > max(plain_n, absent_n) and operator_n > 0:
                return [self._finding(target, base_url, "operator", operator, records=operator_n)]
        return []


def _record_count(response: ActiveResponse) -> int:
    data = json_body(response)
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        return len(lists[0]) if lists else int(bool(data) and response.status == 200)
    return 0


# --- Komut (yalnızca zaman temelli)


def command_payloads() -> list[tuple[str, str]]:
    s = _sleep_s()
    return [
        (f"1;sleep {s}", "1;sleep 0"),
        (f"1|sleep {s}", "1|sleep 0"),
        (f"$(sleep {s})", "$(sleep 0)"),
        (f"`sleep {s}`", "`sleep 0`"),
    ]


@register_active
class InjCommand(InjectionCheck):
    id: ClassVar[str] = "active.generic.inj_command"

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base_url = root(ctx)
        for target, base in await self._targets(ctx):
            for slow, fast in command_payloads():
                response = await delayed(ctx, target, slow, fast, base)
                if response is not None:
                    return [self._finding(target, base_url, "time", response)]
        return []


# --- SSTI

SSTI_SYNTAXES = ("{{%s}}", "${%s}", "<%%= %s %%>", "#{%s}")


@register_active
class InjSsti(InjectionCheck):
    id: ClassVar[str] = "active.generic.inj_ssti"

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base_url = root(ctx)
        tag = secrets.token_hex(3)
        for target, _ in await self._targets(ctx):
            for syntax in SSTI_SYNTAXES:
                first = await send(ctx, target, f"lc{tag}{syntax % '7*7'}{tag}lc")
                if first is None or f"lc{tag}49{tag}lc" not in first.text():
                    continue
                second = await send(ctx, target, f"lc{tag}{syntax % '7*8'}{tag}lc")
                if second is not None and f"lc{tag}56{tag}lc" in second.text():
                    return [
                        self._finding(target, base_url, "evaluation", second, syntax=syntax % "x")
                    ]
        return []


ALL_PAYLOADS: list[str] = [
    *(v for pair in BOOLEAN_PAIRS for v in pair),
    *(p(q) for p in DBMS_PROBES.values() for q in ("'", "")),
    *(v for pair in sql_sleep_payloads() for v in pair),
    *(v for pair in command_payloads() for v in pair),
    *(s % "7*7" for s in SSTI_SYNTAXES),
]
