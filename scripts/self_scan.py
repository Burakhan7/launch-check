"""Kendi sitemizi kendi aracımızla tara (PRE_PHASE3 A6). Sadece standart kütüphane: sunucuda da çalışır.

    python3 scripts/self_scan.py https://sonoyun.space            # hızlı + derin tarama
    python3 scripts/self_scan.py https://sonoyun.space --quick    # sadece hızlı tarama
    python3 scripts/self_scan.py https://sonoyun.space --api https://sonoyun.space

Normal bir kullanıcı gibi API'ye istek atar (rate limit geçerlidir: derin tarama günde 3). Bitince
rapor linklerini ve önem bazında bulgu sayılarını yazar; doğrulanmış critical/high bulgu varsa çıkış
kodu 1'dir. "Yanlış alarm" çıkan Faz 1 bulguları (verification=refuted) sayılmaz.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from typing import Any

POLL_S = 5
PHASE1_TIMEOUT_S = 300
DEEP_TIMEOUT_S = 1500
SEVERITIES = ("critical", "high", "medium", "low", "info")


def call(
    api: str, method: str, path: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{api}{path}",
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "LaunchCheck-self-scan/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise SystemExit(f"{method} {path} → {exc.code}: {detail}") from exc


def wait(api: str, scan_id: str, timeout_s: int) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        report = call(api, "GET", f"/api/scans/{scan_id}?lang=tr")
        if report["status"] in ("done", "failed"):
            return report
        time.sleep(POLL_S)
    raise SystemExit(f"{scan_id} zaman aşımı")


def summary(label: str, report: dict[str, Any], site: str) -> Counter[str]:
    findings = [f for f in report["findings"] if f.get("verification") != "refuted"]
    counts = Counter(f["severity"] for f in findings)
    print(
        f"\n== {label}: skor {report.get('score')} — {site}/tr/report/{report['scan_id']}"
    )
    print("   " + ", ".join(f"{s}: {counts.get(s, 0)}" for s in SEVERITIES))
    for f in findings:
        if f["severity"] in ("critical", "high"):
            print(f"   [{f['severity']}] {f['check_id']} — {f.get('title', '')}")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", help="taranacak site, ör. https://sonoyun.space")
    parser.add_argument("--api", help="API kökü (varsayılan: taranan site)")
    parser.add_argument("--quick", action="store_true", help="sadece hızlı tarama")
    args = parser.parse_args()
    site = args.url.rstrip("/")
    api = (args.api or site).rstrip("/")

    print(f"Hızlı tarama başlıyor: {site}")
    phase1 = wait(
        api,
        call(api, "POST", "/api/scans/web", {"url": site})["scan_id"],
        PHASE1_TIMEOUT_S,
    )
    if phase1["status"] != "done":
        raise SystemExit(f"hızlı tarama başarısız: {phase1.get('error')}")
    counts = summary("Hızlı tarama", phase1, api)

    if not args.quick:
        print("\nDerin tarama başlıyor (birkaç dakika)...")
        started = call(
            api, "POST", f"/api/scans/{phase1['scan_id']}/deep", {"use_reference": True}
        )
        deep = wait(api, started["scan_id"], DEEP_TIMEOUT_S)
        if deep["status"] != "done":
            raise SystemExit(f"derin tarama başarısız: {deep.get('error')}")
        # Derin rapor Faz 1 bulgularını doğrulanmış hâlleriyle içerir: sonuç bunun üzerinden
        counts = summary("Derin tarama", deep, api)

    blocking = counts.get("critical", 0) + counts.get("high", 0)
    print(f"\ncritical/high: {blocking}")
    sys.exit(1 if blocking else 0)


main()
