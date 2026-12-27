"""Veri modeli: scans ve findings. IP veya kullanıcı tanımlayıcı burada YOK.

Bilinçli iki istisna Faz 3'tedir: onay kaydı (`consent_records.ip_hash`): aktif güvenlik testi
izninin ispatı için tuzlu, geri çözülemez IP özeti (docs/decisions.md, Faz 3 Aşama 0); sahiplik
doğrulaması (`ownership_verifications.network_hash`): aynı ağdan başka tarayıcıyla dönen sahibe
aynı token'ı vermek için IP ağının tuzlu, geri çözülemez özeti (karar 2026-12-28)."""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from launchcheck.checks.base import Category, Severity, TargetType

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class ScanStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Verification(enum.StrEnum):
    """Faz 1 bulgusunun Faz 2'deki doğrulama sonucu."""

    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    ESCALATED = "escalated"
    NOT_VERIFIABLE = "not_verifiable"


def _enum(e: type[enum.StrEnum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


def utcnow() -> datetime:
    return datetime.now(UTC)


class Scan(Base):
    __tablename__ = "scans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    target_type: Mapped[TargetType] = mapped_column(_enum(TargetType, "target_type"))
    target_label: Mapped[str] = mapped_column(Text)
    status: Mapped[ScanStatus] = mapped_column(
        _enum(ScanStatus, "scan_status"), default=ScanStatus.QUEUED
    )
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category_scores: Mapped[dict[str, int] | None] = mapped_column(JsonType, nullable=True)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    phase: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # --- Faz 2 ---
    # Faz 2'nin dayandığı Faz 1 taraması
    parent_scan_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Yeniden tarama farkı için önceki Faz 2
    compare_to_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scans.id", ondelete="SET NULL"), nullable=True
    )
    # {"modules": {"render": {"status": "done", "found": 7}}, "eta_s": 420}
    progress: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    # {"competitors": ["https://..."], "use_reference": true, "category": "saas"}
    options: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    # Worker'ın taramayı aldığı an (kuyruk beklemesi süreye ve takılma tespitine karışmasın)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # --- Faz 3 (aktif test) ---
    # {"origins": ["https://siten.com"]}: aktif isteklerin gidebileceği tek yerler
    scope: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    ownership_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ownership_verifications.id", ondelete="SET NULL"), nullable=True
    )
    consent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("consent_records.id", ondelete="SET NULL"), nullable=True
    )
    level: Mapped[str | None] = mapped_column(Text, nullable=True)  # "A" | "A+B"
    # user_abort | budget_exceeded | target_unhealthy | ownership_revoked | ... | error
    abort_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    findings: Mapped[list["FindingRow"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )


class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    check_id: Mapped[str] = mapped_column(Text)
    severity: Mapped[Severity] = mapped_column(_enum(Severity, "severity"))
    category: Mapped[Category] = mapped_column(_enum(Category, "category"))
    evidence: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    # --- Faz 2 ---
    source_phase: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Sadece Faz 1 bulgularının Faz 2'deki kopyalarında dolu
    verification: Mapped[Verification | None] = mapped_column(
        _enum(Verification, "verification"), nullable=True
    )
    module: Mapped[str | None] = mapped_column(Text, nullable=True)

    scan: Mapped[Scan] = relationship(back_populates="findings")


class ScanEvent(Base):
    """Canlı ilerleme akışı. `key` i18n anahtarı; `params` URL dışında kişisel veri taşımaz."""

    __tablename__ = "scan_events"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    module: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)
    params: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)


class ScanAsset(Base):
    """Ekran görüntüsü vb. Dosya `assets_dir/<path>`'tedir; id tahmin edilemez (URL'de)."""

    __tablename__ = "scan_assets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(Text)
    page_url: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ReferenceSiteStatus(enum.StrEnum):
    ACTIVE = "active"
    FAILED = "failed"
    ROBOTS_BLOCKED = "robots_blocked"
    NO_FIELD_DATA = "no_field_data"


class ReferenceSite(Base):
    """Kıyas için referans siteler (kullanıcı verisi değil, saklama süresi yok)."""

    __tablename__ = "reference_sites"
    __table_args__ = (UniqueConstraint("category", "origin", name="uq_reference_category_origin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(Text, index=True)
    origin: Mapped[str] = mapped_column(Text)
    status: Mapped[ReferenceSiteStatus] = mapped_column(
        _enum(ReferenceSiteStatus, "reference_site_status"), default=ReferenceSiteStatus.ACTIVE
    )
    popularity: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    anatomy: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


# --- Faz 3 (docs/PHASE3-ASAMA0.md §9) ---


class OwnershipStatus(enum.StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    EXPIRED = "expired"


class OwnershipVerification(Base):
    """Bir origin'in sahipliğinin kanıtı. `method`: dns_txt, http_file ya da meta_tag (tutan
    yöntem doğrulanınca yazılır). Token herkese açık yere yazılır (sır değil), tahmin edilemez
    olması yeterli. Ortak barındırmada `registrable_domain` host'un kendisidir. `network_hash`:
    doğrulamayı başlatan IP ağının tuzlu özeti (IPv4 adresi, IPv6 /64); aynı adres + aynı ağ =
    aynı kayıt."""

    __tablename__ = "ownership_verifications"
    __table_args__ = (Index("ix_ownership_origin_network", "origin", "network_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    origin: Mapped[str] = mapped_column(Text)
    registrable_domain: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text, default="dns_txt")
    token: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, default=OwnershipStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    network_hash: Mapped[str | None] = mapped_column(Text, nullable=True)

    @property
    def subdomain_root(self) -> str:
        """Alt alan adlarının da kapsama girebildiği alan adı (A+B'de api.siten.com). Yalnızca DNS
        ile kanıtlanan sahiplikte: DNS sahibi alt alan adlarının da sahibidir. Dosya ya da meta
        etiketi yalnızca o host'u kanıtlar; boş değer = alt alan adı istisnası yok."""
        return self.registrable_domain if self.method == "dns_txt" else ""


class ConsentRecord(Base):
    """Aktif test onayı. Değiştirilemez (append-only): ORM'de update engelli, Postgres'te
    tetikleyiciyle UPDATE reddedilir. Silme yalnızca saklama süresi dolunca cron ile."""

    __tablename__ = "consent_records"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    scope: Mapped[dict[str, Any]] = mapped_column(JsonType)
    level: Mapped[str] = mapped_column(Text)
    consent_text_version: Mapped[str] = mapped_column(Text)
    # Yazma onayları (Aşama 1 §10.1): BaaS veri katmanı ve uygulama API'si ayrı
    allow_baas_writes: Mapped[bool] = mapped_column(default=False, server_default="false")
    allow_api_writes: Mapped[bool] = mapped_column(default=False, server_default="false")
    ip_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )


class AppendOnlyError(RuntimeError):
    pass


@event.listens_for(ConsentRecord, "before_update")
def _consent_is_append_only(*_: object) -> None:
    raise AppendOnlyError("consent_records değiştirilemez")


class MutationLog(Base):
    """Faz 3 testlerinin oluşturduğu her kaydın telafi (temizlik) durumu."""

    __tablename__ = "mutation_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    sentinel: Mapped[str] = mapped_column(Text)
    target_ref: Mapped[str] = mapped_column(Text)  # nerede oluşturuldu (maskeli URL şablonu)
    cleanup_status: Mapped[str] = mapped_column(Text, default="pending")  # pending|done|failed
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ActiveAudit(Base):
    """Her aktif isteğin (ve sahiplik DNS sorgusunun) denetim kaydı. Sadece maskeli şablon."""

    __tablename__ = "active_audit"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(Text)  # GET | HEAD | OPTIONS | POST... | DNS
    url_template: Mapped[str] = mapped_column(Text)
    status: Mapped[int] = mapped_column(Integer)  # HTTP durumu; 0 = yanıt yok
    duration_ms: Mapped[int] = mapped_column(Integer)
    bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class BackendVerification(Base):
    """Vendor backend'inin (Supabase projesi, Firebase projesi) sahiplik kanıtı (düzeltme 1).
    Site doğrulamasına bağlıdır; "sitenin kodunda geçiyor" tek başına yetmez. Token sır değil
    (kullanıcının kendi projesine koyduğu değer), tahmin edilemez olması yeterli."""

    __tablename__ = "backend_verifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ownership_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ownership_verifications.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(Text)  # "supabase" | "firebase"
    ref: Mapped[str] = mapped_column(Text)  # Supabase proje ref'i / Firebase proje kimliği
    origin: Mapped[str] = mapped_column(
        Text
    )  # kapsama eklenecek origin (https://<ref>.supabase.co)
    token: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, default=OwnershipStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
