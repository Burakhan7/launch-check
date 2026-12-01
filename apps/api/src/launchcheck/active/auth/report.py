"""Rapordaki Seviye B bölümü (PHASE3-ASAMA2 §7.2) ve 7 gün ücretsiz tekrar hakkı.

Üç durum, asla "güvenli" gibi okunmaz:
- `ran`: en az bir B testi çalıştı (güvenli/açık sonuçları ayrıca listelenir);
- `user_skipped`: kullanıcı kurulumda "giriş testlerini atla" dedi;
- `not_run`: hiçbir B testi çalışamadı (oturum doğrulanamadı, süresi doldu, iki hesap gerekli…).
Kısmi durum (`ran` ama bazıları oturum yüzünden atlandı) nedenleriyle birlikte gösterilir.

Ücretsiz tekrar: B hiç çalışmadıysa ya da oturum nedeniyle yarım kaldıysa, tarama bittikten sonra
`LC_PHASE3_B_FREE_RETRY_DAYS` gün içinde, tarama başına BİR kez (yalnızca B testleri).
"""

from datetime import datetime, timedelta
from typing import Any

# Oturumla ilgili "atlandı" nedenleri: kullanıcı yeni oturumla düzeltebilir → tekrar hakkı
SESSION_REASONS = frozenset(
    {"b_skipped_by_user", "session_not_verified", "session_expired", "two_sessions_required"}
)
RAN = frozenset({"safe", "vulnerable", "error"})


def b_summary(
    *,
    level: str | None,
    options: dict[str, Any],
    results: dict[str, dict[str, Any]],
    status: str,
    finished_at: datetime | None,
    now: datetime,
    retry_days: int,
) -> dict[str, Any] | None:
    if "B" not in (level or ""):
        return None
    b = {cid: r for cid, r in results.items() if r.get("level") == "B"}
    ran = [r for r in b.values() if r.get("status") in RAN]
    session_skips = sorted(
        {
            str(r.get("reason"))
            for r in b.values()
            if r.get("status") == "skipped" and r.get("reason") in SESSION_REASONS
        }
    )
    if ran:
        state = "ran"
    elif options.get("b_skipped"):
        state = "user_skipped"
    else:
        state = "not_run"
    until = finished_at + timedelta(days=retry_days) if finished_at else None
    eligible = (
        status == "done"
        and (state != "ran" or bool(session_skips))
        and not options.get("b_only")  # tekrar taramasının kendisi yeniden tekrarlanmaz
        and not options.get("b_retry_scan")  # hak bir kez
        and until is not None
        and now < until
    )
    return {
        "state": state,
        "ran": len(ran),
        "vulnerable": sum(r.get("status") == "vulnerable" for r in b.values()),
        "reasons": session_skips,
        "retry": {
            "eligible": eligible,
            "until": until.isoformat() if until else None,
            "scan_id": options.get("b_retry_scan"),
        },
    }
