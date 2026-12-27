"""HTTP ile sahiplik kanıtı: dosya ya da meta etiketi (karar 2026-12-27, docs/decisions.md).

DNS TXT'ye ek iki yol. Vibe coder'ların çoğu DNS paneline girmeden, AI aracına tek prompt
yapıştırıp siteyi yeniden yayınlayarak bitirir; x.vercel.app, x.lovable.app gibi ortak barındırma
adresleri de bu yolla doğrulanabilir (DNS'leri platforma aittir).

- **Dosya:** `https://<host>/.well-known/launchcheck.txt`, yanıt 200 ve gövde (boşluklar
  kırpılınca) tam olarak token. Gövde uzunsa ya da HTML ise dosya yok sayılır: her yola
  index.html dönen SPA kanıt değildir (Firebase Hosting kanıtındaki kuralın aynısı).
- **Meta etiketi:** ana sayfanın (`/`) sunucudan gelen ham HTML'inde, `<head>` içinde
  `<meta name="launchcheck-verification" content="<token>">`. JavaScript'in sonradan eklediği
  etiket sayılmaz; `<body>`'den sonrası okunmaz.
- **Yönlendirme:** yalnızca aynı origin içinde, en fazla 3 kez. Başka host'a giden yönlendirme
  kanıt değildir (başkasının sitesine yönlendiren bir siteyi doğrulamamak için).

**Kapsam:** HTTP ile kanıtlanan sahiplik yalnızca o host'u kapsar. DNS'teki "alt alan adları da
kapsamda" istisnası bu yöntemlerde çalışmaz (`OwnershipVerification.subdomain_root`): bir host'a
içerik koyabilmek, aynı alan adındaki diğer host'ların sahibi olmak demek değildir.
"""

from collections.abc import Awaitable, Callable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from launchcheck.active.errors import ScanAborted
from launchcheck.active.ownership.scope import parse_origin

METHOD_DNS = "dns_txt"
METHOD_FILE = "http_file"
METHOD_META = "meta_tag"
HTTP_METHODS = (METHOD_FILE, METHOD_META)

FILE_PATH = "/.well-known/launchcheck.txt"
META_NAME = "launchcheck-verification"
FILE_MAX_BYTES = 512
META_MAX_BYTES = 64 * 1024
MAX_REDIRECTS = 3
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

# Hata kodları (API yanıtı ve arayüz metinleri)
FILE_NOT_FOUND = "http_file_not_found"
FILE_MISMATCH = "http_file_mismatch"
META_NOT_FOUND = "meta_not_found"
META_MISMATCH = "meta_mismatch"
REDIRECTED_OFFSITE = "ownership_redirected_offsite"
UNREACHABLE = "ownership_site_unreachable"

# (durum kodu, gövdenin en fazla META_MAX_BYTES'ı, Location başlığı). Yönlendirme takip edilmez.
ProofGet = Callable[[str], Awaitable[tuple[int, str, str | None]]]


async def fetch_same_origin(get: ProofGet, origin: str, path: str) -> tuple[int, str] | str:
    """(durum, gövde) ya da hata kodu. Yönlendirmeyi yalnızca aynı origin içinde izler."""
    expected = parse_origin(origin)
    url = origin.rstrip("/") + path
    for _ in range(MAX_REDIRECTS + 1):
        try:
            status, body, location = await get(url)
        except ScanAborted:
            raise
        except Exception:
            return UNREACHABLE
        if status in REDIRECT_STATUSES and location:
            target = urljoin(url, location)
            if parse_origin(target) != expected:
                return REDIRECTED_OFFSITE
            url = target
            continue
        return status, body
    return UNREACHABLE  # yönlendirme döngüsü


def _looks_like_html(body: str) -> bool:
    return body.lstrip()[:1] == "<"


FOUND_MAX_CHARS = 120


async def check_file(
    get: ProofGet, origin: str, token: str, found: dict[str, str] | None = None
) -> str | None:
    """None: dosya tam olarak token'ı içeriyor. Değer farklıysa `found`'a dosyada görülen yazılır
    (arayüz "dosyada bulunan / olması gereken" gösterir; sitenin herkese açık içeriği)."""
    result = await fetch_same_origin(get, origin, FILE_PATH)
    if isinstance(result, str):
        return result
    status, body = result
    if status != 200:
        return FILE_NOT_FOUND
    if len(body.encode()) > FILE_MAX_BYTES or _looks_like_html(body):
        # SPA her yola index.html döndürür: dosya aslında yok
        return FILE_NOT_FOUND
    if body.strip() == token:
        return None
    if found is not None:
        found[METHOD_FILE] = body.strip()[:FOUND_MAX_CHARS]
    return FILE_MISMATCH


class _HeadMeta(HTMLParser):
    """`<head>` bitene (ya da `<body>` başlayana) kadar bizim meta etiketimizin değerleri."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []
        self.done = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.done:
            return
        if tag == "body":
            self.done = True
            return
        if tag != "meta":
            return
        values = {key.lower(): (value or "") for key, value in attrs}
        if values.get("name", "").strip().lower() == META_NAME:
            self.values.append(values.get("content", "").strip())

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.done = True


def head_meta_values(html: str) -> list[str]:
    parser = _HeadMeta()
    try:
        parser.feed(html[:META_MAX_BYTES])
        parser.close()
    except Exception:  # bozuk HTML: o ana kadar okunanlar geçerli
        return parser.values
    return parser.values


async def check_meta(
    get: ProofGet, origin: str, token: str, found: dict[str, str] | None = None
) -> str | None:
    """None: ana sayfanın ham HTML'inde, `<head>` içinde doğru meta etiketi var."""
    result = await fetch_same_origin(get, origin, "/")
    if isinstance(result, str):
        return result
    status, body = result
    if status != 200:
        return META_NOT_FOUND
    values = head_meta_values(body)
    if not values:
        return META_NOT_FOUND
    if token in values:
        return None
    if found is not None:
        found[METHOD_META] = values[0][:FOUND_MAX_CHARS]
    return META_MISMATCH


CHECKS = {METHOD_FILE: check_file, METHOD_META: check_meta}


async def check_http(
    get: ProofGet, origin: str, token: str, found: dict[str, str] | None = None
) -> tuple[str | None, dict[str, str]]:
    """Sırayla dosya ve meta etiketi. (tutan yöntem ya da None, yöntem → hata kodu)."""
    errors: dict[str, str] = {}
    for method, check in CHECKS.items():
        error = await check(get, origin, token, found)
        if error is None:
            return method, errors
        errors[method] = error
    return None, errors


def proof_getter(guard: Any, timeout_s: float, user_agent: str) -> ProofGet:
    """API sürecinden kanıt okumak için: Faz 1'in SSRF korumalı taşıması, yönlendirme takip
    edilmez (`fetch_same_origin` kendisi izler). Gövdenin en fazla META_MAX_BYTES'ı okunur."""
    import httpx

    from launchcheck.security.ssrf import GuardedTransport

    async def get(url: str) -> tuple[int, str, str | None]:
        async with (
            httpx.AsyncClient(
                transport=GuardedTransport(guard), timeout=timeout_s, follow_redirects=False
            ) as client,
            client.stream("GET", url, headers={"User-Agent": user_agent}) as response,
        ):
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= META_MAX_BYTES:
                    break
            raw = b"".join(chunks)[:META_MAX_BYTES]
            text = raw.decode(response.encoding or "utf-8", errors="replace")
            return response.status_code, text, response.headers.get("location")

    return get
