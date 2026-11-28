"""Garantili temizlik ve yetim raporu (§6.1).

Tarama bitişinde (başarı, hata, iptal — hepsinde; orkestratörün `finally` bloğu) guard'ın telafi
kuyruğu ters sırayla çalıştırılır ve her kaydın gerçekten silindiği ikinci bir istekle DOĞRULANIR.
Silinemeyen ya da silindiği doğrulanamayan kayıtlar kullanıcıya tam tanımlayıcılarıyla bildirilir
("şu test kayıtlarını biz oluşturduk ama silemedik, lütfen elle sil") ve `mutation_log`'da
`cleanup_status=failed` olur. Temizlik istekleri iptal/bütçe/sağlık engeline takılmaz.
"""

import logging
from dataclasses import asdict, dataclass
from typing import Any

from launchcheck.active.mutation.guard import MutationGuard, PendingUndo, WriteRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Orphan:
    sentinel: str
    target_ref: str
    record_id: str | None  # oluşturma yanıtındaki kimlik: kullanıcı kaydı elle bulup silebilsin
    reason: str  # undo_failed | still_present | no_compensation | error

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


async def _send(guard: MutationGuard, request: WriteRequest) -> Any:
    client, permit = guard.permit_holder
    return await client.write(
        permit,
        request.method,
        request.url,
        json=request.json,
        content=request.content,
        headers=request.headers,
        cleanup=True,
    )


async def _undo_one(guard: MutationGuard, item: PendingUndo) -> str | None:
    """Başarıda None, değilse yetim nedeni."""
    comp = item.compensation
    if comp is None:
        return "no_compensation"
    try:
        undo = await _send(guard, comp.undo)
        if undo.status >= 400 and undo.status != 404:
            return "undo_failed"
        check = await _send(guard, comp.check)
        return None if comp.gone(check) else "still_present"
    except Exception as exc:
        logger.warning("telafi başarısız (%s)", type(exc).__name__)
        return "error"


async def run_cleanup(guard: MutationGuard) -> list[Orphan]:
    orphans: list[Orphan] = []
    while guard.pending:
        item = guard.pending.pop()  # ters sıra: son oluşturulan önce silinir
        reason = await _undo_one(guard, item)
        status = "done" if reason is None else "failed"
        try:
            await guard.log.finish(item.log_id, status)
        except Exception as exc:
            logger.error("telafi durumu yazılamadı (%s)", type(exc).__name__)
        if reason is not None:
            record_id = item.compensation.record_id if item.compensation else None
            orphans.append(Orphan(item.sentinel, item.target_ref, record_id, reason))
    return orphans
