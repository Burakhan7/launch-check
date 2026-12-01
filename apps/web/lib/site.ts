import legal from "../content/legal.json";

/** Site geneli ayarlar. NEXT_PUBLIC_ değişkenleri build sırasında gömülür (Dockerfile ARG'ları).
 * Prod'da deploy/check-env.sh bunların yer tutucu kalmadığını doğrular. */

/** Sitenin kökü (canonical, hreflang ve paylaşım görselleri için mutlak adres). */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(
  /\/+$/,
  "",
);

/** Sitedeki tek iletişim adresi (PRE_PHASE3 A5, PHASE3-UYUM U1): footer, rapor, gizlilik, bot,
 * kullanım şartları, iletişim. Kaynakta sabit adres yok; tek kaynak content/legal.json. */
export const CONTACT_EMAIL = legal.controller.email;
export const CONTACT_URL = `mailto:${CONTACT_EMAIL}`;

export const POLL_INTERVAL_MS = 2000;
export const MAX_APK_BYTES = 150 * 1024 * 1024;
