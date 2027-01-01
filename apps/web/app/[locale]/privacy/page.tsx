import type { Metadata } from "next";
import { getFormatter, getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import type { ReactNode } from "react";
import { Link } from "@/i18n/navigation";
import { legalInfo } from "@/lib/legal";
import { pageMetadata } from "@/lib/seo";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  return pageMetadata("privacy", await rootLocale(), {
    title: t("privacyTitle"),
    description: t("privacyDescription"),
  });
}

const FREE = ["report", "evidence", "apk", "rate", "screenshots"] as const;
const ACTIVE = ["consent", "ownership", "sessions", "evidence"] as const;
const NOT_STORED = ["account", "filename", "secrets", "password"] as const;
const RIGHTS = [
  "learn",
  "info",
  "purpose",
  "recipients",
  "correct",
  "delete",
  "notify",
  "object",
  "damages",
] as const;
const CREDITS = [
  "easyprivacy",
  "retire",
  "axe",
  "takeover",
  "majestic",
  "playwright",
  "rareui",
] as const;

/** KVKK m.10 aydınlatma metni (PHASE3-UYUM U3). Kimlik, süreler ve üçüncü taraflar
 * content/legal.json'dan (tek kaynak); süreler backend sabitleriyle testte eşleştirilir. */
export default async function PrivacyPage() {
  const t = await getTranslations("Privacy");
  const locale = await rootLocale();
  const legal = legalInfo(locale);
  const format = await getFormatter();
  const mail = (email: string) => (
    <a
      href={`mailto:${email}`}
      className="font-medium text-brand underline-offset-4 hover:underline"
    >
      {email}
    </a>
  );
  return (
    <article className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-4 py-12">
      <header className="flex flex-col gap-3">
        <h1 className="text-3xl font-semibold">{t("title")}</h1>
        <p className="text-lg text-muted">{t("intro")}</p>
        <p className="text-xs text-muted">
          {t("updated", { date: format.dateTime(new Date(legal.updated), { dateStyle: "long" }) })}
        </p>
      </header>

      <Section title={t("controllerTitle")}>
        <p>
          {t("controller", {
            name: legal.controllerName,
            type: t(`controllerType.${legal.controllerType}`),
            brand: legal.brand,
            address: legal.address,
          })}
        </p>
        <p>
          {t("controllerEmail")} {mail(legal.email)}
        </p>
        {legal.verbis.registered && <p>{t("verbis", { number: legal.verbis.number })}</p>}
      </Section>

      <Section title={t("dataTitle")}>
        <h3 className="font-semibold text-foreground">{t("freeTitle")}</h3>
        <List items={FREE.map((key) => t(`free.${key}`))} />
        <h3 className="font-semibold text-foreground">{t("activeTitle")}</h3>
        <List items={ACTIVE.map((key) => t(`active.${key}`))} />
        <h3 className="font-semibold text-foreground">{t("basisTitle")}</h3>
        <p>{t("basis")}</p>
        <h3 className="font-semibold text-foreground">{t("notStoredTitle")}</h3>
        <List items={NOT_STORED.map((key) => t(`notStored.${key}`))} />
      </Section>

      <Section title={t("retentionTitle")}>
        <List
          items={[
            t("retention.report", { days: legal.retention.reportDays }),
            t("retention.consent", { days: legal.retention.consentDays }),
            t("retention.session", { minutes: legal.retention.sessionMaxMinutes }),
            t("retention.password", { seconds: legal.retention.passwordMaxSeconds }),
            t("retention.apk"),
            t("retention.backup", { days: legal.retention.backupDays }),
          ]}
        />
        <p>{t("retention.link")}</p>
      </Section>

      <Section title={t("scanTitle")}>
        <p>{t("scan")}</p>
      </Section>

      <Section title={t("transferTitle")}>
        <p>{t("hosting", { provider: legal.hostingProvider, country: legal.hostingCountry })}</p>
        <p>{t("transferBasis", { basis: legal.transferBasis })}</p>
        <p>{t("thirdIntro")}</p>
        <List items={legal.thirdParties.map((party) => t("thirdRow", { ...party }))} />
        <p>{t("ai")}</p>
      </Section>

      <Section title={t("rightsTitle")}>
        <p>{t("rightsIntro")}</p>
        <List items={RIGHTS.map((key) => t(`rights.${key}`))} />
      </Section>

      <Section title={t("applyTitle")}>
        <p>{t("apply", { days: legal.responseDays })}</p>
        <p>
          {t("applyEmail")} {mail(legal.kvkkEmail)}
        </p>
        <p>
          <Link
            href="/cookies"
            className="font-medium text-brand underline-offset-4 hover:underline"
          >
            {t("cookies")}
          </Link>
        </p>
      </Section>

      <Section title={t("creditsTitle")}>
        <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
          {CREDITS.map((key) => (
            <li key={key}>{t(`credits.${key}`)}</li>
          ))}
        </ul>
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

function List({ items }: { items: string[] }) {
  return (
    <ul className="flex list-disc flex-col gap-2 pl-5">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}
