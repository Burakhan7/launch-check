// prebuild: yasal bilgilerde boş alan veya yer tutucu varsa derleme durur (PRE_PHASE3 A4).
// Prod derlemesi (NEXT_PUBLIC_SITE_URL https:// ile başlıyorsa) iletişim adresini de zorunlu tutar;
// yerel `docker compose up` ve geliştirme derlemeleri iletişim adresi olmadan da çalışır.
import { readFileSync } from "node:fs";
import { validateLegal } from "../lib/legal-validate.mjs";

const read = (path) => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL ?? "";
const strict = siteUrl.startsWith("https://") && !siteUrl.includes("localhost");
const errors = validateLegal(read("content/legal.json"), {
  messages: { tr: read("messages/tr.json"), en: read("messages/en.json") },
  contactEmail: process.env.NEXT_PUBLIC_CONTACT_EMAIL ?? "",
  strict,
});

if (errors.length) {
  console.error("Yasal bilgiler eksik (content/legal.json, messages, .env):");
  for (const error of errors) console.error(`  - ${error}`);
  process.exit(1);
}
console.log(`Yasal bilgiler tamam${strict ? " (prod)" : ""}.`);
