import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import type { ReactNode } from "react";
import { pageMetadata } from "@/lib/seo";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  return pageMetadata("cookies", await rootLocale(), {
    title: t("cookiesTitle"),
    description: t("cookiesDescription"),
  });
}

/** Çerez ve tarayıcı depolama aydınlatması (PHASE3-UYUM U4). Liste koddan doğrulandı:
 * NEXT_LOCALE (next-intl) tek çerez; localStorage'da lc-theme ve plan işaretleri. Yeni bir
 * çerez/depolama anahtarı eklenirse tests/legal.test.ts bu sayfayla eşleştirir. */
export default async function CookiesPage() {
  const t = await getTranslations("Cookies");
  return (
    <article className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-4 py-12">
      <header className="flex flex-col gap-3">
        <h1 className="text-3xl font-semibold">{t("title")}</h1>
        <p className="text-lg text-muted">{t("intro")}</p>
      </header>
      <Section title={t("cookieTitle")}>
        <p>{t("cookie")}</p>
      </Section>
      <Section title={t("storageTitle")}>
        <p>{t("storageIntro")}</p>
        <ul className="flex list-disc flex-col gap-2 pl-5">
          <li>{t("storage.theme")}</li>
          <li>{t("storage.plan")}</li>
          <li>{t("storage.verification")}</li>
        </ul>
      </Section>
      <Section title={t("serverTitle")}>
        <p>{t("server")}</p>
      </Section>
      <Section title={t("clearTitle")}>
        <p>{t("clear")}</p>
      </Section>
    </article>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2 text-muted">
      <h2 className="text-xl font-semibold text-foreground">{title}</h2>
      {children}
    </section>
  );
}
