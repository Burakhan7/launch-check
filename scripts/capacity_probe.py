"""Canlı sunucuda kapasite ölçümü (PRE_PHASE3 B3). Sunucuda, repo kökünde, root olarak:

    python3 scripts/capacity_probe.py https://nextjs.org --api https://sonoyun.space

Bir hızlı + derin tarama başlatır; bitene kadar 5 sn'de bir tüm launch-check container'larının
CPU ve belleğini (`docker stats`), sunucunun swap kullanımını (/proc/meminfo) ve çekirdeğin OOM
sayacını (/proc/vmstat) `capacity-<tarih>.csv`'ye yazar. Sonunda özet: toplam süre, container başına
tepe bellek/CPU, tepe swap, OOM olup olmadığı, başarısız/kısmi modüller, render kapsamı.
Sadece standart kütüphane (sunucuda ek kurulum gerekmez). Derin tarama günde 3 sınırına tabidir.
"""

import argparse
import csv
import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT = "launch-check"
POLL_S = 5
UNITS = {
    "b": 1,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
}


def call(
    api: str, method: str, path: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    req = urllib.request.Request(
        f"{api}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "LaunchCheck-capacity/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{method} {path} → {exc.code}: {exc.read()[:300]!r}") from exc


def wait(api: str, scan_id: str, timeout_s: int) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        report = call(api, "GET", f"/api/scans/{scan_id}?lang=tr")
        if report["status"] in ("done", "failed"):
            return report
        time.sleep(POLL_S)
    raise SystemExit(f"{scan_id} zaman aşımı")


def mem_bytes(text: str) -> int:
    value = text.split("/")[0].strip()
    number = "".join(c for c in value if c.isdigit() or c == ".")
    unit = value[len(number) :].strip().lower()
    return int(float(number or 0) * UNITS.get(unit, 1))


def read_kv(path: str, key: str) -> int:
    try:
        for line in Path(path).read_text().splitlines():
            parts = line.replace(":", " ").split()
            if parts and parts[0] == key:
                return int(parts[1])
    except OSError:
        pass
    return 0


def swap_used() -> int:
    return (
        read_kv("/proc/meminfo", "SwapTotal") - read_kv("/proc/meminfo", "SwapFree")
    ) * 1024


class Sampler(threading.Thread):
    def __init__(self, out: Path) -> None:
        super().__init__(daemon=True)
        self.out = out
        self.stop = threading.Event()
        self.peak_mem: dict[str, int] = {}
        self.peak_cpu: dict[str, float] = {}
        self.peak_swap = 0
        self.oom_start = read_kv("/proc/vmstat", "oom_kill")
        self.oom_end = self.oom_start

    def run(self) -> None:
        with self.out.open("w", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "zaman",
                    "container",
                    "cpu_yuzde",
                    "bellek_bayt",
                    "swap_bayt",
                    "oom_kill",
                ]
            )
            while not self.stop.is_set():
                stats = subprocess.run(
                    [
                        "docker",
                        "stats",
                        "--no-stream",
                        "--format",
                        "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                ).stdout
                swap = swap_used()
                self.oom_end = read_kv("/proc/vmstat", "oom_kill")
                self.peak_swap = max(self.peak_swap, swap)
                now = datetime.now(UTC).isoformat(timespec="seconds")
                for line in stats.splitlines():
                    name, cpu, mem = (line.split("|") + ["", "", ""])[:3]
                    if not name.startswith(PROJECT):
                        continue
                    cpu_v = float(cpu.rstrip("%") or 0)
                    mem_v = mem_bytes(mem)
                    self.peak_cpu[name] = max(self.peak_cpu.get(name, 0.0), cpu_v)
                    self.peak_mem[name] = max(self.peak_mem.get(name, 0), mem_v)
                    writer.writerow([now, name, cpu_v, mem_v, swap, self.oom_end])
                fh.flush()
                self.stop.wait(POLL_S)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", help="taranacak site")
    parser.add_argument(
        "--api", required=True, help="kendi API'miz, ör. https://sonoyun.space"
    )
    args = parser.parse_args()
    api = args.api.rstrip("/")
    out = Path(f"capacity-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv")

    sampler = Sampler(out)
    sampler.start()
    started = time.monotonic()
    phase1 = wait(
        api, call(api, "POST", "/api/scans/web", {"url": args.url})["scan_id"], 300
    )
    if phase1["status"] != "done":
        raise SystemExit(f"hızlı tarama başarısız: {phase1.get('error')}")
    deep_id = call(
        api, "POST", f"/api/scans/{phase1['scan_id']}/deep", {"use_reference": True}
    )["scan_id"]
    deep = wait(api, deep_id, 1500)
    wall = time.monotonic() - started
    sampler.stop.set()
    sampler.join()

    meta = deep.get("meta") or {}
    info = meta.get("deep") or {}
    gib = 1024**3
    print(f"\nSite: {args.url} — durum: {deep['status']}")
    print(
        f"Süre: derin tarama {info.get('duration_s')} sn, toplam (hızlı + kuyruk + derin) {wall:.0f} sn"
    )
    print(
        f"Başarısız modüller: {info.get('failed_modules') or '-'}; kısmi: {info.get('partial_modules') or '-'}"
    )
    print(f"Render kapsamı: {meta.get('render') or '-'}")
    print(
        f"Tepe swap: {sampler.peak_swap / gib:.2f} GiB; OOM: {sampler.oom_end - sampler.oom_start}"
    )
    for name in sorted(sampler.peak_mem):
        print(
            f"  {name:32} bellek tepe {sampler.peak_mem[name] / gib:5.2f} GiB, CPU tepe %{sampler.peak_cpu[name]:.0f}"
        )
    print(f"Ayrıntı: {out}")


if __name__ == "__main__":
    main()
