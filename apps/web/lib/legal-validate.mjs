// Yasal bilgilerin doğrulaması (PRE_PHASE3 A4). Hem prebuild betiği (scripts/check-legal.mjs) hem
// testler kullanır; düz JS modülü olduğu için Node derleme olmadan çalıştırabilir.
// Kural, kendi `web.content.template_placeholders` check'imizle aynı mantıkta: köşeli parantezli
// yer tutucu ("[Şirket Adı]"), TODO/XXX/lorem ve boş alan canlıya çıkmaz.

const PLACEHOLDER = /\[[^\]\n]{2,}\]|\bTODO\b|\bXXX\b|lorem ipsum|\.example\b/i;
const REQUIRED = [
  "updated",
  "controller.name",
  "controller.city",
  "hosting.provider",
  "hosting.country.tr",
  "hosting.country.en",
  "transferBasis.tr",
  "transferBasis.en",
];

function get(obj, path) {
  return path.split(".").reduce((value, key) => (value == null ? undefined : value[key]), obj);
}

/** Metin dizilerini (iç içe nesneler dahil) "yol → değer" olarak düzleştirir. */
function strings(obj, prefix = "") {
  if (typeof obj === "string") return [[prefix, obj]];
  if (obj == null || typeof obj !== "object") return [];
  return Object.entries(obj).flatMap(([key, value]) =>
    key.startsWith("_") ? [] : strings(value, prefix ? `${prefix}.${key}` : key),
  );
}

/**
 * @param {object} legal content/legal.json
 * @param {{ messages?: Record<string, object>, contactEmail?: string, strict?: boolean }} opts
 *   messages: dil → messages JSON (Privacy/Terms metinleri de taranır)
 *   strict: prod derlemesi (iletişim adresi de zorunlu)
 * @returns {string[]} hata listesi (boşsa geçerli)
 */
export function validateLegal(legal, { messages = {}, contactEmail = "", strict = false } = {}) {
  const errors = [];
  for (const path of REQUIRED) {
    const value = get(legal, path);
    if (typeof value !== "string" || !value.trim()) errors.push(`legal.json: ${path} boş`);
  }
  if (legal.updated && !/^\d{4}-\d{2}-\d{2}$/.test(legal.updated)) {
    errors.push("legal.json: updated YYYY-MM-DD olmalı");
  }
  for (const [path, value] of strings(legal)) {
    if (PLACEHOLDER.test(value)) errors.push(`legal.json: ${path} yer tutucu içeriyor`);
  }
  for (const [lang, msgs] of Object.entries(messages)) {
    for (const ns of ["Privacy", "Terms"]) {
      for (const [path, value] of strings(msgs[ns] ?? {}, ns)) {
        if (PLACEHOLDER.test(value))
          errors.push(`messages/${lang}.json: ${path} yer tutucu içeriyor`);
      }
    }
  }
  if (strict) {
    const email = contactEmail.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || PLACEHOLDER.test(email)) {
      errors.push("NEXT_PUBLIC_CONTACT_EMAIL boş veya yer tutucu (prod derlemesi)");
    }
  }
  return errors;
}
