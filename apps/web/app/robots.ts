import type { MetadataRoute } from "next";
import { absoluteUrl } from "@/lib/seo";

/** Sadece API kapatılır. Raporlar burada engellenmez: Google noindex etiketini ancak sayfayı
 * okuyabilirse görür; engellenen bir adres linklerden yine de dizine girebilir. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/api/"] },
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}
