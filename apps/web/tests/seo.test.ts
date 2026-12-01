import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import en from "../messages/en.json";
import tr from "../messages/tr.json";
import { PAGES, ogImagePath, pageMetadata, type PageKey } from "../lib/seo";

const KEYS = Object.keys(PAGES) as PageKey[];
const META: Record<PageKey, [string, string]> = {
  home: ["title", "description"],
  privacy: ["privacyTitle", "privacyDescription"],
  bot: ["botTitle", "botDescription"],
  terms: ["termsTitle", "termsDescription"],
  contact: ["contactTitle", "contactDescription"],
  cookies: ["cookiesTitle", "cookiesDescription"],
  sample: ["sampleTitle", "sampleDescription"],
};

describe("sayfa meta verisi (PRE_PHASE3 A3)", () => {
  it.each(["tr", "en"] as const)(
    "%s: canonical kendi adresi, hreflang iki dil + x-default",
    (lang) => {
      for (const page of KEYS) {
        const meta = pageMetadata(page, lang, { title: "T", description: "D" });
        expect(meta.alternates?.canonical).toBe(PAGES[page][lang]);
        expect(meta.alternates?.languages).toEqual({
          tr: PAGES[page].tr,
          en: PAGES[page].en,
          "x-default": PAGES[page].tr,
        });
        expect(meta.openGraph?.url).toBe(PAGES[page][lang]);
        expect(meta.twitter).toMatchObject({ card: "summary_large_image" });
        expect(meta.openGraph?.images).toEqual([
          { url: ogImagePath(page, lang), width: 1200, height: 630, alt: "T" },
        ]);
      }
    },
  );

  it("her sayfanın ve dilin paylaşım görseli repoda var (1200×630 PNG)", () => {
    for (const page of KEYS) {
      for (const lang of ["tr", "en"] as const) {
        const file = join(__dirname, "..", "public", ogImagePath(page, lang));
        expect(existsSync(file), file).toBe(true);
      }
    }
  });

  it.each([
    ["tr", tr],
    ["en", en],
  ] as const)("%s: başlık ve açıklamalar sayfalar arasında tekrarlanmıyor", (_lang, msgs) => {
    const meta = msgs.Meta as Record<string, string>;
    const titles = KEYS.map((page) => meta[META[page][0]]);
    const descriptions = KEYS.map((page) => meta[META[page][1]]);
    for (const value of [...titles, ...descriptions]) expect(value?.length).toBeGreaterThan(10);
    expect(new Set(titles).size).toBe(KEYS.length);
    expect(new Set(descriptions).size).toBe(KEYS.length);
  });
});
