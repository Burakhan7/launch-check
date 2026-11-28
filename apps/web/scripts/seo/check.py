"""Sayfa meta verisi kontrolü (PRE_PHASE3 A3) — derlenmiş siteye karşı, gerçek HTML üzerinden.

Her sayfa ve dil için: `<html lang>`, başlık/açıklama (sayfalar arasında tekrar yok), canonical,
hreflang (tr, en, x-default), og:* ve twitter:* etiketleri, paylaşım görselinin 200 + 1200×630 PNG
olması. Ana sayfada adım numaralarının metne yapışmadığı ("21-2 dakika") kontrol edilir.

    BASE=http://host.docker.internal:3177 SITE=https://sonoyun.space \\
      docker run --rm -e BASE -e SITE --add-host host.docker.internal:host-gateway \\
      -v "$PWD/apps/web/scripts/seo:/s" lc-worker-deep python /s/check.py

BASE: istek atılan sunucu. SITE: sayfalarda beklenen mutlak kök (NEXT_PUBLIC_SITE_URL). Görseller
BASE üzerinden indirilir (yol aynı). Çıkış kodu 0: tamam, 1: hata var.
"""

import os
import struct
import sys
from urllib.parse import urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

BASE = os.environ.get("BASE", "http://localhost:3000").rstrip("/")
SITE = os.environ.get("SITE", BASE).rstrip("/")
PAGES = {
    "home": {"tr": "/tr", "en": "/en"},
    "privacy": {"tr": "/tr/privacy", "en": "/en/privacy"},
    "bot": {"tr": "/tr/bot", "en": "/en/bot"},
    "terms": {"tr": "/tr/terms", "en": "/en/terms"},
    "sample": {"tr": "/tr/ornek-rapor", "en": "/en/sample-report"},
}
OPTIONAL = {"sample"}  # örnek rapor verisi yoksa 404 beklenir
STEP_TEXT = {"tr": "Adım 2: 1-2 dakika", "en": "Step 2:"}

errors: list[str] = []


def fail(page: str, message: str) -> None:
    errors.append(f"{page}: {message}")


def attr(tree: HTMLParser, selector: str, name: str = "content") -> str | None:
    node = tree.css_first(selector)
    return node.attributes.get(name) if node else None


def png_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24])


def main() -> int:
    seen_titles: dict[str, set[str]] = {"tr": set(), "en": set()}
    seen_desc: dict[str, set[str]] = {"tr": set(), "en": set()}
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for page, paths in PAGES.items():
            for lang, path in paths.items():
                label = f"{lang}{path}"
                res = client.get(BASE + path)
                if res.status_code == 404 and page in OPTIONAL:
                    print(f"atlandı (veri yok): {label}")
                    continue
                if res.status_code != 200:
                    fail(label, f"durum {res.status_code}")
                    continue
                tree = HTMLParser(res.text)
                html_lang = attr(tree, "html", "lang")
                if html_lang != lang:
                    fail(label, f"<html lang> {html_lang!r}, beklenen {lang!r}")
                title = tree.css_first("title")
                title_text = title.text().strip() if title else ""
                desc = attr(tree, 'meta[name="description"]') or ""
                if not title_text or not desc:
                    fail(label, "başlık veya açıklama boş")
                if title_text in seen_titles[lang]:
                    fail(label, f"başlık tekrar ediyor: {title_text}")
                if desc in seen_desc[lang]:
                    fail(label, "açıklama başka bir sayfayla aynı")
                seen_titles[lang].add(title_text)
                seen_desc[lang].add(desc)

                canonical = attr(tree, 'link[rel="canonical"]', "href")
                if canonical != SITE + path:
                    fail(label, f"canonical {canonical!r}, beklenen {SITE + path!r}")
                for hl, expected in (
                    ("tr", paths["tr"]),
                    ("en", paths["en"]),
                    ("x-default", paths["tr"]),
                ):
                    href = attr(tree, f'link[rel="alternate"][hreflang="{hl}"]', "href")
                    if href != SITE + expected:
                        fail(
                            label,
                            f"hreflang {hl} {href!r}, beklenen {SITE + expected!r}",
                        )

                for prop in ("og:title", "og:description", "og:url", "og:image"):
                    if not attr(tree, f'meta[property="{prop}"]'):
                        fail(label, f"{prop} yok")
                if attr(tree, 'meta[name="twitter:card"]') != "summary_large_image":
                    fail(label, "twitter:card summary_large_image değil")
                image = attr(tree, 'meta[property="og:image"]') or ""
                if attr(tree, 'meta[name="twitter:image"]') != image:
                    fail(label, "twitter:image og:image ile aynı değil")
                if not image.startswith(SITE + "/og/"):
                    fail(
                        label,
                        f"og:image mutlak değil veya beklenen yerde değil: {image!r}",
                    )
                else:
                    img = client.get(BASE + urlsplit(image).path)
                    size = png_size(img.content) if img.status_code == 200 else None
                    if size != (1200, 630):
                        fail(
                            label,
                            f"og:image {img.status_code} {size}, beklenen 200 1200×630 PNG",
                        )

                if page == "home":
                    steps = [
                        " ".join(li.text(separator=" ").split())
                        for li in tree.css("ol li")
                    ]
                    if not any(STEP_TEXT[lang] in s for s in steps):
                        fail(label, f"adım metni {STEP_TEXT[lang]!r} yok: {steps}")
                    if any(s[:1].isdigit() for s in steps):
                        fail(label, f"adım numarası metne yapışık: {steps}")
                print(f"kontrol edildi: {label}")
    for e in errors:
        print("HATA:", e)
    print(f"{len(errors)} hata")
    return 1 if errors else 0


sys.exit(main())
