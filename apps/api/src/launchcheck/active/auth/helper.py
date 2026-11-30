"""Yardımcı kod: bookmarklet (PHASE3-ASAMA2 §2 seçenek 2; konsol snippet'i yok, decisions B2.2).

Kullanıcı kendi uygulamasında giriş yapmış sekmede yer imine tıklar. Kod:
1. localStorage, sessionStorage ve Firebase'in IndexedDB deposunda JS'in okuyabildiği oturum token
   ADAYLARINI arar (JWT biçimli değerler; JSON içinde access_token/accessToken/idToken/token/jwt).
   Depolanan verinin tamamını DEĞİL, yalnızca aday değerleri alır (en fazla 8).
2. JS'in okuyabildiği çerezleri (`document.cookie`) alır. httpOnly çerezler JS'e görünmez: o
   durumda aday çıkmaz ve kullanıcı token yapıştırma ya da e-posta + parolaya yönlendirilir.
3. Bizim yardımcı sayfamızı YENİ SEKMEDE açar; adaylar URL'nin `#` kısmındadır. `#` sunucuya hiç
   gönderilmez ve sayfa onu hemen adres çubuğundan/geçmişten siler. `fetch` yerine sayfa açmanın
   nedeni: hedef sitenin CSP `connect-src` kuralı başka origin'e isteği engelleyebilir; gezinme
   engellenmez.

Yardımcı sayfa adayları bizim API'mize (aynı origin) gönderir; sunucu her adayı doğrulama adresine
karşı dener, ilk geçerliyi kasaya koyar. Hiçbir aday loglanmaz/saklanmaz.
"""

import json
from importlib import resources
from urllib.parse import quote

MAX_HELPER_TOKENS = 8
MAX_HELPER_TOKEN_CHARS = 8192
MAX_HELPER_COOKIE_CHARS = 8192

# Kaynak ayrı dosyada (web testi de onu çalıştırır); yorum satırları bookmarklet'e girmez
_SOURCE = "\n".join(
    line
    for line in resources.files(__package__)
    .joinpath("bookmarklet.js")
    .read_text("utf-8")
    .splitlines()
    if not line.startswith("//")
)


def helper_page_url(base: str, lang: str, setup_id: str, account: str) -> str:
    return f"{base.rstrip('/')}/{lang}/phase3/helper?s={quote(setup_id)}&a={quote(account)}"


def bookmarklet(page_url: str) -> str:
    """`javascript:` bağlantısı. URL JSON ile kaçışlanır (tırnak/ters bölü kodu bozamaz)."""
    source = _SOURCE.replace('"__HELPER_URL__', json.dumps(page_url)[:-1])
    return "javascript:" + quote(source, safe="()=>{};,.:/\"'[]!&|+-*<>?_ ")
