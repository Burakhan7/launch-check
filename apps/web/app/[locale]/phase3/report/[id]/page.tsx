import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";
import { Phase3Report } from "@/components/phase3/Phase3Report";

// Kullanıcı raporları arama motorlarında çıkmamalı (AGENTS.md §14).
export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Phase3");
  return {
    title: t("reportMetaTitle"),
    robots: { index: false, follow: false, nocache: true },
    referrer: "no-referrer",
  };
}

export default function Phase3ReportPage() {
  return (
    <div className="mx-auto w-full max-w-4xl px-4 py-10">
      <Suspense fallback={null}>
        <Phase3Report />
      </Suspense>
    </div>
  );
}
