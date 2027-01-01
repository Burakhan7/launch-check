import type { Metadata } from "next";
import { getFormatter, getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import { legalInfo } from "@/lib/legal";
import { pageMetadata } from "@/lib/seo";
import { CONTACT_EMAIL, CONTACT_URL } from "@/lib/site";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  return pageMetadata("terms", await rootLocale(), {
    title: t("termsTitle"),
    description: t("termsDescription"),
  });
}

const SECTIONS = ["service", "allowed", "reports", "liability", "changes", "law"] as const;
const MISUSE = ["attack", "bulk", "block"] as const;

export default async function TermsPage() {
  const t = await getTranslations("Terms");
  const tp = await getTranslations("Privacy");
  const legal = legalInfo(await rootLocale());
  const format = await getFormatter();
  return (
    <article className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-4 py-12">
      <header className="flex flex-col gap-3">
        <h1 className="text-3xl font-semibold">{t("title")}</h1>
        <p className="text-lg text-muted">{t("intro")}</p>
        <p className="text-xs text-muted">
          {tp("updated", { date: format.dateTime(new Date(legal.updated), { dateStyle: "long" }) })}
        </p>
      </header>

      {SECTIONS.slice(0, 2).map((key) => (
        <Block key={key} title={t(`${key}Title`)} text={t(key)} />
      ))}
      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-semibold">{t("misuseTitle")}</h2>
        <ul className="flex list-disc flex-col gap-2 pl-5 text-muted">
          {MISUSE.map((key) => (
            <li key={key}>{t(`misuse.${key}`)}</li>
          ))}
        </ul>
      </section>
      {SECTIONS.slice(2).map((key) => (
        <Block key={key} title={t(`${key}Title`)} text={t(key)} />
      ))}
      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-semibold">{t("contactTitle")}</h2>
        <p className="text-muted">
          {t("contact")}{" "}
          <a
            href={CONTACT_URL}
            className="font-medium text-brand underline-offset-4 hover:underline"
          >
            {CONTACT_EMAIL}
          </a>
          {" · "}
          {legal.controllerName} ({legal.brand}), {legal.address}
        </p>
      </section>
    </article>
  );
}

function Block({ title, text }: { title: string; text: string }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xl font-semibold">{title}</h2>
      <p className="text-muted">{text}</p>
    </section>
  );
}
