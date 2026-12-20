// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { readFileSync } from "node:fs";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/i18n/navigation", () => ({
  Link: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));
import { BackendSurfaceMap } from "@/components/report/BackendSurfaceMap";
import type { SurfaceMap } from "@/lib/api";
import { surfaceFromGates } from "@/lib/surface";
import en from "../messages/en.json";
import tr from "../messages/tr.json";

afterEach(cleanup);

function renderMap(surface: SurfaceMap) {
  return render(
    <NextIntlClientProvider locale="tr" messages={tr}>
      <BackendSurfaceMap surface={surface} />
    </NextIntlClientProvider>,
  );
}

const seen = { kind: "not_checked" as const, key: "seen_only", safe: false };

describe("arka yüz haritası", () => {
  it("Faz 2 satırı test edilmedi der ve güvenli diye işaretlemez", () => {
    renderMap({
      mode: "observed",
      hosts: [
        {
          origin: "https://siten.com",
          sources: ["page_request"],
          endpoints: [
            { method: "GET", path_template: "/api/users", source: "page_request", outcome: seen },
          ],
          vendor_summary: null,
          status: seen,
          admin_note: {
            page: "/admin",
            method: "GET",
            path: "/api/admin/users",
            looked: false,
            check_id: null,
          },
          gaps: [],
          alive: null,
          clients: [],
        },
      ],
    });
    expect(screen.getAllByText("Görüldü, henüz test edilmedi.").length).toBeGreaterThan(0);
    expect(screen.getByText("/admin sayfası herkese açılıyor.")).toBeTruthy();
    expect(screen.getByText(/Ona bakamadık/)).toBeTruthy();
    expect(screen.queryByText(/güvenli/i)).toBeNull();
    expect(screen.queryByText("Test etmediğimiz kapılar")).toBeNull();
  });

  it("sahiplik yok satırı güvenli değildir", () => {
    renderMap({
      mode: "active",
      hosts: [
        {
          origin: "https://abcd.supabase.co",
          sources: ["detection"],
          endpoints: [],
          vendor_summary: { tables: 11, buckets: 2, rpcs: 3 },
          status: { kind: "names_only", key: "names_only", safe: false },
          admin_note: null,
          gaps: [],
          alive: null,
          clients: [],
        },
      ],
    });
    expect(screen.getByText("Sahiplik yok, sadece isimler.")).toBeTruthy();
    expect(screen.getByText("11 tablo, 2 depo, 3 RPC")).toBeTruthy();
    expect(screen.queryByText(/güvenli/i)).toBeNull();
  });

  it("eski kapı bölümü raporda ayrı durmuyor", () => {
    const source = readFileSync("components/deep/DeepReport.tsx", "utf8");
    expect(source).not.toContain("function GatesSection");
    expect(source).toContain("BackendSurfaceMap");
  });

  it("kapılardan üretilen harita salt görünüştür", () => {
    const surface = surfaceFromGates(
      {
        total: 2,
        api_endpoints: [{ method: "GET", host: "siten.com", path: "/api/orders" }],
        admin_unverified: ["/yonetim"],
      },
      "https://siten.com",
    );
    expect(surface?.mode).toBe("observed");
    expect(surface?.hosts[0]?.status.safe).toBe(false);
    expect(surface?.hosts[0]?.status.key).toBe("seen_only");
    expect(surface?.hosts[0]?.admin_note?.looked).toBe(false);
  });

  it("menüde olmayan adresleri ve kaynağını yazar", () => {
    renderMap({
      mode: "observed",
      headline: { unlinked: 2, sensitive: 1 },
      offsite: [{ host: "api.up.railway.app", path: "/v1/users", source: "source_map" }],
      file_signals: ["service_role.ts"],
      hosts: [
        {
          origin: "https://siten.com",
          sources: ["manifest"],
          endpoints: [
            {
              method: "GET",
              path_template: "/api/admin",
              source: "manifest",
              outcome: { kind: "names_only", key: "names_only", safe: false },
            },
          ],
          vendor_summary: null,
          status: { kind: "names_only", key: "names_only", safe: false },
          admin_note: null,
          gaps: [],
          alive: null,
          clients: [],
        },
      ],
    });
    expect(screen.getByText(/Menüde olmayan 2 adres/)).toBeTruthy();
    expect(screen.getByText("manifesto")).toBeTruthy();
    expect(screen.getByText(/api\.up\.railway\.app/)).toBeTruthy();
    expect(screen.getByText(/service_role\.ts/)).toBeTruthy();
    expect(screen.queryByText(/güvenli/i)).toBeNull();
  });

  it("ikinci adresi ayrı satırda gösterir ve güvenli demez", () => {
    renderMap({
      mode: "observed",
      offsite: [{ host: "proje.up.railway.app", path: "/v1", source: "source_map" }],
      hosts: [
        {
          origin: "https://siten.com",
          sources: ["page_request"],
          endpoints: [],
          vendor_summary: null,
          status: { kind: "not_checked", key: "seen_only", safe: false },
          admin_note: null,
          gaps: [],
          alive: null,
          clients: [],
        },
        {
          origin: "https://proje.up.railway.app",
          sources: ["page_request", "certificate"],
          endpoints: [],
          vendor_summary: null,
          status: {
            kind: "not_checked",
            key: "second_host",
            safe: false,
            check_id: "web.infra.second_host",
          },
          admin_note: null,
          gaps: [],
          alive: true,
          clients: [],
        },
      ],
    });
    expect(screen.getByText("Sahiplik yok, test edilmedi.")).toBeTruthy();
    expect(screen.getByText("Bunu da doğrula, aynı test orada da çalışsın.")).toBeTruthy();
    expect(screen.getByText(/hâlâ ayakta/)).toBeTruthy();
    expect(screen.getByText(/sertifika kaydı/)).toBeTruthy();
    expect(screen.queryByText(/kodda geçiyor/)).toBeNull();
    expect(screen.queryByText(/güvenli/i)).toBeNull();
  });

  it("TR ve EN harita metinleri aynı anahtarları taşır", () => {
    expect(Object.keys(tr.Surface).sort()).toEqual(Object.keys(en.Surface).sort());
    expect(Object.keys(tr.Surface.outcome).sort()).toEqual(Object.keys(en.Surface.outcome).sort());
    expect(Object.keys(tr.Surface.reason).sort()).toEqual(Object.keys(en.Surface.reason).sort());
    expect(Object.keys(tr.Surface.source).sort()).toEqual(Object.keys(en.Surface.source).sort());
    expect(Object.keys(tr.Surface.client).sort()).toEqual(Object.keys(en.Surface.client).sort());
    expect(Object.keys(tr.Surface.cross).sort()).toEqual(Object.keys(en.Surface.cross).sort());
  });

  it("ortam uyuşmazlığını üstte gösterir ve APK satırına aktif test daveti koymaz", () => {
    renderMap({
      mode: "observed",
      cross: [
        {
          key: "env_mismatch",
          web_host: "api.siten.com",
          apk_host: "10.0.2.2",
        },
      ],
      hosts: [
        {
          origin: "https://api.siten.com",
          sources: ["page_request"],
          endpoints: [],
          vendor_summary: null,
          status: seen,
          admin_note: null,
          gaps: [],
          alive: null,
          clients: ["web"],
        },
        {
          origin: "http://10.0.2.2",
          sources: ["detection"],
          endpoints: [
            {
              method: "GET",
              path_template: "/v1/orders",
              source: "detection",
              outcome: { kind: "not_checked", key: "apk_static", safe: false },
              clients: ["apk"],
            },
          ],
          vendor_summary: null,
          status: { kind: "not_checked", key: "apk_static", safe: false },
          admin_note: null,
          gaps: [],
          alive: null,
          clients: ["apk"],
        },
      ],
    });
    const banner = screen.getAllByText(/api\.siten\.com/)[0];
    expect(banner.textContent).toContain("10.0.2.2");
    const card = screen.getByText("10.0.2.2").closest("li");
    expect(card?.textContent).toContain("Yalnızca APK'da");
    expect(card?.textContent).toContain("Uygulama kodunda görüldü, bu adreslere istek atılmadı.");
    expect(card?.textContent).not.toMatch(/senin olduğunu doğrula/);
    expect(screen.queryByText(/güvenli/i)).toBeNull();
  });

  it("sunucu taramasıyla eşleşen APK raporunda site demez ve kod notunu bir kez yazar", () => {
    const apkStatic = { kind: "not_checked" as const, key: "apk_static", safe: false };
    renderMap({
      mode: "observed",
      partner_mode: "api",
      cross: [
        { key: "secret_only", client: "apk", kind: "openweathermap", service: "OpenWeatherMap" },
        { key: "apk_only", count: 2, host: "api.luviaapp.uk" },
        { key: "shared_backend", host: "api.luviaapp.uk" },
      ],
      hosts: [
        {
          origin: "https://api.luviaapp.uk",
          sources: ["page_request"],
          endpoints: [
            {
              method: "",
              path_template: "/",
              source: "page_request",
              outcome: null,
              clients: ["both"],
            },
            {
              method: "",
              path_template: "/wardrobe/items",
              source: "detection",
              outcome: apkStatic,
              clients: ["apk"],
            },
            {
              method: "",
              path_template: "/outfits/evaluate",
              source: "detection",
              outcome: apkStatic,
              clients: ["apk"],
            },
          ],
          vendor_summary: null,
          status: seen,
          admin_note: null,
          gaps: [],
          alive: null,
          clients: ["both"],
        },
      ],
    });
    expect(screen.getByText("Sunucu taramasında ve APK'da")).toBeTruthy();
    expect(screen.getByText("OpenWeatherMap anahtarı yalnızca APK'da göründü.")).toBeTruthy();
    expect(
      screen.getByText("api.luviaapp.uk üzerinde uygulamanın çağırdığı 2 yol henüz test edilmedi."),
    ).toBeTruthy();
    expect(
      screen.getAllByText("Uygulama kodunda görüldü, bu adreslere istek atılmadı."),
    ).toHaveLength(1);
    expect(screen.queryByText(/sitede/i)).toBeNull();
    expect(screen.queryByText(/güvenli/i)).toBeNull();
  });
});
