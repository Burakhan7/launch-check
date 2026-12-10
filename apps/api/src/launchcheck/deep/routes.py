"""İş 2: menüde olmayan adresler. Kaynak haritası, çatı manifestosu ve istemci çağrıları.

Yalnızca aynı origin'deki dosyalar okunur. Başka host (ör. ``*.up.railway.app``) çekilmez;
adres bir sinyal olarak kalır. Kaynak gövdesi ve secret dönen veriye yazılmaz.
İsim yalnızca yapısal çapa varsa çıkar (kesinlik > kapsam). Düşük güvenli öğe üretilmez.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any
from urllib.parse import urljoin, urlsplit

SOURCE_MAP = "source_map"
MANIFEST = "manifest"
CLIENT_CALLS = "client_calls"
HIGH = "high"

SENSITIVE = frozenset({"admin", "seed", "webhook", "cron", "export", "delete"})
FILE_TOKENS = frozenset({"service_role", "admin", "seed"})
_DENY_RECEIVERS = frozenset(
    {
        "Array",
        "Object",
        "String",
        "Buffer",
        "Set",
        "Map",
        "document",
        "window",
        "NodeList",
        "HTMLCollection",
        "Uint8Array",
        "Promise",
    }
)
_SKIP_BUILD_IDS = frozenset({"chunks", "media", "css", "image", "images"})
_BACKEND_PREFIXES = (
    "/api",
    "/rest",
    "/graphql",
    "/trpc",
    "/rpc",
    "/functions",
    "/webhooks",
    "/webhook",
    "/hooks",
    "/cron",
    "/action",
)
MAX_HITS = 40
MAX_FILES = 20
MAX_OFFSITE = 10
MAX_MANIFESTS = 5

_SECRET_RE = re.compile(
    r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{8,}"
    r"|sb_secret_"
    r"|AKIA[0-9A-Z]{16}"
    r"|-----BEGIN "
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ"
)
_URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{4,300}")
_QUOTED_PATH_RE = re.compile(
    r"""["'`](/(?:api|rest|graphql|trpc|rpc|functions|webhooks?|hooks?|cron)(?:/[A-Za-z0-9_./~-]{0,120})?)["'`]"""
)
_APP_API_RE = re.compile(r"(?:^|/)(?:src/)?app/api/(.+)/route\.[cm]?[jt]sx?$", re.IGNORECASE)
_PAGES_API_RE = re.compile(r"(?:^|/)(?:src/)?pages/api/(.+)\.[cm]?[jt]sx?$", re.IGNORECASE)
_FROM_RE = re.compile(
    r"""(?P<recv>[A-Za-z_$][\w$]{0,40})\s*\.\s*from\(\s*(?P<q>["'`])(?P<name>[A-Za-z_][\w-]{0,62})(?P=q)\s*\)"""
)
_RPC_RE = re.compile(
    r"""(?P<recv>[A-Za-z_$][\w$]{0,40})\s*\.\s*rpc\(\s*(?P<q>["'`])(?P<name>[A-Za-z_]\w{0,62})(?P=q)"""
)
_TRPC_RE = re.compile(
    r"""(?<![A-Za-z0-9_$])trpc(?:\?\.)?((?:\.[A-Za-z_]\w*){1,6})\.(useQuery|useMutation|useInfiniteQuery)\s*\("""
)
_HREF_RE = re.compile(r"""href\s*=\s*["']([^"'#]+)["']""", re.IGNORECASE)
_SCRIPT_SRC_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_MANIFEST_SUFFIXES = (
    "_buildManifest.js",
    "app-paths-manifest.json",
    "build-manifest.json",
    ".vite/manifest.json",
)
_NEXT_STATIC_RE = re.compile(r"/_next/static/([^/\"'\\]+)/")
_SORTED_PAGES_RE = re.compile(r"sortedPages\s*:\s*\[(.*?)\]", re.DOTALL)
_QUOTED_RE = re.compile(r"""["']([^"']+)["']""")
_KEY_PATH_RE = re.compile(r"""["'](/(?:[^"'\\])+)["']\s*:""")
_NAME_RE = re.compile(r"^[A-Za-z_][\w-]{0,63}$")


def origin_of(url: str) -> str:
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def same_origin(url: str, origin: str) -> bool:
    parts = urlsplit(url)
    base = urlsplit(origin)
    if ".." in parts.path.split("/"):
        return False
    return parts.scheme == base.scheme and parts.netloc == base.netloc and bool(base.netloc)


def norm_path(path: str) -> str:
    path = path.split("?", 1)[0].split("#", 1)[0]
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"


def _tokens(value: str) -> set[str]:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", value)
    return {part.lower() for part in re.split(r"[^A-Za-z0-9]+", split) if part}


def _prefixed(path: str) -> bool:
    return any(path == prefix or path.startswith(prefix + "/") for prefix in _BACKEND_PREFIXES)


def is_backend_path(path: str) -> bool:
    cleaned = norm_path(path)
    if not cleaned.startswith("/") or _SECRET_RE.search(cleaned):
        return False
    return _prefixed(cleaned) or bool(_tokens(cleaned) & SENSITIVE)


def _clean_source_path(path: str) -> str:
    path = path.replace("\\", "/").replace("\\/", "/")
    return re.sub(r"^(?:webpack://[^/]*/|\./|\.\./)+", "", path)


def route_from_source_path(path: str) -> str | None:
    cleaned = _clean_source_path(path)
    if "node_modules/" in f"/{cleaned}":
        return None
    app = _APP_API_RE.search(cleaned)
    if app:
        return norm_path("/api/" + app.group(1))
    pages = _PAGES_API_RE.search(cleaned)
    if pages:
        name = pages.group(1)
        if name.endswith("/index"):
            name = name[: -len("/index")]
        return norm_path("/api/" + name)
    return None


def _file_signal(path: str) -> str | None:
    cleaned = _clean_source_path(path)
    if "node_modules/" in f"/{cleaned}":
        return None
    base = cleaned.rsplit("/", 1)[-1][:80]
    if not base or _SECRET_RE.search(base):
        return None
    if _tokens(base) & FILE_TOKENS or any(token in base.lower() for token in ("service_role",)):
        return base
    return None


class _Bag:
    def __init__(self) -> None:
        self.hits: list[dict[str, str]] = []
        self.files: list[str] = []
        self.offsite: list[dict[str, str]] = []
        self._paths: set[str] = set()

    def add_path(self, path: str, source: str, method: str = "GET") -> None:
        path = norm_path(path)
        if not is_backend_path(path) or path in self._paths or len(self.hits) >= MAX_HITS:
            return
        self._paths.add(path)
        self.hits.append({"path": path, "source": source, "confidence": HIGH, "method": method})

    def add_file(self, path: str) -> None:
        name = _file_signal(path)
        if name and name not in self.files and len(self.files) < MAX_FILES:
            self.files.append(name)

    def add_offsite(self, url: str, source: str) -> None:
        if _SECRET_RE.search(urlsplit(url).path):
            return
        parts = urlsplit(url.split("?", 1)[0])
        if not parts.scheme or not parts.hostname:
            return
        path = norm_path(parts.path or "/")
        key = f"{parts.hostname}{path}"
        if any(f"{item['host']}{item['path']}" == key for item in self.offsite):
            return
        if len(self.offsite) >= MAX_OFFSITE:
            return
        self.offsite.append({"host": parts.hostname, "path": path, "source": source})


def _scan_text(bag: _Bag, text: str, source: str, origin: str) -> None:
    for match in _QUOTED_PATH_RE.finditer(text):
        bag.add_path(match.group(1), source)
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,);\"'`")
        if _SECRET_RE.search(url) and _SECRET_RE.search(urlsplit(url).path or ""):
            continue
        if same_origin(url, origin):
            bag.add_path(urlsplit(url).path or "/", source)
        else:
            bag.add_offsite(url, source)


def parse_sourcemap(body: bytes, origin: str, *, truncated: bool) -> _Bag:
    bag = _Bag()
    if truncated or not body:
        return bag
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return bag
    if not isinstance(data, dict):
        return bag
    sources = data.get("sources") if isinstance(data.get("sources"), list) else []
    for item in sources:
        if not isinstance(item, str):
            continue
        route = route_from_source_path(item)
        if route:
            bag.add_path(route, SOURCE_MAP)
        bag.add_file(item)
    contents = data.get("sourcesContent")
    if isinstance(contents, list):
        for item in contents:
            if isinstance(item, str):
                _scan_text(bag, item, SOURCE_MAP, origin)
    return bag


def _paths_from_js_manifest(text: str) -> list[str]:
    found: list[str] = []
    for block in _SORTED_PAGES_RE.findall(text):
        found.extend(_QUOTED_RE.findall(block))
    found.extend(_KEY_PATH_RE.findall(text))
    return found


def _paths_from_json_manifest(data: Any) -> list[tuple[str, str]]:
    """(yol, method). Server action anahtarları POST."""
    found: list[tuple[str, str]] = []
    if not isinstance(data, dict):
        return found
    actions = data.get("serverActions")
    if isinstance(actions, dict):
        for key in actions:
            if isinstance(key, str) and _NAME_RE.match(key):
                found.append((f"/action/{key}", "POST"))
    for key, value in data.items():
        if isinstance(key, str) and key.startswith("/"):
            path = key[: -len("/route")] if key.endswith("/route") else key
            if path not in ("/page", "/layout"):
                found.append((path, "GET"))
        if isinstance(value, dict):
            src = value.get("src") if isinstance(value.get("src"), str) else key
            if isinstance(src, str):
                route = route_from_source_path(src)
                if route:
                    found.append((route, "GET"))
    return found


def parse_manifest(text: str, *, truncated: bool) -> _Bag:
    bag = _Bag()
    if truncated or not text.strip():
        return bag
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return bag
        for path, method in _paths_from_json_manifest(data):
            bag.add_path(path, MANIFEST, method)
        return bag
    for path in _paths_from_js_manifest(text):
        bag.add_path(path, MANIFEST)
    return bag


def parse_client_calls(text: str) -> _Bag:
    bag = _Bag()
    if not text:
        return bag
    for match in _FROM_RE.finditer(text):
        if match.group("recv") in _DENY_RECEIVERS:
            continue
        bag.add_path(f"/rest/v1/{match.group('name')}", CLIENT_CALLS)
    for match in _RPC_RE.finditer(text):
        if match.group("recv") in _DENY_RECEIVERS:
            continue
        bag.add_path(f"/rest/v1/rpc/{match.group('name')}", CLIENT_CALLS)
    for match in _TRPC_RE.finditer(text):
        name = match.group(1).lstrip(".").replace("/", "")
        if not name:
            continue
        method = "POST" if match.group(2) == "useMutation" else "GET"
        bag.add_path("/api/trpc/" + name, CLIENT_CALLS, method)
    return bag


def manifest_candidates(
    html_blobs: Iterable[str], script_urls: Iterable[str], origin: str
) -> list[str]:
    """Aynı origin manifesto adresleri. Başka host ve `..` dönmez."""
    raw: list[str] = []
    base = origin.rstrip("/") + "/"
    for blob in html_blobs:
        raw.extend(_SCRIPT_SRC_RE.findall(blob))
    raw.extend(script_urls)
    found: list[str] = []

    def add(url: str) -> None:
        absolute = urljoin(base, url)
        if same_origin(absolute, origin) and absolute not in found:
            found.append(absolute)

    for item in raw:
        path = urlsplit(urljoin(base, item)).path
        if path.endswith(_MANIFEST_SUFFIXES):
            add(item)
        for build_id in _NEXT_STATIC_RE.findall(item):
            if build_id not in _SKIP_BUILD_IDS:
                add(f"/_next/static/{build_id}/_buildManifest.js")
    return found[:MAX_MANIFESTS]


def linked_paths(html_blobs: Iterable[str], origin: str) -> set[str]:
    found: set[str] = set()
    base = origin.rstrip("/") + "/"
    for html in html_blobs:
        for href in _HREF_RE.findall(html):
            absolute = urljoin(base, href)
            if href.startswith("/") or same_origin(absolute, origin):
                found.add(norm_path(urlsplit(absolute).path or "/"))
    return found


def route_meta(
    *,
    hits: Iterable[Mapping[str, str]],
    files: Iterable[str],
    offsite: Iterable[Mapping[str, str]],
    seen: Iterable[str],
    origin: str,
) -> dict[str, Any]:
    """Yüksek güvenli, menüde ve sayfa isteğinde olmayan adreslerin özeti."""
    seen_paths = {norm_path(path) for path in seen}
    endpoints: list[dict[str, str]] = []
    known: set[str] = set()
    unlinked = 0
    sensitive = 0
    for item in hits:
        if item.get("confidence") != HIGH:
            continue
        path = norm_path(str(item.get("path") or ""))
        if not is_backend_path(path) or path in known:
            continue
        known.add(path)
        if len(endpoints) >= MAX_HITS:
            break
        endpoints.append(
            {
                "path": path,
                "method": str(item.get("method") or "GET"),
                "source": str(item.get("source") or SOURCE_MAP),
                "confidence": HIGH,
                "origin": origin_of(origin) or origin.rstrip("/"),
            }
        )
        if path not in seen_paths:
            unlinked += 1
            if _tokens(path) & SENSITIVE:
                sensitive += 1
    file_names: list[str] = []
    for name in files:
        base = str(name).rsplit("/", 1)[-1][:80]
        if base and base not in file_names and not _SECRET_RE.search(base):
            file_names.append(base)
        if len(file_names) >= MAX_FILES:
            break
    remote: list[dict[str, str]] = []
    for item in offsite:
        host = str(item.get("host") or "")
        path = norm_path(str(item.get("path") or "/"))
        if not host or _SECRET_RE.search(host) or _SECRET_RE.search(path):
            continue
        row = {"host": host, "path": path, "source": str(item.get("source") or SOURCE_MAP)}
        if row not in remote:
            remote.append(row)
        if len(remote) >= MAX_OFFSITE:
            break
    return {
        "endpoints": endpoints,
        "offsite": remote,
        "file_signals": file_names,
        "headline": {"unlinked": unlinked, "sensitive": sensitive},
    }


async def load_manifests(
    origin: str,
    fetch: Callable[[str], Awaitable[bytes | None]],
    *,
    html: Iterable[str],
    script_urls: Iterable[str],
    max_bytes: int,
) -> _Bag:
    """Aday manifesto adreslerini çeker. Kapsam dışı host için `fetch` çağrılmaz."""
    bag = _Bag()
    for url in manifest_candidates(html, script_urls, origin):
        body = await fetch(url)
        if body is None or len(body) >= max_bytes:
            continue
        parsed = parse_manifest(body.decode("utf-8", "replace"), truncated=False)
        for hit in parsed.hits:
            bag.add_path(hit["path"], MANIFEST, hit.get("method", "GET"))
    return bag
