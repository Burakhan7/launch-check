/** Faz 3 (aktif güvenlik testi) API istemcisi ve saf yardımcılar. Uçlar `LC_PHASE3_ENABLED=false`
 * iken 404 döner; arayüz bunu "henüz açık değil" olarak gösterir. */

import {
  type Finding,
  request,
  type ScanStatus,
  type Severity,
  SEVERITY_ORDER,
  type SurfaceMap,
} from "./api";

export type CheckStatus = "safe" | "vulnerable" | "not_applicable" | "skipped" | "error";
export type BackendKind = "supabase" | "firebase";

export interface DnsRecord {
  host: string;
  type: string;
  value: string;
}

export interface VerifyStarted {
  verification_id: string;
  origin: string;
  /** Ortak barındırmada (x.vercel.app) yok: DNS platformun. */
  dns_record: DnsRecord | null;
  dns_available: boolean;
  http_file: { url: string; path: string; content: string };
  meta_tag: { name: string; content: string; html: string };
  expires_at: string;
  /** Bu tarayıcının önceki doğrulaması hâlâ geçerliyse "verified" (adım atlanır). */
  status?: string;
  method?: string | null;
  ownership_expires_at?: string | null;
}

export interface CheckResult {
  status: string;
  error: string | null;
  /** Yöntem → hata kodu (http_file, meta_tag, dns_txt). Yalnızca sahiplik kontrolünde. */
  errors?: Record<string, string>;
  method?: string | null;
  /** Değer farklıysa sitede görülen değer (yöntem → değer). */
  found?: Record<string, string>;
}

export interface BackendStarted {
  backend_verification_id: string;
  kind: BackendKind;
  ref: string;
  origin: string;
  instructions: {
    function: string | null;
    sql: string | null;
    proof_url: string | null;
    proof_value: string | null;
  };
}

export interface WriteOption {
  key: "write_baas" | "write_api";
  label: string;
  description: string;
  default: boolean;
}

export interface ConsentText {
  version: string;
  title: string;
  body: string[];
  accept: string;
  write_options: WriteOption[];
}

export interface ActiveResult {
  pack: string;
  status: CheckStatus;
  reason?: string | null;
  findings?: number;
  untested?: string[];
  title: string;
  status_text: string;
  reason_text: string | null;
  untested_texts: string[];
  level?: "B";
  authed_findings?: number;
}

/** Rapordaki Seviye B bölümü (PHASE3-ASAMA2 §7.2). "Atlandı" asla "güvenli" gibi okunmaz. */
export interface LevelB {
  state: "ran" | "user_skipped" | "not_run";
  ran: number;
  vulnerable: number;
  reasons: string[];
  reason_texts: string[];
  retry: { eligible: boolean; until: string | null; scan_id: string | null };
}

export interface Orphan {
  sentinel: string;
  target_ref: string;
  record_id: string | null;
  reason: string;
}

/** Sürmekte olan testin aşaması (sunucu her adımda yazar). Eski taramalarda yok. */
export type ActiveStage = "ownership" | "discovery" | "checks" | "authed" | "cleanup";

export interface ActiveProgress {
  stage?: ActiveStage;
  done?: number;
  total?: number;
  current?: string;
  pack?: string;
}

export interface ActiveScan {
  scan_id: string;
  status: ScanStatus;
  progress?: ActiveProgress | null;
  target_label: string;
  scope: { origins: string[]; paths?: [string, string][] } | null;
  level: string | null;
  abort_reason: string | null;
  abort_reason_text: string | null;
  audit_summary: {
    total: number;
    by_method: Record<string, number>;
    by_status: Record<string, number>;
  };
  mutations: { created?: number; cleaned?: number; failed?: number };
  results: Record<string, ActiveResult>;
  summary: {
    findings?: number;
    by_severity?: Partial<Record<Severity, number>>;
    score?: number;
    // Test edilen uç sayısı (eski taramalarda yok); 0 ise "açık yok" güvenli demek değildir
    endpoints?: number;
    apk_endpoints?: number;
    // Faz 2 taramasından gelen uçlar ve kapsam dışı kalan host'lar (eski taramalarda yok)
    web_endpoints?: number;
    offsite_hosts?: string[];
  };
  findings: (Finding & { pack: string | null })[];
  surface?: SurfaceMap | null;
  orphans: Orphan[];
  created_at: string;
  finished_at: string | null;
  level_b?: LevelB | null;
  verification_id?: string | null;
}

const JSON_HEADERS = { "content-type": "application/json" };

function post<T>(path: string, lang: string, body: unknown): Promise<T> {
  return request(`/api/phase3${path}?lang=${lang}`, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  });
}

export type Account = "a" | "b";
export type Level = "A" | "A+B";

export interface AccountStatus {
  /** `code_required`: site e-posta/SMS doğrulama kodu istedi, giriş kodu bekliyor. */
  state: "pending" | "working" | "code_required" | "valid" | "invalid";
  method: "token" | "helper" | "password" | null;
  error: string | null;
  error_text: string | null;
  /** Hataya ek bilgi (ör. doğrulanması gereken backend adresi). */
  detail?: string | null;
  since?: number | null;
}

export interface SessionSetup {
  setup_id: string;
  check_url: string;
  skipped: boolean;
  /** Sunucuyu kullanan mobil uygulamada (bağlı APK taraması) görülen giriş servisleri. */
  mobile_backends?: MobileBackend[];
  accounts: Record<Account, AccountStatus>;
  helper: Record<Account, string> | null;
}

export type MobileBackend = "firebase" | "supabase";

/** Yardımcı sayfaya bookmarklet'ten gelen veri (URL'nin `#` kısmı). */
export interface HelperPayload {
  origin: string;
  tokens: string[];
  cookie: string;
}

const MAX_HELPER_TOKENS = 8;
const MAX_HELPER_CHARS = 8192;

/** `#…` kısmını güvenle okur; biçim bozuksa null. Sınırlar sunucuyla aynı (helper.py). */
export function readHelperPayload(hash: string): HelperPayload | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (!raw) return null;
  let data: unknown;
  try {
    data = JSON.parse(decodeURIComponent(raw));
  } catch {
    return null;
  }
  if (!data || typeof data !== "object") return null;
  const { origin, tokens, cookie } = data as Record<string, unknown>;
  if (typeof origin !== "string" || !/^https?:\/\/[^/]+$/.test(origin)) return null;
  const list = Array.isArray(tokens)
    ? tokens.filter(
        (t): t is string => typeof t === "string" && t.length >= 20 && t.length <= MAX_HELPER_CHARS,
      )
    : [];
  return {
    origin,
    tokens: list.slice(0, MAX_HELPER_TOKENS),
    cookie: typeof cookie === "string" ? cookie.slice(0, MAX_HELPER_CHARS) : "",
  };
}

/** A+B taraması açılabilir mi: en az bir geçerli oturum ya da açıkça "atla". */
export function sessionsReady(setup: SessionSetup | null): boolean {
  if (!setup) return false;
  if (setup.skipped) return true;
  const states = Object.values(setup.accounts).map((a) => a.state);
  // Bir hesap hâlâ giriş yapıyorsa ya da kod bekliyorsa tarama açılmaz (kurulum tek kullanımlık)
  if (states.some((s) => s === "working" || s === "code_required")) return false;
  return states.includes("valid");
}

export const phase3 = {
  verifyStart: (origin: string, lang: string, previousId?: string | null) =>
    post<VerifyStarted>("/verify/start", lang, {
      origin,
      ...(previousId ? { previous_verification_id: previousId } : {}),
    }),
  verifyCheck: (id: string, lang: string) =>
    post<CheckResult>("/verify/check", lang, { verification_id: id }),
  backendStart: (verificationId: string, kind: BackendKind, ref: string, lang: string) =>
    post<BackendStarted>("/backends/start", lang, { verification_id: verificationId, kind, ref }),
  backendCheck: (id: string, anonKey: string | null, lang: string) =>
    post<CheckResult>("/backends/check", lang, { backend_verification_id: id, anon_key: anonKey }),
  consent: (lang: string) => request<ConsentText>(`/api/phase3/consent?lang=${lang}`),
  createScan: (
    body: {
      verification_id: string;
      consent: boolean;
      consent_text_version: number;
      write_baas: boolean;
      write_api: boolean;
      level?: Level;
      session_setup_id?: string;
    },
    lang: string,
  ) => post<{ scan_id: string }>("/scans", lang, body),
  /** Doğrulama adresi isteğe bağlı: e-posta + parolada sunucu kendisi bulur. */
  sessionStart: (verificationId: string, lang: string, checkUrl?: string) =>
    post<SessionSetup>("/sessions/start", lang, {
      verification_id: verificationId,
      ...(checkUrl ? { check_url: checkUrl } : {}),
    }),
  /** Gelişmiş yöntemler (token / yardımcı kod) için doğrulama adresi. */
  sessionCheckUrl: (id: string, checkUrl: string, lang: string) =>
    post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/check-url`, lang, {
      check_url: checkUrl,
    }),
  /** Girişte sitenin istediği doğrulama kodu (bekleyen tarayıcıya iletilir). */
  sessionCode: (id: string, account: Account, code: string, lang: string) =>
    post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/code`, lang, { account, code }),
  sessionGet: (id: string, lang: string) =>
    request<SessionSetup>(`/api/phase3/sessions/${encodeURIComponent(id)}?lang=${lang}`),
  sessionToken: (
    id: string,
    body: { account: Account; authorization?: string; cookie?: string },
    lang: string,
  ) => post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/token`, lang, body),
  sessionHelper: (id: string, account: Account, payload: HelperPayload, lang: string) =>
    post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/helper`, lang, {
      account,
      ...payload,
    }),
  /** Mobil uygulama test hesabı (Firebase/Supabase Auth): token'ı sunucu sağlayıcıdan alır. */
  sessionProvider: (
    id: string,
    body: {
      account: Account;
      provider: "firebase" | "supabase";
      api_key: string;
      project_url?: string;
      email: string;
      password: string;
    },
    lang: string,
  ) => post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/provider`, lang, body),
  /** E-posta + parola (§2 seçenek 3): sunucu girişi arka planda yapar; sonuç `sessionGet` ile. */
  sessionPassword: (
    id: string,
    body: { account: Account; login_url: string; email: string; password: string },
    lang: string,
  ) => post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/password`, lang, body),
  /** B ücretsiz tekrarı: yalnızca giriş yapmış testler, aynı onay ve kapsam. */
  retryB: (scanId: string, setupId: string, lang: string) =>
    post<{ scan_id: string }>(`/scans/${encodeURIComponent(scanId)}/retry-b`, lang, {
      session_setup_id: setupId,
    }),
  sessionSkip: (id: string, lang: string) =>
    post<SessionSetup>(`/sessions/${encodeURIComponent(id)}/skip`, lang, {}),
  getScan: (id: string, lang: string) =>
    request<ActiveScan>(`/api/phase3/scans/${encodeURIComponent(id)}?lang=${lang}`),
  abort: (id: string, lang: string) =>
    post<{ status: string }>(`/scans/${encodeURIComponent(id)}/abort`, lang, {}),
};

/** Rapor sırası: önce açıklar (bulgu kartları), sonra "güvenli", sonra bakılamayanlar. */
export const STATUS_ORDER: CheckStatus[] = [
  "vulnerable",
  "error",
  "skipped",
  "not_applicable",
  "safe",
];

export function groupResults(
  results: Record<string, ActiveResult>,
): Record<CheckStatus, [string, ActiveResult][]> {
  const groups = Object.fromEntries(
    STATUS_ORDER.map((s) => [s, [] as [string, ActiveResult][]]),
  ) as Record<CheckStatus, [string, ActiveResult][]>;
  for (const entry of Object.entries(results).sort(([a], [b]) => a.localeCompare(b))) {
    (groups[entry[1].status] ?? groups.error).push(entry);
  }
  return groups;
}

/** Başlık sayıdır (§12): "N sömürülebilir açık" + önem dağılımı (sıfırlar gösterilmez). */
export function headline(scan: Pick<ActiveScan, "summary" | "findings">): {
  count: number;
  bySeverity: [Severity, number][];
} {
  const counts = scan.summary.by_severity ?? {};
  const count = scan.summary.findings ?? scan.findings.length;
  return {
    count,
    bySeverity: SEVERITY_ORDER.map((s) => [s, counts[s] ?? 0] as [Severity, number]).filter(
      ([, n]) => n > 0,
    ),
  };
}

export const ACTIVE_STAGES: ActiveStage[] = ["ownership", "discovery", "checks", "cleanup"];

/** İlerleme çubuğu yüzdesi: aşamalar sabit paylı, testler kendi içinde done/total ile ilerler.
 * Hiç bitmeden 100 olmaz; kuyrukta veya bilgi yokken 0. */
export function progressPercent(progress: ActiveProgress | null | undefined): number {
  const stage = progress?.stage;
  if (!stage) return 0;
  const share = (p: ActiveProgress) =>
    p.total && p.total > 0 ? Math.min(1, Math.max(0, (p.done ?? 0) / p.total)) : 0;
  switch (stage) {
    case "ownership":
      return 5;
    case "discovery":
      return 15;
    case "checks":
      return Math.round(20 + 65 * share(progress));
    case "authed":
      return Math.round(85 + 8 * share(progress));
    case "cleanup":
      return 95;
  }
}

/** Adım listesinde hangi aşamanın işaretleneceği ("authed", testler adımının parçasıdır). */
export function stageIndex(stage: ActiveStage | undefined): number {
  if (!stage) return -1;
  return ACTIVE_STAGES.indexOf(stage === "authed" ? "checks" : stage);
}

export function isFinished(status: ScanStatus): boolean {
  return status === "done" || status === "failed";
}

/** Kapsamdaki adresler (origin + yol önekli girdiler) okunur tek liste. */
export function scopeList(scope: ActiveScan["scope"]): string[] {
  if (!scope) return [];
  return [...scope.origins, ...(scope.paths ?? []).map(([origin, prefix]) => `${origin}${prefix}`)];
}

/** B testlerinin sonuçları (rapor B bölümü), önce açıklar. */
export function levelBResults(scan: Pick<ActiveScan, "results">): [string, ActiveResult][] {
  return Object.entries(scan.results)
    .filter(([, r]) => r.level === "B")
    .sort(
      ([a, x], [b, y]) =>
        STATUS_ORDER.indexOf(x.status) - STATUS_ORDER.indexOf(y.status) || a.localeCompare(b),
    );
}
