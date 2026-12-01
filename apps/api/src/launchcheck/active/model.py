"""Faz 3 check modeli ve kayıt defteri (§8.1).

Faz 3 check'leri Faz 1/2'nin kayıt defterine (`checks.registry`) GİREMEZ: orası `phase >= 3`'ü ve
`active.` önekini reddeder. Faz 3'ün kendi kayıt defteri yalnızca `phase == 3` kabul eder. Böylece
bir Faz 3 testi Faz 1/2 taramasında çalışamaz, Faz 1/2 check'i de Faz 3 orkestratörüne karışamaz.
"""

import importlib
import pkgutil
import re
from abc import abstractmethod
from typing import TYPE_CHECKING, ClassVar, Literal

from launchcheck.checks.base import Category, Check, Finding, Severity, TargetType

if TYPE_CHECKING:
    from launchcheck.active.context import ActiveContext

ACTIVE_ID_PATTERN = re.compile(r"^active\.([a-z0-9_]+)\.[a-z0-9_]+$")
PACKS_PACKAGE = "launchcheck.active.packs"
Level = Literal["A", "B"]
WriteKind = Literal["baas", "api"]
Backend = Literal["supabase", "firebase"]


class ActiveCheck(Check):
    target: ClassVar[TargetType] = TargetType.WEB
    phase: ClassVar[int] = 3
    pack: ClassVar[str]  # "generic" | "supabase" | "firebase" | ...
    level: ClassVar[Level] = "A"  # A: kimlik doğrulamasız, B: oturum gerekli (Aşama 2)
    # Seviye B: gereken geçerli oturum sayısı (1: tek hesap testleri, 2: çapraz/IDOR). A: 0
    accounts: ClassVar[int] = 0
    # Çalışma sırası (küçük önce). Oturumu sonlandıran test (çıkış) en sona kalır
    order: ClassVar[int] = 0
    # A+B taramasında giriş yapmış hâlde TEKRAR koşulur mu (B2.6). Yalnızca uçları/parametreleri
    # yoklayan, sonucu "kimin verisi" yorumuna bağlı olmayan testler (injection, hata sızıntısı,
    # yönlendirme). "Giriş yapmadan veri" gibi testler oturumla koşarsa kendi veriyi açık sanar.
    authed_rerun: ClassVar[bool] = False
    mutates: ClassVar[bool] = False  # yazma yapıyorsa ayrı onay gerekir
    # Yazmanın türü (§10.1): "baas" = Supabase/Firebase veri katmanı (varsayılan açık onay),
    # "api" = uygulamanın kendi API'si (yan etki riski; varsayılan kapalı onay)
    write_kind: ClassVar[WriteKind | None] = None
    # Vendor backend'ine istek atıyorsa: o backend için ayrı sahiplik kanıtı şart (okuma dahil)
    requires_backend: ClassVar[Backend | None] = None

    @abstractmethod
    def applies_when(self, ctx: "ActiveContext") -> bool:
        """Tespit koşulu (Faz 1/2 parmak izi). Jenerik paket testleri True döner."""

    @abstractmethod
    async def run(self, ctx: "ActiveContext") -> list[Finding]:  # type: ignore[override]
        ...


class ActiveRegistry:
    def __init__(self) -> None:
        self._checks: dict[str, ActiveCheck] = {}

    def register[C: type[ActiveCheck]](self, cls: C) -> C:
        _validate(cls)
        if cls.id in self._checks:
            raise ValueError(f"check id zaten kayıtlı: {cls.id}")
        self._checks[cls.id] = cls()
        return cls

    def all(self) -> list[ActiveCheck]:
        return sorted(self._checks.values(), key=lambda c: c.id)

    def __len__(self) -> int:
        return len(self._checks)


def _validate(cls: type[ActiveCheck]) -> None:
    check_id = getattr(cls, "id", None)
    match = ACTIVE_ID_PATTERN.match(check_id) if isinstance(check_id, str) else None
    if match is None:
        raise ValueError(f"geçersiz Faz 3 check id: {check_id!r}")
    if not issubclass(cls, ActiveCheck) or cls.phase != 3:
        raise ValueError(f"{check_id}: Faz 3 check'i ActiveCheck ve phase == 3 olmalı")
    if getattr(cls, "pack", None) != match.group(1):
        raise ValueError(f"{check_id}: pack, id'deki paket adıyla uyuşmuyor")
    if cls.level not in ("A", "B"):
        raise ValueError(f"{check_id}: level A veya B olmalı")
    if cls.authed_rerun and (cls.level != "A" or cls.mutates):
        raise ValueError(f"{check_id}: oturumla tekrar yalnızca yazmayan A testlerinde")
    accounts_ok = cls.accounts == 0 if cls.level == "A" else cls.accounts in (1, 2)
    if not accounts_ok:
        raise ValueError(f"{check_id}: A testi oturum istemez; B testi 1 ya da 2 oturum ister")
    if cls.mutates != (cls.write_kind is not None):
        raise ValueError(f"{check_id}: yazan test write_kind ('baas'/'api') belirtmeli")
    if cls.write_kind not in (None, "baas", "api"):
        raise ValueError(f"{check_id}: write_kind baas veya api olmalı")
    if cls.requires_backend not in (None, "supabase", "firebase"):
        raise ValueError(f"{check_id}: bilinmeyen backend")
    if not isinstance(getattr(cls, "category", None), Category):
        raise ValueError(f"{check_id}: category eksik")
    if not isinstance(getattr(cls, "default_severity", None), Severity):
        raise ValueError(f"{check_id}: default_severity eksik")


active_registry = ActiveRegistry()
register_active = active_registry.register
_loaded = False


def load_active_packs() -> ActiveRegistry:
    """`active/packs/` altındaki modülleri yükler. Aşama 0'da paket boştur → 0 check."""
    global _loaded
    if not _loaded:
        package = importlib.import_module(PACKS_PACKAGE)
        for module in pkgutil.walk_packages(package.__path__, f"{PACKS_PACKAGE}."):
            importlib.import_module(module.name)
        _loaded = True
    return active_registry
