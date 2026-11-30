"""Denetim logu (§7): her aktif istek ve sahiplik DNS sorgusu `active_audit`'e yazılır.

Sadece maskeli URL şablonu saklanır: yol içindeki kimlik benzeri parçalar `{id}`, sorgu değerlerinin
hepsi `{v}` olur (token, e-posta, kişisel veri taşıyabilirler). Kullanıcı bilgisi ve fragment
atılır. Yazılamayan denetim kaydı taramayı durdurur (kayıtsız aktif istek olmaz: fail-closed).
"""

import logging
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from launchcheck.active.errors import ActiveError
from launchcheck.active.pgsafe import pg_text
from launchcheck.db.models import ActiveAudit

logger = logging.getLogger(__name__)

ID_TOKEN = "{id}"  # noqa: S105 (sır değil)
VALUE_TOKEN = "{v}"  # noqa: S105 (sır değil)
MAX_TEMPLATE_CHARS = 512
DNS_METHOD = "DNS"
_UUID = re.compile(r"^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$", re.I)
_HEX = re.compile(r"^[0-9a-f]{12,}$", re.I)
_TOKENISH = re.compile(r"^[A-Za-z0-9_\-.=+~]{20,}$")
_HAS_DIGIT = re.compile(r"\d")


def _is_id(segment: str) -> bool:
    if not segment:
        return False
    if segment.isdigit() or "@" in segment or _UUID.match(segment) or _HEX.match(segment):
        return True
    return bool(_TOKENISH.match(segment) and _HAS_DIGIT.search(segment))


def url_template(url: str) -> str:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return "{invalid}"
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    path = "/".join(ID_TOKEN if _is_id(s) else s for s in parts.path.split("/"))
    query = "&".join(f"{k}={VALUE_TOKEN}" for k, _ in parse_qsl(parts.query, True))
    template = f"{parts.scheme}://{netloc}{path or '/'}" + (f"?{query}" if query else "")
    return pg_text(template)[:MAX_TEMPLATE_CHARS]


class AuditWriteError(ActiveError):
    pass


@dataclass(frozen=True)
class AuditEntry:
    method: str
    url_template: str
    status: int
    duration_ms: int
    bytes: int


class AuditSink(Protocol):
    async def write(self, entry: AuditEntry) -> None: ...


class MemoryAuditSink:
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    async def write(self, entry: AuditEntry) -> None:
        self.entries.append(entry)


class DbAuditSink:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], scan_id: uuid.UUID) -> None:
        self._sessionmaker = sessionmaker
        self._scan_id = scan_id

    async def write(self, entry: AuditEntry) -> None:
        async with self._sessionmaker() as session:
            session.add(ActiveAudit(scan_id=self._scan_id, **entry.__dict__))
            await session.commit()


class AuditLog:
    def __init__(self, sink: AuditSink) -> None:
        self._sink = sink
        self.counts: Counter[str] = Counter()

    async def _write(self, entry: AuditEntry) -> None:
        try:
            await self._sink.write(entry)
        except Exception as exc:
            logger.error("denetim kaydı yazılamadı (%s)", type(exc).__name__)
            raise AuditWriteError("audit") from exc
        self.counts[entry.method] += 1

    async def http(
        self, method: str, url: str, status: int | None, duration_ms: int, size: int
    ) -> None:
        await self._write(AuditEntry(method, url_template(url), status or 0, duration_ms, size))

    async def dns(self, name: str, status: int, duration_ms: int) -> None:
        await self._write(AuditEntry(DNS_METHOD, f"{name} TXT", status, duration_ms, 0))

    def summary(self) -> dict[str, Any]:
        return {"total": sum(self.counts.values()), "by_method": dict(sorted(self.counts.items()))}
