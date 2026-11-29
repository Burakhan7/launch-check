"use client";

import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { FindingCard, SeverityBadge } from "@/components/report/FindingCard";
import { ApiError } from "@/lib/api";
import {
  type ActiveResult,
  type ActiveScan,
  type CheckStatus,
  groupResults,
  headline,
  isFinished,
  phase3,
  scopeList,
} from "@/lib/phase3";

const POLL_MS = 2000;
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
        <h1 className="text-3xl font-bold tracking-tight">{t("report.title")}</h1>
        <p className="text-sm text-muted">{t("report.target", { target: scan.target_label })}</p>
      </header>
      {running ? (
        <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-5">
          <p className="font-medium" role="status">
            {scan.status === "queued" ? t("report.queued") : t("report.running")}
          </p>
          <button
            type="button"
            onClick={abort}
            disabled={aborting}
            className="rounded-xl border border-sev-high px-4 py-2 text-sm font-semibold text-sev-high hover:bg-sev-high-soft disabled:opacity-60"
          >
            {aborting ? t("report.aborting") : t("report.abort")}
          </button>
        </section>
      ) : (
        <FinishedReport scan={scan} />
      )}
    </div>
  );
}

function FinishedReport({ scan }: { scan: ActiveScan }) {
  const t = useTranslations("Phase3.report");
  const top = headline(scan);
  const groups = groupResults(scan.results);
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
        <h2 className="text-2xl font-bold">{t("headline", { count: top.count })}</h2>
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
