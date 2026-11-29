"""Jenerik paket: kimliksiz erişilen veri ve yönetim yüzeyleri (yalnızca okuma).

Kanıt asgari: alan ADLARI, kayıt sayısı (üst sınırlı), yol ve maskeli kısa alıntı. Değerler
saklanmaz.
"""

import re
from typing import Any, ClassVar
from urllib.parse import quote

from launchcheck.active.context import ActiveContext
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.active.evidence import capture
from launchcheck.active.model import ActiveCheck, register_active
from launchcheck.active.packs.generic._common import (
    baseline,
    endpoints,
    json_body,
    looks_like_baseline,
    record_count,
    root,
    safe_get,
    sensitive_fields,
)
from launchcheck.active.results import NotApplicable, NotApplicableReason
from launchcheck.checks.base import Category, Finding, Severity
from launchcheck.config import get_settings

MAX_RECORDS_REPORTED = 100
ID_SEGMENT_RE = re.compile(r"^\d{1,12}$")
PROTECTED = (401, 403)


class GenericCheck(ActiveCheck):
    pack: ClassVar[str] = "generic"
    category: ClassVar[Category] = Category.SECURITY

    def applies_when(self, ctx: ActiveContext) -> bool:
        return True  # protokol/davranış düzeyinde: her sitede


def _template(url: str, base: str) -> str:
    return url.removeprefix(base) or "/"


@register_active
class ApiUnauthData(GenericCheck):
    """Sitenin kendi API uçları kimlik olmadan kişisel/hassas veri dönüyor mu."""

    id: ClassVar[str] = "active.generic.api_unauth_data"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        urls = endpoints(ctx, get_settings().phase3_generic_max_endpoints)
        if not urls:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        base = root(ctx)
        exposed: list[dict[str, Any]] = []
        first = None
        for url in urls:
            response = await safe_get(ctx, url)
            if response is None or response.status != 200:
                continue
            data = json_body(response)
            fields = sensitive_fields(data) if data is not None else []
            if fields:
                first = first or response
                exposed.append(
                    {
                        "path": _template(url, base),
                        "fields": fields[:10],
                        "records": min(record_count(data), MAX_RECORDS_REPORTED),
                    }
                )
        if not exposed or first is None:
            return []
        return [self.finding({"endpoints": exposed, **capture(first, proof="(değerler gizlendi)")})]


@register_active
class IdorUnauthObjectRead(GenericCheck):
    """Kimliksiz, ID değiştirerek başka bir kaydı okuma. Liste korumalı ama tekil kayıt açık mı,
    ya da sıralı ID'li bir kayıt ve komşusu kimliksiz okunuyor mu. Yalnızca bir komşu okunur."""

    id: ClassVar[str] = "active.generic.idor_unauth_object_read"
    default_severity: ClassVar[Severity] = Severity.HIGH

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        urls = endpoints(ctx, get_settings().phase3_generic_max_endpoints)
        candidates: list[tuple[str, str]] = []  # (okunacak, komşu)
        for url in urls:
            head, _, last = url.rstrip("/").rpartition("/")
            if ID_SEGMENT_RE.match(last):
                neighbor = int(last) + 1 if int(last) < 2 else int(last) - 1
                candidates.append((url, f"{head}/{neighbor}"))
            else:
                candidates.append((f"{url.rstrip('/')}/1", f"{url.rstrip('/')}/2"))
        if not candidates:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        base = root(ctx)
        for url, neighbor in candidates[:8]:
            first = await safe_get(ctx, url)
            if first is None or first.status != 200:
                continue
            data = json_body(first)
            fields = sensitive_fields(data) if isinstance(data, dict) else []
            if not fields:
                continue
            second = await safe_get(ctx, neighbor)
            other = json_body(second) if second is not None and second.status == 200 else None
            if isinstance(other, dict) and sensitive_fields(other) and other != data:
                return [
                    self.finding(
                        {
                            "path": _template(url, base),
                            "neighbor": _template(neighbor, base),
                            "fields": fields[:10],
                            **capture(second, proof="(komşu kaydın değerleri gizlendi)"),  # type: ignore[arg-type]
                        }
                    )
                ]
        return []


# Kimliksiz erişilen yönetim/hata ayıklama yüzeyini doğrulayan içerik imzaları
SURFACE_SIGNATURES: dict[str, tuple[str, ...]] = {
    "/actuator": ('"_links"',),
    "/actuator/env": ('"propertySources"', '"activeProfiles"'),
    "/actuator/heapdump": (),  # HEAD: içerik tipi ve boyut
    "/server-status": ("Apache Server Status", "Server uptime"),
    "/debug/pprof/": ("/debug/pprof/", "goroutine"),
    "/_profiler/": ("Symfony Profiler", "sf-toolbar"),
    "/telescope/requests": ("Laravel Telescope", '"entries"'),
    "/horizon/dashboard": ("Horizon", "laravel"),
    "/console": ("Werkzeug", "Interactive Console"),
    "/__debug__/": ("djDebug", "Django Debug Toolbar"),
    "/phpmyadmin/": ("phpMyAdmin",),
    "/adminer.php": ("Adminer",),
    "/elmah.axd": ("Error Log for", "ELMAH"),
    "/trace.axd": ("Application Trace",),
}
BINARY_DUMP_TYPES = ("application/octet-stream", "application/x-hprof")


@register_active
class SensitivePaths(GenericCheck):
    """Yönetim/hata ayıklama yüzeyleri kimliksiz erişilebiliyor mu. Yalnızca içerik imzasıyla
    doğrulanan yanıt sayılır; SPA'nın her yola döndüğü sayfa ve giriş ekranına yönlendirme
    sayılmaz."""

    id: ClassVar[str] = "active.generic.paths_sensitive"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        ref = await baseline(ctx)
        found: list[dict[str, str]] = []
        proof = None
        for path, severity in get_settings().phase3_sensitive_paths.items():
            signatures = SURFACE_SIGNATURES.get(path, ())
            if not signatures:  # büyük ikili döküm: gövde indirilmez
                try:
                    response = await ctx.client.head(base + path)
                except (ActiveRequestError, OutOfScopeError):
                    continue
                kind = response.headers.get("content-type", "")
                if response.status == 200 and kind.startswith(BINARY_DUMP_TYPES):
                    found.append({"path": path, "severity": severity})
                continue
            response = await safe_get(ctx, base + path)
            if response is None or response.status != 200 or looks_like_baseline(response, ref):
                continue
            text = response.text()
            if any(sig in text for sig in signatures):
                found.append({"path": path, "severity": severity})
                proof = proof or response
        if not found:
            return []
        worst = min((Severity(f["severity"]) for f in found), key=lambda s: s.rank)
        evidence: dict[str, Any] = {"paths": found}
        if proof is not None:
            evidence.update(capture(proof))
        return [self.finding(evidence, severity=worst)]


LISTING_SIGNATURES = (
    re.compile(r"<title>\s*Index of /", re.IGNORECASE),
    re.compile(r"<h1>\s*Index of /", re.IGNORECASE),
    re.compile(r"Directory listing for /", re.IGNORECASE),
    re.compile(r"<ListBucketResult\b"),  # S3 uyumlu bucket listesi
    re.compile(r"\[To Parent Directory\]", re.IGNORECASE),  # IIS
)


@register_active
class DirListing(GenericCheck):
    """Statik dizinlerde dosya listesi görünüyor mu (yükleme, yedek klasörleri dahil)."""

    id: ClassVar[str] = "active.generic.dir_listing"
    default_severity: ClassVar[Severity] = Severity.LOW

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        dirs = list(get_settings().phase3_listing_dirs)
        for url in ctx.discovery.endpoints:  # keşfedilen script/uç klasörleri
            folder = url.removeprefix(base).rsplit("/", 1)[0] + "/"
            if folder != "/" and folder not in dirs:
                dirs.append(folder)
        listed: list[str] = []
        proof = None
        for folder in dirs[:15]:
            response = await safe_get(ctx, base + folder)
            if response is None or response.status != 200:
                continue
            if any(rx.search(response.text()) for rx in LISTING_SIGNATURES):
                listed.append(folder)
                proof = proof or response
        if not listed or proof is None:
            return []
        return [self.finding({"dirs": listed, **capture(proof)})]


INTROSPECTION = "{__schema{queryType{name} types{name}}}"
GRAPHQL_HEADERS = {"Accept": "application/json", "Apollo-Require-Preflight": "true"}


@register_active
class GraphqlIntrospection(GenericCheck):
    """GraphQL şeması dışarıya açık mı. Sorgu GET ile gönderilir (yalnızca okuma); sunucu yalnızca
    POST kabul ediyorsa test edilmedi olarak işaretlenir (yazma metodu kullanılmaz)."""

    id: ClassVar[str] = "active.generic.graphql_introspection"
    default_severity: ClassVar[Severity] = Severity.MEDIUM

    async def run(self, ctx: ActiveContext) -> list[Finding]:  # type: ignore[override]
        base = root(ctx)
        paths = [u.removeprefix(base) for u in ctx.discovery.graphql]
        paths += [p for p in get_settings().phase3_graphql_paths if p not in paths]
        seen_endpoint = False
        for path in paths:
            url = f"{base}{path}?query={quote(INTROSPECTION)}"
            response = await safe_get(ctx, url, headers=GRAPHQL_HEADERS)
            if response is None:
                continue
            data = json_body(response)
            schema = (
                (data or {}).get("data", {}).get("__schema") if isinstance(data, dict) else None
            )
            if isinstance(schema, dict):
                types = schema.get("types") or []
                return [
                    self.finding(
                        {
                            "path": path,
                            "type_count": len(types) if isinstance(types, list) else 0,
                            **capture(response, proof="__schema döndü (tip adları gizlendi)"),
                        }
                    )
                ]
            if isinstance(data, dict) and "errors" in data:
                seen_endpoint = True  # GraphQL var, introspection kapalı ya da GET kapalı
            elif response.status == 405:
                seen_endpoint = True
                ctx.untested("graphql_post")
        if not seen_endpoint:
            raise NotApplicable(NotApplicableReason.NO_TARGET)
        return []
