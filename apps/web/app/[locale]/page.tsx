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

/** Başlığın <g>…</g> kısmı renk geçişiyle boyanır */
const gradient = { g: (chunks: ReactNode) => <span className="text-gradient">{chunks}</span> };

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
    <div className="hero-glow">
      <section
        id="scan"
        className="mx-auto flex w-full max-w-3xl scroll-mt-20 flex-col items-center gap-6 px-4 pt-14 pb-12 text-center sm:pt-24"
      >
        <span className="rounded-full border border-line bg-surface/70 px-3 py-1 text-xs font-semibold text-muted backdrop-blur">
          {t("badge")}
        </span>
        <h1 className="text-4xl font-bold tracking-tight text-balance sm:text-6xl">
          <span className="block">{t("titleA")}</span>
          <span className="text-gradient block pb-1">{t("titleB")}</span>
        </h1>
        <p className="max-w-2xl text-lg text-pretty text-muted">{t("subtitle")}</p>
        <div className="mt-2 w-full text-left">
          <ScanForm />
        </div>
        <ul className="flex flex-wrap justify-center gap-x-5 gap-y-2 text-sm text-muted">
          {TRUST_KEYS.map((key) => (
            <li key={key} className="flex items-center gap-1.5">
              <CheckIcon className="h-4 w-4" />
              {t(`trust.${key}`)}
            </li>
          ))}
        </ul>
        <p className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-sm">
          {sample && (
            <a href={PAGES.sample[locale]} className={LINK}>
              {ts("homeLink")} →
            </a>
          )}
          <Link href="/privacy" className="text-muted hover:text-brand">
            {t("privacyLink")}
          </Link>
        </p>
      </section>

      {sample && (
        <section className="mx-auto w-full max-w-4xl px-4 pb-16">
          <ReportPreview
            findings={pickPreviewFindings(sample.deep.findings)}
            total={sample.deep.findings.length}
            score={sample.deep.score}
            scoreLabel={sample.deep.score_label}
            categoryScores={sample.deep.category_scores}
            href={PAGES.sample[locale]}
          />
        </section>
      )}

      <section className="border-y border-line/70 bg-surface/50">
        <dl className="mx-auto grid w-full max-w-5xl grid-cols-2 gap-6 px-4 py-8 md:grid-cols-4">
          {STAT_KEYS.map((key) => (
            <div key={key} className="flex flex-col gap-1">
              <dt className="order-2 text-sm text-muted">{t(`stats.${key}.label`)}</dt>
              <dd className="order-1 text-3xl font-bold tracking-tight">
                {t(`stats.${key}.value`)}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section
        aria-labelledby="why-title"
        className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-4 py-20"
      >
        <SectionHeading id="why-title" intro={t("whyIntro")}>
          {t.rich("whyTitle", gradient)}
        </SectionHeading>
        <div className="grid gap-4 md:grid-cols-3">
          {WHY_KEYS.map((key) => (
            <Card key={key}>
              <h3 className="text-lg font-semibold">{t(`why.${key}.title`)}</h3>
              <p className="text-sm text-pretty text-muted">{t(`why.${key}.text`)}</p>
            </Card>
          ))}
        </div>
      </section>

      <section
        id="how"
        aria-labelledby="how-title"
        className="mx-auto flex w-full max-w-5xl scroll-mt-20 flex-col gap-8 px-4 pb-20"
      >
        <SectionHeading id="how-title" intro={t("howIntro")}>
          {t.rich("howTitle", gradient)}
        </SectionHeading>
        <ol className="grid gap-3 md:grid-cols-5">
          {HOW_KEYS.map((key, i) => (
            <li key={key}>
              <Card>
                {/* Numara CSS ile çizilir: metne yapışmaz, ekran okuyucu "Adım 2:" duyar */}
                <span
                  aria-hidden="true"
                  data-step={i + 1}
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-brand-contrast before:content-[attr(data-step)]"
                />
                <h3 className="font-semibold">
                  <span className="sr-only">{t("step", { n: i + 1 })} </span>
                  {t(`how.${key}.title`)}
                </h3>
                <p className="text-sm text-pretty text-muted">{t(`how.${key}.text`)}</p>
              </Card>
            </li>
          ))}
        </ol>
      </section>

      <section
        id="checks"
        aria-labelledby="phases-title"
        className="mx-auto flex w-full max-w-5xl scroll-mt-20 flex-col gap-8 px-4 pb-20"
      >
        <SectionHeading id="phases-title" intro={t("phasesIntro")}>
          {t.rich("phasesTitle", gradient)}
        </SectionHeading>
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

      <section
        aria-labelledby="trust-title"
        className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-4 pb-20"
      >
        <SectionHeading id="trust-title" intro={t("trustIntro")}>
          {t.rich("trustTitle", gradient)}
        </SectionHeading>
        <div className="grid gap-4 md:grid-cols-3">
          {TRUST_CARD_KEYS.map((key) => (
            <Card key={key}>
              <h3 className="flex items-center gap-2 text-lg font-semibold">
                <CheckIcon />
                {t(`trustCards.${key}.title`)}
              </h3>
              <p className="text-sm text-pretty text-muted">{t(`trustCards.${key}.text`)}</p>
            </Card>
          ))}
        </div>
        <p className="flex flex-wrap justify-center gap-x-5 gap-y-2 text-sm">
          <Link href="/privacy" className={LINK}>
            {t("privacyLink")}
          </Link>
          <Link href="/bot" className={LINK}>
            {t("trustBot")}
          </Link>
        </p>
      </section>

      <section
        id="faq"
        aria-labelledby="faq-title"
        className="mx-auto flex w-full max-w-3xl scroll-mt-20 flex-col gap-8 px-4 pb-20"
      >
        <SectionHeading id="faq-title">{t.rich("faqTitle", gradient)}</SectionHeading>
        <div className="flex flex-col gap-3">
          {FAQ_KEYS.map((key) => (
            <details key={key} className="faq-item rounded-2xl border border-line bg-surface">
              <summary className="flex cursor-pointer items-center justify-between gap-4 p-4 font-semibold">
                {t(`faq.${key}.q`)}
                <span aria-hidden="true" className="faq-plus text-xl leading-none text-muted">
                  +
                </span>
              </summary>
              <p className="px-4 pb-4 text-sm text-pretty text-muted">{t(`faq.${key}.a`)}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="mx-auto w-full max-w-5xl px-4 pb-24">
        <div className="flex flex-col items-center gap-5 rounded-3xl border border-line bg-surface px-6 py-14 text-center">
          <h2 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">
            {t.rich("finalTitle", gradient)}
          </h2>
          <p className="max-w-xl text-pretty text-muted">{t("finalText")}</p>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <a
              href="#scan"
              className="rounded-full bg-foreground px-6 py-3 text-sm font-semibold text-background transition hover:opacity-90"
            >
              {t("finalCta")} →
            </a>
            {sample && (
              <a
                href={PAGES.sample[locale]}
                className="rounded-full border border-line px-6 py-3 text-sm font-semibold transition hover:border-brand hover:text-brand"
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
    <figure className="overflow-hidden rounded-3xl border border-line bg-surface shadow-[0_30px_90px_-40px_color-mix(in_srgb,var(--brand)_60%,transparent)]">
      <figcaption className="flex items-center justify-between gap-3 border-b border-line px-5 py-3 text-xs text-muted">
        <span className="flex items-center gap-2">
          <span aria-hidden="true" className="flex gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-sev-critical/70" />
            <span className="h-2.5 w-2.5 rounded-full bg-sev-medium/70" />
            <span className="h-2.5 w-2.5 rounded-full bg-score-good/70" />
          </span>
          {t("label")}
        </span>
        <span>{t("findings", { count: total })}</span>
      </figcaption>
      <div className="grid gap-6 p-5 sm:p-6 md:grid-cols-[14rem_1fr]">
        <div className="flex flex-col gap-4">
          <div>
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">{t("score")}</p>
            <p className="text-5xl font-bold tracking-tight">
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
                  className={`rounded-full px-2 py-0.5 font-semibold ${SEV_BADGE[finding.severity]}`}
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
    <div className="flex flex-col gap-3 text-center">
      <h2 id={id} className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">
        {children}
      </h2>
      {intro && <p className="mx-auto max-w-2xl text-pretty text-muted">{intro}</p>}
    </div>
  );
}

function Card({ children }: { children: ReactNode }) {
  return (
    <article className="flex h-full flex-col gap-2 rounded-2xl border border-line bg-surface p-5">
      {children}
    </article>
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

function CheckIcon({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 20 20"
      className={`mt-0.5 shrink-0 text-brand ${className}`}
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
