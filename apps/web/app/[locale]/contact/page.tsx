import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import type { ReactNode } from "react";
import { Link } from "@/i18n/navigation";
import { legalInfo } from "@/lib/legal";
import { pageMetadata } from "@/lib/seo";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  return pageMetadata("contact", await rootLocale(), {
    title: t("contactTitle"),
    description: t("contactDescription"),
  });
}

/** İletişim (PHASE3-UYUM U2): veri sorumlusu kimliği ve e-posta; form yok (karar: yalnızca
 * e-posta, spam koruması ve ayrı aydınlatma gerektirmesin). Bilgiler content/legal.json'dan. */
export default async function ContactPage() {
  const t = await getTranslations("Contact");
  const tp = await getTranslations("Privacy");
  const legal = legalInfo(await rootLocale());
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
      </header>
      <Card title={t("controllerTitle")}>
        <p>
          {tp("controller", {
            name: legal.controllerName,
            type: tp(`controllerType.${legal.controllerType}`),
            brand: legal.brand,
            address: legal.address,
          })}
        </p>
        {legal.verbis.registered && <p>{tp("verbis", { number: legal.verbis.number })}</p>}
      </Card>
      <Card title={t("emailTitle")}>
        <p>{mail(legal.email)}</p>
      </Card>
      <Card title={t("kvkkTitle")}>
        <p>{mail(legal.kvkkEmail)}</p>
        <p>
          <Link href="/privacy" className="underline-offset-4 hover:underline">
            {t("kvkk", { days: legal.responseDays })}
          </Link>
        </p>
      </Card>
      {legal.phone && (
        <Card title={t("phoneTitle")}>
          <p>{legal.phone}</p>
        </Card>
      )}
    </article>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-5 text-muted">
      <h2 className="font-semibold text-foreground">{title}</h2>
      {children}
    </section>
  );
}
