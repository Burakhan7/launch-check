"use client";

import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { useRouter } from "@/i18n/navigation";
import { ApiError, request, type ScanReport } from "@/lib/api";

/** APK raporundan sunucu taraması: API modunda başlar, iki rapor birbirine bağlanır. */
export function startBackendScan(url: string, lang: string, apkScanId: string) {
  return request<{ scan_id: string }>(`/api/scans/web?lang=${lang}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ url, apk_scan_id: apkScanId }),
  });
}

/** APK raporu: uygulamanın konuştuğu (sahibine ait olabilecek) sunucular, tek tıkla API modunda
 *  taranır. Liste API'den gelir; bilinen servisler (Google, Firebase, Supabase...) elenmiştir. */
export function BackendHosts({ report }: { report: ScanReport }) {
  const t = useTranslations("BackendHosts");
  const te = useTranslations("Errors");
  const locale = useLocale();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hosts = ((report.meta.backend_hosts as string[] | undefined) ?? []).filter(Boolean);
  if (report.status !== "done" || hosts.length === 0) return null;

  async function scan(host: string) {
    setBusy(host);
    setError(null);
    try {
      const { scan_id } = await startBackendScan(`https://${host}`, locale, report.scan_id);
      router.push(`/report/${scan_id}`);
    } catch (err) {
      setError(err instanceof ApiError && err.message ? err.message : te("generic"));
      setBusy(null);
    }
  }

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-5">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t("title")}</h2>
        <p className="text-sm text-muted">{t("text")}</p>
      </div>
      <ul className="flex flex-col gap-2">
        {hosts.map((host) => (
          <li
            key={host}
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line px-4 py-3"
          >
            <span className="min-w-0 truncate font-mono text-sm" title={host}>
              {host}
            </span>
            <button
              type="button"
              onClick={() => scan(host)}
              disabled={busy !== null}
              className="rounded-xl bg-brand px-4 py-1.5 text-sm font-semibold text-brand-contrast hover:bg-brand-strong disabled:opacity-70"
            >
              {busy === host ? t("starting") : t("scan")}
            </button>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted">{t("note")}</p>
      {error && (
        <p role="alert" className="text-sm text-sev-critical">
          {error}
        </p>
      )}
    </section>
  );
}
