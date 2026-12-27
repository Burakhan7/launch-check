import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { hasLocale, NextIntlClientProvider } from "next-intl";
import { getTranslations } from "next-intl/server";
import { notFound } from "next/navigation";
import { locale as rootLocale } from "next/root-params";
import { Footer, Header } from "@/components/SiteChrome";
import { routing } from "@/i18n/routing";
import { SITE_URL } from "@/lib/site";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin", "latin-ext"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin", "latin-ext"] });

export function generateStaticParams() {
  return routing.locales.map((locale) => ({ locale }));
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#09070f" },
  ],
};

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Meta");
  // Varsayılanlar; her sayfa kendi canonical/hreflang/og verisini lib/seo.ts ile verir
  return {
    metadataBase: new URL(SITE_URL),
    title: t("title"),
    description: t("description"),
  };
}

export default async function LocaleLayout({ children }: LayoutProps<"/[locale]">) {
  const lang = await rootLocale();
  // Uzantılı yollar (/sitemap.xml, /swagger-ui.html) dil ara katmanına uğramaz ve buraya [locale]
  // olarak gelebilir: desteklenmeyen dil 200 + lang="swagger-ui.html" yerine 404 olmalı.
  if (!hasLocale(routing.locales, lang)) notFound();
  return (
    <html
      lang={lang}
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      // data-theme ilk boyamadan önce betikle konur; sunucu HTML'iyle farkı beklenen bir durum
      suppressHydrationWarning
    >
      <head>
        {/* Sabit, kendi betiğimiz (kullanıcı girdisi yok): tema yanıp sönmesini önler */}
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
        {/* Launch Check'in kendi sitesi için Faz 3 sahiplik doğrulaması (herkese açık token, sır değil) */}
        <meta
          name="launchcheck-verification"
          content="lc_verify_Jxq5sxnopsOEGDq-pcJvTWnz_BZo0kka5JNdlM7F7js"
        />
      </head>
      <body className="flex min-h-full flex-col">
        <NextIntlClientProvider>
          <Header />
          <main className="flex flex-1 flex-col">{children}</main>
          <Footer />
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
