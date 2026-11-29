"""Faz 3 check'lerinin gördüğü bağlam (§2)."""

from dataclasses import dataclass, field
from typing import Any

from launchcheck.active.discovery import Discovery, FirebaseProject, SupabaseProject
from launchcheck.active.engine.canary import CanaryStore
from launchcheck.active.engine.client import ActiveClient
from launchcheck.active.mutation.guard import MutationGuard
from launchcheck.active.ownership.scope import Scope
from launchcheck.deep.events import EventSink


@dataclass
class ActiveContext:
    scan_id: str
    scope: Scope
    level: str  # "A" | "A+B"
    # Faz 1/2'nin tespit ettikleri (platform, framework, supabase/firebase izleri): paket seçimi
    fingerprint: dict[str, Any]
    # Okuma istekleri buradan; yazma yalnızca `mutations` üzerinden (istemcinin yazma izni guard'da)
    client: ActiveClient
    mutations: MutationGuard
    events: EventSink
    # Tarama başında yeniden tespit (anahtarlar yalnızca bellekte)
    discovery: Discovery = field(default_factory=Discovery)
    # Sahipliği ayrıca kanıtlanmış vendor backend'leri (A1.6/A1.7): "supabase", "firebase"
    verified_backends: frozenset[str] = frozenset()
    # Backend türü → tarama başı kanıt sonucu ("verified" ya da hata kodu); atlama nedeni için
    backend_status: dict[str, str] = field(default_factory=dict)
    # Kanıtı tutan Supabase projeleri (anahtar yalnızca bellekte)
    supabase: list[SupabaseProject] = field(default_factory=list)
    # Kanıtı tutan Firebase projeleri (yapılandırma keşiften; API anahtarı yalnızca bellekte)
    firebase: list[FirebaseProject] = field(default_factory=list)
    # Onay verilen yazma türleri: "baas", "api"
    write_kinds: frozenset[str] = frozenset()
    # SSRF kanaryası (LC_PHASE3_CANARY_DOMAIN + Redis); yoksa SSRF testi "atlandı"
    canary: CanaryStore | None = None
    # Doğrulanmış SİTE origin'i. Kapsamda vendor backend'leri de olabilir; sitenin kendi istekleri
    # (keşif, jenerik paket) her zaman buraya gider
    site_origin: str = ""
    cache: dict[str, Any] = field(default_factory=dict)
    current_check: str | None = None
    untested_parts: dict[str, list[str]] = field(default_factory=dict)

    def untested(self, part: str) -> None:
        """Çalışan testin güvenlik gereği bilinçli olarak denemediği bir alt kısmı (ör. volatile
        RPC'ler, SMS OTP) kaydeder; raporda "güvenlik gereği test edilmedi" olarak görünür."""
        if self.current_check is not None:
            parts = self.untested_parts.setdefault(self.current_check, [])
            if part not in parts:
                parts.append(part)
