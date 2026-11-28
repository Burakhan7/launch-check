import type { MetadataRoute } from "next";
import { hasSampleReport } from "@/lib/sampleReport";
import { absoluteUrl, PAGES, type PageKey } from "@/lib/seo";

/** Herkese açık sayfalar; her biri TR/EN alternatifleriyle. Raporlar (noindex, 7 gün) girmez. */
export default function sitemap(): MetadataRoute.Sitemap {
  const pages = (Object.keys(PAGES) as PageKey[]).filter(
    (page) => page !== "sample" || hasSampleReport(),
  );
  return pages.flatMap((page) =>
    (["tr", "en"] as const).map((locale) => ({
      url: absoluteUrl(PAGES[page][locale]),
      alternates: {
        languages: { tr: absoluteUrl(PAGES[page].tr), en: absoluteUrl(PAGES[page].en) },
      },
      priority: page === "home" ? 1 : 0.5,
    })),
  );
}
