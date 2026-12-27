"""Tarama başında hafif yeniden tespit (docs/PHASE3-ASAMA1.md §3; düzeltme 7).

Doğrulanmış sitenin ana sayfası ve aynı origin'deki script'leri **kapsam içinden** (ActiveClient:
denetimli, hız sınırlı) yeniden çekilir ve şunlar çıkarılır:
- Sitenin kendi API uçları (`/api/...`, `fetch("/...")` gibi string'ler): jenerik paket için.
- Supabase projeleri (`<ref>.supabase.co`) ve anon/publishable anahtar; Firebase yapılandırması.
- GraphQL uç ipuçları.

Anahtarlar YALNIZCA bellekte tutulur: `repr`'de görünmez, DB'ye/loga/kanıta yazılmaz (Faz 1
maskeleme kuralı). Vendor backend'leri burada sadece TESPİT edilir; onlara istek atmak ayrıca
sahiplik kanıtı ister (düzeltme 1, Aşama 1 A1.6/A1.7). Başka origin'deki script'ler çekilmez (kapsam
dışı).
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from launchcheck.active.engine.client import ActiveClient
from launchcheck.active.errors import ActiveRequestError, OutOfScopeError
from launchcheck.checks.shared.backends import FIREBASE_PROJECT_RE, SUPABASE_URL_RE
from launchcheck.checks.shared.domains import registered_domain
from launchcheck.checks.shared.secret_patterns import find_supabase_jwts

logger = logging.getLogger(__name__)

# Sitenin kendi API'sine işaret eden string'ler: "/api/x", fetch("/x"), axios.get("/x")
API_LITERAL_RE = re.compile(
    r"""["'`](/(?:api|rest|graphql|gql|v\d+|functions|webhooks?|trpc|rpc|auth)(?:/[^"'`\s<>{}]*)?)["'`]""",
    re.IGNORECASE,
)
FETCH_CALL_RE = re.compile(
    r"""(?:fetch|axios(?:\.(?:get|post|put|patch|delete))?|\$http\.\w+)\(\s*["'`](/[^"'`\s<>{}]+)["'`]"""
)
SUPABASE_PUBLISHABLE_RE = re.compile(r"sb_publishable_[A-Za-z0-9_-]{20,}")
FIREBASE_FIELD_RE = {
    name: re.compile(rf"""{name}["']?\s*[:=]\s*["']([^"']{{3,200}})["']""")
    for name in ("apiKey", "authDomain", "databaseURL", "storageBucket", "appId")
}
# Şablon string'lerdeki uçlar: `/api/scans/web?lang=${lang}`. Sorgu (?) ya da değişken (${)
# öncesindeki sabit kısım alınır; yol bir değişkenle bitiyorsa (`/api/items/${id}`) gerçek uç
# değildir, alınmaz.
TEMPLATE_API_RE = re.compile(
    r"""`(/(?:api|rest|graphql|gql|v\d+|functions|webhooks?|trpc|rpc|auth)"""
    r"""(?:/[^"'`\s<>{}$?]*)?)(\?|\$\{)""",
    re.IGNORECASE,
)
GRAPHQL_HINT_RE = re.compile(r"""["'`](/[\w/-]*graphql[\w/-]*)["'`]""", re.IGNORECASE)
MAX_SCRIPT_BYTES_FOR_SCAN = 3 * 1024 * 1024


@dataclass
class SupabaseProject:
    ref: str
    url: str  # https://<ref>.supabase.co
    anon_key: str | None = field(default=None, repr=False)  # sadece bellekte
    # Koddaki çağrılardan: .from("tablo"), .rpc("fn"), .storage.from("bucket")
    tables: list[str] = field(default_factory=list)
    rpcs: list[str] = field(default_factory=list)
    buckets: list[str] = field(default_factory=list)
    # Kodda `/storage/v1/object/public/<bucket>/` adresi geçen (yani herkese açık) bucket'lar
    public_buckets: list[str] = field(default_factory=list)
    # Koddaki `.from("t").insert({a: .., b: ..})` çağrılarının sütun adları: şema anon'a kapalıyken
    # yazma testinin tek bilgi kaynağı (değerler alınmaz)
    insert_columns: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class FirebaseProject:
    project_id: str
    database_url: str | None = None
    storage_bucket: str | None = None
    auth_domain: str | None = None
    api_key: str | None = field(default=None, repr=False)  # sadece bellekte
    # Koddaki Firestore koleksiyonları: collection(db, "users"), db.collection("users")
    collections: list[str] = field(default_factory=list)


@dataclass
class Discovery:
    endpoints: list[str] = field(default_factory=list)  # sitenin kendi uçları (tam URL)
    # Kodda POST ile çağrılan uçlar (axios.post, fetch(..., {method: "POST"})): oluşturma adayları
    post_endpoints: list[str] = field(default_factory=list)
    # Uç → koddaki sorgu parametresi adları ("/api/items?category=" → ["category"]); injection için
    params: dict[str, list[str]] = field(default_factory=dict)
    graphql: list[str] = field(default_factory=list)
    supabase: list[SupabaseProject] = field(default_factory=list)
    firebase: list[FirebaseProject] = field(default_factory=list)
    scripts_fetched: int = 0

    def summary(self) -> dict[str, Any]:
        """Rapora/meta'ya yazılabilir özet: anahtar YOK, sadece varlık bilgisi."""
        return {
            "endpoints": len(self.endpoints),
            "graphql": len(self.graphql),
            "supabase": [p.ref for p in self.supabase],
            "firebase": [p.project_id for p in self.firebase],
            "scripts_fetched": self.scripts_fetched,
        }


def _script_urls(html: str, page_url: str) -> list[str]:
    tree = LexborHTMLParser(html)
    urls = []
    for node in tree.css("script[src], link[rel=modulepreload][href]"):
        raw = node.attributes.get("src") or node.attributes.get("href") or ""
        if raw:
            urls.append(urljoin(page_url, raw))
    return list(dict.fromkeys(urls))


def extract_endpoints(texts: list[str], origin: str, limit: int) -> list[str]:
    found: list[str] = []
    for text in texts:
        for rx in (FETCH_CALL_RE, API_LITERAL_RE):
            for m in rx.finditer(text):
                path = m.group(1).split("?")[0].rstrip("/") or "/"
                if "${" in path or "//" in path[1:]:
                    continue
                url = origin + path
                if url not in found:
                    found.append(url)
                if len(found) >= limit:
                    return found
        for m in TEMPLATE_API_RE.finditer(text):
            path, end = m.group(1), m.group(2)
            if end == "${" and path.endswith("/"):
                continue  # yolun kendisi değişkenle bitiyor
            path = path.rstrip("/") or "/"
            if "//" in path[1:]:
                continue
            url = origin + path
            if url not in found:
                found.append(url)
            if len(found) >= limit:
                return found
    return found


PARAM_NAME_RE = re.compile(r"(?:^|&)([A-Za-z_][\w.\[\]-]{0,40})=")
MAX_PARAMS_PER_ENDPOINT = 6


def extract_params(texts: list[str], origin: str) -> dict[str, list[str]]:
    """Koddaki uç adreslerinin sorgu kısmından parametre ADLARI (değerler alınmaz)."""
    out: dict[str, list[str]] = {}
    for text in texts:
        for rx in (FETCH_CALL_RE, API_LITERAL_RE):
            for m in rx.finditer(text):
                path, _, query = m.group(1).partition("?")
                if not query or "${" in path:
                    continue
                url = origin + (path.rstrip("/") or "/")
                names = out.setdefault(url, [])
                for name in PARAM_NAME_RE.findall(query):
                    if name not in names and len(names) < MAX_PARAMS_PER_ENDPOINT:
                        names.append(name)
    return {k: v for k, v in out.items() if v}


SB_FROM_RE = re.compile(r"""(storage\s*)?\.from\(\s*["'`]([A-Za-z_][\w-]{0,62})["'`]\s*\)""")
SB_RPC_RE = re.compile(r"""\.rpc\(\s*["'`]([A-Za-z_]\w{0,62})["'`]""")
SB_PUBLIC_OBJECT_RE = re.compile(r"/storage/v1/object/public/([\w-]{1,63})/")


def supabase_names(text: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """(tablolar, RPC'ler, bucket'lar, herkese açık bucket'lar) — koddan, sırası korunarak."""
    tables: list[str] = []
    buckets: list[str] = []
    for m in SB_FROM_RE.finditer(text):
        target = buckets if m.group(1) else tables
        if m.group(2) not in target:
            target.append(m.group(2))
    public = list(dict.fromkeys(SB_PUBLIC_OBJECT_RE.findall(text)))
    buckets += [b for b in public if b not in buckets]
    rpcs = list(dict.fromkeys(SB_RPC_RE.findall(text)))
    return tables, rpcs, buckets, public


SB_INSERT_RE = re.compile(
    r"""\.from\(\s*["'`]([A-Za-z_][\w-]{0,62})["'`]\s*\)\s*\.(?:insert|upsert)\(\s*\[?\s*\{([^{}]{0,400})\}"""
)
OBJECT_KEY_RE = re.compile(r"""^["'`]?([A-Za-z_]\w{0,62})["'`]?\s*(?::|$)""")
MAX_INSERT_COLUMNS = 8


def supabase_insert_columns(text: str) -> dict[str, list[str]]:
    """Tablo → koddaki insert nesnesinin düz anahtarları (kısaltılmış `{body}` dahil, `...yayılım`
    hariç). İç içe nesne içeren çağrılar eşleşmez; ilk görülen çağrı kullanılır."""
    found: dict[str, list[str]] = {}
    for m in SB_INSERT_RE.finditer(text):
        keys = []
        for part in m.group(2).split(","):
            key = OBJECT_KEY_RE.match(part.strip())
            if key and key.group(1) not in keys:
                keys.append(key.group(1))
        if keys and m.group(1) not in found:
            found[m.group(1)] = keys[:MAX_INSERT_COLUMNS]
    return found


POST_CALL_RE = re.compile(
    r"""(?:\.post\(\s*["'`](/[^"'`\s<>{}?]+)["'`])"""
    r"""|(?:fetch\(\s*["'`](/[^"'`\s<>{}?]+)["'`]\s*,\s*\{[^}]{0,200}?method\s*:\s*["'`]POST)""",
    re.IGNORECASE,
)


def extract_post_endpoints(texts: list[str], origin: str) -> list[str]:
    found: list[str] = []
    for text in texts:
        for m in POST_CALL_RE.finditer(text):
            path = (m.group(1) or m.group(2)).rstrip("/") or "/"
            if "${" not in path and origin + path not in found:
                found.append(origin + path)
    return found


def extract_supabase(texts: list[str]) -> list[SupabaseProject]:
    joined = "\n".join(texts)
    projects: dict[str, SupabaseProject] = {}
    for m in SUPABASE_URL_RE.finditer(joined):
        projects.setdefault(m.group(1), SupabaseProject(m.group(1), m.group(0)))
    anon = [h for h in find_supabase_jwts([("bundle", joined)]) if h.extra.get("role") == "anon"]
    for hit in anon:
        project = projects.get(str(hit.extra.get("ref") or ""))
        if project is not None and project.anon_key is None:
            project.anon_key = hit.value
    publishable = SUPABASE_PUBLISHABLE_RE.findall(joined)
    if len(projects) == 1 and publishable:
        only = next(iter(projects.values()))
        if only.anon_key is None:
            only.anon_key = publishable[0]
    elif anon and len(projects) == 1:  # ref'siz anon JWT (eski projeler) tek projeye aittir
        only = next(iter(projects.values()))
        only.anon_key = only.anon_key or anon[0].value
    if projects:
        tables, rpcs, buckets, public = supabase_names(joined)
        inserts = supabase_insert_columns(joined)
        for project in projects.values():  # çok projeli sitelerde adlar ayrıştırılamaz: hepsine
            project.tables, project.rpcs = list(tables), list(rpcs)
            project.buckets, project.public_buckets = list(buckets), list(public)
            project.insert_columns = {t: list(c) for t, c in inserts.items()}
    return list(projects.values())


FS_COLLECTION_RE = re.compile(
    r"""collection(?:Group)?\(\s*(?:[\w.$]+\s*,\s*)?["'`]([A-Za-z_][\w-]{0,62})["'`]"""
)


def extract_firebase(texts: list[str]) -> list[FirebaseProject]:
    projects: dict[str, FirebaseProject] = {}
    collections = list(
        dict.fromkeys(m.group(1) for t in texts for m in FS_COLLECTION_RE.finditer(t))
    )
    for text in texts:
        for m in FIREBASE_PROJECT_RE.finditer(text):
            project_id = m.group(1)
            # Yapılandırma nesnesi genelde projectId'nin çevresinde: ±1500 karakter
            window = text[max(0, m.start() - 1500) : m.end() + 1500]
            fields = {
                k: (rx.search(window) or [None, None])[1] for k, rx in FIREBASE_FIELD_RE.items()
            }
            project = projects.setdefault(project_id, FirebaseProject(project_id))
            project.database_url = project.database_url or fields["databaseURL"]
            project.storage_bucket = project.storage_bucket or fields["storageBucket"]
            project.auth_domain = project.auth_domain or fields["authDomain"]
            project.api_key = project.api_key or fields["apiKey"]
    for project in projects.values():
        project.collections = list(collections)
    return list(projects.values())


async def discover(
    client: ActiveClient, origin: str, max_scripts: int, max_endpoints: int
) -> Discovery:
    """Ana sayfa + aynı origin script'leri. Kapsam dışı script'ler atlanır (istek atılmaz)."""
    out = Discovery()
    try:
        home = await client.get(origin + "/")
    except ActiveRequestError as exc:
        logger.info("keşif: ana sayfa alınamadı (%s)", exc.kind)
        return out
    html = home.text()
    texts = [html]
    for url in _script_urls(html, home.url):
        if out.scripts_fetched >= max_scripts:
            break
        if not client.scope.is_in_scope(url):
            continue
        try:
            response = await client.get(url)
        except (ActiveRequestError, OutOfScopeError):
            continue
        out.scripts_fetched += 1
        if response.status == 200:
            texts.append(response.body[:MAX_SCRIPT_BYTES_FOR_SCAN].decode("utf-8", "replace"))
    root = f"{urlsplit(origin).scheme}://{urlsplit(origin).netloc}"
    out.endpoints = extract_endpoints(texts, root, max_endpoints)
    out.params = extract_params(texts, root)
    out.post_endpoints = extract_post_endpoints(texts, root)
    out.graphql = [
        root + p
        for p in dict.fromkeys(m.group(1) for t in texts for m in GRAPHQL_HINT_RE.finditer(t))
    ]
    out.supabase = extract_supabase(texts)
    out.firebase = extract_firebase(texts)
    return out


SAFE_METHODS = frozenset({"", "GET", "HEAD"})


def passive_endpoint_urls(
    items: list[dict[str, str]],
    site_origin: str,
    in_scope: Callable[[str], bool],
    registrable: str,
    unsafe_words: list[str],
    limit: int,
) -> tuple[list[str], list[str]]:
    """Sitenin Faz 1/2 taramasında görülen API uçları (tarayıcının attığı istekler, kaynak
    haritası, istemci çağrıları). Kapsamdaki (doğrulanmış origin) GET uçları teste eklenir;
    aynı alan adının doğrulanmamış host'ları (ör. api.siten.com) istek atılmadan "kapsam dışı"
    olarak döner. Başka şirketlerin host'ları (Stripe, Supabase…) iki listeye de girmez."""
    scheme = urlsplit(site_origin).scheme or "https"
    words = [w.lower() for w in unsafe_words]
    urls: list[str] = []
    offsite: list[str] = []
    for item in items:
        host = str(item.get("host") or "").lower()
        path = str(item.get("path") or "")
        method = str(item.get("method") or "").upper()
        if not host or not path.startswith("/") or path == "/":
            continue
        if method not in SAFE_METHODS or "{" in path or ".." in path:
            continue
        if any(w in path.lower() for w in words):
            continue
        url = f"{scheme}://{host}{path.rstrip('/')}"
        if in_scope(url):
            if url not in urls and len(urls) < limit:
                urls.append(url)
        elif registered_domain(host.split(":")[0]) == registrable and host not in offsite:
            offsite.append(host)
    return urls, offsite


def apk_endpoint_urls(
    paths: list[str], origin: str, unsafe_words: list[str], limit: int
) -> list[str]:
    """Bağlı APK raporunda bu sunucuya giden yollar (API sunucularının kökü sayfa döndürmez, ana
    sayfa keşfi uç bulamaz). Yalnızca GET ile denenecekleri için çıkış/silme gibi adlar elenir."""
    root = f"{urlsplit(origin).scheme}://{urlsplit(origin).netloc}"
    words = [w.lower() for w in unsafe_words]
    out: list[str] = []
    for path in paths:
        if not isinstance(path, str) or not path.startswith("/") or path == "/":
            continue
        if ".." in path or any(w in path.lower() for w in words):
            continue
        url = root + path.rstrip("/")
        if url not in out:
            out.append(url)
        if len(out) >= limit:
            break
    return out
