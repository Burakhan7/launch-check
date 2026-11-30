import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Phase3Helper } from "@/components/phase3/Phase3Helper";

// Bookmarklet'in açtığı sekme: arama motorlarına kapalı, başka siteye adres bilgisi vermez.
export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Phase3.helper");
  return {
    title: t("title"),
    robots: { index: false, follow: false, nocache: true },
    referrer: "no-referrer",
  };
}

export default function Phase3HelperPage() {
  return (
    <div className="mx-auto w-full max-w-xl px-4 py-10">
      <Phase3Helper />
    </div>
  );
}
