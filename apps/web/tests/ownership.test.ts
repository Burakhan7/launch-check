import { describe, expect, it } from "vitest";
import {
  AUTO_CHECK,
  detectPlatform,
  foundValue,
  methodError,
  methodsFor,
  nextCheckDelayS,
  originKey,
  rememberedVerification,
  rememberVerification,
  siteFromQuery,
} from "@/lib/ownership";

describe("Faz 3 sahiplik adımı", () => {
  it("barındırma platformunu adresten tanır, alan adı benzerliğine kanmaz", () => {
    expect(detectPlatform("https://benim-app.lovable.app")).toBe("lovable");
    expect(detectPlatform("https://x.vercel.app")).toBe("vercel");
    expect(detectPlatform("https://site.web.app")).toBe("firebase");
    expect(detectPlatform("https://siten.com")).toBe("custom");
    expect(detectPlatform("https://notvercel.app")).toBe("custom");
  });

  it("ortak barındırmada DNS yolunu sunmaz, önerilen yol ilk sırada", () => {
    expect(methodsFor({ dns_available: true })).toEqual(["ai", "file", "meta", "dns"]);
    expect(methodsFor({ dns_available: false })).toEqual(["ai", "file", "meta"]);
  });

  it("seçili yöntemin hatasını gösterir; AI yolunda 'değer farklı' önce gelir", () => {
    const errors = {
      http_file: "http_file_not_found",
      meta_tag: "meta_mismatch",
      dns_txt: "txt_not_found",
    };
    expect(methodError("file", errors, "txt_not_found")).toBe("http_file_not_found");
    expect(methodError("dns", errors, null)).toBe("txt_not_found");
    expect(methodError("ai", errors, null)).toBe("meta_mismatch");
    expect(methodError("ai", { http_file: "http_file_not_found" }, null)).toBe(
      "http_file_not_found",
    );
    expect(methodError("meta", undefined, "expired")).toBe("expired");
  });

  it("otomatik kontrol önce yayınlamaya süre tanır ve sınırda durur", () => {
    expect(nextCheckDelayS(0)).toBe(AUTO_CHECK.firstDelayS);
    expect(nextCheckDelayS(1)).toBe(AUTO_CHECK.intervalS);
    expect(nextCheckDelayS(AUTO_CHECK.maxAttempts)).toBeNull();
    // Saatlik 30 kontrol sınırının altında kalır
    expect(AUTO_CHECK.maxAttempts).toBeLessThan(30);
  });

  it("?site= yalnızca http(s) adresi kabul eder", () => {
    expect(siteFromQuery("?site=https%3A%2F%2Fapi.siten.com")).toBe("https://api.siten.com");
    expect(siteFromQuery("?site=javascript:alert(1)")).toBe("");
    expect(siteFromQuery("")).toBe("");
  });
});

describe("Faz 3 doğrulamasını hatırlama", () => {
  function memoryStorage(): Storage {
    const data = new Map<string, string>();
    return {
      get length() {
        return data.size;
      },
      clear: () => data.clear(),
      getItem: (key) => data.get(key) ?? null,
      key: (i) => Array.from(data.keys())[i] ?? null,
      removeItem: (key) => void data.delete(key),
      setItem: (key, value) => void data.set(key, value),
    };
  }

  it("aynı adresin farklı yazılışlarında aynı doğrulamayı bulur", () => {
    const storage = memoryStorage();
    rememberVerification("https://sonoyun.space", "id-1", storage);
    expect(rememberedVerification("sonoyun.space", storage)).toBe("id-1");
    expect(rememberedVerification("https://SONOYUN.space/tr?x=1", storage)).toBe("id-1");
    expect(rememberedVerification("https://baska.com", storage)).toBeNull();
    expect(originKey("x.lovable.app/giris")).toBe("https://x.lovable.app");
  });

  it("sitede görülen değeri seçili yönteme göre verir", () => {
    const found = { http_file: "lc_verify_eski" };
    expect(foundValue("file", found)).toBe("lc_verify_eski");
    expect(foundValue("ai", found)).toBe("lc_verify_eski");
    expect(foundValue("meta", found)).toBeNull();
    expect(foundValue("dns", undefined)).toBeNull();
  });
});
