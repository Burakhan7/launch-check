"""Araştırma taraması komutu. Worker konteynerinde çalışır, sonucu stdout'a JSON yazar.

    docker compose exec -T worker python -m launchcheck.research https://a.com https://b.com
    docker compose exec -T worker python -m launchcheck.research --file - < sites.txt
    docker compose exec -T worker-deep python -m launchcheck.research --deep https://a.com

`--deep` tarayıcılı Faz 2 modüllerini de çalıştırır; Chromium sadece worker-deep imajında var.

Varsayılan olarak gecede en fazla 3 site (--limit). Saklama ve 15 gün sonra silme işini
scripts/research_nightly.sh yapar; bu komut diske bir şey yazmaz.
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime

from launchcheck.research.runner import research_scan

DEFAULT_LIMIT = 3


def read_sites(args: argparse.Namespace) -> list[str]:
    sites = list(args.urls)
    if args.file:
        path = args.file
        stream = sys.stdin if path == "-" else open(path, encoding="utf-8")  # noqa: SIM115
        with stream:
            sites += [line.strip() for line in stream]
    # Boş satır ve # yorumları atlanır, sıra korunarak tekrarlar elenir
    seen: list[str] = []
    for site in sites:
        if site and not site.startswith("#") and site not in seen:
            seen.append(site)
    return seen[: args.limit]


async def run(sites: list[str], deep: bool = False) -> dict[str, object]:
    results = []
    for site in sites:  # sırayla: aynı anda tek site, sunucu ve hedef yorulmasın
        results.append((await research_scan(site, deep=deep)).as_dict())
    return {"generated_at": datetime.now(UTC).isoformat(), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="*", help="taranacak siteler")
    parser.add_argument("--file", help="her satırda bir site; '-' stdin")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="en fazla kaç site")
    parser.add_argument("--deep", action="store_true", help="tarayıcılı Faz 2 modülleri de")
    args = parser.parse_args()
    sites = read_sites(args)
    if not sites:
        raise SystemExit("site yok")
    json.dump(asyncio.run(run(sites, deep=args.deep)), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
