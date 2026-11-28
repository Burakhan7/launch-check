import type { ScanReport } from "./api";
import data from "../content/sample-report/data.json";

/** Örnek rapor verisi (PRE_PHASE3 A2): demo sitenin gerçek taramasından `scripts/export_sample_report.py`
 * ile üretilir; ekran görüntüleri `public/sample-report/` altındadır. Statik import: standalone
 * derlemeye girer ve 7 günlük silmeye tabi değildir. Henüz üretilmediyse dil değerleri `null`. */
export type SampleReportData = {
  site: string;
  generatedAt: string;
  phase1: ScanReport;
  deep: ScanReport;
};

type RawFile = {
  generated_at: string | null;
  site: string | null;
  tr: { phase1: ScanReport; deep: ScanReport } | null;
  en: { phase1: ScanReport; deep: ScanReport } | null;
};

const raw = data as unknown as RawFile;

export function sampleReport(locale: string): SampleReportData | null {
  const entry = locale === "en" ? raw.en : raw.tr;
  if (!entry || !raw.site || !raw.generated_at) return null;
  return { site: raw.site, generatedAt: raw.generated_at, ...entry };
}

export function hasSampleReport(): boolean {
  return sampleReport("tr") !== null && sampleReport("en") !== null;
}
