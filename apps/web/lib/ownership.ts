/** Faz 3 sahiplik adımının saf mantığı (arayüzden ayrı, Vitest ile sınanır).
 *
 * Üç yöntem aynı token'ı kullanır (backend: active/ownership/http_proof.py). Arayüz bir yöntemi
 * öne çıkarır, ama "Kontrol et" hepsine bakar: kullanıcı hangisini yaptıysa o tutar. */

import type { VerifyStarted } from "@/lib/phase3";
import { browserStorage } from "@/lib/storage";

export type OwnershipMethod = "ai" | "file" | "meta" | "dns";

/** Backend'in yöntem adları (VerifyCheckResult.errors anahtarları). */
export const BACKEND_METHOD: Record<OwnershipMethod, string | null> = {
  ai: null, // AI prompt'u dosyayı ve etiketi birlikte ekletir: ikisinin hatası da gösterilir
  file: "http_file",
  meta: "meta_tag",
  dns: "dns_txt",
};

export type Platform =
  | "lovable"
  | "vercel"
  | "netlify"
  | "firebase"
  | "replit"
  | "github"
  | "cloudflare"
  | "render"
  | "custom";

const PLATFORM_SUFFIXES: [string, Platform][] = [
  ["lovable.app", "lovable"],
  ["lovableproject.com", "lovable"],
  ["vercel.app", "vercel"],
  ["netlify.app", "netlify"],
  ["web.app", "firebase"],
  ["firebaseapp.com", "firebase"],
  ["replit.app", "replit"],
  ["github.io", "github"],
  ["pages.dev", "cloudflare"],
  ["onrender.com", "render"],
];

export function hostOf(origin: string): string {
  try {
    return new URL(origin).hostname.toLowerCase();
  } catch {
    return origin
      .replace(/^https?:\/\//, "")
      .split("/")[0]
      .toLowerCase();
  }
}

/** Adresten barındırma platformu. Kendi alan adında "custom" (platform bilinemez). */
export function detectPlatform(origin: string): Platform {
  const host = hostOf(origin);
  for (const [suffix, platform] of PLATFORM_SUFFIXES) {
    if (host === suffix || host.endsWith(`.${suffix}`)) return platform;
  }
  return "custom";
}

/** Sunulan yöntemler, önerilen önce. Ortak barındırmada DNS yok (DNS platformun). */
export function methodsFor(started: Pick<VerifyStarted, "dns_available">): OwnershipMethod[] {
  return started.dns_available ? ["ai", "file", "meta", "dns"] : ["ai", "file", "meta"];
}

/** Seçili yöntemin gösterilecek hata kodu. */
export function methodError(
  method: OwnershipMethod,
  errors: Record<string, string> | undefined,
  fallback: string | null,
): string | null {
  const key = BACKEND_METHOD[method];
  if (key && errors?.[key]) return errors[key];
  if (method === "ai" && errors) {
    // Dosya ya da etiketten biri "değer farklı" diyorsa o daha yararlı
    for (const code of ["http_file_mismatch", "meta_mismatch", "ownership_redirected_offsite"]) {
      if (Object.values(errors).includes(code)) return code;
    }
    return errors.http_file ?? errors.meta_tag ?? fallback;
  }
  return fallback;
}

/** Otomatik kontrol: ilk deneme kullanıcıya yayınlama süresi tanır, sonra sabit aralık.
 * 20 deneme, saatlik 30 kontrol sınırının (rate_limit_phase3_check_per_hour) altında kalır. */
export const AUTO_CHECK = { firstDelayS: 20, intervalS: 15, maxAttempts: 20 } as const;

export function nextCheckDelayS(attempt: number): number | null {
  if (attempt >= AUTO_CHECK.maxAttempts) return null;
  return attempt === 0 ? AUTO_CHECK.firstDelayS : AUTO_CHECK.intervalS;
}

/** Adres alanı için ?site= önerisi: yalnızca http(s) adresleri (rapordaki "doğrula" linki). */
export function siteFromQuery(search: string): string {
  const value = new URLSearchParams(search).get("site") ?? "";
  return /^https?:\/\/[^\s/]+/i.test(value) ? value : "";
}

/** Adresin backend'deki origin'ine yakın anahtar: şema yoksa https, küçük harf, yol yok. */
export function originKey(raw: string): string {
  const value = raw.trim();
  try {
    const url = new URL(/^https?:\/\//i.test(value) ? value : `https://${value}`);
    return url.origin.toLowerCase();
  } catch {
    return value.toLowerCase();
  }
}

const STORE_KEY = "lc:phase3:verifications";

function readStore(storage: Storage | undefined): Record<string, string> {
  try {
    const parsed = JSON.parse(storage?.getItem(STORE_KEY) ?? "{}");
    return parsed && typeof parsed === "object" ? (parsed as Record<string, string>) : {};
  } catch {
    return {};
  }
}

/** Bu tarayıcıda bu adres için başlatılmış doğrulamanın kimliği. Kimlik bir sırdır (taramayı o
 * açar), bu yüzden yalnızca bu tarayıcıda durur; sunucu token'ı ancak bu kimlikle korur. */
export function rememberedVerification(
  raw: string,
  storage: Storage | undefined = browserStorage(),
): string | null {
  return readStore(storage)[originKey(raw)] ?? null;
}

export function rememberVerification(
  origin: string,
  id: string,
  storage: Storage | undefined = browserStorage(),
): void {
  if (!storage) return;
  const store = readStore(storage);
  store[originKey(origin)] = id;
  try {
    storage.setItem(STORE_KEY, JSON.stringify(store));
  } catch {
    // Kota dolu ya da gizli mod: yalnızca bir sonraki denemede token yenilenir
  }
}

/** Seçili yöntem için sitede görülen değer (dosya / etiket farklıysa). */
export function foundValue(
  method: OwnershipMethod,
  found: Record<string, string> | undefined,
): string | null {
  if (!found) return null;
  const key = BACKEND_METHOD[method];
  if (key) return found[key] ?? null;
  return found.http_file ?? found.meta_tag ?? null;
}
