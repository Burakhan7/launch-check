"""Faz 3 canlı doğrulama (A1.10) için açıkları TAKLİT eden demo site. Düzeltme 8:

- Gerçek açık YOK: veritabanı yok, komut çalıştırılmaz, şablon motoru yok. "SQL injection" metin
  eşleştirmesiyle, "komut injection" sınırlı bir `asyncio.sleep` ile, "SSTI" yalnızca sayısal
  çarpma regex'iyle taklit edilir. Herkese açık sunucuda gerçek açık, bize saldırı kapısı olurdu.
- Tek uygulama, iki yüz (Host'a göre): `vuln.<alan>` açıkları taklit eder, `secure.<alan>` aynı uçların
  doğru yapılandırılmış hâlidir (yanlış pozitif kontrolü).
- Bellekteki kayıtlar sayı ve süreyle sınırlı; yüklenen "dosyalar" yalnızca sentinel'li, betiksiz
  metin olabilir ve `default-src 'none'` CSP'siyle sunulur. SSRF taklidi YALNIZCA bizim kanarya alan
  adımıza istek atar. Bütün site noindex.

Çalıştırma: `uvicorn app:app --app-dir /srv/vuln --port 8095` (API imajı; docker-compose profili
`vulnlab`). Ayarlar ortamdan: VULN_SUPABASE_URL, VULN_SUPABASE_KEY (herkese açık publishable key),
VULN_FIREBASE_CONFIG (JSON), VULN_CANARY_DOMAIN.
"""

import asyncio
import base64
import json
import os
import re
import secrets
import time
from collections import OrderedDict
from typing import Any
from urllib.parse import parse_qsl

import demo_app

Scope = dict[str, Any]
MAX_RECORDS = 200
RECORD_TTL_S = 600
MAX_UPLOAD_BYTES = 10_000
MAX_SLEEP_S = 5.0
SENTINEL = re.compile(r"launchcheck-test-[0-9a-f-]{36}-[0-9a-f]{12}")
FORBIDDEN_UPLOAD = re.compile(rb"<\s*(script|iframe|form|object|embed|meta|link)|javascript:|on\w+\s*=", re.I)
USERS = [
    {"id": i, "full_name": f"Demo Kullanıcı {i}", "email": f"demo{i}@example.test", "phone": f"+90 555 000 00 0{i}"}
    for i in range(1, 6)
]
PRODUCTS = [{"id": i, "name": f"Ürün {i}", "price": 10 * i} for i in range(1, 4)]


class Store:
    """Sınırlı, süreli bellek deposu (internete açık; kötüye kullanılamasın)."""

    def __init__(self) -> None:
        self.items: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def put(self, value: Any) -> str:
        self._expire()
        while len(self.items) >= MAX_RECORDS:
            self.items.popitem(last=False)
        key = secrets.token_hex(6)
        self.items[key] = (time.monotonic(), value)
        return key

    def get(self, key: str) -> Any:
        self._expire()
        item = self.items.get(key)
        return item[1] if item else None

    def delete(self, key: str) -> None:
        self.items.pop(key, None)

    def _expire(self) -> None:
        cutoff = time.monotonic() - RECORD_TTL_S
        for key in [k for k, (at, _) in self.items.items() if at < cutoff]:
            self.items.pop(key, None)


PROJECTS = Store()
UPLOADS = Store()
LOGIN_COUNTS: dict[str, int] = {}


def _jwt(claims: dict[str, Any], alg: str = "HS256") -> str:
    def b64(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return f"{b64({'alg': alg, 'typ': 'JWT'})}.{b64(claims)}.ZGVtby1zaWduYXR1cmU"


def page_html(vuln: bool) -> str:
    supabase = os.environ.get("VULN_SUPABASE_URL", "")
    key = os.environ.get("VULN_SUPABASE_KEY", "")
    firebase = os.environ.get("VULN_FIREBASE_CONFIG", "")
    table = "profiles" if vuln else "secure_profiles"
    collection = "users" if vuln else "secure_users"
    # Supabase şemayı anon'a göstermeyebilir (yeni projeler): tablolar/bucket'lar yalnızca koddan
    # bulunur. Gerçek bir site de kullandığı tabloları kodunda anar (A1.10 canlı tur bulgusu).
    extra = (
        'sb.from("posts").select("title,author_token"); sb.from("notes").insert({body: "x"});'
        ' sb.from("products").select(); sb.storage.from("invoices").getPublicUrl("a.pdf");'
        ' sb.rpc("get_users");'
        if vuln
        else 'sb.from("products").select();'
    )
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="robots" content="noindex,nofollow"><title>Launch Check test sitesi</title></head>
<body><h1>Launch Check Faz 3 test sitesi ({'açıkları taklit eder' if vuln else 'güvenli yapılandırma'})</h1>
<p>Bu site yalnızca Launch Check'in aktif testlerini doğrulamak için var. Gerçek veri içermez.</p>
<a href="/login">Giriş</a> <a href="/forgot-password">Şifremi unuttum</a> <a href="/app/login">Demo uygulama</a>
<script>window.SUPABASE_URL="{supabase}";window.SUPABASE_KEY="{key}";
const sb = createClient("{supabase}", "{key}"); sb.from("{table}").select(); sb.rpc("get_stats");
{extra}
const firebaseConfig = {firebase or '{}'}; const q = collection(db, "{collection}");</script>
<script src="/assets/app.js"></script></body></html>"""


APP_JS = """
fetch("/api/users"); fetch("/api/orders/7");
fetch("/api/products?category=kirtasiye"); fetch("/api/search?q=kalem");
fetch("/api/ping?host=example.test"); fetch("/api/hello?name=dunya");
fetch("/api/preview?url=https://example.test"); fetch("/api/me");
const gql = "/graphql"; const login = "/api/auth/login";
const reset = "/api/auth/forgot-password"; const hook = "/api/webhooks/stripe";
axios.post("/api/projects", {}); axios.post("/api/upload", {});
fetch("/app/api/me"); fetch("/app/api/notes"); fetch("/app/api/profiles");
fetch("/app/api/premium/reports"); axios.post("/app/api/logout", {});
"""
SCHEMA = {"data": {"__schema": {"queryType": {"name": "Query"}, "types": [{"name": n} for n in ("Query", "User", "Order")]}}}


class Response:
    def __init__(self, status: int = 200, body: Any = b"", headers: dict[str, str] | None = None) -> None:
        self.status = status
        self.headers = {"x-robots-tag": "noindex, nofollow", **(headers or {})}
        if isinstance(body, dict | list):
            self.body = json.dumps(body, ensure_ascii=False).encode()
            self.headers.setdefault("content-type", "application/json")
        else:
            self.body = body.encode() if isinstance(body, str) else body
            self.headers.setdefault("content-type", "text/plain; charset=utf-8")


def html(text: str, status: int = 200) -> Response:
    return Response(status, text, {"content-type": "text/html; charset=utf-8"})


async def handle(method: str, path: str, query: dict[str, str], headers: dict[str, str], body: bytes, vuln: bool) -> Response:
    origin = headers.get("origin")
    response = await route(method, path, query, headers, body, vuln)
    if path.startswith("/api/") and origin:
        if vuln:  # CORS: Origin'i yansıtır + çerez izni (açık taklidi)
            response.headers |= {"access-control-allow-origin": origin, "access-control-allow-credentials": "true"}
        elif origin.endswith(("://secure.sonoyun.space", "://secure.localhost")):
            response.headers |= {"access-control-allow-origin": origin}
    return response


async def route(method: str, path: str, q: dict[str, str], h: dict[str, str], body: bytes, vuln: bool) -> Response:
    if path == "/app" or path.startswith("/app/"):  # Seviye B demo uygulaması (B2.8)
        r = demo_app.route(method, path, h, body, vuln)
        return Response(r.status, r.body, r.headers)
    if path == "/":
        cookie = _jwt({"sub": "guest", "iat": int(time.time()), "exp": int(time.time()) + (400 if vuln else 1) * 86400})
        return Response(200, page_html(vuln), {"content-type": "text/html; charset=utf-8", "set-cookie": f"session={cookie}; Path=/; HttpOnly"})
    if path == "/robots.txt":
        return Response(200, "User-agent: *\nDisallow: /\n")
    if path == "/assets/app.js":
        return Response(200, APP_JS, {"content-type": "application/javascript"})
    if path == "/login" and "next" in q:  # açık yönlendirme
        target = q["next"] if vuln and q["next"].startswith(("//", "http")) else "/"
        return Response(302, "", {"location": target})
    if path == "/api/users":
        return Response(200, USERS) if vuln else Response(401, {"error": "unauthorized"})
    if m := re.fullmatch(r"/api/orders/(\d+)", path):
        if not vuln:
            return Response(401, {"error": "unauthorized"})
        n = int(m.group(1))
        return Response(200, {"id": n, "email": f"siparis{n}@example.test", "address": f"Demo Sok. {n}"})
    if path == "/api/products":
        return products(q, vuln)
    if path == "/api/search":
        if vuln and any(k.endswith("[$ne]") for k in q):
            return Response(200, PRODUCTS)
        return Response(200, [] if q.get("q", "").startswith("lc_none_") else PRODUCTS[:1])
    if path == "/api/ping":
        m = re.search(r"(?:;|\||\$\(|`)\s*sleep ([\d.]+)", q.get("host", ""))
        if vuln and m:
            await asyncio.sleep(min(float(m.group(1)), MAX_SLEEP_S))
        return Response(200, {"ok": True})
    if path == "/api/hello":
        name = q.get("name", "")
        if vuln:
            name = re.sub(r"\{\{(\d{1,3})\*(\d{1,3})\}\}", lambda m: str(int(m.group(1)) * int(m.group(2))), name)
        return Response(200, f"<p>Merhaba {name.replace('<', '&lt;')}</p>", {"content-type": "text/html; charset=utf-8"})
    if path == "/api/preview":
        return await preview(q, vuln)
    if path == "/api/me":
        auth = h.get("authorization", "")
        if vuln and auth.startswith("Bearer ") and auth.endswith("."):
            return Response(200, {"sub": "guest"})  # imzasız (alg=none) token kabulü
        return Response(401, {"error": "unauthorized"})
    if path == "/graphql":
        return Response(200, SCHEMA) if vuln else Response(400, {"errors": [{"message": "GraphQL introspection is not allowed"}]})
    if path == "/uploads/":
        return html("<title>Index of /uploads/</title><a href='../'>../</a>") if vuln else html("Forbidden", 403)
    if path == "/actuator/env":
        return Response(200, {"activeProfiles": ["demo"], "propertySources": []}) if vuln else Response(404, "")
    if path == "/api/auth/login" and method == "POST":
        return login(h, vuln)
    if path == "/api/auth/forgot-password" and method == "POST":
        return login(h, vuln, ok_status=200)
    if path == "/api/webhooks/stripe" and method == "POST":
        if vuln:
            return Response(200, {"received": True})
        return Response(400, {"error": "No signatures found matching the expected signature for payload"})
    if path == "/api/projects" or path.startswith("/api/projects/"):
        return projects(method, path, body, vuln)
    if path == "/api/upload" or path.startswith(("/api/upload/", "/uploads/")):
        return uploads(method, path, h, body, vuln)
    return Response(404, {"error": "not found"})


def products(q: dict[str, str], vuln: bool) -> Response:
    value = q.get("category", q.get("id", ""))
    if not vuln:
        return Response(200, PRODUCTS)  # parametre sorguya karışmaz
    if "'" in value and not re.search(r"'\d+'='\d+|LIKE|IS NOT NULL|=@@|sqlite_version", value):
        return Response(500, 'Traceback (most recent call last):\n  File "/app/db.py", line 12\npsycopg2.errors.SyntaxError: syntax error at or near "\'"')
    if re.search(r"'7'='8|7=8", value):
        return Response(200, [])
    if "version() LIKE 'PostgreSQL%'" in value:
        return Response(200, PRODUCTS)
    if re.search(r"@@|sqlite_version", value):
        return Response(500, "error")
    return Response(200, PRODUCTS)


async def preview(q: dict[str, str], vuln: bool) -> Response:
    """SSRF taklidi: YALNIZCA bizim kanarya alan adımıza istek atar; başka hiçbir yere değil."""
    canary = os.environ.get("VULN_CANARY_DOMAIN", "").strip(".").lower()
    for value in q.values():
        host = re.sub(r"^https?://", "", value).split("/")[0].split(":")[0].lower()
        if vuln and canary and host.endswith("." + canary):
            import httpx

            try:
                async with httpx.AsyncClient(timeout=3, follow_redirects=False) as client:
                    await client.get(value if value.startswith("http") else f"http://{value.lstrip('/')}")
            except httpx.HTTPError:
                pass
    return Response(200, {"title": "önizleme"})


def login(h: dict[str, str], vuln: bool, ok_status: int = 401) -> Response:
    client = h.get("x-forwarded-for", "local").split(",")[0]
    LOGIN_COUNTS[client] = LOGIN_COUNTS.get(client, 0) + 1
    if len(LOGIN_COUNTS) > 1000:
        LOGIN_COUNTS.clear()
    if not vuln and LOGIN_COUNTS[client] > 3:
        return Response(429, {"error": "Too many attempts"}, {"retry-after": "60"})
    return Response(ok_status, {"error": "invalid credentials"} if ok_status == 401 else {"message": "Eğer kayıtlıysa e-posta gönderildi"})


def projects(method: str, path: str, body: bytes, vuln: bool) -> Response:
    if method == "POST" and path == "/api/projects":
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return Response(400, {"error": "bad json"})
        if not isinstance(data, dict) or not SENTINEL.search(json.dumps(data)):
            return Response(400, {"error": "only test records"})
        row = data if vuln else {k: data[k] for k in ("title", "name") if k in data}
        key = PROJECTS.put(row)
        return Response(201, {"id": key, **row})
    if m := re.fullmatch(r"/api/projects/(\w+)", path):
        if method == "DELETE":
            PROJECTS.delete(m.group(1))
            return Response(204, b"")
        row = PROJECTS.get(m.group(1))
        return Response(200, {"id": m.group(1), **row}) if row else Response(404, {"error": "not found"})
    return Response(405, b"")


def uploads(method: str, path: str, h: dict[str, str], body: bytes, vuln: bool) -> Response:
    if method == "POST" and path == "/api/upload":
        if not vuln:
            return Response(415, {"error": "type not allowed"})
        if len(body) > MAX_UPLOAD_BYTES or FORBIDDEN_UPLOAD.search(body) or not SENTINEL.search(body.decode("utf-8", "replace")):
            return Response(400, {"error": "only test files"})
        match = re.search(rb"\r\n\r\n(.*?)\r\n--", body, re.S)
        key = UPLOADS.put(match.group(1) if match else b"")
        return Response(201, {"id": key, "url": f"/uploads/{key}/test.html"})
    if m := re.fullmatch(r"/api/upload/(\w+)", path):
        if method == "DELETE":
            UPLOADS.delete(m.group(1))
            return Response(204, b"")
        return Response(200 if UPLOADS.get(m.group(1)) else 404, b"")
    if m := re.fullmatch(r"/uploads/(\w+)/test\.html", path):
        content = UPLOADS.get(m.group(1))
        if content is None:
            return Response(404, b"")
        return Response(200, content, {"content-type": "text/html; charset=utf-8", "content-security-policy": "default-src 'none'"})
    return Response(404, b"")


async def app(scope: Scope, receive: Any, send: Any) -> None:
    if scope["type"] == "lifespan":
        while (await receive())["type"] != "lifespan.shutdown":
            await send({"type": "lifespan.startup.complete"})
        await send({"type": "lifespan.shutdown.complete"})
        return
    if scope["type"] != "http":
        return
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if len(body) > MAX_UPLOAD_BYTES * 2:
            break
        if not message.get("more_body"):
            break
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
    query = dict(parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True))
    vuln = headers.get("host", "").startswith("vuln.")
    response = await handle(scope["method"], scope["path"], query, headers, body, vuln)
    await send(
        {
            "type": "http.response.start",
            "status": response.status,
            "headers": [(k.encode(), v.encode()) for k, v in response.headers.items()],
        }
    )
    await send({"type": "http.response.body", "body": response.body})
