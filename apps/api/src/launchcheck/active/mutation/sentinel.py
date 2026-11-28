"""Test kaydı imzası (§6.1). Oluşturulan her kayıt `launchcheck-test-<scan_id>-<nonce>` taşır:
temizlikte bulunur, müşterinin loglarında/veritabanında bizim olduğu anlaşılır."""

import json
import re
import secrets
from typing import Any

PREFIX = "launchcheck-test-"
NONCE_BYTES = 6
_RE = re.compile(
    re.escape(PREFIX)
    + r"(?P<scan>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})-[0-9a-f]{12}"
)


def new_sentinel(scan_id: str) -> str:
    return f"{PREFIX}{scan_id}-{secrets.token_hex(NONCE_BYTES)}"


def is_sentinel(value: str, scan_id: str | None = None) -> bool:
    match = _RE.fullmatch(value)
    return bool(match) and (scan_id is None or match.group("scan") == scan_id)


def payload_contains(payload: Any, needle: str) -> bool:
    """JSON gövdesi ya da ham bayt içinde değer olarak geçiyor mu?"""
    if payload is None or not needle:
        return False
    if isinstance(payload, bytes):
        return needle.encode() in payload
    if isinstance(payload, str):
        return needle in payload
    return needle in json.dumps(payload, ensure_ascii=False)
