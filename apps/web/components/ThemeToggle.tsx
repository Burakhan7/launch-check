"use client";

import { useTranslations } from "next-intl";
import { browserStorage } from "@/lib/storage";
import { applyTheme, writeTheme } from "@/lib/theme";

/** Üst menüdeki ay/güneş butonu. Hangi ikonun görüneceğini CSS (`data-theme`) seçer: sunucu
 * HTML'i ile ilk boyama aynı kalır, hidrasyon farkı olmaz. Seçim alt bilgideki seçiciyle aynı
 * yere (localStorage, lc-theme) yazılır. */
export function ThemeToggle() {
  const t = useTranslations("Theme");

  function toggle() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    writeTheme(browserStorage(), next);
    applyTheme(next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={t("toggle")}
      title={t("toggle")}
      className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-line text-muted transition-colors hover:border-brand hover:text-brand"
    >
      {/* Açık temada ay (koyuya geç), koyu temada güneş (açığa geç) */}
      <svg
        viewBox="0 0 24 24"
        className="h-4.5 w-4.5 dark:hidden"
        fill="currentColor"
        aria-hidden="true"
      >
        <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z" />
      </svg>
      <svg
        viewBox="0 0 24 24"
        className="hidden h-4.5 w-4.5 dark:block"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
      </svg>
    </button>
  );
}
