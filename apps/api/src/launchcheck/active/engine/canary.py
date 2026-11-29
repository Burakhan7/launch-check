"""SSRF kanaryası deposu (docs/PHASE3-ASAMA1.md §7). Hem kanarya dinleyicisi (`launchcheck.canary`)
hem SSRF testi kullanır; ortak nokta Redis'tir.

- Her deneme benzersiz bir ad alır: `<scan_id>-<nonce>.<LC_PHASE3_CANARY_DOMAIN>`. Ad tahmin
  edilemez; o ada düşen HER istek hedef sunucudan gelmiştir (SSRF kanıtı).
- Dinleyici yalnızca bu biçime uyan adların isabetini kaydeder (kaynak IP, metot, kısaltılmış yol,
  zaman); başka hiçbir şey saklanmaz. Kayıtlar `TTL_S` (7 gün) sonra Redis'ten düşer.
- Biz kanarya adresine hiçbir zaman istek atmayız; o ad yalnızca hedefe parametre olarak verilir.
"""

import json
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

KEY_PREFIX = "lc:p3:canary:hit:"
RATE_KEY_PREFIX = "lc:p3:canary:rate:"
TTL_S = 7 * 86400
MAX_HITS_PER_LABEL = 20
MAX_PATH_CHARS = 120
NONCE_BYTES = 6
LABEL_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}-[0-9a-f]{12}$"
)


class CanaryRedis(Protocol):
    async def get(self, key: str) -> Any: ...
    async def set(self, key: str, value: str, ex: int | None = None) -> Any: ...


@dataclass(frozen=True)
class Canary:
    label: str
    host: str

    @property
    def url(self) -> str:
        return f"http://{self.host}/"


class CanaryStore:
    def __init__(self, redis: CanaryRedis, domain: str) -> None:
        self._redis = redis
        self.domain = domain.strip(".").lower()

    def new(self, scan_id: str) -> Canary:
        label = f"{scan_id}-{secrets.token_hex(NONCE_BYTES)}"
        return Canary(label, f"{label}.{self.domain}")

    def label_of(self, host: str) -> str | None:
        """`<etiket>.<alan>[:port]` → etiket; biçime uymayan ya da başka alan adı → None."""
        host = host.split(":", 1)[0].strip(".").lower()
        suffix = "." + self.domain
        if not host.endswith(suffix):
            return None
        label = host[: -len(suffix)]
        return label if LABEL_RE.match(label) else None

    async def record(self, host: str, ip: str, method: str, path: str) -> bool:
        label = self.label_of(host)
        if label is None:
            return False
        key = KEY_PREFIX + label
        hits = await self.hits(label)
        if len(hits) >= MAX_HITS_PER_LABEL:
            return True
        hits.append(
            {"ip": ip, "method": method[:10], "path": path[:MAX_PATH_CHARS], "at": int(time.time())}
        )
        await self._redis.set(key, json.dumps(hits), ex=TTL_S)
        return True

    async def hits(self, label: str) -> list[dict[str, Any]]:
        raw = await self._redis.get(KEY_PREFIX + label)
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except ValueError:
            return []
        return data if isinstance(data, list) else []
