"""Aydınlatma metnindeki saklama süreleri (apps/web/content/legal.json → retention) koddaki gerçek
sabitlerle aynı olmalı (PHASE3-UYUM §10). Biri değişip diğeri unutulursa bu test düşer."""

import json
import re
from pathlib import Path

from launchcheck.active.auth.login import LOGIN_SECRET_TTL_S
from launchcheck.config import Settings

LEGAL = Path(__file__).resolve().parents[2] / "web" / "content" / "legal.json"
BACKUP_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "backup.sh"


def test_retention_in_privacy_notice_matches_code() -> None:
    retention = json.loads(LEGAL.read_text("utf-8"))["retention"]
    defaults = Settings()
    # Rapor, bulgu, kanıt, denetim kaydı: aynı cron, aynı süre
    assert retention["reportDays"] == defaults.report_retention_days
    # Onay kaydı + IP özeti ve sahiplik doğrulaması, taramalarla aynı kesimle silinir (worker/cron.py)
    assert retention["consentDays"] == defaults.report_retention_days
    assert retention["sessionMaxMinutes"] * 60 == defaults.phase3_session_max_ttl_s
    assert retention["passwordMaxSeconds"] == LOGIN_SECRET_TTL_S


def test_backup_retention_in_privacy_notice_matches_script() -> None:
    """Yedeklerin en uzun saklama süresi (backup.sh MAX_KEEP_DAYS) metindekiyle aynı."""
    retention = json.loads(LEGAL.read_text("utf-8"))["retention"]
    match = re.search(r"^MAX_KEEP_DAYS=(\d+)$", BACKUP_SCRIPT.read_text("utf-8"), re.M)
    assert match is not None
    assert retention["backupDays"] == int(match.group(1))
