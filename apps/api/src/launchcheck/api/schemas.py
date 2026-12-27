import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr

from launchcheck.checks.base import Category, Severity, TargetType
from launchcheck.db.models import ScanStatus, Verification
from launchcheck.scoring import ScoreLabel
from launchcheck.security.url import MAX_URL_LENGTH


class WebScanRequest(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    # APK raporundan "bu sunucuyu da tara": API modunda tarar, iki raporu birbirine bağlar.
    apk_scan_id: str = Field(default="", max_length=200)


class ScanCreated(BaseModel):
    scan_id: uuid.UUID


class ErrorInfo(BaseModel):
    code: str
    message: str


class DeepScanRequest(BaseModel):
    competitors: list[str] = Field(default_factory=list, max_length=3)
    use_reference: bool = True
    compare_to: uuid.UUID | None = None
    # Kıyas kategorisi (GET /api/benchmark/categories); boşsa kurallarla tespit edilir
    category: str | None = Field(default=None, max_length=40)


class DeepScanCreated(BaseModel):
    scan_id: uuid.UUID
    queue_position: int
    eta_s: int


class EventOut(BaseModel):
    id: int
    module: str
    text: str
    created_at: datetime


class EventsResponse(BaseModel):
    events: list[EventOut]
    status: ScanStatus


class TimelineItem(BaseModel):
    when: str  # today | week | month
    text: str


class ImpactOut(BaseModel):
    who: str
    ease: str  # easy | moderate | hard
    consequence: str
    legal: str | None
    timeline: list[TimelineItem]
    fix_minutes: int


class FindingOut(BaseModel):
    id: uuid.UUID | None = None
    check_id: str
    severity: Severity
    category: Category
    title: str
    description: str
    why_it_matters: str
    fix_steps: list[str]
    fix_prompt: str
    evidence: dict[str, Any]
    # Faz 2
    source_phase: int = 1
    verification: Verification | None = None
    module: str | None = None
    # Etki kartı (Faz 2 raporu, önem ≥ medium) ve yeniden tarama eşleştirmesi
    impact: ImpactOut | None = None
    fingerprint: str = ""


class PassedCheckOut(BaseModel):
    check_id: str
    category: Category
    title: str


class ScanReport(BaseModel):
    scan_id: uuid.UUID
    status: ScanStatus
    target_type: TargetType
    target_label: str
    phase: int
    score: int | None
    score_label: ScoreLabel | None
    category_scores: dict[str, int] | None
    meta: dict[str, Any]
    error: ErrorInfo | None
    findings: list[FindingOut]
    passed: list[PassedCheckOut]
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime
    # Faz 2
    parent_scan_id: uuid.UUID | None = None
    progress: dict[str, Any] | None = None
    queue_position: int | None = None
    eta_s: int | None = None
    # Faz 2 rapor bölümleri (fark paneli, öncelik planı, kapılar, yeniden tarama farkı, asset'ler)
    sections: dict[str, Any] | None = None
    # İş 4: web + APK birleşik harita. Yoksa Faz 2'nin kendi haritası durur.
    surface: dict[str, Any] | None = None


# --- Faz 3 (docs/PHASE3-ASAMA0.md §10)


class VerifyStartRequest(BaseModel):
    origin: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    # Bu tarayıcının aynı adres için daha önce başlattığı doğrulama: token korunur
    previous_verification_id: uuid.UUID | None = None


class DnsRecordOut(BaseModel):
    host: str
    type: str
    value: str


class HttpFileOut(BaseModel):
    url: str
    path: str
    content: str


class MetaTagOut(BaseModel):
    name: str
    content: str
    html: str


class VerifyStarted(BaseModel):
    verification_id: uuid.UUID
    origin: str
    # Ortak barındırmada (x.vercel.app) DNS sunulmaz: dns_record None, dns_available false
    dns_record: DnsRecordOut | None
    dns_available: bool = True
    http_file: HttpFileOut
    meta_tag: MetaTagOut
    expires_at: datetime
    status: str = "pending"  # önceki doğrulama hâlâ geçerliyse "verified"
    method: str | None = None
    ownership_expires_at: datetime | None = None


class VerifyCheckRequest(BaseModel):
    verification_id: uuid.UUID


class VerifyCheckResult(BaseModel):
    status: str  # pending | verified | expired
    error: str | None = None
    # Yöntem → hata kodu (dns_txt, http_file, meta_tag); arayüz her sekmede kendi hatasını gösterir
    errors: dict[str, str] = Field(default_factory=dict)
    method: str | None = None  # doğrulandıysa tutan yöntem
    # Değer farklıysa sitede görülen değer (yöntem → değer); beklenen değer token'dır
    found: dict[str, str] = Field(default_factory=dict)
    ownership_expires_at: datetime | None = None


class WriteOptionOut(BaseModel):
    key: str  # write_baas | write_api (POST /phase3/scans alan adı)
    label: str
    description: str
    default: bool


class ConsentTextOut(BaseModel):
    version: str
    title: str
    body: list[str]
    accept: str
    # Tek kurulum ekranındaki yazma onayı seçenekleri (§10.2)
    write_options: list[WriteOptionOut] = Field(default_factory=list)


class ActiveScanRequest(BaseModel):
    verification_id: uuid.UUID
    consent: bool = False
    consent_text_version: int | None = None
    level: str = Field(default="A", max_length=8)
    # Yazma onayları (§10.2, tek kurulum adımı). None → varsayılan (BaaS açık, API kapalı)
    write_baas: bool | None = None
    write_api: bool | None = None
    # Seviye B (A+B): kurulumda toplanan oturumlar ya da "atla" seçimi (PHASE3-ASAMA2 §2.1)
    session_setup_id: uuid.UUID | None = None


class SessionSetupStart(BaseModel):
    verification_id: uuid.UUID
    # Giriş yapmışken açılan adres (ör. https://siten.com/api/me). İsteğe bağlı: parolalı girişte
    # sayfanın kendi isteklerinden bulunur; token/yardımcı kod için gerekir.
    check_url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)


class SessionCheckUrlRequest(BaseModel):
    check_url: str = Field(min_length=8, max_length=MAX_URL_LENGTH)


class SessionCodeRequest(BaseModel):
    """Girişte siteden gelen doğrulama kodu (e-posta/SMS). Parola gibi kasada kısa ömürlü."""

    account: Literal["a", "b"]
    code: SecretStr = Field(min_length=3, max_length=12)


class SessionTokenRequest(BaseModel):
    account: Literal["a", "b"]
    authorization: str | None = Field(default=None, max_length=8200)
    cookie: str | None = Field(default=None, max_length=8200)
    headers: dict[str, str] | None = None


class AccountStatusOut(BaseModel):
    state: str
    method: str | None = None
    error: str | None = None
    error_text: str | None = None
    detail: str | None = None
    since: float | None = None


class PasswordLoginRequest(BaseModel):
    """§2 seçenek 3. Parola `SecretStr`: repr/log/hata çıktısında görünmez; DB'ye hiç yazılmaz."""

    account: Literal["a", "b"]
    login_url: str = Field(min_length=8, max_length=MAX_URL_LENGTH)
    email: str = Field(min_length=1, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=512)


class ProviderLoginRequest(BaseModel):
    """Mobil uygulama test hesabı: Firebase Auth / Supabase Auth ile e-posta + parola. Parola
    `SecretStr`: yalnızca sağlayıcının giriş isteğinde kullanılır, hiçbir yere yazılmaz."""

    account: Literal["a", "b"]
    provider: Literal["firebase", "supabase"]
    # Herkese açık yapılandırma: Firebase Web API anahtarı ya da Supabase anon/publishable anahtarı
    api_key: str = Field(min_length=10, max_length=2048)
    project_url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)  # yalnızca Supabase
    email: str = Field(min_length=1, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=512)


class SessionSetupOut(BaseModel):
    setup_id: str
    check_url: str
    skipped: bool
    # Sunucuyu kullanan mobil uygulamada görülen giriş servisleri (firebase/supabase)
    mobile_backends: list[str] = []
    accounts: dict[str, AccountStatusOut]
    # Hesap başına bookmarklet (`javascript:` bağlantısı)
    helper: dict[str, str] | None = None


class HelperSubmit(BaseModel):
    """Yardımcı sayfanın (bizim origin'imiz) bookmarklet'ten aldığı adaylar."""

    account: Literal["a", "b"]
    origin: str = Field(max_length=MAX_URL_LENGTH)  # bookmarklet'in çalıştığı sayfanın origin'i
    tokens: list[str] = Field(default_factory=list, max_length=8)
    cookie: str | None = Field(default=None, max_length=8192)


class ActiveScanOut(BaseModel):
    scan_id: uuid.UUID
    status: ScanStatus
    scope: dict[str, Any] | None
    level: str | None
    abort_reason: str | None
    abort_reason_text: str | None = None
    progress: dict[str, Any] | None
    audit_summary: dict[str, Any]
    checks: dict[str, Any]
    orphans: list[dict[str, Any]]
    # Aşama 1: test bazında durum, gruplar, Faz 3 özeti ve bulgular (seçilen dilde)
    target_label: str = ""
    # Sentinel test kayıtları: oluşturulan / temizlenen (müşteriye "ne yaptık" şeffaflığı)
    mutations: dict[str, int] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    # Arka yüz haritası (İş 1). Eski taramalarda yok.
    surface: dict[str, Any] | None = None
    # Seviye B bölümü (PHASE3-ASAMA2 §7.2): durum, nedenler (metinli), ücretsiz tekrar hakkı
    level_b: dict[str, Any] | None = None
    # Taramanın bağlı olduğu sahiplik doğrulaması (B tekrarında yeni oturum kurulumu için)
    verification_id: uuid.UUID | None = None
    created_at: datetime
    finished_at: datetime | None


class RetryBRequest(BaseModel):
    session_setup_id: uuid.UUID


class AbortResult(BaseModel):
    status: str  # aborting | aborted


class BackendStartRequest(BaseModel):
    verification_id: uuid.UUID
    kind: str = Field(max_length=16)
    ref: str = Field(min_length=4, max_length=64)


class BackendInstructions(BaseModel):
    function: str | None = None
    sql: str | None = None
    proof_url: str | None = None
    proof_value: str | None = None


class BackendStarted(BaseModel):
    backend_verification_id: uuid.UUID
    kind: str
    ref: str
    origin: str
    instructions: BackendInstructions
    expires_at: datetime


class BackendCheckRequest(BaseModel):
    backend_verification_id: uuid.UUID
    # Supabase anon/publishable anahtarı: herkese açık; yalnızca bu kontrolde bellekte kullanılır,
    # saklanmaz ve loglanmaz
    anon_key: str | None = Field(default=None, max_length=2048)


class BackendCheckResult(BaseModel):
    status: str
    error: str | None = None
