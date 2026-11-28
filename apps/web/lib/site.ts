/** Site geneli ayarlar. NEXT_PUBLIC_ değişkenleri build sırasında gömülür (Dockerfile ARG'ları).
 * Prod'da deploy/check-env.sh bunların yer tutucu kalmadığını doğrular. */

/** Sitenin kökü (canonical, hreflang ve paylaşım görselleri için mutlak adres). */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(
  /\/+$/,
  "",
);

/** Sitedeki tek iletişim adresi (PRE_PHASE3 A5): footer, rapor, gizlilik, bot, kullanım şartları.
 * Kaynakta sabit e-posta adresi yazılmaz; değer sadece ortam değişkeninden gelir. */
export const CONTACT_EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL || "destek@launchcheck.example";
export const CONTACT_URL = `mailto:${CONTACT_EMAIL}`;

export const POLL_INTERVAL_MS = 2000;
export const MAX_APK_BYTES = 150 * 1024 * 1024;
