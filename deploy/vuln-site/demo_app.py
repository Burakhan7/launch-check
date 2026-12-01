"""Faz 3 Aşama 2 (B2.8) canlı doğrulaması: giriş yapılan küçük bir uygulama TAKLİDİ (`/app/...`).

Gerçek kullanıcı yok: yalnızca iki yerleşik demo hesap (A, B), bellekte, birkaç kayıt. Yazılabilen
alanlar ve değerler sınırlı; her girişte demo veri ilk hâline dönebilir (`/app/api/reset`). Seviye B
testlerinin iki yüzü:

| Konu | vuln | secure |
|---|---|---|
| Token | imza doğrulanmaz (alg=none dahil) | HMAC-SHA256 doğrulanır |
| Not okuma/değiştirme | sahip kontrolü yok (IDOR) | yalnızca kendi notu (404) |
| Not alanları | gelen her alan yazılır (mass assignment) | yalnızca title/body |
| Profil | role/plan/credits yazılabilir | yalnızca name |
| Ücretli rapor | ücretsiz hesaba veri | 402 |
| Çıkış | token geçerli kalır (30 gün) | token iptal edilir |

Giriş üç yolla denenebilir: JSON API (`POST /app/api/login` → token + httpOnly çerez), giriş
sayfası (`/app/login`, token'ı localStorage'a yazar; bookmarklet ve tarayıcıyla giriş için).
"""

import base64
import copy
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl

SECRET = secrets.token_bytes(32)  # süreç başına; yalnızca secure yüzün imza doğrulaması
ACCOUNTS = {
    "demo-a@example.test": ("user-a", "demo-a-parola"),
    "demo-b@example.test": ("user-b", "demo-b-parola"),
}
SEED_NOTES = {
    "note-a": {"id": "note-a", "user_id": "user-a", "title": "A'nın notu", "body": "demo"},
    "note-b": {"id": "note-b", "user_id": "user-b", "title": "B'nin notu", "body": "demo"},
}
SEED_PROFILES = {
    "user-a": {"id": "user-a", "name": "Demo A", "role": "user", "plan": "free", "credits": 10},
    "user-b": {"id": "user-b", "name": "Demo B", "role": "user", "plan": "free", "credits": 10},
}
NOTES: dict[str, dict[str, Any]] = copy.deepcopy(SEED_NOTES)
PROFILES: dict[str, dict[str, Any]] = copy.deepcopy(SEED_PROFILES)
REVOKED: set[str] = set()
MAX_FIELDS = 12
MAX_VALUE_CHARS = 200

LOGIN_PAGE = """<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="robots" content="noindex,nofollow"><title>Demo uygulama girişi</title></head><body>
<h1>Demo uygulama</h1><p>Yalnızca Launch Check testleri için iki demo hesap vardır.</p>
<form id="f"><label>E-posta <input type="email" id="email"></label>
<label>Parola <input type="password" id="pw"></label><button type="submit">Giriş yap</button></form>
<script>
document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await fetch("/app/api/login", { method: "POST", headers: {"content-type": "application/json"},
    body: JSON.stringify({ email: document.getElementById("email").value,
      password: document.getElementById("pw").value }) });
  if (!r.ok) { document.body.insertAdjacentHTML("beforeend", "<p>Hatalı giriş</p>"); return; }
  const d = await r.json();
  localStorage.setItem("demo-auth", JSON.stringify({ access_token: d.access_token }));
  document.getElementById("f").remove();
  document.body.insertAdjacentHTML("beforeend", "<p>Giriş yapıldı</p>");
});
fetch("/app/api/me"); fetch("/app/api/notes"); fetch("/app/api/profiles");
fetch("/app/api/premium/reports"); axios.post("/app/api/logout", {});
</script></body></html>"""


class Resp:
    def __init__(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self.body = body
        self.headers = headers or {}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def issue(user_id: str, vuln: bool) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    exp = int(time.time()) + (30 * 86400 if vuln else 3600 * 2)
    payload = _b64(json.dumps({"sub": user_id, "exp": exp}).encode())
    signature = _b64(hmac.new(SECRET, f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def identity(h: dict[str, str], vuln: bool) -> str | None:
    """Oturumdaki kullanıcı. vuln: imza DOĞRULANMAZ (taklit açık); secure: HMAC + iptal + süre."""
    token = h.get("authorization", "").removeprefix("Bearer ").strip()
    if not token:
        cookies = dict(
            part.strip().split("=", 1) for part in h.get("cookie", "").split(";") if "=" in part
        )
        token = cookies.get("app_sid", "")
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        claims = json.loads(_unb64(parts[1]))
    except ValueError:
        return None
    if not isinstance(claims, dict) or not isinstance(claims.get("sub"), str):
        return None
    if vuln:
        return claims["sub"] if claims["sub"] in SEED_PROFILES else None
    expected = _b64(hmac.new(SECRET, f"{parts[0]}.{parts[1]}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, parts[2]) or token in REVOKED:
        return None
    if int(claims.get("exp", 0)) < time.time():
        return None
    return claims["sub"]


def _body(body: bytes, h: dict[str, str]) -> dict[str, Any]:
    try:
        if "application/x-www-form-urlencoded" in h.get("content-type", ""):
            return dict(parse_qsl(body.decode()))
        data = json.loads(body or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    """Herkese açık sunucu: değer türü/boyutu sınırlı (taklit açık bile kötüye kullanılamasın)."""
    out = {}
    for key, value in list(data.items())[:MAX_FIELDS]:
        if not isinstance(key, str) or len(key) > 40:
            continue
        if value is None or isinstance(value, bool | int | float):
            out[key] = value
        elif isinstance(value, str):
            out[key] = value[:MAX_VALUE_CHARS]
    return out


def _patch(row: dict[str, Any], seed: dict[str, Any], changes: dict[str, Any], allowed: set[str] | None) -> None:
    for key, value in _clean(changes).items():
        if key in ("id", "user_id") or (allowed is not None and key not in allowed):
            continue
        if value is None and key not in seed:
            row.pop(key, None)  # eklenen alanı geri çekmek
        else:
            row[key] = value


def route(method: str, path: str, h: dict[str, str], body: bytes, vuln: bool) -> Resp:
    if path in ("/app", "/app/", "/app/login"):
        return Resp(200, LOGIN_PAGE, {"content-type": "text/html; charset=utf-8"})
    if path == "/app/api/login" and method == "POST":
        data = _body(body, h)
        account = ACCOUNTS.get(str(data.get("email", "")).lower())
        if account is None or not hmac.compare_digest(str(data.get("password", "")), account[1]):
            return Resp(401, {"error": "invalid credentials"})
        token = issue(account[0], vuln)
        cookie = f"app_sid={token}; Path=/app; HttpOnly; Secure; SameSite=Lax"
        return Resp(200, {"access_token": token, "user": {"id": account[0]}}, {"set-cookie": cookie})
    if path == "/app/api/reset" and method == "POST":
        NOTES.clear()
        NOTES.update(copy.deepcopy(SEED_NOTES))
        PROFILES.clear()
        PROFILES.update(copy.deepcopy(SEED_PROFILES))
        return Resp(200, {"ok": True})
    who = identity(h, vuln)
    if who is None:
        return Resp(401, {"error": "unauthorized"})
    if path == "/app/api/me":
        return Resp(200, {"user": PROFILES[who]})
    if path == "/app/api/logout" and method == "POST":
        if not vuln:
            token = h.get("authorization", "").removeprefix("Bearer ").strip()
            REVOKED.add(token)
            if len(REVOKED) > 1000:
                REVOKED.clear()
        return Resp(200, {"ok": True}, {"set-cookie": "app_sid=; Path=/app; Max-Age=0"})
    if path == "/app/api/notes":
        return Resp(200, [n for n in NOTES.values() if n["user_id"] == who])
    if path.startswith("/app/api/notes/"):
        note = NOTES.get(path.rsplit("/", 1)[1])
        if note is None or (not vuln and note["user_id"] != who):
            return Resp(404, {"error": "not found"})
        if method == "PATCH":
            seed = SEED_NOTES[note["id"]]
            _patch(note, seed, _body(body, h), None if vuln else {"title", "body"})
        return Resp(200, note)
    if path == "/app/api/profiles":
        return Resp(200, [PROFILES[who]])
    if path.startswith("/app/api/profiles/"):
        pid = path.rsplit("/", 1)[1]
        profile = PROFILES.get(pid)
        if profile is None or pid != who:
            return Resp(404, {"error": "not found"})
        if method == "PATCH":
            allowed = {"name", "role", "plan", "credits"} if vuln else {"name"}
            _patch(profile, SEED_PROFILES[pid], _body(body, h), allowed)
        return Resp(200, profile)
    if path == "/app/api/premium/reports":
        if not vuln and PROFILES[who]["plan"] == "free":
            return Resp(402, {"error": "payment required"})
        return Resp(200, [{"id": 1, "title": "Aylık rapor", "visits": 1200}])
    return Resp(404, {"error": "not found"})
