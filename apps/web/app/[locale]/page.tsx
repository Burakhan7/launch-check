import type { Metadata } from "next";
import type { ReactNode } from "react";
import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import { ScanForm } from "@/components/ScanForm";
import { Link } from "@/i18n/navigation";
import type { Finding, ScoreLabel, Severity } from "@/lib/api";
import { sampleReport } from "@/lib/sampleReport";
import { PAGES, pageMetadata } from "@/lib/seo";

const TRUST_KEYS = ["noSignup", "public", "apk", "reports"] as const;
const STAT_KEYS = ["checks", "quick", "gate", "retention"] as const;
const WHY_KEYS = ["security", "visibility", "sales"] as const;
const HOW_KEYS = ["paste", "quick", "deep", "fix", "rescan"] as const;
const QUICK_KEYS = ["secrets", "files", "security", "launch", "apk"] as const;
const DEEP_KEYS = ["render", "speed", "external", "privacy", "funnel", "benchmark"] as const;
const TRUST_CARD_KEYS = ["passive", "deletion", "gate"] as const;
const FAQ_KEYS = ["free", "harm", "tools", "data", "after", "deep"] as const;
/** Önizlemede her kategoriden bir bulgu: ürünün sadece güvenliğe bakmadığı görünsün */
const PREVIEW_CATEGORIES = ["security", "prod_readiness", "conversion"] as const;
const PREVIEW_SCORES = ["security", "prod_readiness", "performance", "conversion"] as const;

const SEV_BADGE: Record<Severity, string> = {
  critical: "bg-sev-critical-soft text-sev-critical",
  high: "bg-sev-high-soft text-sev-high",
  medium: "bg-sev-medium-soft text-sev-medium",
  low: "bg-sev-low-soft text-sev-low",
  info: "bg-sev-info-soft text-sev-info",
};

const SCORE_LABEL_TEXT: Record<ScoreLabel, string> = {
  not_ready: "text-score-bad",
  needs_work: "text-score-mid",
  good: "text-score-good",
};

const LINK = "font-semibold text-brand underline-offset-4 hover:underline";

/** Başlığın <g>…</g> kısmı vurgu rengiyle boyanır */
const accent = { g: (chunks: ReactNode) => <span className="text-accent">{chunks}</span> };
/** Koyu kapanış panelinde vurgu rengi okunmaz: vurgu sadece ağırlıkla kalır */
const plain = { g: (chunks: ReactNode) => <span>{chunks}</span> };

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
  const sample = sampleReport(locale);
  return (
    <div>
      <section
        id="scan"
        className="mx-auto grid w-full max-w-6xl scroll-mt-20 items-start gap-12 px-4 pt-12 pb-16 sm:pt-20 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)] lg:gap-16 lg:pb-24"
      >
        <div className="flex flex-col gap-6">
          <h1 className="text-4xl font-semibold tracking-tight text-balance sm:text-5xl lg:text-[3.5rem] lg:leading-[1.05]">
            <span className="block">{t("titleA")}</span>
            <span className="text-accent block pb-1">{t("titleB")}</span>
          </h1>
          <p className="max-w-xl text-lg text-pretty text-muted">{t("subtitle")}</p>
          <ScanForm />
          <div className="flex flex-col gap-3 text-sm text-muted">
            <p className="font-medium text-foreground">{t("badge")}</p>
            <ul className="flex flex-wrap gap-x-5 gap-y-2">
              {TRUST_KEYS.map((key) => (
                <li key={key} className="flex items-center gap-1.5">
                  <CheckIcon className="h-4 w-4" />
                  {t(`trust.${key}`)}
                </li>
              ))}
            </ul>
            <p className="flex flex-wrap items-center gap-x-5 gap-y-2">
              {sample && (
                <a href={PAGES.sample[locale]} className={LINK}>
                  {ts("homeLink")} →
                </a>
              )}
              <Link href="/privacy" className="text-muted transition-colors hover:text-brand">
                {t("privacyLink")}
              </Link>
            </p>
          </div>
        </div>
        {/* Önizleme üste sabit: form sekmesi değişip sol sütun uzayıp kısalınca yerinden oynamaz */}
        {sample && (
          <div className="lg:sticky lg:top-24">
            <ReportPreview
              findings={pickPreviewFindings(sample.deep.findings)}
              total={sample.deep.findings.length}
              score={sample.deep.score}
              scoreLabel={sample.deep.score_label}
              categoryScores={sample.deep.category_scores}
              href={PAGES.sample[locale]}
            />
          </div>
        )}
      </section>

      <section className="border-y border-line bg-surface">
        <dl className="mx-auto grid w-full max-w-6xl grid-cols-2 px-4 md:grid-cols-4">
          {STAT_KEYS.map((key, i) => (
            <div
              key={key}
              className={`flex flex-col gap-1 py-6 md:px-6 ${i > 0 ? "md:border-l md:border-line" : "md:pl-0"} ${i % 2 === 1 ? "pl-6 border-l border-line md:pl-6" : ""}`}
            >
              <dt className="order-2 text-sm text-muted">{t(`stats.${key}.label`)}</dt>
              <dd className="order-1 text-2xl font-medium tracking-tight tabular-nums">
                {t(`stats.${key}.value`)}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section
        aria-labelledby="why-title"
        className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16"
      >
        <SectionHeading id="why-title" intro={t("whyIntro")}>
          {t.rich("whyTitle", accent)}
        </SectionHeading>
        <ul className="flex flex-col divide-y divide-line border-y border-line">
          {WHY_KEYS.map((key) => (
            <li key={key} className="grid gap-2 py-6 sm:grid-cols-[12rem_1fr] sm:gap-8">
              <h3 className="font-semibold">{t(`why.${key}.title`)}</h3>
              <p className="text-pretty text-muted">{t(`why.${key}.text`)}</p>
            </li>
          ))}
        </ul>
      </section>

      <section
        id="how"
        aria-labelledby="how-title"
        className="mx-auto flex w-full max-w-6xl scroll-mt-20 flex-col gap-10 px-4 pb-24"
      >
        <SectionHeading id="how-title" intro={t("howIntro")}>
          {t.rich("howTitle", accent)}
        </SectionHeading>
        <ol className="grid gap-8 md:grid-cols-5 md:gap-6">
          {HOW_KEYS.map((key, i) => (
            <li key={key} className="relative flex gap-4 md:flex-col md:gap-3">
              {/* Adımları bağlayan ince çizgi: masaüstünde yatay, telefonda dikey */}
              {i < HOW_KEYS.length - 1 && (
                <span
                  aria-hidden="true"
                  className="absolute top-8 bottom-[-2rem] left-4 w-px bg-line md:top-4 md:right-[-1.5rem] md:bottom-auto md:left-10 md:h-px md:w-auto"
                />
              )}
              {/* Numara CSS ile çizilir: metne yapışmaz, ekran okuyucu "Adım 2:" duyar */}
              <span
                aria-hidden="true"
                data-step={i + 1}
                className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-background text-sm font-medium tabular-nums before:content-[attr(data-step)]"
              />
              <div className="flex flex-col gap-1.5">
                <h3 className="font-semibold">
                  <span className="sr-only">{t("step", { n: i + 1 })} </span>
                  {t(`how.${key}.title`)}
                </h3>
                <p className="text-sm text-pretty text-muted">{t(`how.${key}.text`)}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section
        id="checks"
        aria-labelledby="phases-title"
        className="mx-auto flex w-full max-w-6xl scroll-mt-20 flex-col gap-10 px-4 pb-24"
      >
        <SectionHeading id="phases-title" intro={t("phasesIntro")}>
          {t.rich("phasesTitle", accent)}
        </SectionHeading>
        <div className="grid gap-4 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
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
        <p className="text-sm text-muted">{t("phase3")}</p>
      </section>

      <section
        aria-labelledby="trust-title"
        className="mx-auto grid w-full max-w-6xl gap-10 px-4 pb-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16"
      >
        <div className="flex flex-col gap-6">
          <SectionHeading id="trust-title" intro={t("trustIntro")}>
            {t.rich("trustTitle", accent)}
          </SectionHeading>
          <p className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
            <Link href="/privacy" className={LINK}>
              {t("privacyLink")}
            </Link>
            <Link href="/bot" className={LINK}>
              {t("trustBot")}
            </Link>
          </p>
        </div>
        <ul className="flex flex-col divide-y divide-line rounded-2xl border border-line bg-surface">
          {TRUST_CARD_KEYS.map((key) => (
            <li key={key} className="flex gap-4 p-6">
              <CheckIcon className="h-5 w-5 text-brand" />
              <div className="flex flex-col gap-1">
                <h3 className="font-semibold">{t(`trustCards.${key}.title`)}</h3>
                <p className="text-sm text-pretty text-muted">{t(`trustCards.${key}.text`)}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section
        id="faq"
        aria-labelledby="faq-title"
        className="mx-auto grid w-full max-w-6xl scroll-mt-20 gap-10 px-4 pb-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16"
      >
        <SectionHeading id="faq-title">{t.rich("faqTitle", accent)}</SectionHeading>
        <div className="flex flex-col divide-y divide-line border-y border-line">
          {FAQ_KEYS.map((key) => (
            <details key={key} className="faq-item">
              <summary className="flex cursor-pointer items-center justify-between gap-4 py-5 font-semibold">
                {t(`faq.${key}.q`)}
                <span aria-hidden="true" className="faq-plus text-xl leading-none text-muted">
                  +
                </span>
              </summary>
              <p className="pb-5 text-pretty text-muted">{t(`faq.${key}.a`)}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="mx-auto w-full max-w-6xl px-4 pb-24">
        <div className="flex flex-col items-start gap-6 rounded-2xl bg-foreground px-6 py-12 text-background sm:px-12 md:flex-row md:items-center md:justify-between">
          <div className="flex max-w-xl flex-col gap-3">
            <h2 className="text-3xl font-semibold tracking-tight text-balance">
              {t.rich("finalTitle", plain)}
            </h2>
            <p className="text-pretty opacity-80">{t("finalText")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <a
              href="#scan"
              className="rounded-lg bg-background px-6 py-3 text-sm font-semibold text-foreground transition-opacity hover:opacity-90"
            >
              {t("finalCta")} →
            </a>
            {sample && (
              <a
                href={PAGES.sample[locale]}
                className="rounded-lg border border-background/30 px-6 py-3 text-sm font-semibold transition-colors hover:border-background"
              >
                {ts("homeLink")}
              </a>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

function pickPreviewFindings(findings: Finding[]): Finding[] {
  const picked: Finding[] = [];
  for (const category of PREVIEW_CATEGORIES) {
    const match = findings.find((finding) => finding.category === category);
    if (match) picked.push(match);
  }
  return picked.length > 0 ? picked : findings.slice(0, 3);
}

function scoreColor(value: number): string {
  if (value < 50) return "bg-score-bad";
  if (value < 80) return "bg-score-mid";
  return "bg-score-good";
}

/** Hero altındaki rapor önizlemesi: demo sitenin gerçek derin tarama raporundan, statik */
async function ReportPreview({
  findings,
  total,
  score,
  scoreLabel,
  categoryScores,
  href,
}: {
  findings: Finding[];
  total: number;
  score: number | null;
  scoreLabel: ScoreLabel | null;
  categoryScores: Record<string, number> | null;
  href: string;
}) {
  const t = await getTranslations("Home.preview");
  const tSev = await getTranslations("Severity");
  const tCat = await getTranslations("Category");
  const tScore = await getTranslations("ScoreLabel");
  return (
    <figure className="overflow-hidden rounded-2xl border border-line bg-surface shadow-[0_1px_2px_rgba(0,0,0,0.05),0_8px_24px_rgba(0,0,0,0.06)]">
      <figcaption className="flex items-center justify-between gap-3 border-b border-line px-5 py-3 text-xs text-muted">
        <span>{t("label")}</span>
        <span className="font-mono tabular-nums">{t("findings", { count: total })}</span>
      </figcaption>
      <div className="flex flex-col gap-6 p-5 sm:p-6">
        <div className="grid gap-5 sm:grid-cols-[9rem_minmax(0,1fr)] sm:items-start">
          <div>
            <p className="text-xs font-medium text-muted">{t("score")}</p>
            <p className="text-5xl font-semibold tracking-tight tabular-nums">
              {score ?? "–"}
              <span className="text-lg font-medium text-muted">/100</span>
            </p>
            {scoreLabel && (
              <p className={`text-sm font-semibold ${SCORE_LABEL_TEXT[scoreLabel]}`}>
                {tScore(scoreLabel)}
              </p>
            )}
          </div>
          {categoryScores && (
            <ul className="flex flex-col gap-2">
              {PREVIEW_SCORES.filter((key) => key in categoryScores).map((key) => (
                <li key={key} className="flex flex-col gap-1 text-xs">
                  <span className="flex justify-between">
                    <span>{tCat(key)}</span>
                    <span className="text-muted">{categoryScores[key]}</span>
                  </span>
                  <span className="h-1.5 overflow-hidden rounded-full bg-surface-strong">
                    <span
                      className={`block h-full rounded-full ${scoreColor(categoryScores[key])}`}
                      style={{ width: `${Math.max(categoryScores[key], 3)}%` }}
                    />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <ul className="flex flex-col gap-3">
          {findings.map((finding) => (
            <li
              key={finding.check_id}
              className="flex flex-col gap-2 rounded-2xl border border-line bg-background p-4"
            >
              <span className="flex flex-wrap items-center gap-2 text-xs">
                <span
                  className={`rounded-md px-2 py-0.5 font-semibold ${SEV_BADGE[finding.severity]}`}
                >
                  {tSev(finding.severity)}
                </span>
                <span className="text-muted">{tCat(finding.category)}</span>
              </span>
              <span className="font-semibold">{finding.title}</span>
              <span className="flex items-center gap-1.5 text-xs font-medium text-brand">
                <CheckIcon className="h-4 w-4" />
                {t("prompt")}
              </span>
            </li>
          ))}
          <li>
            <a href={href} className={`text-sm ${LINK}`}>
              {t("cta")} →
            </a>
          </li>
        </ul>
      </div>
    </figure>
  );
}

function SectionHeading({
  id,
  intro,
  children,
}: {
  id: string;
  intro?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h2 id={id} className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">
        {children}
      </h2>
      {intro && <p className="text-pretty text-muted">{intro}</p>}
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
      className={`flex flex-col gap-4 rounded-2xl border p-5 ${highlight ? "border-brand/40 bg-background" : "border-line bg-surface"}`}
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

function CheckIcon({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 20 20"
      className={`mt-0.5 shrink-0 text-muted ${className}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 10.5l3 3 7-7" />
    </svg>
  );
}
