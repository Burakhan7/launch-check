"""Cron işleri bitince harici heartbeat adresine ping (PRE_PHASE3 B1, docs/ops.md → İzleme).

Healthchecks.io gibi bir servis, beklenen sürede ping gelmezse uyarı verir: "7 günlük silme
çalışmıyor" gibi sessiz arızalar böyle fark edilir. Adres boşsa hiçbir şey yapılmaz.

Ping adresi bir sırdır (bilen herkes "çalıştı" diyebilir): adres loglanmaz, sadece sonuç loglanır.
httpx her isteğin URL'sini INFO seviyesinde logladığı için ping httpcore ile atılır (httpcore URL'yi
INFO'da loglamaz). Ping'in başarısız olması işi başarısız saymaz.
"""

import logging

import httpcore

logger = logging.getLogger(__name__)

PING_TIMEOUT_S = 10.0


async def ping(name: str, url: str, pool: httpcore.AsyncConnectionPool | None = None) -> bool:
    if not url:
        return False
    owned = pool is None
    http = pool or httpcore.AsyncConnectionPool()
    timeouts = {
        "connect": PING_TIMEOUT_S,
        "read": PING_TIMEOUT_S,
        "write": PING_TIMEOUT_S,
        "pool": PING_TIMEOUT_S,
    }
    try:
        res = await http.request("GET", url, extensions={"timeout": timeouts})
        ok = res.status < 400
        if not ok:
            logger.warning("heartbeat %s: yanıt %s", name, res.status)
        return ok
    except Exception as exc:  # ping hiçbir koşulda cron işini bozmamalı; sadece türü loglanır
        logger.warning("heartbeat %s: gönderilemedi (%s)", name, type(exc).__name__)
        return False
    finally:
        if owned:
            await http.aclose()
