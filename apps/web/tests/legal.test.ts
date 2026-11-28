import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import legal from "../content/legal.json";
import { validateLegal } from "../lib/legal-validate.mjs";
import en from "../messages/en.json";
import tr from "../messages/tr.json";

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));

describe("yasal bilgiler (PRE_PHASE3 A4)", () => {
  it("repodaki legal.json ve metinler geçerli", () => {
    expect(validateLegal(legal, { messages: { tr, en } })).toEqual([]);
  });

  it("boş alan derlemeyi durdurur", () => {
    const broken = clone(legal);
    broken.controller.city = "  ";
    expect(validateLegal(broken)).toContain("legal.json: controller.city boş");
  });

  it("köşeli parantezli yer tutucu ve TODO derlemeyi durdurur", () => {
    const broken = clone(legal);
    broken.controller.name = "[Ad Soyad]";
    broken.transferBasis.en = "TODO legal basis";
    const errors = validateLegal(broken);
    expect(errors).toContain("legal.json: controller.name yer tutucu içeriyor");
    expect(errors).toContain("legal.json: transferBasis.en yer tutucu içeriyor");
  });

  it("gizlilik/kullanım şartları metnindeki yer tutucu da yakalanır", () => {
    const msgs = clone(tr);
    msgs.Terms.law = "Bu şartlara [ülke] hukuku uygulanır.";
    expect(validateLegal(legal, { messages: { tr: msgs } })).toEqual([
      "messages/tr.json: Terms.law yer tutucu içeriyor",
    ]);
  });

  it("prod derlemesinde iletişim e-postası zorunlu ve örnek adres olamaz", () => {
    expect(validateLegal(legal, { strict: true, contactEmail: "" })).toHaveLength(1);
    expect(validateLegal(legal, { strict: true, contactEmail: "a@site.example" })).toHaveLength(1);
    expect(validateLegal(legal, { strict: true, contactEmail: "destek@sonoyun.space" })).toEqual(
      [],
    );
    // Geliştirme derlemesi e-postasız da geçer (yerel docker compose up)
    expect(validateLegal(legal, { contactEmail: "" })).toEqual([]);
  });
});

describe("sabit e-posta adresi yok (PRE_PHASE3 A5)", () => {
  const ROOT = join(__dirname, "..");
  const DIRS = ["app", "components", "lib", "content", "messages"];
  const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;

  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const path = join(dir, name);
      return statSync(path).isDirectory() ? files(path) : [path];
    });
  }

  it("kaynakta sadece .example yer tutucuları var; gerçek adres ortam değişkeninden gelir", () => {
    const found = DIRS.flatMap((dir) => files(join(ROOT, dir)))
      .filter((path) => /\.(tsx?|mjs|json)$/.test(path))
      // Örnek rapor, demo taramasının çıktısıdır: içindeki adresler bulguların düzeltme
      // prompt'larındaki örneklerdir (destek@siten.com), sitenin iletişim adresi değildir.
      .filter((path) => !path.includes(join("content", "sample-report")))
      .flatMap((path) =>
        [...readFileSync(path, "utf8").matchAll(EMAIL)]
          .map((m) => m[0])
          .filter((email) => !email.endsWith(".example"))
          .map((email) => `${path}: ${email}`),
      );
    expect(found).toEqual([]);
  });
});
