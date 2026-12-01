"""Paylaşım görselleri (og:image / twitter:image, 1200×630) — PRE_PHASE3 A3.

Sayfa başlıkları `messages/{tr,en}.json`'dan okunur; şablon tek bir HTML'dir. Çıktı:
`public/og/<sayfa>-<dil>.png` (lib/seo.ts → PAGES). Metin değişince yeniden üret:

    docker run --rm -v "$PWD/apps/web:/web" lc-worker-deep python /web/scripts/og/generate.py

(Playwright + Chromium worker-deep imajında var; dış ağa çıkmaz, yazı tipi sistem yazı tipidir.)
"""

import asyncio
import html
import json
from pathlib import Path

from playwright.async_api import async_playwright

WEB = Path(__file__).resolve().parents[2]
OUT = WEB / "public" / "og"

# Sayfa → (başlık anahtarı, alt yazı anahtarı) messages içinde
PAGES = {
    "home": ("Home.title", "Home.badge"),
    "privacy": ("Privacy.title", "Meta.privacyDescription"),
    "bot": ("Bot.title", "Meta.botDescription"),
    "terms": ("Terms.title", "Meta.termsDescription"),
    "contact": ("Contact.title", "Meta.contactDescription"),
    "cookies": ("Cookies.title", "Meta.cookiesDescription"),
    "sample": ("Sample.title", "Sample.badge"),
}

TEMPLATE = """<!doctype html><html><head><meta charset="utf-8"><style>
* {{ margin: 0; box-sizing: border-box; }}
body {{ width: 1200px; height: 630px; font-family: "DejaVu Sans", "Liberation Sans", sans-serif;
  background: radial-gradient(circle at 85% 15%, #ede4ff 0, #ffffff 55%); color: #1e1433;
  display: flex; flex-direction: column; justify-content: space-between; padding: 72px 80px; }}
.brand {{ display: flex; align-items: center; gap: 20px; font-size: 34px; font-weight: 700; }}
.mark {{ width: 64px; height: 64px; border-radius: 18px;
  background: linear-gradient(135deg, #8b5cf6, #6d28d9); display: flex; align-items: center;
  justify-content: center; }}
h1 {{ font-size: {size}px; line-height: 1.12; font-weight: 800; letter-spacing: -1px;
  max-width: 1000px; }}
p {{ font-size: 28px; line-height: 1.4; color: #5b4b7a; max-width: 980px; }}
.domain {{ font-size: 26px; color: #7c3aed; font-weight: 700; }}
</style></head><body>
<div class="brand"><div class="mark"><svg width="40" height="40" viewBox="0 0 32 32">
<path d="M9.5 16.5l4.2 4.2L22.8 11" fill="none" stroke="#fff" stroke-width="3.2"
stroke-linecap="round" stroke-linejoin="round"/></svg></div>Launch Check</div>
<div><h1>{title}</h1><p style="margin-top:24px">{subtitle}</p></div>
<div class="domain">{domain}</div>
</body></html>"""


def lookup(messages: dict, key: str) -> str:
    value: object = messages
    for part in key.split("."):
        value = value[part]  # type: ignore[index]
    return str(value)


def shorten(text: str, limit: int = 150) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1200, "height": 630})
        for lang in ("tr", "en"):
            messages = json.loads(
                (WEB / "messages" / f"{lang}.json").read_text(encoding="utf-8")
            )
            for name, (title_key, sub_key) in PAGES.items():
                title = lookup(messages, title_key)
                doc = TEMPLATE.format(
                    title=html.escape(title),
                    subtitle=html.escape(shorten(lookup(messages, sub_key))),
                    domain="sonoyun.space",
                    size=72 if len(title) < 40 else 60,
                )
                await page.set_content(doc)
                await page.screenshot(path=str(OUT / f"{name}-{lang}.png"))
                print(f"{name}-{lang}.png")
        await browser.close()


asyncio.run(main())
