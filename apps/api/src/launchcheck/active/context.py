"""Faz 3 check'lerinin gördüğü bağlam (§2)."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from launchcheck.active.auth.client import AuthedClient
from launchcheck.active.auth.user_url import url_for_session
from launchcheck.active.auth.vault import ACCOUNTS, Account, AuthSession
from launchcheck.active.discovery import Discovery, FirebaseProject, SupabaseProject
from launchcheck.active.engine.canary import CanaryStore
from launchcheck.active.engine.client import ActiveClient
from launchcheck.active.mutation.guard import MutationGuard
from launchcheck.active.ownership.scope import Scope
from launchcheck.active.results import Skipped, SkipReason
from launchcheck.deep.events import EventSink

if TYPE_CHECKING:
    from launchcheck.active.auth.discovery import AccountView


class SessionState(StrEnum):
    VALID = "valid"  # kurulumda doğrulandı
    INVALID = "invalid"  # kurulumda doğrulanamadı
    EXPIRED = "expired"  # tarama sırasında düştü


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
    # Seviye B (PHASE3-ASAMA2 §5): kasadan açılan oturumlar (YALNIZCA bellekte; repr'de yok) ve
    # hesap başına durum. Kurulumda "giriş testlerini atla" seçildiyse b_skipped_by_user.
    sessions: dict[Account, AuthSession] = field(default_factory=dict, repr=False)
    session_state: dict[Account, SessionState] = field(default_factory=dict)
    b_skipped_by_user: bool = False
    # Kimlik doğrulamalı keşif (B2.3): hesap → kimliği, uçları, KENDİ kayıtları
    account_views: dict[Account, "AccountView"] = field(default_factory=dict)
    # Kurulumda doğrulanan, giriş yapmışken açılan adres (oturum canlılığı ve kimlik)
    check_url: str | None = None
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

    def valid_accounts(self) -> list[Account]:
        return [
            a
            for a in ACCOUNTS
            if a in self.sessions and self.session_state.get(a) == SessionState.VALID
        ]

    def check_url_for(self, account: Account) -> str | None:
        """Bu hesabın doğrulama adresi: `{uid}` yer tutucusu hesabın kimliğiyle doldurulur;
        kimlik okunamazsa None."""
        if not self.check_url or account not in self.sessions:
            return self.check_url
        return url_for_session(self.check_url, self.sessions[account])

    def authed(self, account: Account) -> AuthedClient:
        """Bu hesabın oturumuyla istemci. Oturum yoksa/düştüyse uygun "atlandı" sinyali."""
        if account not in self.valid_accounts():
            expired = self.session_state.get(account) == SessionState.EXPIRED
            raise Skipped(
                SkipReason.SESSION_EXPIRED if expired else SkipReason.SESSION_NOT_VERIFIED
            )
        return AuthedClient(self.client, self.sessions[account])

    def session_expired(self, account: Account) -> None:
        """Test, oturumun düştüğünü fark etti (ör. önceden geçerli istek 401): bu hesap bundan
        sonra kullanılmaz, kalan testleri "atlandı — oturum süresi doldu" olur (§2.3)."""
        self.session_state[account] = SessionState.EXPIRED
        raise Skipped(SkipReason.SESSION_EXPIRED)
