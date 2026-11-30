"""Postgres'e yazılacak metni güvenli hâle getirir.

Postgres `text`/`varchar` NUL baytını (`\\x00`), `jsonb` ise `\\u0000`'ı reddeder. Aktif testler
NUL içeren yükler gönderir (`%00` decode edilince gerçek NUL olur) ve yanıt alıntıları ikili veri
taşıyabilir. Reddedilen bir denetim kaydı taramayı (fail-closed) durdurur; bu yüzden DB'ye giden
her serbest metin buradan geçer. NUL görünür `\\x00` metnine, eşleşmemiş vekil (surrogate)
karakterler U+FFFD'ye çevrilir: kanıt okunabilir kalır, bilgi kaybolmaz.
"""

from typing import Any

NUL_TEXT = "\\x00"


def pg_text(value: str) -> str:
    if "\x00" in value:
        value = value.replace("\x00", NUL_TEXT)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        value = value.encode("utf-8", "replace").decode("utf-8")
    return value


def pg_json(value: Any) -> Any:
    """JSON'a gidecek yapıyı (dict/list/str) derinlemesine temizler; anahtarlar dahil."""
    if isinstance(value, str):
        return pg_text(value)
    if isinstance(value, dict):
        return {pg_json(k) if isinstance(k, str) else k: pg_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [pg_json(v) for v in value]
    return value
