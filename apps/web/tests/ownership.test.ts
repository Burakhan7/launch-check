import { describe, expect, it } from "vitest";
import {
  AUTO_CHECK,
  detectPlatform,
  methodError,
  methodsFor,
  nextCheckDelayS,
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
