import type { Metadata } from "next";
import { SITE_URL } from "./site";

/** Sayfa adı → dil başına yol. Paylaşım görselleri `public/og/<sayfa>-<dil>.png` (1200×630). */
export const PAGES = {
  home: { tr: "/tr", en: "/en" },
  privacy: { tr: "/tr/privacy", en: "/en/privacy" },
  bot: { tr: "/tr/bot", en: "/en/bot" },
  terms: { tr: "/tr/terms", en: "/en/terms" },
  contact: { tr: "/tr/contact", en: "/en/contact" },
  cookies: { tr: "/tr/cookies", en: "/en/cookies" },
  sample: { tr: "/tr/ornek-rapor", en: "/en/sample-report" },
} as const;

export type PageKey = keyof typeof PAGES;
type Locale = "tr" | "en";

const OG_LOCALE: Record<Locale, string> = { tr: "tr_TR", en: "en_US" };

export function absoluteUrl(path: string): string {
  return `${SITE_URL}${path}`;
}

export function ogImagePath(page: PageKey, locale: Locale): string {
  return `/og/${page}-${locale}.png`;
}

/** Her sayfanın kendi canonical'ı, TR/EN hreflang alternatifleri (x-default: TR), Open Graph ve
 * Twitter kartı. Göreli yollar layout'taki `metadataBase` ile mutlak adrese çevrilir. */
export function pageMetadata(
  page: PageKey,
  locale: string,
  { title, description }: { title: string; description: string },
): Metadata {
  const lang: Locale = locale === "en" ? "en" : "tr";
  const paths = PAGES[page];
  const image = { url: ogImagePath(page, lang), width: 1200, height: 630, alt: title };
  return {
    title,
    description,
    alternates: {
      canonical: paths[lang],
      languages: { tr: paths.tr, en: paths.en, "x-default": paths.tr },
    },
    openGraph: {
      type: "website",
      siteName: "Launch Check",
      locale: OG_LOCALE[lang],
      alternateLocale: [OG_LOCALE[lang === "tr" ? "en" : "tr"]],
      url: paths[lang],
      title,
      description,
      images: [image],
    },
    twitter: { card: "summary_large_image", title, description, images: [image.url] },
  };
}
