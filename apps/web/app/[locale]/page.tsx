import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import { ScanForm } from "@/components/ScanForm";
import { Link } from "@/i18n/navigation";
import { hasSampleReport } from "@/lib/sampleReport";
import { PAGES, pageMetadata } from "@/lib/seo";

const QUICK_KEYS = ["secrets", "files", "security", "launch", "apk"] as const;
const DEEP_KEYS = ["render", "speed", "external", "privacy", "funnel", "benchmark"] as const;
const HOW_KEYS = ["one", "two", "three"] as const;

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  return pageMetadata("home", await rootLocale(), {
    title: t("title"),
    description: t("description"),
  });
}

export default async function HomePage() {
  const t = await getTranslations("Home");
  const ts = await getTranslations("Sample");
  const locale = (await rootLocale()) === "en" ? "en" : "tr";
  return (
    <div className="hero-glow">
      <section className="mx-auto flex w-full max-w-3xl flex-col items-center gap-6 px-4 pt-14 pb-10 text-center sm:pt-20">
        <span className="rounded-full bg-brand-soft px-3 py-1 text-xs font-semibold text-brand">
          {t("badge")}
        </span>
        <h1 className="text-4xl font-bold tracking-tight text-balance sm:text-5xl">{t("title")}</h1>
        <p className="max-w-2xl text-lg text-pretty text-muted">{t("subtitle")}</p>
        <div className="mt-2 w-full text-left">
          <ScanForm />
        </div>
        {hasSampleReport() && (
          <a
            href={PAGES.sample[locale]}
            className="text-sm font-semibold text-brand underline-offset-4 hover:underline"
          >
            {ts("homeLink")} →
          </a>
        )}
        <p className="text-sm text-muted">
          {t("privacyNote")}{" "}
          <Link
            href="/privacy"
            className="font-medium text-brand underline-offset-4 hover:underline"
          >
            {t("privacyLink")}
          </Link>
        </p>
      </section>

      <section
        aria-labelledby="phases-title"
        className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 pb-14"
      >
        <div className="flex flex-col gap-2 text-center">
          <h2 id="phases-title" className="text-2xl font-semibold">
            {t("phasesTitle")}
          </h2>
          <p className="mx-auto max-w-2xl text-pretty text-muted">{t("phasesIntro")}</p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <PhaseCard
            title={t("quick.title")}
            time={t("quick.time")}
            items={QUICK_KEYS.map((key) => t(`quick.items.${key}`))}
          />
          <PhaseCard
            title={t("deep.title")}
            time={t("deep.time")}
            items={DEEP_KEYS.map((key) => t(`deep.items.${key}`))}
            note={t("deepNote")}
            highlight
          />
        </div>
        <p className="text-center text-sm text-muted">{t("phase3")}</p>
      </section>

      <section className="mx-auto w-full max-w-3xl px-4 pb-20">
        <h2 className="mb-4 text-xl font-semibold">{t("howTitle")}</h2>
        <ol className="grid gap-3">
          {HOW_KEYS.map((key, i) => (
            <li key={key} className="flex items-start gap-3 rounded-2xl border border-line p-4">
              {/* Numara CSS ile çizilir: metne yapışmaz ("21-2 dakika"), ekran okuyucu "Adım 2:" duyar */}
              <span
                aria-hidden="true"
                data-step={i + 1}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-brand-contrast before:content-[attr(data-step)]"
              />
              <span className="text-sm">
                <span className="sr-only">{t("step", { n: i + 1 })} </span>
                {t(`how.${key}`)}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function PhaseCard({
  title,
  time,
  items,
  note,
  highlight = false,
}: {
  title: string;
  time: string;
  items: string[];
  note?: string;
  highlight?: boolean;
}) {
  return (
    <article
      className={`flex flex-col gap-4 rounded-2xl border p-5 ${highlight ? "border-brand bg-brand-soft/40" : "border-line bg-surface"}`}
    >
      <header className="flex flex-col gap-1">
        <h3 className="text-lg font-semibold">{title}</h3>
        <p className="text-sm font-medium text-brand">{time}</p>
      </header>
      <ul className="grid gap-2">
        {items.map((item) => (
          <li key={item} className="flex gap-3 text-sm">
            <CheckIcon />
            <span>{item}</span>
          </li>
        ))}
      </ul>
      {note && <p className="mt-auto text-xs text-muted">{note}</p>}
    </article>
  );
}

function CheckIcon() {
  return (
    <svg
      viewBox="0 0 20 20"
      className="mt-0.5 h-5 w-5 shrink-0 text-brand"
      fill="currentColor"
      aria-hidden="true"
    >
      <path
        fillRule="evenodd"
        d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.7-9.3a1 1 0 00-1.4-1.4L9 10.6 7.7 9.3a1 1 0 00-1.4 1.4l2 2a1 1 0 001.4 0l4-4z"
        clipRule="evenodd"
      />
    </svg>
  );
}
