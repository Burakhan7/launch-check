import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { readHelperPayload } from "@/lib/phase3";

// Sunucunun gönderdiği bookmarklet'in KAYNAĞI (apps/api/.../bookmarklet.js) burada sahte tarayıcı
// depolarıyla çalıştırılır: hangi değerleri aldığı, neleri ALMADIĞI ve nereye gönderdiği.
const SOURCE = readFileSync(
  fileURLToPath(new URL("../../api/src/launchcheck/active/auth/bookmarklet.js", import.meta.url)),
  "utf-8",
)
  .split("\n")
  .filter((line) => !line.startsWith("//"))
  .join("\n");

const HELPER = "https://sonoyun.space/tr/phase3/helper?s=kurulum&a=a";
const JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLWEifQ.aW16YS1kZWdlcmktMTIzNDU2Nzg5MA";
const JWT2 = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJmaXJlYmFzZSJ9.ZmlyZWJhc2UtaW16YS0xMjM0NTY3OA";

function storage(entries: Record<string, string>) {
  const keys = Object.keys(entries);
  return { length: keys.length, key: (i: number) => keys[i], getItem: (k: string) => entries[k] };
}

function indexedDb(rows: unknown[] | null) {
  return {
    open() {
      const request: { result?: unknown; onsuccess?: () => void; onerror?: () => void } = {};
      setTimeout(() => {
        if (rows === null) return request.onerror?.();
        request.result = {
          objectStoreNames: { contains: (n: string) => n === "firebaseLocalStorage" },
          transaction: () => ({
            objectStore: () => ({
              getAll() {
                const q: { result?: unknown; onsuccess?: () => void } = {};
                setTimeout(() => {
                  q.result = rows;
                  q.onsuccess?.();
                });
                return q;
              },
            }),
          }),
        };
        request.onsuccess?.();
      });
      return request;
    },
  };
}

async function run(opts: {
  local?: Record<string, string>;
  session?: Record<string, string>;
  idb?: unknown[] | null;
  cookie?: string;
}) {
  const opened: string[] = [];
  const code = SOURCE.replace('"__HELPER_URL__', JSON.stringify(HELPER).slice(0, -1));
  const fn = new Function(
    "localStorage",
    "sessionStorage",
    "indexedDB",
    "document",
    "location",
    "window",
    `return ${code}`,
  );
  await fn(
    storage(opts.local ?? {}),
    storage(opts.session ?? {}),
    indexedDb(opts.idb ?? null),
    { cookie: opts.cookie ?? "" },
    { origin: "https://siten.com" },
    { open: (url: string) => opened.push(url) },
  );
  expect(opened).toHaveLength(1);
  const [base, hash] = opened[0].split("#");
  expect(base).toBe(HELPER);
  return readHelperPayload(`#${hash}`);
}

describe("bookmarklet", () => {
  it("Supabase: sb-*-auth-token içindeki access_token'ı alır, refresh token'ı almaz", async () => {
    const payload = await run({
      local: {
        "sb-abcdefghijklmnopqrst-auth-token": JSON.stringify({
          access_token: JWT,
          refresh_token: "yenileme-tokeni-alinmamali-12345",
          user: { email: "a@b.co" },
        }),
        theme: "dark",
      },
    });
    expect(payload).toEqual({ origin: "https://siten.com", tokens: [JWT], cookie: "" });
  });

  it("Firebase: IndexedDB'deki stsTokenManager.accessToken'ı alır", async () => {
    const payload = await run({
      idb: [
        { fbase_key: "firebase:authUser:x", value: { stsTokenManager: { accessToken: JWT2 } } },
      ],
    });
    expect(payload?.tokens).toEqual([JWT2]);
  });

  it("Düz SPA: sessionStorage'daki çıplak JWT'yi ve okunabilir çerezleri alır", async () => {
    const payload = await run({ session: { token: JWT }, cookie: "sid=okunabilir" });
    expect(payload?.tokens).toEqual([JWT]);
    expect(payload?.cookie).toBe("sid=okunabilir");
  });

  it("httpOnly çerez: hiçbir token bulamaz (sunucu diğer yöntemlere yönlendirir)", async () => {
    const payload = await run({ local: { theme: "dark", lang: "tr" }, cookie: "theme=dark" });
    expect(payload?.tokens).toEqual([]);
  });

  it("kısa ve alakasız değerleri aday saymaz", async () => {
    const payload = await run({
      local: { token: "kisa", settings: JSON.stringify({ token: 42, nested: { jwt: "x" } }) },
    });
    expect(payload?.tokens).toEqual([]);
  });
});

describe("readHelperPayload", () => {
  it("bozuk ya da eksik veriyi reddeder", () => {
    expect(readHelperPayload("")).toBeNull();
    expect(readHelperPayload("#bozuk%")).toBeNull();
    expect(
      readHelperPayload(`#${encodeURIComponent(JSON.stringify({ origin: "javascript:x" }))}`),
    ).toBeNull();
  });

  it("sınırları uygular", () => {
    const many = Array.from({ length: 12 }, (_, i) => `${JWT}${i}`);
    const payload = readHelperPayload(
      `#${encodeURIComponent(JSON.stringify({ origin: "https://siten.com", tokens: [...many, 5, "kisa"], cookie: 7 }))}`,
    );
    expect(payload?.tokens).toHaveLength(8);
    expect(payload?.cookie).toBe("");
  });
});
