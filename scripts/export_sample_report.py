"""Örnek rapor verisini canlı bir derin taramadan üretir (PRE_PHASE3 A2). Sadece standart kütüphane.

    python3 scripts/export_sample_report.py --base https://sonoyun.space --deep <derin tarama id>

- Derin taramanın ve bağlı olduğu hızlı taramanın TR ve EN raporlarını indirir.
- Raporun gösterdiği ekran görüntülerini `apps/web/public/sample-report/<id>.webp` olarak indirir.
- Kıyastaki örnek/rakip sitelerin ekran görüntüleri ALINMAZ: örnek rapor kalıcı ve herkese açık bir
  sayfadır, gerçek sitelerin görüntülerini orada süresiz yayınlamayız (raporlar 7 gün tutulur).
- Sonuç: `apps/web/content/sample-report/data.json` (web imajına derlemede girer).

Hedef sadece kendi demo sitemiz olmalıdır (deploy/demo-site); gerçek kişi/şirket sitesi kullanılmaz.
"""

import argparse
import json
import re
import shutil
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "apps" / "web" / "content" / "sample-report" / "data.json"
ASSETS = ROOT / "apps" / "web" / "public" / "sample-report"
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
USER_AGENT = "LaunchCheck-sample-export/1.0"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


def report(base: str, scan_id: str, lang: str) -> dict[str, Any]:
    data = json.loads(get(f"{base}/api/scans/{scan_id}?lang={lang}"))
    if data.get("status") != "done":
        raise SystemExit(f"{scan_id} tamamlanmamış: {data.get('status')}")
    return data


def strip_example_screenshots(deep: dict[str, Any]) -> None:
    benchmark = (deep.get("meta") or {}).get("benchmark") or {}
    for example in benchmark.get("examples") or []:
        example["assets"] = {}


def asset_ids(deep: dict[str, Any]) -> set[str]:
    """Raporun kendi ekran görüntüleri: bölüm listesi + meta'daki *asset_id / *_assets alanları."""
    ids = {
        a["id"] for a in (deep.get("sections") or {}).get("assets") or [] if a.get("id")
    }

    def walk(node: Any, key: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif (
            isinstance(node, str)
            and UUID.match(node)
            and ("asset" in key or key in {"mobile", "desktop"})
        ):
            ids.add(node)

    walk(deep.get("meta") or {})
    return ids


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="ör. https://sonoyun.space")
    parser.add_argument("--deep", required=True, help="derin taramanın (Faz 2) kimliği")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    out: dict[str, Any] = {}
    for lang in ("tr", "en"):
        deep = report(base, args.deep, lang)
        if deep.get("phase") != 2 or not deep.get("parent_scan_id"):
            raise SystemExit("--deep bir derin tarama kimliği olmalı")
        strip_example_screenshots(deep)
        out[lang] = {"phase1": report(base, deep["parent_scan_id"], lang), "deep": deep}

    deep_tr = out["tr"]["deep"]
    if ASSETS.exists():
        shutil.rmtree(ASSETS)
    ASSETS.mkdir(parents=True)
    (ASSETS / ".gitkeep").write_text("")
    saved = 0
    for asset_id in sorted(asset_ids(deep_tr)):
        try:
            body = get(f"{base}/api/scans/{args.deep}/assets/{asset_id}")
        except OSError:
            continue  # rapora ait olmayan veya silinmiş görüntü
        (ASSETS / f"{asset_id}.webp").write_bytes(body)
        saved += 1

    data = {
        "generated_at": deep_tr.get("finished_at") or deep_tr.get("created_at"),
        "site": deep_tr["target_label"],
        "tr": out["tr"],
        "en": out["en"],
    }
    DATA.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    counts = {lang: len(out[lang]["deep"]["findings"]) for lang in ("tr", "en")}
    print(f"site: {data['site']}, bulgu (derin): {counts}, ekran görüntüsü: {saved}")
    print(f"yazıldı: {DATA.relative_to(ROOT)} ve {ASSETS.relative_to(ROOT)}/")


main()
