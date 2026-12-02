"""Faz 3 sunucu ölçümü (A1.10 §5): Faz 3 herkese açılmadan, sunucuda kapasite + SSRF kanaryası.

Sunucuda, repo kökünde, root olarak. Önce .env'de (LC_PHASE3_ENABLED=false KALIR):
    LC_PHASE3_CONSENT_IP_SALT=<rastgele>   LC_PHASE3_CANARY_DOMAIN=oob.sonoyun.space

    python3 scripts/phase3_probe.py up                         # api-p3 + worker-active + canary
    python3 scripts/phase3_probe.py start https://vuln.sonoyun.space   # DNS TXT değerini yazar
    (TXT kaydını ekle)
    python3 scripts/phase3_probe.py scan                       # doğrula + tara + ölç
    python3 scripts/phase3_probe.py down                       # Faz 3 servislerini kapat

`scan`: sahiplik doğrulanır, jenerik paket taranır (backend kanıtı verilmez: Supabase/Firebase
testleri "atlandı" olur; bu ölçüm için yeterli). Tarama boyunca `docker stats` örneklenir
(capacity_probe.Sampler). Sonunda: süre, istek sayısı, test durumları, SSRF sonucu, tepe bellek/CPU,
swap ve OOM. Yalnızca standart kütüphane.
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capacity_probe import Sampler  # noqa: E402

API = "http://127.0.0.1:18000/api/phase3"
STATE = Path(".phase3-probe.json")  # verification_id; .gitignore'da
COMPOSE = [
    "docker",
    "compose",
    "-f",
    "docker-compose.yml",
    "-f",
    "docker-compose.small.yml",
    "-f",
    "deploy/phase3-probe.yml",
    "--profile",
    "phase3",
    "--profile",
    "phase3probe",
    "--profile",
    "vulnlab",
]
SERVICES = ["api-p3", "worker-active", "canary"]
POLL_S = 5


def call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            data: dict[str, Any] = json.loads(res.read())
            return data
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{method} {path} → {exc.code}: {exc.read()[:300]!r}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"api-p3'e ulaşılamadı ({exc.reason}); önce: phase3_probe.py up") from exc


def up() -> None:
    subprocess.run([*COMPOSE, "up", "-d", "--build", *SERVICES], check=True)
    subprocess.run([*COMPOSE, "up", "-d", "vuln-site"], check=False)  # yeni .env (kanarya) ile
    for _ in range(30):
        try:
            with urllib.request.urlopen("http://127.0.0.1:18000/api/health", timeout=5) as res:
                print("api-p3 hazır:", res.read().decode()[:200])
                return
        except (urllib.error.URLError, OSError):
            time.sleep(2)
    raise SystemExit("api-p3 açılmadı: docker compose logs api-p3")


def down() -> None:
    # Durdur VE sil: durmuş ama silinmemiş container'ı healthwatch "çalışmıyor" diye uyarır
    subprocess.run([*COMPOSE, "rm", "-sf", *SERVICES], check=True)
    print("Faz 3 servisleri kapatıldı. Herkese açık /api/phase3 zaten kapalıydı (404).")


def start(origin: str) -> None:
    started = call("POST", "/verify/start", {"origin": origin})
    STATE.write_text(json.dumps({"verification_id": started["verification_id"]}))
    record = started["dns_record"]
    print("Cloudflare'e TXT kaydı ekle (eskileri silmene gerek yok):")
    print(f"  Name: {record['host'].split('.')[0]}   Type: TXT")
    print(f"  Content: {record['value']}")
    print("Sonra: python3 scripts/phase3_probe.py scan")


def scan() -> None:
    vid = json.loads(STATE.read_text())["verification_id"]
    check = call("POST", "/verify/check", {"verification_id": vid})
    if check["status"] != "verified":
        raise SystemExit(f"sahiplik doğrulanmadı: {check} (DNS yayılımı birkaç dakika sürebilir)")
    version = call("GET", "/consent?lang=tr")["version"]
    out = Path(f"phase3-capacity-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv")
    sampler = Sampler(out)
    sampler.start()
    began = time.monotonic()
    sid = call(
        "POST",
        "/scans",
        {
            "verification_id": vid,
            "consent": True,
            "consent_text_version": version,
            "level": "A",
            "write_baas": True,
            "write_api": True,
        },
    )["scan_id"]
    print("tarama:", sid)
    while True:
        report = call("GET", f"/scans/{sid}?lang=tr")
        if report["status"] in ("done", "failed"):
            break
        time.sleep(POLL_S)
    wall = time.monotonic() - began
    sampler.stop.set()
    sampler.join()
    summarize(report, wall, sampler, out)


def summarize(report: dict[str, Any], wall: float, sampler: Sampler, out: Path) -> None:
    mib = 1024**2
    checks = report.get("checks") or {}
    ssrf = (report.get("results") or {}).get("active.generic.ssrf") or {}
    print(f"\nDurum: {report['status']}  durdurma: {report.get('abort_reason') or '-'}")
    print(f"Süre: {wall:.0f} sn   istek: {(report.get('audit_summary') or {}).get('total')}")
    print(f"Özet: {report.get('summary')}")
    print(f"Test kayıtları: {report.get('mutations')}  yetim: {report.get('orphans')}")
    for status in ("vulnerable", "error", "skipped", "not_applicable"):
        print(f"  {status}: {len(checks.get(status) or [])} {checks.get(status) or ''}")
    print(f"SSRF: {ssrf.get('status')} {ssrf.get('reason_text') or ''}")
    print(
        f"Tepe swap: {sampler.peak_swap / mib:.0f} MiB; OOM: {sampler.oom_end - sampler.oom_start}"
    )
    for name in sorted(sampler.peak_mem):
        print(
            f"  {name:34} bellek tepe {sampler.peak_mem[name] / mib:6.0f} MiB, "
            f"CPU tepe %{sampler.peak_cpu[name]:.0f}"
        )
    print(f"Ayrıntı: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("up")
    sub.add_parser("down")
    sub.add_parser("scan")
    start_p = sub.add_parser("start")
    start_p.add_argument("origin")
    args = parser.parse_args()
    if args.cmd == "start":
        start(args.origin)
    else:
        {"up": up, "down": down, "scan": scan}[args.cmd]()


if __name__ == "__main__":
    main()
