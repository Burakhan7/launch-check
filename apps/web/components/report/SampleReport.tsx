"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/navigation";
import type { ScanReport } from "@/lib/api";
import { SampleReportProvider } from "@/lib/reportMode";
import { DeepReport } from "../deep/DeepReport";
import { ReportBody } from "./ReportView";

type Tab = "deep" | "quick";

/** Örnek rapor: canlı rapor bileşenleri sabit veriyle, örnek kipte (düğmeler kapalı). */
export function SampleReport({
  site,
  generatedAt,
  phase1,
  deep,
}: {
  site: string;
  generatedAt: string;
  phase1: ScanReport;
  deep: ScanReport;
}) {
  const t = useTranslations("Sample");
  const format = useFormatter();
  const [tab, setTab] = useState<Tab>("deep");
  const tabs: [Tab, string][] = [
    ["deep", t("tabDeep")],
    ["quick", t("tabQuick")],
  ];

  return (
    <SampleReportProvider assetBase="/sample-report">
      <div className="mx-auto flex w-full max-w-4xl flex-col gap-4 px-4 pt-10">
        <span className="w-fit rounded-md bg-brand-soft px-3 py-1 text-xs font-semibold text-brand">
          {t("badge")}
        </span>
        <h1 className="text-3xl font-semibold tracking-tight text-balance">{t("title")}</h1>
        <p className="text-pretty text-muted">{t("intro", { site })}</p>
        <p className="text-xs text-muted">
          {t("scannedAt", { date: format.dateTime(new Date(generatedAt), { dateStyle: "long" }) })}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <div role="tablist" aria-label={t("tabsLabel")} className="flex gap-2">
            {tabs.map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                id={`sample-tab-${key}`}
                aria-selected={tab === key}
                aria-controls="sample-panel"
                onClick={() => setTab(key)}
                className={`rounded-xl px-4 py-2 text-sm font-semibold ${
                  tab === key
                    ? "bg-brand text-brand-contrast"
                    : "border border-line text-foreground hover:border-brand"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <Link
            href="/"
            className="ml-auto text-sm font-semibold text-brand underline-offset-4 hover:underline"
          >
            {t("cta")}
          </Link>
        </div>
      </div>
      <div id="sample-panel" role="tabpanel" aria-labelledby={`sample-tab-${tab}`}>
        {tab === "deep" ? <DeepReport report={deep} /> : <ReportBody report={phase1} />}
      </div>
    </SampleReportProvider>
  );
}
