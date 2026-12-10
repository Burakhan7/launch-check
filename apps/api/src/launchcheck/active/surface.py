"""Arka yüz haritası (İş 1).

Keşif, bulgu, denetim kaydı ve atlanan testlerden host satırları üretir. Ağ isteği atmaz:
`client` yalnızca testin bunu kanıtlaması için imzada durur ve hiç kullanılmaz.

İş 2 kaynakları (`source_map`, `manifest`, `client_calls`) `routes` sözlüğünden gelir;
onlar `names_only` kalır. İş 3 ikinci adresi ayrı host satırı yapar (`alive` True ya da None).
İş 4 `clients` alanını rapor okunurken doldurur; bu kurucu boş bırakır.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from launchcheck.active.discovery import Discovery
from launchcheck.active.results import CheckResult

Mode = Literal["active", "observed"]
OutcomeKind = Literal["tested", "not_checked", "names_only"]

TESTED_KEYS = ("no_auth_list", "db_error_leak", "lock_missing_one")
_TESTED_RANK = {
    key: i for i, key in enumerate(("lock_missing_one", "db_error_leak", "no_auth_list"))
}
_KIND_RANK = {"tested": 0, "names_only": 1, "not_checked": 2}

SESSION_REASONS = frozenset(
    {"b_skipped_by_user", "session_not_verified", "session_expired", "two_sessions_required"}
)
OWNERSHIP_REASONS = frozenset(
    {"backend_ownership_missing", "backend_proof_failed", "backend_key_not_found"}
)
LIST_CHECKS = frozenset(
    {
        "active.generic.api_unauth_data",
        "active.supabase.rls_read_open",
        "active.firebase.rtdb_read_unauth",
        "active.firebase.firestore_read_unauth",
    }
)
ADMIN_CHECK = "web.security.client_only_admin_route"
_ID_SEGMENT = re.compile(
    r"^(?:\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|[0-9a-f]{16,}|[A-Za-z0-9_-]{20,})$",
    re.IGNORECASE,
)
_SECRET_FIELDS = frozenset({"anon_key", "api_key", "insert_columns"})
DISCOVERED_SOURCES = frozenset({"source_map", "manifest", "client_calls"})
SECOND_HOST_CHECK = "web.infra.second_host"


@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    key: str
    check_id: str | None = None
    safe: bool = False

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {"kind": self.kind, "key": self.key, "safe": self.safe}
        if self.check_id:
            data["check_id"] = self.check_id
        return data


@dataclass
class Endpoint:
    method: str
    path_template: str
    source: str
    outcome: Outcome | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "path_template": self.path_template,
            "source": self.source,
            "outcome": self.outcome.to_json() if self.outcome else None,
        }


@dataclass
class AdminNote:
    page: str
    method: str | None = None
    path: str | None = None
    looked: bool = False
    check_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "method": self.method,
            "path": self.path,
            "looked": self.looked,
            "check_id": self.check_id,
        }


@dataclass
class BackendHost:
    origin: str
    sources: list[str] = field(default_factory=list)
    endpoints: list[Endpoint] = field(default_factory=list)
    vendor_summary: dict[str, int] | None = None
    status: Outcome = field(
        default_factory=lambda: Outcome("not_checked", "no_listed_result", safe=False)
    )
    admin_note: AdminNote | None = None
    gaps: list[Outcome] = field(default_factory=list)
    # İş 3 canlılığı True ya da None yazar. İş 4 clients'ı rapor anında doldurur; burada boş kalır.
    alive: bool | None = None
    clients: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "sources": self.sources,
            "endpoints": [e.to_json() for e in self.endpoints],
            "vendor_summary": self.vendor_summary,
            "status": self.status.to_json(),
            "admin_note": self.admin_note.to_json() if self.admin_note else None,
            "gaps": [g.to_json() for g in self.gaps],
            "alive": self.alive,
            "clients": self.clients,
        }


@dataclass
class Surface:
    mode: Mode
    hosts: list[BackendHost]
    headline: dict[str, int] | None = None
    offsite: list[dict[str, str]] = field(default_factory=list)
    file_signals: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {"mode": self.mode, "hosts": [h.to_json() for h in self.hosts]}
        if self.headline:
            data["headline"] = self.headline
        if self.offsite:
            data["offsite"] = self.offsite
        if self.file_signals:
            data["file_signals"] = self.file_signals
        return data


def path_template(path: str) -> str:
    parts = ["{id}" if _ID_SEGMENT.match(part) else part for part in path.split("/")]
    return "/".join(parts) or "/"


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def discovery_view(discovery: Discovery | Mapping[str, Any] | None) -> dict[str, Any]:
    """Haritaya girecek keşif özeti. Anahtar ve ekleme sütunları alınmaz."""
    if discovery is None:
        return {
            "endpoints": [],
            "post_endpoints": [],
            "graphql": [],
            "supabase": [],
            "firebase": [],
        }
    if isinstance(discovery, Discovery):
        return {
            "endpoints": list(discovery.endpoints),
            "post_endpoints": list(discovery.post_endpoints),
            "graphql": list(discovery.graphql),
            "supabase": [_supabase_public(p) for p in discovery.supabase],
            "firebase": [_firebase_public(p) for p in discovery.firebase],
        }
    return {
        "endpoints": list(discovery.get("endpoints") or []),
        "post_endpoints": list(discovery.get("post_endpoints") or []),
        "graphql": list(discovery.get("graphql") or []),
        "supabase": [_drop_secrets(p) for p in discovery.get("supabase") or []],
        "firebase": [_drop_secrets(p) for p in discovery.get("firebase") or []],
    }


def _drop_secrets(item: Any) -> dict[str, Any]:
    if not isinstance(item, Mapping):
        return {}
    return {k: v for k, v in item.items() if k not in _SECRET_FIELDS}


def _supabase_public(project: Any) -> dict[str, Any]:
    return {
        "ref": project.ref,
        "url": project.url,
        "tables": list(project.tables),
        "buckets": list(project.buckets),
        "rpcs": list(project.rpcs),
    }


def _firebase_public(project: Any) -> dict[str, Any]:
    return {
        "project_id": project.project_id,
        "database_url": project.database_url,
        "collections": list(project.collections),
    }


def _outcome(kind: OutcomeKind, key: str, check_id: str | None = None) -> Outcome:
    # Bakılmadı ve sahiplik-yok hiçbir zaman "güvenli" değildir. Test edilen sonuç da
    # bir açık cümlesidir; yeşil "güvenli" rozeti bu haritada yok.
    return Outcome(kind, key, check_id, safe=False)


def _better(a: Outcome | None, b: Outcome) -> Outcome:
    if a is None:
        return b
    if _KIND_RANK[b.kind] != _KIND_RANK[a.kind]:
        return b if _KIND_RANK[b.kind] < _KIND_RANK[a.kind] else a
    if a.kind == "tested" and b.kind == "tested":
        return b if _TESTED_RANK.get(b.key, 9) < _TESTED_RANK.get(a.key, 9) else a
    return a


def _as_evidence(finding: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(finding, Mapping):
        return str(finding.get("check_id") or ""), dict(finding.get("evidence") or {})
    return str(getattr(finding, "check_id", "")), dict(getattr(finding, "evidence", None) or {})


def _reason(result: Any) -> str | None:
    if isinstance(result, CheckResult):
        return result.reason
    if isinstance(result, Mapping):
        reason = result.get("reason")
        return str(reason) if reason else None
    return None


def _status_of(evidence: Mapping[str, Any], item: Mapping[str, Any] | None = None) -> int | None:
    if item is not None and isinstance(item.get("status"), int):
        return int(item["status"])
    response = evidence.get("response")
    if isinstance(response, Mapping) and isinstance(response.get("status"), int):
        return int(response["status"])
    return None


def _is_list(item: Mapping[str, Any]) -> bool:
    records = item.get("records")
    if isinstance(records, int) and records > 0:
        return True
    fields = item.get("fields")
    return bool(isinstance(fields, list) and fields)


def _split_request(evidence: Mapping[str, Any], site_origin: str) -> tuple[str, str, str]:
    request = evidence.get("request") if isinstance(evidence.get("request"), Mapping) else {}
    url = str(request.get("url") or "")
    origin = origin_of(url) or site_origin.rstrip("/")
    path = str(evidence.get("path") or "")
    if not path and url:
        path = urlsplit(url).path
    method = str(request.get("method") or "GET").upper()
    return origin, method, path_template(path or "/")


class _Acc:
    def __init__(self) -> None:
        self.endpoints: dict[tuple[str, str, str], Endpoint] = {}
        self.vendor: dict[str, dict[str, int]] = {}
        self.sources: dict[str, list[str]] = {}
        self.outcomes: dict[tuple[str, str], Outcome] = {}

    def add_source(self, origin: str, source: str) -> None:
        if not origin:
            return
        bucket = self.sources.setdefault(origin, [])
        if source not in bucket:
            bucket.append(source)

    def add_endpoint(self, origin: str, method: str, path: str, source: str) -> None:
        if not origin or not path:
            return
        method = method.upper()
        path = path_template(path)
        self.add_source(origin, source)
        key = (origin, method, path)
        if key not in self.endpoints:
            self.endpoints[key] = Endpoint(method, path, source)

    def set_outcome(self, origin: str, path: str, outcome: Outcome) -> None:
        if not origin:
            return
        current = self.outcomes.get((origin, path))
        self.outcomes[(origin, path)] = _better(current, outcome)


def _add_url(acc: _Acc, url: str, method: str, source: str) -> None:
    origin = origin_of(url)
    path = urlsplit(url).path or "/"
    acc.add_endpoint(origin, method, path, source)


def _from_discovery(acc: _Acc, view: Mapping[str, Any]) -> None:
    posts = {str(u) for u in view.get("post_endpoints") or []}
    for url in view.get("endpoints") or []:
        _add_url(acc, str(url), "POST" if url in posts else "GET", "js_bundle")
    for url in posts:
        _add_url(acc, url, "POST", "js_bundle")
    for url in view.get("graphql") or []:
        _add_url(acc, str(url), "POST", "js_bundle")
    for project in view.get("supabase") or []:
        if not isinstance(project, Mapping):
            continue
        url = str(project.get("url") or "")
        origin = origin_of(url) or (
            f"https://{project['ref']}.supabase.co" if project.get("ref") else ""
        )
        acc.add_source(origin, "detection")
        acc.vendor[origin] = {
            "tables": len(project.get("tables") or []),
            "buckets": len(project.get("buckets") or []),
            "rpcs": len(project.get("rpcs") or []),
        }
    for project in view.get("firebase") or []:
        if not isinstance(project, Mapping):
            continue
        db = str(project.get("database_url") or "")
        origin = origin_of(db) or (
            f"https://{project['project_id']}.firebaseio.com" if project.get("project_id") else ""
        )
        acc.add_source(origin, "detection")
        acc.vendor[origin] = {"collections": len(project.get("collections") or [])}


def _from_gates(acc: _Acc, gates: Mapping[str, Any], site_origin: str) -> None:
    site = site_origin.rstrip("/")
    seen_paths: set[str] = set()
    for item in gates.get("api_endpoints") or []:
        if not isinstance(item, Mapping):
            continue
        host = str(item.get("host") or "")
        origin = host if "://" in host else (f"https://{host}" if host else site)
        path = str(item.get("path") or "/")
        acc.add_endpoint(origin, str(item.get("method") or "GET"), path, "page_request")
        seen_paths.add(path_template(path))
    supabase = gates.get("supabase") if isinstance(gates.get("supabase"), Mapping) else {}
    summary = {
        "tables": len(supabase.get("tables") or []),
        "buckets": len(supabase.get("buckets") or []),
        "rpcs": len(supabase.get("rpcs") or []),
    }
    projects = list(supabase.get("projects") or [])
    for index, project in enumerate(projects):
        origin = origin_of(str(project)) or str(project)
        acc.add_source(origin, "detection")
        if index == 0 and any(summary.values()):
            acc.vendor[origin] = summary
    firebase = gates.get("firebase") if isinstance(gates.get("firebase"), Mapping) else {}
    for project in firebase.get("projects") or []:
        text = str(project)
        origin = origin_of(text) or f"https://{text}.firebaseio.com"
        acc.add_source(origin, "detection")
    for raw in list(gates.get("webhooks") or []) + list(gates.get("auth_endpoints") or []):
        text = str(raw).strip()
        method, _, path = text.partition(" ")
        if not path:
            path, method = method, "GET"
        if path_template(path) in seen_paths:
            continue
        acc.add_endpoint(site, method, path, "js_bundle")


def _apply_findings(
    acc: _Acc, findings: Sequence[Any], site_origin: str, audit: Sequence[Any]
) -> None:
    """Yalnızca mevcut kanıttan üç müşteri cümlesi. Denetimdeki 200, bulgu yoksa liste sayılmaz."""
    locked: dict[str, set[str]] = {}
    for entry in audit:
        method, template, status = _audit_tuple(entry)
        if method not in {"GET", "HEAD"} or status not in {401, 403}:
            continue
        origin = origin_of(template)
        path = path_template(urlsplit(template).path or "/")
        if origin:
            locked.setdefault(origin, set()).add(path)

    for finding in findings:
        check_id, evidence = _as_evidence(finding)
        if check_id == "active.generic.verbose_errors":
            kinds = evidence.get("kinds") or []
            status = _status_of(evidence)
            if "sql_error" in kinds and status is not None and status >= 500:
                origin, method, path = _split_request(evidence, site_origin)
                acc.add_endpoint(origin, method, path, "js_bundle")
                acc.set_outcome(origin, path, _outcome("tested", "db_error_leak", check_id))
            continue
        if check_id not in LIST_CHECKS:
            continue
        origin, method, fallback = _split_request(evidence, site_origin)
        project = str(evidence.get("project") or "")
        if project and (not origin or origin == site_origin.rstrip("/")):
            if check_id.startswith("active.supabase."):
                origin = f"https://{project}.supabase.co"
            elif check_id.startswith("active.firebase."):
                origin = f"https://{project}.firebaseio.com"
        items = _list_items(evidence)
        open_paths = []
        closed_paths = set(locked.get(origin, set()))
        for item in items:
            if item.get("table"):
                path = f"/rest/v1/{item['table']}"
            elif item.get("top_level_keys"):
                path = "/"
            else:
                path = path_template(str(item.get("path") or fallback or "/"))
            status = _status_of(evidence, item)
            if status in {401, 403}:
                closed_paths.add(path)
                acc.add_endpoint(origin, method, path, "js_bundle")
                continue
            if _is_list(item) or item.get("table") or item.get("top_level_keys"):
                if status not in (None, 200):
                    continue
                acc.add_endpoint(origin, method, path, "js_bundle")
                open_paths.append(path)
        for path in open_paths:
            sibling_locked = any(other != path for other in closed_paths)
            key = "lock_missing_one" if sibling_locked else "no_auth_list"
            acc.set_outcome(origin, path, _outcome("tested", key, check_id))
        # Vendor bulgusunda tek yol "/" ise host geneli de aynı sonucu taşır.
        if (
            check_id != "active.generic.api_unauth_data"
            and open_paths
            and not any(p != "/" for p in open_paths)
        ):
            acc.set_outcome(origin, "/", _outcome("tested", "no_auth_list", check_id))


def _list_items(evidence: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    items: list[Mapping[str, Any]] = []
    for key in ("endpoints", "tables"):
        raw = evidence.get(key)
        if isinstance(raw, list):
            items.extend(item for item in raw if isinstance(item, Mapping))
    keys = evidence.get("top_level_keys")
    if isinstance(keys, list) and keys:
        items.append({"path": "/", "top_level_keys": keys, "records": len(keys)})
    if not items and (_is_list(evidence) or evidence.get("path")):
        items.append(evidence)
    return items


def _audit_tuple(entry: Any) -> tuple[str, str, int]:
    if isinstance(entry, Mapping):
        return (
            str(entry.get("method") or "").upper(),
            str(entry.get("url_template") or ""),
            int(entry.get("status") or 0),
        )
    return (
        str(getattr(entry, "method", "")).upper(),
        str(getattr(entry, "url_template", "")),
        int(getattr(entry, "status", 0) or 0),
    )


def _admin_note(findings: Sequence[Any], endpoints: list[Endpoint], mode: Mode) -> AdminNote | None:
    pages: list[str] = []
    check_id = None
    for finding in findings:
        cid, evidence = _as_evidence(finding)
        if cid != ADMIN_CHECK:
            continue
        check_id = cid
        for route in evidence.get("routes") or []:
            if isinstance(route, Mapping) and route.get("path"):
                pages.append(str(route["path"]))
    if not pages:
        return None
    page = ", ".join(dict.fromkeys(pages))
    leaf = pages[0].rstrip("/").rsplit("/", 1)[-1].lower()
    match = next(
        (
            ep
            for ep in endpoints
            if ep.path_template.rstrip("/") != pages[0].rstrip("/")
            and leaf
            and leaf in ep.path_template.lower()
        ),
        None,
    )
    looked = (
        mode == "active"
        and match is not None
        and match.outcome is not None
        and (match.outcome.kind == "tested")
    )
    return AdminNote(
        page=page,
        method=match.method if match else None,
        path=match.path_template if match else None,
        looked=looked,
        check_id=check_id,
    )


def _from_routes(acc: _Acc, routes: Mapping[str, Any] | None, site: str) -> None:
    if not routes:
        return
    for item in routes.get("endpoints") or []:
        if not isinstance(item, Mapping) or item.get("confidence") != "high":
            continue
        path = str(item.get("path") or "")
        origin = str(item.get("origin") or site)
        source = str(item.get("source") or "source_map")
        if source not in DISCOVERED_SOURCES:
            continue
        method = str(item.get("method") or "GET")
        key = (origin, method.upper(), path_template(path))
        if key in acc.endpoints:
            continue
        acc.add_endpoint(origin, method, path, source)
        acc.set_outcome(origin, path_template(path), _outcome("names_only", "names_only"))


def _host_outcome(
    endpoints: list[Endpoint],
    *,
    names_only: bool,
    session_skipped: bool,
    mode: Mode,
) -> tuple[Outcome, list[Outcome]]:
    if mode == "observed":
        if endpoints and all(item.source in DISCOVERED_SOURCES for item in endpoints):
            return _outcome("names_only", "names_only"), []
        return _outcome("not_checked", "seen_only"), []
    best: Outcome | None = None
    for endpoint in endpoints:
        if endpoint.outcome and endpoint.outcome.kind == "tested":
            best = _better(best, endpoint.outcome)
    if best is not None:
        status = best
    elif names_only:
        status = _outcome("names_only", "names_only")
    elif session_skipped:
        status = _outcome("not_checked", "session_not_given")
    else:
        status = _outcome("not_checked", "no_listed_result")
    gaps: list[Outcome] = []
    if session_skipped and status.key != "session_not_given":
        gaps.append(_outcome("not_checked", "session_not_given"))
    return status, gaps


def build_surface(
    *,
    mode: Mode = "active",
    site_origin: str = "",
    discovery: Discovery | Mapping[str, Any] | None = None,
    findings: Sequence[Any] = (),
    audit: Sequence[Any] = (),
    results: Mapping[str, Any] | None = None,
    backend_status: Mapping[str, str] | None = None,
    verified_backends: Sequence[str] = (),
    untested_parts: Mapping[str, Sequence[str]] | None = None,
    gates: Mapping[str, Any] | None = None,
    routes: Mapping[str, Any] | None = None,
    second_hosts: Sequence[Mapping[str, Any]] | None = None,
    client: Any = None,
) -> Surface:
    """Saf kurucu. `client` kullanılmaz; test bunu mock ile doğrular."""
    del client  # ağ yok
    site = site_origin.rstrip("/")
    acc = _Acc()
    if mode == "observed":
        _from_gates(acc, gates or {}, site)
    else:
        _from_discovery(acc, discovery_view(discovery))
        if mode == "active":
            _apply_findings(acc, findings, site, audit)
    _from_routes(acc, routes, site)

    reasons = [_reason(r) for r in (results or {}).values()]
    session_skipped = any(r in SESSION_REASONS for r in reasons)
    ownership_missing = any(r in OWNERSHIP_REASONS for r in reasons)
    verified = set(verified_backends)
    status_map = dict(backend_status or {})

    by_origin: dict[str, list[Endpoint]] = {}
    for (origin, _method, path), endpoint in acc.endpoints.items():
        outcome = acc.outcomes.get((origin, path))
        if mode == "observed":
            discovered = endpoint.source in DISCOVERED_SOURCES
            key = "names_only" if discovered else "seen_only"
            kind: OutcomeKind = "names_only" if discovered else "not_checked"
            endpoint.outcome = _outcome(kind, key)
        elif outcome is not None:
            endpoint.outcome = outcome
        by_origin.setdefault(origin, []).append(endpoint)

    for origin in list(acc.sources):
        by_origin.setdefault(origin, [])

    hosts: list[BackendHost] = []
    for origin in _ordered(by_origin, site):
        endpoints = sorted(by_origin[origin], key=lambda e: (e.path_template, e.method))
        vendor = acc.vendor.get(origin)
        kind = _vendor_kind(origin)
        proven = bool(kind and (kind in verified or status_map.get(kind) == "verified"))
        names_only = bool(vendor) and kind is not None and not proven
        if names_only or (ownership_missing and kind and not proven):
            names_only = bool(vendor) or bool(kind)
        if mode == "active" and names_only:
            for endpoint in endpoints:
                if endpoint.outcome is None or endpoint.outcome.kind != "tested":
                    endpoint.outcome = _outcome("names_only", "names_only")
        elif mode == "active":
            fallback = (
                "session_not_given" if session_skipped and origin == site else "no_listed_result"
            )
            for endpoint in endpoints:
                if endpoint.outcome is None:
                    endpoint.outcome = _outcome("not_checked", fallback)
        status, gaps = _host_outcome(
            endpoints,
            names_only=names_only and mode == "active",
            session_skipped=session_skipped and origin == site and mode == "active",
            mode=mode,
        )
        if untested_parts and mode == "active" and origin == site and any(untested_parts.values()):
            gaps.append(_outcome("not_checked", "untested_part"))
        hosts.append(
            BackendHost(
                origin=origin,
                sources=acc.sources.get(origin, ["detection"]),
                endpoints=endpoints,
                vendor_summary=vendor if vendor and any(vendor.values()) else None,
                status=status,
                gaps=_unique_gaps(gaps),
            )
        )
    headline = None
    offsite: list[dict[str, str]] = []
    file_signals: list[str] = []
    if routes:
        raw_headline = routes.get("headline")
        if isinstance(raw_headline, Mapping):
            headline = {
                "unlinked": int(raw_headline.get("unlinked") or 0),
                "sensitive": int(raw_headline.get("sensitive") or 0),
            }
        offsite = [dict(item) for item in routes.get("offsite") or [] if isinstance(item, Mapping)]
        file_signals = [str(name) for name in routes.get("file_signals") or []]
    hosts = _attach_second_hosts(hosts, second_hosts or [], site)
    promoted = {
        str(item.get("host") or "").lower().rstrip(".")
        for item in (second_hosts or [])
        if isinstance(item, Mapping) and item.get("host")
    }
    offsite = [item for item in offsite if str(item.get("host") or "").lower() not in promoted]
    return Surface(
        mode,
        _place_admin(hosts, findings, gates or {}, site, mode),
        headline,
        offsite,
        file_signals,
    )


def _attach_second_hosts(
    hosts: list[BackendHost], items: Sequence[Mapping[str, Any]], site: str
) -> list[BackendHost]:
    """Platformun ikinci adresi ayrı satır. Canlılık True ya da None; False yazılmaz."""
    if not items:
        return hosts
    site_host = (urlsplit(site).hostname or "").lower().rstrip(".")
    by_origin = {host.origin: host for host in hosts}
    made: list[BackendHost] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        host = str(item.get("host") or "").lower().rstrip(".")
        if not host or host == site_host:
            continue
        origin = f"https://{host}"
        sources = [str(source) for source in item.get("sources") or [] if isinstance(source, str)]
        alive = True if item.get("alive") is True else None
        status = Outcome("not_checked", "second_host", check_id=SECOND_HOST_CHECK, safe=False)
        current = by_origin.get(origin)
        if current is None:
            current = BackendHost(
                origin=origin,
                sources=sources or ["detection"],
                status=status,
                alive=alive,
            )
            made.append(current)
            by_origin[origin] = current
        else:
            current.status = status
            current.alive = alive
            for source in sources:
                if source not in current.sources:
                    current.sources.append(source)
    if not made:
        return hosts
    index = next(
        (
            i + 1
            for i, host in enumerate(hosts)
            if (urlsplit(host.origin).hostname or "").lower() == site_host
        ),
        0,
    )
    return [*hosts[:index], *made, *hosts[index:]]


def _place_admin(
    hosts: list[BackendHost],
    findings: Sequence[Any],
    gates: Mapping[str, Any],
    site: str,
    mode: Mode,
) -> list[BackendHost]:
    pages = [str(p) for p in (gates.get("admin_unverified") or [])]
    note = _admin_note(findings, [ep for h in hosts for ep in h.endpoints], mode)
    if note is None and pages:
        note = AdminNote(page=", ".join(pages), looked=False)
    if note is None:
        return hosts
    target = site or (hosts[0].origin if hosts else "")
    if not target:
        return hosts
    for host in hosts:
        if host.origin == target:
            host.admin_note = note
            return hosts
    hosts.insert(
        0,
        BackendHost(
            origin=target,
            sources=["page_request"],
            status=_outcome(
                "not_checked", "seen_only" if mode == "observed" else "no_listed_result"
            ),
            admin_note=note,
        ),
    )
    return hosts


def _unique_gaps(gaps: list[Outcome]) -> list[Outcome]:
    seen: set[str] = set()
    out: list[Outcome] = []
    for gap in gaps:
        if gap.key in seen:
            continue
        seen.add(gap.key)
        out.append(gap)
    return out


def _vendor_kind(origin: str) -> str | None:
    host = urlsplit(origin).hostname or ""
    if host.endswith(".supabase.co"):
        return "supabase"
    if host.endswith((".firebaseio.com", ".firebaseapp.com", ".firebasedatabase.app")):
        return "firebase"
    return None


def _ordered(by_origin: Mapping[str, Any], site: str) -> list[str]:
    origins = list(by_origin)
    origins.sort(key=lambda o: (o != site, o))
    return origins
