import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Phase3Setup } from "@/components/phase3/Phase3Setup";

// Faz 3 henüz herkese açık değil (LC_PHASE3_ENABLED): arama motorlarına kapalı, site haritasında yok.
export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Phase3");
  return { title: t("metaTitle"), robots: { index: false, follow: false, nocache: true } };
}

export default function Phase3Page() {
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10">
      <Phase3Setup />
    </div>
  );
}
