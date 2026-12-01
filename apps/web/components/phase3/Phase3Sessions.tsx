"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import {
  type Account,
  type AccountStatus,
  type Level,
  phase3,
  type SessionSetup,
  sessionsReady,
} from "@/lib/phase3";

const INPUT =
  "min-w-0 flex-1 rounded-xl border border-line bg-surface px-4 py-3 text-base outline-none focus:border-brand focus:bg-background";
const BUTTON =
  "rounded-xl bg-brand px-4 py-3 text-sm font-semibold text-brand-contrast hover:bg-brand-strong disabled:opacity-60";
const SECONDARY =
  "rounded-xl border border-line px-4 py-3 text-sm font-semibold hover:border-brand hover:text-brand disabled:opacity-60";
const ACCOUNTS: Account[] = ["a", "b"];
type Method = "token" | "helper" | "password";
const HELPER_POLL_MS = 3000;

function errorOf(err: unknown): string {
  return err instanceof ApiError ? err.message || err.code : String(err);
}

/** Test kapsamı (A ya da A+B, §1) ve A+B için tarama ÖNCESİ giriş erişimi (§2): yöntem seçimi,
 * doğrulama, tekrar / başka yöntem / atla. Tarama başladıktan sonra hiçbir şey sorulmaz. */
export function SessionsStep({
  verificationId,
  onDone,
  abOnly = false,
}: {
  verificationId: string;
  onDone: (level: Level, setupId: string | null) => void;
  /** B ücretsiz tekrarı: kapsam seçimi yok, "atla" yok (yalnızca giriş erişimi). */
  abOnly?: boolean;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [level, setLevel] = useState<Level>(abOnly ? "A+B" : "A");
  const [checkUrl, setCheckUrl] = useState("");
  const [setup, setSetup] = useState<SessionSetup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setSetup(await phase3.sessionStart(verificationId, checkUrl.trim(), lang));
    } catch (err) {
      setError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  async function skip() {
    if (!setup) return;
    setBusy(true);
    try {
      await phase3.sessionSkip(setup.setup_id, lang);
      onDone("A+B", setup.setup_id);
    } catch (err) {
      setError(errorOf(err));
      setBusy(false);
    }
  }

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-background p-5">
      <fieldset className={abOnly ? "hidden" : "flex flex-col gap-3"}>
        <legend className="mb-2 font-semibold">{t("tierTitle")}</legend>
        {(["A", "A+B"] as Level[]).map((value) => (
          <label key={value} className="flex items-start gap-3 rounded-xl border border-line p-3">
            <input
              type="radio"
              name="p3-level"
              className="mt-1"
              checked={level === value}
              onChange={() => setLevel(value)}
            />
            <span className="flex flex-col gap-1">
              <span className="font-medium">{t(value === "A" ? "tierA" : "tierAB")}</span>
              <span className="text-xs text-muted">
                {t(value === "A" ? "tierAHelp" : "tierABHelp")}
              </span>
            </span>
          </label>
        ))}
      </fieldset>

      {level === "A" && (
        <button type="button" onClick={() => onDone("A", null)} className={BUTTON}>
          {t("next")}
        </button>
      )}

      {level === "A+B" && (
        <>
          <div className="flex flex-col gap-2 rounded-xl bg-surface p-4 text-sm">
            <p className="font-medium">{t("summaryTitle")}</p>
            <ul className="list-disc ps-5 text-muted">
              {(["summaryAccounts", "summaryAccess", "summaryWrite", "summaryFinds"] as const).map(
                (key) => (
                  <li key={key}>{t(key)}</li>
                ),
              )}
            </ul>
          </div>
          <form onSubmit={start} className="flex flex-col gap-2">
            <label htmlFor="p3-check-url" className="text-sm font-medium">
              {t("checkUrlLabel")}
            </label>
            <p className="text-xs text-muted">{t("checkUrlHelp")}</p>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="p3-check-url"
                type="url"
                inputMode="url"
                required
                placeholder={t("checkUrlPlaceholder")}
                value={checkUrl}
                onChange={(e) => setCheckUrl(e.target.value)}
                className={INPUT}
              />
              <button type="submit" disabled={busy || !checkUrl} className={SECONDARY}>
                {setup ? t("checkUrlChange") : t("checkUrlSave")}
              </button>
            </div>
          </form>
          {setup &&
            ACCOUNTS.map((account) => (
              <AccountPanel key={account} account={account} setup={setup} onChange={setSetup} />
            ))}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !sessionsReady(setup)}
              onClick={() => setup && onDone("A+B", setup.setup_id)}
              className={BUTTON}
            >
              {t("next")}
            </button>
            {!abOnly && (
              <button type="button" disabled={busy || !setup} onClick={skip} className={SECONDARY}>
                {t("skip")}
              </button>
            )}
          </div>
          {!abOnly && <p className="text-xs text-muted">{t("skipHelp")}</p>}
        </>
      )}
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </section>
  );
}

function StatusLine({ status, name }: { status: AccountStatus; name: string }) {
  const t = useTranslations("Phase3.sessions");
  if (status.state === "valid")
    return (
      <p className="text-sm font-medium text-score-good">
        {t("valid", { account: name, method: t(`method.${status.method ?? "token"}`) })}
      </p>
    );
  if (status.state === "invalid")
    return (
      <div role="alert" className="flex flex-col gap-1 text-sm">
        <p className="font-medium text-sev-high">{t("invalid", { account: name })}</p>
        {status.error_text && <p>{status.error_text}</p>}
        <p className="text-muted">{t("retryHint")}</p>
      </div>
    );
  if (status.state === "working")
    return (
      <p role="status" className="text-sm text-muted">
        {t("working", { account: name })}
      </p>
    );
  return <p className="text-sm text-muted">{t("pending", { account: name })}</p>;
}

function AccountPanel({
  account,
  setup,
  onChange,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
}) {
  const t = useTranslations("Phase3.sessions");
  const [method, setMethod] = useState<Method>("token");
  const name = t(`account.${account}`);
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-line p-4">
      <h3 className="font-semibold">{name}</h3>
      <StatusLine status={setup.accounts[account]} name={name} />
      <div role="tablist" aria-label={t("methodTitle")} className="flex flex-wrap gap-2">
        {(["token", "helper", "password"] as Method[]).map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={method === m}
            onClick={() => setMethod(m)}
            className={`rounded-full border px-3 py-1 text-sm ${method === m ? "border-brand text-brand" : "border-line text-muted"}`}
          >
            {t(`method.${m}`)}
            {m === "token" && ` (${t("recommended")})`}
          </button>
        ))}
      </div>
      {method === "token" && <TokenForm account={account} setup={setup} onChange={onChange} />}
      {method === "helper" && <HelperBox account={account} setup={setup} onChange={onChange} />}
      {method === "password" && (
        <PasswordForm account={account} setup={setup} onChange={onChange} />
      )}
    </div>
  );
}

function TokenForm({
  account,
  setup,
  onChange,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [authorization, setAuthorization] = useState("");
  const [cookie, setCookie] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = `p3-token-${account}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onChange(
        await phase3.sessionToken(
          setup.setup_id,
          { account, authorization: authorization || undefined, cookie: cookie || undefined },
          lang,
        ),
      );
      // Değer bir kez gönderildi; ekranda tutulmaz
      setAuthorization("");
      setCookie("");
    } catch (err) {
      setError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <p className="text-xs text-muted">{t("tokenHelp")}</p>
      <label htmlFor={`${id}-auth`} className="text-sm">
        {t("authorizationLabel")}
      </label>
      <textarea
        id={`${id}-auth`}
        rows={2}
        autoComplete="off"
        spellCheck={false}
        value={authorization}
        onChange={(e) => setAuthorization(e.target.value)}
        className={`${INPUT} font-mono text-xs`}
      />
      <label htmlFor={`${id}-cookie`} className="text-sm">
        {t("cookieLabel")}
      </label>
      <textarea
        id={`${id}-cookie`}
        rows={2}
        autoComplete="off"
        spellCheck={false}
        value={cookie}
        onChange={(e) => setCookie(e.target.value)}
        className={`${INPUT} font-mono text-xs`}
      />
      <button type="submit" disabled={busy || (!authorization && !cookie)} className={BUTTON}>
        {busy ? t("verifying") : t("verify")}
      </button>
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </form>
  );
}

function HelperBox({
  account,
  setup,
  onChange,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const link = useRef<HTMLAnchorElement>(null);
  const code = setup.helper?.[account] ?? "";
  const done = setup.accounts[account].state === "valid";

  // React `javascript:` href'lerini engeller; bookmarklet bağlantısı DOM'a doğrudan yazılır
  useEffect(() => {
    if (link.current && code) link.current.setAttribute("href", code);
  }, [code]);

  // Yardımcı kod başka sekmede çalışır: sonuç gelene kadar durum yoklanır
  useEffect(() => {
    if (done) return;
    const timer = setInterval(() => {
      phase3
        .sessionGet(setup.setup_id, lang)
        .then(onChange)
        .catch(() => undefined);
    }, HELPER_POLL_MS);
    return () => clearInterval(timer);
  }, [done, setup.setup_id, lang, onChange]);

  if (!code) return <p className="text-sm text-muted">{t("helperUnavailable")}</p>;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <ol className="list-decimal ps-5">
        <li>{t("helperStep1")}</li>
        <li>{t("helperStep2", { account: t(`account.${account}`) })}</li>
        <li>{t("helperStep3")}</li>
      </ol>
      <a
        ref={link}
        draggable
        onClick={(e) => e.preventDefault()}
        className="self-start rounded-xl border border-dashed border-brand px-4 py-2 font-semibold text-brand"
      >
        {t("helperLink", { account: t(`account.${account}`) })}
      </a>
      <p className="text-xs text-muted">{t("helperLimit")}</p>
      <details>
        <summary className="cursor-pointer text-xs text-muted">{t("helperShowCode")}</summary>
        <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-surface p-3 font-mono text-xs whitespace-pre-wrap break-all">
          {decodeURIComponent(code.replace(/^javascript:/, ""))}
        </pre>
      </details>
    </div>
  );
}

const PASSWORD_POLL_MS = 2000;

function PasswordForm({
  account,
  setup,
  onChange,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [loginUrl, setLoginUrl] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const working = setup.accounts[account].state === "working";
  const id = `p3-pw-${account}`;

  // Giriş arka planda (başlıksız tarayıcı) sürüyor: sonuç gelene kadar durum yoklanır
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => {
      phase3
        .sessionGet(setup.setup_id, lang)
        .then(onChange)
        .catch(() => undefined);
    }, PASSWORD_POLL_MS);
    return () => clearInterval(timer);
  }, [working, setup.setup_id, lang, onChange]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const sent = password;
      setPassword(""); // parola ekranda/bellekte tutulmaz
      onChange(
        await phase3.sessionPassword(
          setup.setup_id,
          { account, login_url: loginUrl.trim(), email: email.trim(), password: sent },
          lang,
        ),
      );
    } catch (err) {
      setError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2" autoComplete="off">
      <p className="rounded-lg bg-surface p-3 text-xs">{t("passwordWarning")}</p>
      <label htmlFor={`${id}-url`} className="text-sm">
        {t("loginUrlLabel")}
      </label>
      <input
        id={`${id}-url`}
        type="url"
        inputMode="url"
        required
        placeholder={t("loginUrlPlaceholder")}
        value={loginUrl}
        onChange={(e) => setLoginUrl(e.target.value)}
        className={INPUT}
      />
      <label htmlFor={`${id}-email`} className="text-sm">
        {t("emailLabel")}
      </label>
      <input
        id={`${id}-email`}
        type="text"
        required
        autoComplete="off"
        spellCheck={false}
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        className={INPUT}
      />
      <label htmlFor={`${id}-password`} className="text-sm">
        {t("passwordLabel")}
      </label>
      <input
        id={`${id}-password`}
        type="password"
        required
        autoComplete="new-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        className={INPUT}
      />
      <button
        type="submit"
        disabled={busy || working || !loginUrl || !email || !password}
        className={BUTTON}
      >
        {working ? t("loggingIn") : t("passwordSubmit")}
      </button>
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </form>
  );
}
