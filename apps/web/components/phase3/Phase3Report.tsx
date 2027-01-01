"use client";

import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { SessionsStep } from "@/components/phase3/Phase3Sessions";
import { BackendSurfaceMap } from "@/components/report/BackendSurfaceMap";
import { FindingCard, SeverityBadge } from "@/components/report/FindingCard";
import { Link, useRouter } from "@/i18n/navigation";
import { ApiError } from "@/lib/api";
import {
  type ActiveResult,
  type ActiveScan,
  type CheckStatus,
  ACTIVE_STAGES,
  type ActiveProgress,
  groupResults,
  headline,
  isFinished,
  progressPercent,
  stageIndex,
  type LevelB,
  levelBResults,
  phase3,
  scopeList,
} from "@/lib/phase3";

const POLL_MS = 2000;
/** İlerlemede "şu an" satırı test adını değil grubunu gösterir: test adları bulgu cümlesidir
 * ("API'n ... veriyor") ve sürerken okunursa açık bulunmuş sanılır. */
const PACKS = new Set(["generic", "supabase", "firebase", "jwt", "authz"]);
const NON_FINDING_GROUPS: CheckStatus[] = ["error", "skipped", "not_applicable", "safe"];

/** Faz 3 raporu (docs/PHASE3-ASAMA1.md §13). Faz 1/2 skoruyla harmanlanmaz; başlık sayıdır. */
export function Phase3Report() {
  const t = useTranslations("Phase3");
  const lang = useLocale();
  const { id } = useParams<{ id: string }>();
  const [scan, setScan] = useState<ActiveScan | null>(null);
  const [missing, setMissing] = useState(false);
  const [aborting, setAborting] = useState(false);

  const [refresh, setRefresh] = useState(0);

  // Tamamlanana kadar 2 sn'de bir yokla (ReportView ile aynı kalıp: setTimeout zinciri, iptalli)
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function poll() {
      try {
        const data = await phase3.getScan(id, lang);
        if (cancelled) return;
        setScan(data);
        if (!isFinished(data.status)) timer = setTimeout(poll, POLL_MS);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) setMissing(true);
        else timer = setTimeout(poll, POLL_MS * 2);
      }
    }
    void poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [id, lang, refresh]);

  if (missing) return <p className="py-24 text-center text-muted">{t("unavailable")}</p>;
  if (!scan) return null;

  async function abort() {
    setAborting(true);
    try {
      await phase3.abort(id, lang);
      setRefresh((n) => n + 1);
    } finally {
      setAborting(false);
    }
  }

  const running = !isFinished(scan.status);
  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-2">
        <h1 className="text-3xl font-semibold tracking-tight">{t("report.title")}</h1>
        <p className="text-sm text-muted">{t("report.target", { target: scan.target_label })}</p>
      </header>
      {running ? (
        <section className="flex flex-col gap-5 rounded-2xl border border-line bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="font-medium" role="status">
              {scan.status === "queued" ? t("report.queued") : t("report.running")}
            </p>
            <button
              type="button"
              onClick={abort}
              disabled={aborting}
              className="rounded-lg border border-sev-high px-4 py-2 text-sm font-semibold text-sev-high hover:bg-sev-high-soft disabled:opacity-60"
            >
              {aborting ? t("report.aborting") : t("report.abort")}
            </button>
          </div>
          {scan.status === "running" && (
            <RunningProgress progress={scan.progress} requests={scan.audit_summary.total} />
          )}
        </section>
      ) : (
        <FinishedReport scan={scan} />
      )}
    </div>
  );
}

/** Test sürerken müşterinin gördüğü ilerleme: çubuk, aşama listesi, o an çalışan test, istek
 * sayısı. Veri sunucudan gelir (aşama + kaçıncı test); tahmin veya sahte ilerleme yok. */
function RunningProgress({
  progress,
  requests,
}: {
  progress: ActiveProgress | null | undefined;
  requests: number;
}) {
  const t = useTranslations("Phase3.report.progress");
  const percent = progressPercent(progress);
  const active = stageIndex(progress?.stage);
  const counting =
    (progress?.stage === "checks" || progress?.stage === "authed") && (progress.total ?? 0) > 0;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <div
          role="progressbar"
          aria-label={t("label")}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-2 overflow-hidden rounded-full bg-surface-strong"
        >
          <div
            className="h-full rounded-full bg-brand transition-[width] duration-500 motion-reduce:transition-none"
            style={{ width: `${Math.max(percent, 2)}%` }}
          />
        </div>
        <p className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-sm text-muted">
          <span>
            {progress?.stage === "authed"
              ? t("authed")
              : progress?.stage
                ? t(`stages.${progress.stage}` as "stages.checks")
                : t("stages.ownership")}
          </span>
          <span className="font-mono tabular-nums">
            {counting
              ? t("count", {
                  done: Math.min((progress?.done ?? 0) + 1, progress?.total ?? 0),
                  total: progress?.total ?? 0,
                })
              : t("percent", { percent })}
          </span>
        </p>
        {progress?.pack && (
          <p className="text-sm">
            {t("current", {
              group: PACKS.has(progress.pack)
                ? t(`packs.${progress.pack}` as "packs.generic")
                : t("packs.other"),
            })}
          </p>
        )}
      </div>
      <ol className="flex flex-col gap-2 text-sm">
        {ACTIVE_STAGES.map((stage, i) => {
          const state = i < active ? "done" : i === active ? "now" : "next";
          return (
            <li key={stage} className="flex items-center gap-3">
              <span
                aria-hidden="true"
                className={`flex size-5 shrink-0 items-center justify-center rounded-full border text-[11px] ${
                  state === "done"
                    ? "border-score-good bg-score-good text-background"
                    : state === "now"
                      ? "border-brand text-brand"
                      : "border-line text-muted"
                }`}
              >
                {state === "done" ? (
                  <svg
                    viewBox="0 0 20 20"
                    className="size-3.5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.25"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M5 10.5l3 3 7-7" />
                  </svg>
                ) : (
                  i + 1
                )}
              </span>
              <span
                className={state === "next" ? "text-muted" : state === "now" ? "font-medium" : ""}
              >
                {t(`stages.${stage}` as "stages.checks")}
              </span>
            </li>
          );
        })}
      </ol>
      <p className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-xs text-muted">
        <span className="tabular-nums">{t("requests", { count: requests })}</span>
        <span>{t("note")}</span>
      </p>
    </div>
  );
}

function FinishedReport({ scan }: { scan: ActiveScan }) {
  const t = useTranslations("Phase3.report");
  const top = headline(scan);
  // Hiç uç bulunamadıysa yalnızca kök adrese genel testler yapılmıştır: "açık yok" demeyiz
  const noEndpoints = top.count === 0 && scan.summary.endpoints === 0;
  // Sitenin çağırdığı ama doğrulanmamış host'lar (ör. api.siten.com): istek atılmadı
  const offsite = scan.summary.offsite_hosts ?? [];
  // B testleri ayrı bölümde (PHASE3-ASAMA2 §7.2); burada yalnızca A
  const groups = groupResults(
    Object.fromEntries(Object.entries(scan.results).filter(([, r]) => r.level !== "B")),
  );
  // Açık bulunan testlerin güvenlik gereği denemediği alt kısımlar (ör. POST injection)
  const vulnerableNotes = groups.vulnerable.flatMap(([, r]) =>
    r.untested_texts.map((note) => `${r.title}: ${note}`),
  );
  return (
    <>
      {scan.status === "failed" && (
        <p role="alert" className="rounded-xl bg-sev-high-soft p-4 text-sev-high">
          {t("failed")}
        </p>
      )}
      {scan.abort_reason && scan.status !== "failed" && (
        <p role="status" className="rounded-xl bg-sev-medium-soft p-4 text-sev-medium">
          {t("stopped", { reason: scan.abort_reason_text ?? scan.abort_reason })}
        </p>
      )}
      <section className="flex flex-col gap-3 rounded-2xl border border-line bg-background p-6">
        <h2 className="text-2xl font-semibold">
          {noEndpoints ? t("headlineNoEndpoints") : t("headline", { count: top.count })}
        </h2>
        {noEndpoints && <p className="text-sm">{t("headlineNoEndpointsNote")}</p>}
        {offsite.length > 0 && (
          <p className="rounded-xl bg-sev-medium-soft p-3 text-sm text-sev-medium">
            {t("offsiteHosts", { hosts: offsite.join(", "), count: offsite.length })}
          </p>
        )}
        {top.bySeverity.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {top.bySeverity.map(([severity, n]) => (
              <span key={severity} className="flex items-center gap-1.5 text-sm">
                <SeverityBadge severity={severity} /> × {n}
              </span>
            ))}
          </div>
        )}
        {top.count > 0 && <p className="text-sm text-muted">{t("headlineNote")}</p>}
      </section>

      {scan.surface && scan.surface.hosts.length > 0 && (
        <BackendSurfaceMap surface={scan.surface} />
      )}

      {scan.findings.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-xl font-semibold">{t("findings")}</h2>
          {scan.findings.map((finding, i) => (
            <FindingCard key={`${finding.check_id}-${i}`} finding={finding} defaultOpen={i === 0} />
          ))}
        </section>
      )}

      {vulnerableNotes.length > 0 && (
        <section className="flex flex-col gap-1 text-sm text-muted">
          <h3 className="font-semibold">{t("untestedNotes")}</h3>
          <ul className="flex flex-col gap-0.5">
            {vulnerableNotes.map((note) => (
              <li key={note}>• {note}</li>
            ))}
          </ul>
        </section>
      )}

      {NON_FINDING_GROUPS.map((status) =>
        groups[status].length > 0 ? (
          <ResultGroup key={status} status={status} items={groups[status]} />
        ) : null,
      )}

      {scan.level !== "A+B" && (
        <section className="flex flex-col gap-2 rounded-2xl border border-brand/40 bg-brand-soft p-5">
          <h2 className="font-semibold text-brand">{t("levelBTitle")}</h2>
          <p className="text-sm">{t("levelB")}</p>
        </section>
      )}
      {scan.level_b && <LevelBSection scan={scan} levelB={scan.level_b} />}

      <AuditSummary scan={scan} />
    </>
  );
}

function ResultGroup({ status, items }: { status: CheckStatus; items: [string, ActiveResult][] }) {
  const t = useTranslations("Phase3.report");
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">
        {t(`groups.${status}` as "groups.safe")} ({items.length})
      </h2>
      {status === "skipped" && <p className="text-sm text-muted">{t("skippedHint")}</p>}
      <ul className="flex flex-col divide-y divide-line rounded-2xl border border-line">
        {items.map(([id, result]) => (
          <li key={id} className="flex flex-col gap-1 px-4 py-3 text-sm">
            <span className="font-medium">{result.title}</span>
            {result.reason_text && <span className="text-muted">{result.reason_text}</span>}
            {result.untested_texts.map((note) => (
              <span key={note} className="text-xs text-muted">
                • {note}
              </span>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

function AuditSummary({ scan }: { scan: ActiveScan }) {
  const t = useTranslations("Phase3.report");
  const scope = scopeList(scan.scope);
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5 text-sm">
      <h2 className="text-lg font-semibold">{t("auditTitle")}</h2>
      <p>{t("requests", { count: scan.audit_summary.total })}</p>
      <div className="flex flex-col gap-1">
        <p>{t("scope")}</p>
        <ul className="flex flex-col gap-0.5 font-mono text-xs break-all">
          {scope.map((entry) => (
            <li key={entry}>{entry}</li>
          ))}
        </ul>
      </div>
      {(scan.mutations.created ?? 0) > 0 && (
        <p>
          {t("sentinels", {
            created: scan.mutations.created ?? 0,
            cleaned: scan.mutations.cleaned ?? 0,
          })}
        </p>
      )}
      {scan.orphans.length > 0 && (
        <div className="flex flex-col gap-2 rounded-xl border border-sev-high/40 bg-background p-4">
          <h3 className="font-semibold text-sev-high">{t("orphansTitle")}</h3>
          <p>{t("orphansHelp")}</p>
          <ul className="flex flex-col gap-2 font-mono text-xs break-all">
            {scan.orphans.map((orphan) => (
              <li key={orphan.sentinel} className="flex flex-col gap-0.5">
                <span>{orphan.sentinel}</span>
                <span>
                  {t("where")}: {orphan.target_ref}
                </span>
                {orphan.record_id && (
                  <span>
                    {t("record")}: {orphan.record_id}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function LevelBSection({ scan, levelB }: { scan: ActiveScan; levelB: LevelB }) {
  const t = useTranslations("Phase3.report.b");
  const lang = useLocale();
  const router = useRouter();
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState("");
  const results = levelBResults(scan);
  const notRun = levelB.state !== "ran";
  const until = levelB.retry.until
    ? new Date(levelB.retry.until).toLocaleDateString(lang, { dateStyle: "long" })
    : "";

  async function start(setupId: string | null) {
    if (!setupId) return;
    try {
      const { scan_id } = await phase3.retryB(scan.scan_id, setupId, lang);
      router.push(`/phase3/report/${scan_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message || err.code : String(err));
    }
  }

  return (
    <section
      className={`flex flex-col gap-3 rounded-2xl border p-5 ${notRun ? "border-sev-medium bg-sev-medium-soft" : "border-line bg-background"}`}
    >
      <h2 className="text-xl font-semibold">{t("title")}</h2>
      {notRun ? (
        <>
          <p className="font-medium">
            {t(levelB.state === "user_skipped" ? "userSkipped" : "notRun")}
          </p>
          <p className="text-sm">{t("notSafe")}</p>
        </>
      ) : (
        <p className="text-sm">{t("ran", { ran: levelB.ran, vulnerable: levelB.vulnerable })}</p>
      )}
      {levelB.reason_texts.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
          {levelB.reason_texts.map((text) => (
            <li key={text}>• {text}</li>
          ))}
        </ul>
      )}
      {results.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
          {results.map(([id, r]) => (
            <li key={id} className="flex flex-wrap gap-2">
              <span className="font-medium">{r.title}</span>
              <span className="text-muted">— {r.status_text}</span>
            </li>
          ))}
        </ul>
      )}
      {levelB.retry.scan_id && (
        <Link
          href={`/phase3/report/${levelB.retry.scan_id}`}
          className="text-sm font-semibold text-brand underline"
        >
          {t("retryReport")}
        </Link>
      )}
      {levelB.retry.eligible && scan.verification_id && (
        <div className="flex flex-col gap-2 rounded-xl bg-background p-4">
          <p className="font-medium">{t("retryTitle", { until })}</p>
          <p className="text-sm text-muted">{t("retryHow")}</p>
          {retrying ? (
            <SessionsStep
              verificationId={scan.verification_id}
              abOnly
              onDone={(_level, setupId) => void start(setupId)}
            />
          ) : (
            <button
              type="button"
              onClick={() => setRetrying(true)}
              className="self-start rounded-xl bg-brand px-4 py-3 text-sm font-semibold text-brand-contrast hover:bg-brand-strong"
            >
              {t("retryStart")}
            </button>
          )}
          {error && (
            <p role="alert" className="text-sm text-sev-high">
              {error}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
