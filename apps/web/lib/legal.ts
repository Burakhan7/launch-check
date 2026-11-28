import legal from "../content/legal.json";

/** Yasal bilgilerin tek kaynağı (PRE_PHASE3 A4): content/legal.json. Derleme öncesi
 * scripts/check-legal.mjs boş/yer tutucu alanları reddeder. */
export function legalInfo(locale: string) {
  const lang = locale === "en" ? "en" : "tr";
  return {
    updated: legal.updated,
    controllerName: legal.controller.name,
    controllerCity: legal.controller.city,
    hostingProvider: legal.hosting.provider,
    hostingCountry: legal.hosting.country[lang],
    transferBasis: legal.transferBasis[lang],
  };
}
