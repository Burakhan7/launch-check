"""Aktif test onayı (docs/PHASE3-ASAMA0.md §4).

- Onay metninin sürümü vardır (`LC_PHASE3_CONSENT_TEXT_VERSION`); metinler i18n'de
  `phase3_consent.v<n>` altında. Hangi sürümün onaylandığı kayda yazılır.
- `consent_records` değiştirilemez (models.py: ORM engeli + Postgres tetikleyicisi).
- IP özeti: sistem geneli sabit tuzla HMAC-SHA256. Ham IP hiçbir yerde saklanmaz; aynı IP hep aynı
  özete düşer (onayı veren ile tarama isteğini atanı korelasyonla eşleştirmek mümkün), tuz olmadan
  geri çözülemez. Gerekçe ve AGENTS.md §6 istisnası: docs/decisions.md (Faz 3 Aşama 0).
"""

import hashlib
import hmac
from dataclasses import dataclass

from launchcheck.db.models import ConsentRecord
from launchcheck.i18n.loader import load_catalog, normalize_lang

LEVEL_A = "A"
LEVEL_AB = "A+B"


class ConsentUnavailableError(Exception):
    """Tuz tanımlı değil ya da onay metninin bu sürümü yok: Faz 3 taraması açılamaz."""


@dataclass(frozen=True)
class ConsentText:
    version: str
    title: str
    body: list[str]
    accept: str


def hash_ip(ip: str, salt: str) -> str:
    if not salt:
        raise ConsentUnavailableError("LC_PHASE3_CONSENT_IP_SALT boş")
    return hmac.new(salt.encode(), ip.encode(), hashlib.sha256).hexdigest()


def consent_text(version: int, lang: str) -> ConsentText:
    texts = load_catalog(normalize_lang(lang)).get("phase3_consent") or {}
    entry = texts.get(f"v{version}")
    if not isinstance(entry, dict):
        raise ConsentUnavailableError(f"onay metni sürümü yok: v{version}")
    return ConsentText(
        version=str(version),
        title=str(entry["title"]),
        body=[str(p) for p in entry["body"]],
        accept=str(entry["accept"]),
    )


def new_consent_record(
    origins: list[str],
    paths: list[tuple[str, str]],
    level: str,
    version: int,
    allow_baas_writes: bool,
    allow_api_writes: bool,
    ip: str,
    salt: str,
) -> ConsentRecord:
    # Metin bu sürümde yoksa kayıt açılmaz (kullanıcı neyi onayladığı belli olmayan bir sürüme
    # onay vermiş olmasın)
    consent_text(version, "tr")
    return ConsentRecord(
        scope={"origins": sorted(set(origins))}
        | ({"paths": sorted([o, p] for o, p in set(paths))} if paths else {}),
        level=level,
        consent_text_version=str(version),
        allow_baas_writes=allow_baas_writes,
        allow_api_writes=allow_api_writes,
        ip_hash=hash_ip(ip, salt),
    )
