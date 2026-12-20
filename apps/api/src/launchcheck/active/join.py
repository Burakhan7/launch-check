"""Web + APK tek harita (İş 4). Korelasyon ve sunum. Ağ isteği yok.

Otomatik birleştirme yalnızca güçlü ortak kimlikte olur: aynı Supabase ref, aynı Firebase
proje id, ya da APK host'u web origin'inin alt alan adı. Aksi halde ancak kullanıcı iki
taramayı açıkça bağladıysa (`force`) birleşir.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from launchcheck.checks.shared.dev_urls import KNOWN_SAFE_HOSTS, is_non_prod_host
from launchcheck.checks.shared.non_api_hosts import is_non_api
from launchcheck.checks.shared.secret_patterns import SERVICE_NAMES

_DEV_WORDS = ("staging", "stage", "dev", "develop", "development", "test", "qa", "uat", "local")
_LOCAL = {"localhost", "127.0.0.1", "0.0.0.0", "10.0.2.2", "10.0.3.2"}  # noqa: S104
_LOOPBACK = {"localhost", "127.0.0.1", "0.0.0.0"}  # noqa: S104
_SECRET_CHECKS = ("secrets.leaked_key", "secrets.service_role")
_URL_CHECKS = ("apk.network.localhost_urls", "apk.network.staging_urls", "apk.network.cleartext")
_RANK = {"env_mismatch": 0, "secret_only": 1, "apk_only": 2, "shared_backend": 3}


def _host_of(value: object) -> str:
    text = str(value or "").strip().lower()
    if "://" in text:
        text = urlsplit(text).hostname or ""
    return text.split("/")[0].split(":")[0].rstrip(".")


def _supabase_ref(value: object) -> str:
    host = _host_of(value)
    if host.endswith(".supabase.co") and host != "supabase.co":
        return host.split(".")[0]
    return ""


def _firebase_id(value: object) -> str:
    text = str(value or "").strip()
    host = _host_of(text)
    if host.endswith(".firebaseio.com"):
        return host.removesuffix(".firebaseio.com")
    if host.endswith(".firebaseapp.com"):
        return host.removesuffix(".firebaseapp.com")
    if "://" in text or "." in text:
        return ""
    return text.lower()


def is_dev_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    if not host or host in KNOWN_SAFE_HOSTS:
        return False
    if host in _LOCAL:
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        first, second = int(parts[0]), int(parts[1])
        if first == 10 or (first == 192 and second == 168) or (first == 172 and 16 <= second <= 31):
            return True
    if is_non_prod_host(host):
        return True
    return any(
        label == word or label.startswith(word + "-") for label in parts[:-1] for word in _DEV_WORDS
    )


def under_origin(host: str, origin_host: str) -> bool:
    origin = _host_of(origin_host).removeprefix("www.")
    host = _host_of(host)
    if not origin or not host or host in _LOCAL:
        return False
    return host == origin or host.endswith("." + origin)


def _add(bucket: list[str], value: str) -> None:
    if value and value not in bucket:
        bucket.append(value)


def _endpoints_from(value: object) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if not isinstance(value, list):
        return rows
    for item in value:
        if not isinstance(item, dict):
            continue
        host = _host_of(item.get("host") or item.get("url") or "")
        path = str(item.get("path") or "/")
        path = path.split("?", 1)[0] or "/"
        if host:
            rows.append({"host": host, "path": path, "method": str(item.get("method") or "")})
    return rows


def _urls_from_findings(findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for finding in findings:
        if finding.get("check_id") not in _URL_CHECKS:
            continue
        evidence = finding.get("evidence") or {}
        for url in list(evidence.get("urls") or []) + list(evidence.get("domains") or []):
            host = _host_of(url)
            path = "/"
            if "://" in str(url):
                path = (urlsplit(str(url)).path or "/").split("?", 1)[0] or "/"
            if host:
                rows.append({"host": host, "path": path, "method": ""})
    return rows


def keys_from_web(
    origin: str,
    meta: dict[str, Any] | None,
    parent_meta: dict[str, Any] | None,
    findings: list[dict[str, Any]],
    surface: dict[str, Any] | None,
) -> dict[str, Any]:
    meta = meta or {}
    parent_meta = parent_meta or {}
    gates = meta.get("gates") or {}
    supabase: list[str] = []
    firebase: list[str] = []
    hosts: list[str] = []
    endpoints: list[dict[str, str]] = []
    for blob in (meta, parent_meta):
        for url in blob.get("supabase_urls") or []:
            _add(supabase, _supabase_ref(url))
        for project in blob.get("firebase_project_ids") or []:
            _add(firebase, _firebase_id(project))
    for url in (gates.get("supabase") or {}).get("projects") or []:
        _add(supabase, _supabase_ref(url))
        _add(hosts, _host_of(url))
    for project in (gates.get("firebase") or {}).get("projects") or []:
        _add(firebase, _firebase_id(project))
    for item in _endpoints_from(gates.get("api_endpoints")):
        _add(hosts, item["host"])
        endpoints.append(item)
    if surface:
        for host in surface.get("hosts") or []:
            if isinstance(host, dict):
                _add(hosts, _host_of(host.get("origin")))
                endpoints.extend(_endpoints_from(host.get("endpoints")))
    origin_host = _host_of(origin)
    return {
        "origin": origin_host,
        "supabase": supabase,
        "firebase": firebase,
        "hosts": hosts,
        "endpoints": endpoints,
        "secrets": _secrets(findings),
        # API modundaki ortak: taranan şey bir site değil, APK'nın sunucusu
        "mode": str(meta.get("scan_mode") or ""),
    }


def keys_from_apk(meta: dict[str, Any] | None, findings: list[dict[str, Any]]) -> dict[str, Any]:
    meta = meta or {}
    supabase: list[str] = []
    firebase: list[str] = []
    for url in meta.get("supabase_urls") or []:
        _add(supabase, _supabase_ref(url))
    firebase_meta = meta.get("firebase") or {}
    if isinstance(firebase_meta, dict):
        _add(firebase, _firebase_id(firebase_meta.get("project_id")))
    for project in meta.get("firebase_project_ids") or []:
        _add(firebase, _firebase_id(project))
    # Ham APK string'lerindeki "localhost"/127.0.0.1 çoğu zaman kütüphane varsayılanıdır (Flutter,
    # OkHttp, Firebase emülatörü); bunlar sadece kütüphane filtreli localhost_urls check'i
    # bulduysa sayılır. Emülatör (10.0.2.2) ve staging adresleri uygulamaya özgüdür, kalır.
    # Eski raporlarda doküman/kütüphane adresleri de kayıtlı: harita onları göstermez.
    raw = [
        e
        for e in _endpoints_from(meta.get("api_endpoints"))
        if e["host"] not in _LOOPBACK and not is_non_api(e["host"], e.get("path") or "/")
    ]
    endpoints = raw + _urls_from_findings(findings)
    hosts: list[str] = []
    for item in endpoints:
        _add(hosts, item["host"])
    for ref in supabase:
        _add(hosts, f"{ref}.supabase.co")
    return {
        "origin": "",
        "supabase": supabase,
        "firebase": firebase,
        "hosts": hosts,
        "endpoints": endpoints,
        "secrets": _secrets(findings),
        # Uygulama sahibine ait olabilecek sunucular (üçüncü taraflar elenmiş; eski raporda yok)
        "own_hosts": [_host_of(h) for h in meta.get("backend_hosts") or [] if _host_of(h)],
    }


def _secrets(findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for finding in findings:
        check_id = str(finding.get("check_id") or "")
        if not any(token in check_id for token in _SECRET_CHECKS):
            continue
        evidence = finding.get("evidence") or {}
        kind = str(evidence.get("kind") or "")
        masked = str(evidence.get("masked") or "")
        if not kind or not masked or (kind, masked) in seen:
            continue
        seen.add((kind, masked))
        found.append({"kind": kind, "masked": masked})
    return found


def auto_join(web: dict[str, Any], apk: dict[str, Any]) -> bool:
    if set(web.get("supabase") or []) & set(apk.get("supabase") or []):
        return True
    if set(web.get("firebase") or []) & set(apk.get("firebase") or []):
        return True
    origin = str(web.get("origin") or "")
    return any(under_origin(host, origin) for host in apk.get("hosts") or [])


def pick_partner(
    current: dict[str, Any], candidates: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Açık bağ önce gelir. Sonra güçlü kimlik. Aynı tür ve alakasız aday yok."""
    linked = str(current.get("linked_to") or "")
    current_id = str(current.get("id") or "")
    for candidate in candidates:
        other = str(candidate.get("id") or "")
        points = str(candidate.get("linked_to") or "")
        if candidate.get("type") == current.get("type"):
            continue
        if (linked and other == linked) or (points and points == current_id):
            return candidate
    for candidate in candidates:
        if candidate.get("type") == current.get("type"):
            continue
        web, apk = (current, candidate) if current.get("type") == "web" else (candidate, current)
        if auto_join(web.get("keys") or {}, apk.get("keys") or {}):
            return candidate
    return None


def _origin_for(host: str) -> str:
    return f"{'http' if is_dev_host(host) else 'https'}://{host}"


def _copy_host(host: dict[str, Any]) -> dict[str, Any]:
    endpoints = []
    for item in host.get("endpoints") or []:
        if isinstance(item, dict):
            copied = dict(item)
            copied["clients"] = ["web"]
            endpoints.append(copied)
    copied_host = dict(host)
    copied_host["endpoints"] = endpoints
    copied_host["clients"] = ["web"]
    return copied_host


def _apk_outcome() -> dict[str, Any]:
    return {"kind": "not_checked", "key": "apk_static", "safe": False}


def _merge_clients(current: list[str], extra: str) -> list[str]:
    if "both" in current:
        return ["both"]
    if extra in current:
        return current or [extra]
    if current and current != [extra]:
        return ["both"]
    return [extra]


def merge(
    web_surface: dict[str, Any] | None, web: dict[str, Any], apk: dict[str, Any]
) -> dict[str, Any]:
    surface = dict(web_surface or {"mode": "observed", "hosts": []})
    hosts = [_copy_host(host) for host in surface.get("hosts") or [] if isinstance(host, dict)]
    by_host = {_host_of(host.get("origin")): host for host in hosts}
    origin = str(web.get("origin") or "")
    if origin and origin not in by_host:
        hosts.insert(
            0,
            {
                "origin": _origin_for(origin),
                "sources": ["page_request"],
                "endpoints": [],
                "vendor_summary": None,
                "status": {"kind": "not_checked", "key": "seen_only", "safe": False},
                "admin_note": None,
                "gaps": [],
                "alive": None,
                "clients": ["web"],
            },
        )
        by_host[origin] = hosts[0]

    def row(host: str) -> dict[str, Any]:
        current = by_host.get(host)
        if current is None:
            current = {
                "origin": _origin_for(host),
                "sources": ["detection"],
                "endpoints": [],
                "vendor_summary": None,
                "status": _apk_outcome(),
                "admin_note": None,
                "gaps": [],
                "alive": None,
                "clients": ["apk"],
            }
            hosts.append(current)
            by_host[host] = current
        return current

    for ref in set(web.get("supabase") or []) & set(apk.get("supabase") or []):
        current = row(f"{ref}.supabase.co")
        current["clients"] = _merge_clients(list(current.get("clients") or []), "web")
        current["clients"] = _merge_clients(list(current.get("clients") or []), "apk")
    for project in set(web.get("firebase") or []) & set(apk.get("firebase") or []):
        current = row(f"{project}.firebaseio.com")
        current["clients"] = _merge_clients(list(current.get("clients") or []), "web")
        current["clients"] = _merge_clients(list(current.get("clients") or []), "apk")

    own_hosts = set(apk.get("own_hosts") or [])
    apk_only = 0
    apk_only_hosts: list[str] = []
    for item in apk.get("endpoints") or []:
        host = item["host"]
        path = item["path"]
        current = row(host)
        current["clients"] = _merge_clients(list(current.get("clients") or []), "apk")
        match = next(
            (
                endpoint
                for endpoint in current["endpoints"]
                if endpoint.get("path_template") == path
            ),
            None,
        )
        if match is not None:
            match["clients"] = ["both"]
            continue
        if host == origin and path == "/":
            # Ortak tarama bu adresin kökünü zaten istedi
            current["endpoints"].append(
                {
                    "method": item.get("method") or "",
                    "path_template": path,
                    "source": "page_request",
                    "outcome": None,
                    "clients": ["both"],
                }
            )
            continue
        # Üçüncü taraf servislerin (Google, Firebase, hava durumu...) adresleri "eksik" sayılmaz
        if not own_hosts or host in own_hosts:
            apk_only += 1
            _add(apk_only_hosts, host)
        current["endpoints"].append(
            {
                "method": item.get("method") or "",
                "path_template": path,
                "source": "detection",
                "outcome": _apk_outcome(),
                "clients": ["apk"],
            }
        )

    for host in hosts:
        if (
            host.get("clients") == ["both"]
            and (host.get("status") or {}).get("key") == "apk_static"
        ):
            host["status"] = {"kind": "not_checked", "key": "seen_only", "safe": False}

    cross: list[dict[str, Any]] = []
    prod = [str(host) for host in web.get("hosts") or [] if host and not is_dev_host(str(host))]
    named = [host for host in prod if _host_of(host) != origin]
    if not named and origin and not is_dev_host(origin):
        named = [origin]
    dev = [host for host in apk.get("hosts") or [] if is_dev_host(host)]
    if named and dev:
        cross.append({"key": "env_mismatch", "web_host": named[0], "apk_host": dev[0]})
    web_secrets = {(item["kind"], item["masked"]) for item in web.get("secrets") or []}
    apk_secrets = {(item["kind"], item["masked"]) for item in apk.get("secrets") or []}
    for kind, _masked in sorted(apk_secrets - web_secrets):
        cross.append(
            {"key": "secret_only", "client": "apk", "kind": kind, "service": _service(kind)}
        )
    for kind, _masked in sorted(web_secrets - apk_secrets):
        cross.append(
            {"key": "secret_only", "client": "web", "kind": kind, "service": _service(kind)}
        )
    if apk_only:
        only: dict[str, Any] = {"key": "apk_only", "count": apk_only}
        if len(apk_only_hosts) == 1:
            only["host"] = apk_only_hosts[0]
        cross.append(only)
    shared = [host["origin"] for host in hosts if host.get("clients") == ["both"]]
    if shared:
        cross.append({"key": "shared_backend", "host": _host_of(shared[0])})
    cross.sort(key=lambda item: _RANK.get(str(item.get("key")), 9))
    surface["hosts"] = hosts
    surface["cross"] = cross
    surface["mode"] = surface.get("mode") or "observed"
    if web.get("mode") == "api":
        surface["partner_mode"] = "api"
    return surface


def _service(kind: str) -> str:
    return SERVICE_NAMES.get(kind, kind)


def joined_or_original(
    surface: dict[str, Any] | None,
    web: dict[str, Any],
    apk: dict[str, Any],
    *,
    force: bool = False,
    client: Any = None,
) -> dict[str, Any] | None:
    """Birleşmezse None: çağıran mevcut haritayı olduğu gibi bırakır. `client` kullanılmaz."""
    del client
    if not force and not auto_join(web, apk):
        return None
    return merge(surface, web, apk)
