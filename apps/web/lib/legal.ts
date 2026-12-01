import legal from "../content/legal.json";

/** Yasal ve iletişim bilgilerinin tek kaynağı (PHASE3-UYUM U1): content/legal.json. Derleme öncesi
 * scripts/check-legal.mjs boş/biçimsiz/yer tutucu alanları reddeder. */
export type Lang = "tr" | "en";

export interface ThirdParty {
  name: string;
  purpose: string;
  shared: string;
  country: string;
}

export function legalInfo(locale: string) {
  const lang: Lang = locale === "en" ? "en" : "tr";
  const c = legal.controller;
  return {
    updated: legal.updated,
    controllerType: c.type as "gercek_kisi" | "tuzel_kisi",
    controllerName: c.name,
    brand: c.brand,
    address: c.address,
    email: c.email,
    kvkkEmail: c.kvkkEmail,
    phone: c.phone,
    hostingProvider: legal.hosting.provider,
    hostingCountry: legal.hosting.country[lang],
    transferBasis: legal.transferBasis[lang],
    thirdParties: legal.thirdParties.map((p): ThirdParty => ({
      name: p.name,
      purpose: p.purpose[lang],
      shared: p.shared[lang],
      country: p.country[lang],
    })),
    retention: legal.retention,
    verbis: legal.verbis,
    responseDays: legal.responseDays,
  };
}
