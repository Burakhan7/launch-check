"""Kullanıcı kimliği yolda olan doğrulama adresleri (ör. `/wardrobe/items/{uid}`).

Birçok API kullanıcının kaydını `/users/{userId}` gibi yolda kimlikle verir; iki test hesabının da
açabildiği ortak bir adres yoktur. Kullanıcı adrese yer tutucu yazar; her hesabın adresi kendi
oturumundaki JWT'nin kullanıcı kimliğiyle (imza doğrulanmaz, yalnızca okunur) doldurulur. Kimlik
okunamıyorsa adres kurulamaz: tahmin edilmez.
"""

import base64
import contextlib
import json
import re
from urllib.parse import quote

from launchcheck.active.auth.vault import AuthSession

USER_ID_CLAIMS = ("sub", "user_id", "uid", "id")
# Swagger/OpenAPI'deki yaygın adlar da kabul edilir: {uid}, {userId}, {user_id}, {userID}
USER_PLACEHOLDER = re.compile(r"\{(?:uid|userId|user_id|userID)\}")


def has_user_placeholder(url: str | None) -> bool:
    return bool(url) and bool(USER_PLACEHOLDER.search(url or ""))


def session_user_id(session: AuthSession) -> str | None:
    """Oturumdaki JWT'nin kullanıcı kimliği (imza doğrulanmaz; yalnızca okunur)."""
    for value in session.secret_values():
        token = value.removeprefix("Bearer ").strip()
        parts = token.split(".")
        if len(parts) != 3:
            continue
        with contextlib.suppress(ValueError, json.JSONDecodeError):
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
            if isinstance(payload, dict):
                for claim in USER_ID_CLAIMS:
                    if isinstance(payload.get(claim), str | int) and str(payload[claim]):
                        return str(payload[claim])
    return None


def fill_user(url: str, user_id: str) -> str:
    """Yer tutucuları kullanıcı kimliğiyle doldurur (kimlik yol parçası olarak kodlanır)."""
    return USER_PLACEHOLDER.sub(quote(user_id, safe=""), url)


def url_for_session(url: str, session: AuthSession) -> str | None:
    """Bu oturumun doğrulama adresi. Yer tutucu yoksa adresin kendisi; kimlik okunamazsa None."""
    if not has_user_placeholder(url):
        return url
    user_id = session_user_id(session)
    return fill_user(url, user_id) if user_id else None
