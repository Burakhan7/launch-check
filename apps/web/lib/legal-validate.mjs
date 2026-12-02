// Yasal ve iletişim bilgilerinin doğrulaması (PRE_PHASE3 A4, PHASE3-UYUM U1). Hem prebuild betiği
// (scripts/check-legal.mjs) hem testler kullanır; düz JS modülü olduğu için Node derleme olmadan
// çalıştırabilir. Kural, kendi `web.content.template_placeholders` check'imizle aynı mantıkta:
// yer tutucu ("[Şirket Adı]", "{{ad}}", TODO, örnek alan adları) ve boş alan canlıya çıkmaz.

const PLACEHOLDER =
  /\[[^\]\n]{2,}\]|\{\{[^}\n]*\}\}|\bTODO\b|\bXXX\b|lorem ipsum|\.example\b|@example\.|alanadin(?:iz)?\b/i;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const REQUIRED = [
  "updated",
  "controller.type",
  "controller.name",
  "controller.brand",
  "controller.address",
  "controller.email",
  "controller.kvkkEmail",
  "hosting.provider",
  "hosting.country.tr",
  "hosting.country.en",
  "transferBasis.tr",
  "transferBasis.en",
];
const THIRD_PARTY = [
  "name",
  "purpose.tr",
  "purpose.en",
  "shared.tr",
  "shared.en",
  "country.tr",
  "country.en",
];
const RETENTION = [
  "reportDays",
  "consentDays",
  "sessionMaxMinutes",
  "passwordMaxSeconds",
  "backupDays",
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

const blank = (value) => typeof value !== "string" || !value.trim();

/**
 * @param {object} legal content/legal.json
 * @param {{ messages?: Record<string, object> }} opts messages: dil → messages JSON (yasal
 *   sayfaların metinleri de taranır)
 * @returns {string[]} hata listesi (boşsa geçerli)
 */
export function validateLegal(legal, { messages = {} } = {}) {
  const errors = [];
  for (const path of REQUIRED) {
    if (blank(get(legal, path))) errors.push(`legal.json: ${path} boş`);
  }
  if (legal.updated && !/^\d{4}-\d{2}-\d{2}$/.test(legal.updated)) {
    errors.push("legal.json: updated YYYY-MM-DD olmalı");
  }
  const type = get(legal, "controller.type");
  if (type && !["gercek_kisi", "tuzel_kisi"].includes(type)) {
    errors.push("legal.json: controller.type gercek_kisi ya da tuzel_kisi olmalı");
  }
  for (const path of ["controller.email", "controller.kvkkEmail"]) {
    const value = get(legal, path);
    if (!blank(value) && !EMAIL.test(value.trim()))
      errors.push(`legal.json: ${path} e-posta değil`);
  }
  const parties = legal.thirdParties;
  if (!Array.isArray(parties)) errors.push("legal.json: thirdParties liste olmalı");
  for (const [i, party] of (Array.isArray(parties) ? parties : []).entries()) {
    for (const path of THIRD_PARTY) {
      if (blank(get(party, path))) errors.push(`legal.json: thirdParties.${i}.${path} boş`);
    }
  }
  for (const key of RETENTION) {
    const value = get(legal, `retention.${key}`);
    if (!Number.isInteger(value) || value <= 0)
      errors.push(`legal.json: retention.${key} pozitif tam sayı olmalı`);
  }
  if (!Number.isInteger(legal.responseDays) || legal.responseDays <= 0 || legal.responseDays > 30) {
    errors.push("legal.json: responseDays 1-30 olmalı (KVKK m.13: en geç 30 gün)");
  }
  if (typeof get(legal, "verbis.registered") !== "boolean") {
    errors.push("legal.json: verbis.registered true/false olmalı");
  } else if (legal.verbis.registered && blank(legal.verbis.number)) {
    errors.push("legal.json: verbis.number boş (kayıtlı işaretlenmiş)");
  }
  for (const [path, value] of strings(legal)) {
    if (PLACEHOLDER.test(value)) errors.push(`legal.json: ${path} yer tutucu içeriyor`);
  }
  for (const [lang, msgs] of Object.entries(messages)) {
    for (const ns of LEGAL_NAMESPACES) {
      for (const [path, value] of strings(msgs[ns] ?? {}, ns)) {
        if (PLACEHOLDER.test(value))
          errors.push(`messages/${lang}.json: ${path} yer tutucu içeriyor`);
      }
    }
  }
  return errors;
}

export const LEGAL_NAMESPACES = ["Privacy", "Terms", "Contact", "Cookies"];
