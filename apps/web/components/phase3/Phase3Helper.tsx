"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import { type Account, phase3, readHelperPayload } from "@/lib/phase3";

type State = "working" | "valid" | "invalid" | "broken";

/** Bookmarklet'in açtığı sekme (PHASE3-ASAMA2 §2 seçenek 2). Token adayları URL'nin `#` kısmında
 * gelir: sunucuya hiç gitmez ve okunur okunmaz adres çubuğundan/geçmişten silinir. Adaylar yalnızca
 * kendi API'mize (aynı origin) gönderilir; ekranda gösterilmez. */
export function Phase3Helper() {
  const t = useTranslations("Phase3.helper");
  const lang = useLocale();
  const [state, setState] = useState<State>("working");
  const [account, setAccount] = useState<Account | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const { hash, pathname, search } = window.location;
    window.history.replaceState(null, "", pathname + search);
    const params = new URLSearchParams(search);
    const setupId = params.get("s");
    const acc = params.get("a");
    const payload = readHelperPayload(hash);
    if (!payload || !setupId || (acc !== "a" && acc !== "b")) {
      void Promise.resolve().then(() => setState("broken"));
      return;
    }
    phase3
      .sessionHelper(setupId, acc, payload, lang)
      .then((setup) => {
        const status = setup.accounts[acc];
        setAccount(acc);
        setState(status.state === "valid" ? "valid" : "invalid");
        setMessage(status.error_text ?? "");
      })
      .catch((err) => {
        setState("invalid");
        setMessage(err instanceof ApiError ? err.message || err.code : String(err));
      });
  }, [lang]);

  const name = account ? t(`account.${account}`) : "";
  return (
    <section
      aria-live="polite"
      className="flex flex-col gap-3 rounded-2xl border border-line bg-background p-6"
    >
      <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
      {state === "working" && <p className="text-muted">{t("working")}</p>}
      {state === "valid" && (
        <p className="font-medium text-score-good">{t("valid", { account: name })}</p>
      )}
      {state === "invalid" && (
        <>
          <p className="font-medium text-sev-high">{t("invalid", { account: name })}</p>
          {message && <p className="text-sm">{message}</p>}
        </>
      )}
      {state === "broken" && <p className="text-sev-high">{t("broken")}</p>}
      {state !== "working" && <p className="text-sm text-muted">{t("closeHint")}</p>}
    </section>
  );
}
