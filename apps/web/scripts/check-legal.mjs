// prebuild: yasal/iletişim bilgilerinde boş alan, biçimsiz e-posta ya da yer tutucu varsa derleme
// durur (PRE_PHASE3 A4, PHASE3-UYUM U1). Her derlemede (geliştirme dahil): yer tutucu canlıya çıkamaz.
import { readFileSync } from "node:fs";
import { validateLegal } from "../lib/legal-validate.mjs";

const read = (path) => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));

const errors = validateLegal(read("content/legal.json"), {
  messages: { tr: read("messages/tr.json"), en: read("messages/en.json") },
});

if (errors.length) {
  console.error("Yasal bilgiler eksik (content/legal.json, messages):");
  for (const error of errors) console.error(`  - ${error}`);
  process.exit(1);
}
console.log("Yasal bilgiler tamam.");
