import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import legal from "../content/legal.json";
import { validateLegal } from "../lib/legal-validate.mjs";
import en from "../messages/en.json";
import tr from "../messages/tr.json";

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));

describe("yasal bilgiler (PRE_PHASE3 A4, PHASE3-UYUM U1)", () => {
  it("repodaki legal.json ve metinler geçerli", () => {
    expect(validateLegal(legal, { messages: { tr, en } })).toEqual([]);
  });

  it("boş alan derlemeyi durdurur", () => {
    const broken = clone(legal);
    broken.controller.address = "  ";
    broken.thirdParties[0].shared.en = "";
    const errors = validateLegal(broken);
    expect(errors).toContain("legal.json: controller.address boş");
    expect(errors).toContain("legal.json: thirdParties.0.shared.en boş");
  });

  it("yer tutucular derlemeyi durdurur", () => {
    const broken = clone(legal);
    broken.controller.name = "[Ad Soyad]";
    broken.controller.address = "{{adres}}";
    broken.transferBasis.en = "TODO legal basis";
    broken.controller.email = "destek@alanadiniz.com";
    const errors = validateLegal(broken);
    expect(errors).toContain("legal.json: controller.name yer tutucu içeriyor");
    expect(errors).toContain("legal.json: controller.address yer tutucu içeriyor");
    expect(errors).toContain("legal.json: transferBasis.en yer tutucu içeriyor");
    expect(errors).toContain("legal.json: controller.email yer tutucu içeriyor");
  });

  it("e-posta biçimi, veri sorumlusu türü, saklama ve VERBİS kuralları", () => {
    const broken = clone(legal);
    broken.controller.kvkkEmail = "eposta-degil";
    broken.controller.type = "sirket";
    broken.retention.reportDays = 0;
    broken.responseDays = 45;
    broken.verbis = { registered: true, number: "" };
    expect(validateLegal(broken)).toEqual(
      expect.arrayContaining([
        "legal.json: controller.kvkkEmail e-posta değil",
        "legal.json: controller.type gercek_kisi ya da tuzel_kisi olmalı",
        "legal.json: retention.reportDays pozitif tam sayı olmalı",
        "legal.json: responseDays 1-30 olmalı (KVKK m.13: en geç 30 gün)",
        "legal.json: verbis.number boş (kayıtlı işaretlenmiş)",
      ]),
    );
  });

  it("yasal sayfaların metnindeki yer tutucu da yakalanır", () => {
    const msgs = clone(tr);
    msgs.Terms.law = "Bu şartlara [ülke] hukuku uygulanır.";
    expect(validateLegal(legal, { messages: { tr: msgs } })).toEqual([
      "messages/tr.json: Terms.law yer tutucu içeriyor",
    ]);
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

  it("gerçek e-posta adresi yalnızca tek kaynakta (content/legal.json)", () => {
    const found = DIRS.flatMap((dir) => files(join(ROOT, dir)))
      .filter((path) => /\.(tsx?|mjs|json)$/.test(path))
      // Örnek rapor, demo taramasının çıktısıdır: içindeki adresler bulguların düzeltme
      // prompt'larındaki örneklerdir (destek@siten.com), sitenin iletişim adresi değildir.
      .filter((path) => !path.includes(join("content", "sample-report")))
      .filter((path) => !path.endsWith(join("content", "legal.json")))
      .flatMap((path) =>
        [...readFileSync(path, "utf8").matchAll(EMAIL)]
          .map((m) => m[0])
          .filter((email) => !email.endsWith(".example"))
          .map((email) => `${path}: ${email}`),
      );
    expect(found).toEqual([]);
  });
});

describe("çerez sayfası koddaki tarayıcı depolamayla tutarlı (PHASE3-UYUM U4)", () => {
  const ROOT = join(__dirname, "..");
  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const path = join(dir, name);
      return statSync(path).isDirectory() ? files(path) : [path];
    });
  }

  it("tarayıcıya yalnızca çerez sayfasında anlatılan yerler yazar", () => {
    const writers = ["app", "components", "lib"]
      .flatMap((dir) => files(join(ROOT, dir)))
      .filter((path) => /\.(tsx?|mjs)$/.test(path))
      .filter((path) =>
        /\.setItem\(|document\.cookie\s*=|cookies\(\)\.set/.test(readFileSync(path, "utf8")),
      )
      .map((path) => path.slice(ROOT.length + 1).replaceAll("\\", "/"))
      .sort();
    // lib/theme.ts → lc-theme, lib/planStorage.ts → plan işaretleri,
    // lib/ownership.ts → doğrulama numaraları; NEXT_LOCALE next-intl'den
    expect(writers).toEqual(["lib/ownership.ts", "lib/planStorage.ts", "lib/theme.ts"]);
    expect(tr.Cookies.storage.theme).toContain("lc-theme");
    expect(tr.Cookies.storage.verification).toContain("lc:phase3:verifications");
    expect(en.Cookies.storage.verification).toContain("lc:phase3:verifications");
    expect(tr.Cookies.cookie).toContain("NEXT_LOCALE");
    expect(en.Cookies.cookie).toContain("NEXT_LOCALE");
  });
});
