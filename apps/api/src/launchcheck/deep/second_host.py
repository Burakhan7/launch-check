"""Platformun ikinci adresi (İş 3).

Üç hazır sinyal birleşir: sayfanın kendi başarılı yüklemesi, bundle/kaynak haritası/manifestodaki
mutlak adres, mevcut crt.sh yanıtındaki platform adı. Yeni host'a istek yok. Canlılık yalnızca
pasif: sayfa o host'tan bir kaynağı yüklediyse ya da sertifika kaydı yeniyse "ayakta". Yalnızca
kaynak haritasında görülen adres için canlılık uydurulmaz.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from launchcheck.checks.web.infra import matches_platform
from launchcheck.config import get_settings
from launchcheck.deep.context import DeepContext
from launchcheck.deep.external.subdomains import HOST_RE

CHECK_ID = "web.infra.second_host"
PAGE_REQUEST = "page_request"
JS_BUNDLE = "js_bundle"
SOURCE_MAP = "source_map"
MANIFEST = "manifest"
CERTIFICATE = "certificate"
_SOURCES = (PAGE_REQUEST, CERTIFICATE, JS_BUNDLE, SOURCE_MAP, MANIFEST)
_LIMIT = 8


def _host_of(value: object) -> str:
    text = str(value or "").strip().lower()
    if "://" in text:
        text = urlsplit(text).hostname or ""
    return text.split("/")[0].split(":")[0].rstrip(".")


def _twins(host: str) -> set[str]:
    bare = host.removeprefix("www.")
    return {host, bare, f"www.{bare}"}


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _entry_names(entry: dict[str, Any]) -> list[str]:
    dns_names = entry.get("dns_names")
    if isinstance(dns_names, list):
        raw = "\n".join(str(name) for name in dns_names)
    else:
        raw = f"{entry.get('name_value') or ''}\n{entry.get('common_name') or ''}"
    names: list[str] = []
    for line in raw.split("\n"):
        name = line.strip().lower().rstrip(".")
        if not name or "*" in name or "@" in name or not HOST_RE.match(name):
            continue
        names.append(name)
    return names


def _covers(names: list[str], domain: str) -> bool:
    suffix = "." + domain.lower().rstrip(".")
    domain = domain.lower().rstrip(".")
    return any(name == domain or name.endswith(suffix) for name in names)


def platform_certs_from_ct(
    payload: object, domain: str, platform_domains: list[str]
) -> list[dict[str, Any]]:
    """Aynı sertifika kaydında müşteri alan adı da geçen platform host'ları.

    Mevcut crt.sh / Cert Spotter gövdesini okur; yeni sorgu yok. Tarih yoksa `not_before` boş
    kalır ve canlılık kanıtı sayılmaz.
    """
    if not isinstance(payload, list) or not domain:
        return []
    found: dict[str, datetime | None] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        names = _entry_names(entry)
        if not _covers(names, domain):
            continue
        when = _parse_time(entry.get("not_before"))
        for name in names:
            if not matches_platform(name, platform_domains):
                continue
            previous = found.get(name)
            if name not in found or (when is not None and (previous is None or when > previous)):
                found[name] = when
    return [{"host": host, "not_before": found[host]} for host in sorted(found)]


def _recent(when: datetime | None, now: datetime, days: int) -> bool:
    if when is None or days <= 0:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    if when > now:
        return False
    return now - when <= timedelta(days=days)


def classify_second_hosts(
    *,
    origin_host: str,
    platform_domains: list[str],
    loaded: list[str],
    mentioned: list[tuple[str, str]],
    certs: list[tuple[str, datetime | None]],
    now: datetime,
    cert_recent_days: int,
) -> list[dict[str, Any]]:
    """İkinci adresler. `alive` True ya da None; False yazılmaz. Ağ yok."""
    origin = _host_of(origin_host)
    if not origin or matches_platform(origin, platform_domains):
        return []
    own = _twins(origin)
    loaded_set = {_host_of(host) for host in loaded}
    sources: dict[str, set[str]] = {}
    cert_when: dict[str, datetime | None] = {}

    def add(host: str, source: str) -> None:
        host = _host_of(host)
        if (
            not host
            or host in own
            or not matches_platform(host, platform_domains)
            or source not in _SOURCES
        ):
            return
        sources.setdefault(host, set()).add(source)

    for host in loaded_set:
        add(host, PAGE_REQUEST)
    for host, source in mentioned:
        add(host, source if source in _SOURCES else JS_BUNDLE)
    for host, when in certs:
        host = _host_of(host)
        add(host, CERTIFICATE)
        if host in sources and CERTIFICATE in sources[host]:
            previous = cert_when.get(host)
            if host not in cert_when or (
                when is not None and (previous is None or when > previous)
            ):
                cert_when[host] = when

    rows: list[dict[str, Any]] = []
    for host in sorted(sources):
        alive = host in loaded_set or _recent(cert_when.get(host), now, cert_recent_days)
        ordered = [source for source in _SOURCES if source in sources[host]]
        rows.append(
            {
                "host": host,
                "sources": ordered,
                "alive": True if alive else None,
                "seen": ordered[0],
            }
        )
    rows.sort(key=lambda row: (row["alive"] is not True, row["host"]))
    return rows[:_LIMIT]


def _mentioned(ctx: DeepContext) -> list[tuple[str, str]]:
    routes = ctx.meta.get("routes") or {}
    found: list[tuple[str, str]] = []
    for item in routes.get("offsite") or []:
        if isinstance(item, dict) and item.get("host"):
            found.append((str(item["host"]), str(item.get("source") or SOURCE_MAP)))
    for finding in ctx.parent_findings:
        if finding.check_id != "web.infra.origin_exposed":
            continue
        host = (finding.evidence or {}).get("host")
        if host:
            found.append((str(host), JS_BUNDLE))
    return found


def _certs(ctx: DeepContext) -> list[tuple[str, datetime | None]]:
    if ctx.external is None:
        return []
    rows: list[tuple[str, datetime | None]] = []
    for item in ctx.external.platform_certs:
        if not isinstance(item, dict) or not item.get("host"):
            continue
        when = item.get("not_before")
        rows.append((str(item["host"]), when if isinstance(when, datetime) else _parse_time(when)))
    return rows


def collect_second_hosts(ctx: DeepContext, now: datetime | None = None) -> list[dict[str, Any]]:
    settings = get_settings()
    origin = urlsplit(ctx.target_url or "").hostname or ctx.target_label
    render = ctx.render
    return classify_second_hosts(
        origin_host=origin or "",
        platform_domains=list(settings.web_platform_default_domains),
        loaded=list(render.loaded_hosts) if render is not None else [],
        mentioned=_mentioned(ctx),
        certs=_certs(ctx),
        now=now or datetime.now(UTC),
        cert_recent_days=settings.second_host_cert_recent_days,
    )


def apply_second_hosts(ctx: DeepContext) -> None:
    """Harita satırı ve tek bulgu. Skor, orkestratör bu bulguyu satır olarak yazınca girer."""
    from launchcheck.checks.web.deep.second_host import SecondHost

    hosts = collect_second_hosts(ctx)
    ctx.meta.pop("second_hosts", None)
    ctx.cache.pop("second_host_finding", None)
    if not hosts:
        return
    ctx.meta["second_hosts"] = hosts
    origin = _host_of(urlsplit(ctx.target_url or "").hostname or ctx.target_label)
    primary = next((row for row in hosts if row["alive"] is True), hosts[0])
    ctx.cache["second_host_finding"] = SecondHost().finding(
        {
            "site": origin,
            "host": primary["host"],
            "alive": True if primary["alive"] is True else None,
            "seen": primary["seen"],
            "hosts": hosts,
        }
    )
