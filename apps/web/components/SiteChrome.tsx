import { getTranslations } from "next-intl/server";
import { locale as rootLocale } from "next/root-params";
import { Link } from "@/i18n/navigation";
import { PAGES } from "@/lib/seo";
import { LazyThemeSwitcher } from "./LazyThemeSwitcher";
import { LocaleSwitcher } from "./LocaleSwitcher";
import { LogoMark } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

// Telefonda dokunma hedefi en az 24×24 px olmalı (WCAG 2.5.8); metin linkleri tek başına ~20 px
const TAP = "inline-flex min-h-8 min-w-8 items-center";

export async function Header() {
  const t = await getTranslations("Nav");
  const locale = (await rootLocale()) === "en" ? "en" : "tr";
  const anchors = [
    { hash: "how", label: t("how") },
    { hash: "checks", label: t("checks") },
    { hash: "faq", label: t("faq") },
  ];
  return (
    <header className="sticky top-0 z-20 border-b border-line/70 bg-background/80 backdrop-blur">
      <div className="mx-auto flex h-16 w-full max-w-5xl items-center justify-between gap-4 px-4">
        <Link
          href="/"
          aria-label="Launch Check"
          className="flex items-center gap-2.5 font-semibold tracking-tight"
        >
          <LogoMark />
          {/* Telefonda menü sığsın diye sadece logo işareti */}
          <span className="hidden text-lg sm:inline">Launch Check</span>
        </Link>
        <nav aria-label={t("label")} className="hidden items-center gap-5 md:flex">
          {anchors.map((item) => (
            <Link
              key={item.hash}
              href={{ pathname: "/", hash: item.hash }}
              className={`${TAP} text-sm text-muted transition hover:text-foreground`}
            >
              {item.label}
            </Link>
          ))}
          <a
            href={PAGES.sample[locale]}
            className={`${TAP} text-sm text-muted transition hover:text-foreground`}
          >
            {t("sample")}
          </a>
        </nav>
        <div className="flex items-center gap-2 sm:gap-3">
          <ThemeToggle />
          <LocaleSwitcher />
          <Link
            href={{ pathname: "/", hash: "scan" }}
            className="inline-flex min-h-9 items-center rounded-full bg-foreground px-4 text-sm font-semibold text-background transition hover:opacity-90"
          >
            {t("cta")}
          </Link>
        </div>
      </div>
    </header>
  );
}

export async function Footer() {
  const t = await getTranslations("Footer");
  return (
    <footer className="mt-auto border-t border-line/70">
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-3 px-4 py-8 text-sm text-muted sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-3">
          <p>{t("tagline")}</p>
          <LazyThemeSwitcher />
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          <Link href="/privacy" className={`${TAP} hover:text-brand`}>
            {t("privacy")}
          </Link>
          <Link href="/terms" className={`${TAP} hover:text-brand`}>
            {t("terms")}
          </Link>
          <Link href="/cookies" className={`${TAP} hover:text-brand`}>
            {t("cookies")}
          </Link>
          <Link href="/bot" className={`${TAP} hover:text-brand`}>
            {t("bot")}
          </Link>
          <Link href="/contact" className={`${TAP} hover:text-brand`}>
            {t("contact")}
          </Link>
          {/* Rare UI lisansı görünür atıf ister */}
          <a href="https://rareui.com" className={`${TAP} hover:text-brand`} rel="noopener">
            {t("rareUi")}
          </a>
        </div>
      </div>
    </footer>
  );
}
