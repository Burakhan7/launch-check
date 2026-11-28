import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import { SampleReport } from "@/components/report/SampleReport";
import { sampleReport } from "@/lib/sampleReport";
import { pageMetadata } from "@/lib/seo";

// TR adresi /tr/ornek-rapor, EN adresi /en/sample-report. Diğer iki birleşim de çalışır ama
// canonical her zaman dilin kendi adresini gösterir (yinelenen içerik sayılmaz).
export async function generateMetadata(): Promise<Metadata> {
  const locale = await rootLocale();
  const t = await getTranslations("Meta");
  return pageMetadata("sample", locale, {
    title: t("sampleTitle"),
    description: t("sampleDescription"),
  });
}

export default async function SampleReportPage() {
  const data = sampleReport(await rootLocale());
  if (!data) notFound();
  return <SampleReport {...data} />;
}
