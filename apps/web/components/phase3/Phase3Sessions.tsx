"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import {
  type Account,
  type AccountStatus,
  type Level,
  type MobileBackend,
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
type Advanced = "provider" | "token" | "helper";
const HELPER_POLL_MS = 3000;
const PASSWORD_POLL_MS = 2000;

function errorOf(err: unknown): string {
  return err instanceof ApiError ? err.message || err.code : String(err);
}

/** Test kapsamı (A ya da A+B, §1) ve A+B için tarama ÖNCESİ giriş erişimi (§2). Varsayılan yol
 * e-posta + parola: kullanıcı yalnızca giriş sayfasını, e-postayı ve parolayı verir; oturumu ve
 * doğrulama adresini sunucu bulur, site kod isterse burada sorulur (karar 2026-12-03). Token ve
 * yardımcı kod "gelişmiş seçenekler"de. Tarama başladıktan sonra hiçbir şey sorulmaz. */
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
  const [setup, setSetup] = useState<SessionSetup | null>(null);
  const [loginUrl, setLoginUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const starting = useRef(false);
  // Sunucuyu bir mobil uygulama kullanıyorsa web giriş sayfası yoktur: mobil yöntem öne alınır
  const mobile: MobileBackend | null = setup?.mobile_backends?.[0] ?? null;

  async function start() {
    if (setup || starting.current) return;
    starting.current = true;
    setBusy(true);
    setError("");
    try {
      setSetup(await phase3.sessionStart(verificationId, lang));
    } catch (err) {
      setError(errorOf(err));
    } finally {
      starting.current = false;
      setBusy(false);
    }
  }

  function choose(value: Level) {
    setLevel(value);
    if (value === "A+B") void start();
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
              onChange={() => choose(value)}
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
          {!setup && (
            <button type="button" disabled={busy} onClick={() => void start()} className={BUTTON}>
              {t("begin")}
            </button>
          )}
          {mobile && (
            <p className="rounded-xl border border-brand bg-surface p-4 text-sm">
              {t("mobileNote", { provider: t(`provider.${mobile}`) })}
            </p>
          )}
          {setup && mobile && <AdvancedCheckUrl setup={setup} onChange={setSetup} defaultOpen />}
          {setup &&
            ACCOUNTS.map((account) => (
              <AccountPanel
                key={account}
                account={account}
                setup={setup}
                onChange={setSetup}
                loginUrl={loginUrl}
                onLoginUrl={setLoginUrl}
                mobile={mobile}
              />
            ))}
          {setup && !mobile && <AdvancedCheckUrl setup={setup} onChange={setSetup} />}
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

function StatusLine({
  status,
  name,
  failed,
}: {
  status: AccountStatus;
  name: string;
  /** Son denemenin istek hatası (ör. deneme hakkı doldu): sunucudaki eski durumun yerine geçer. */
  failed: string;
}) {
  const t = useTranslations("Phase3.sessions");
  if (failed && status.state !== "working" && status.state !== "code_required")
    return (
      <div role="alert" className="flex flex-col gap-1 text-sm">
        <p className="font-medium text-sev-high">{t("invalid", { account: name })}</p>
        <p>{failed}</p>
        <p className="text-muted">{t("retryHint")}</p>
      </div>
    );
  if (status.state === "valid")
    return (
      <p className="text-sm font-medium text-score-good">
        {t("valid", { account: name, method: t(`method.${status.method ?? "password"}`) })}
      </p>
    );
  if (status.state === "invalid")
    return (
      <div role="alert" className="flex flex-col gap-1 text-sm">
        <p className="font-medium text-sev-high">{t("invalid", { account: name })}</p>
        {status.error_text && <p>{status.error_text}</p>}
        {status.detail && (
          <p>
            {t("detail")} <code className="font-mono text-xs">{status.detail}</code>
          </p>
        )}
        <p className="text-muted">{t("retryHint")}</p>
      </div>
    );
  if (status.state === "working")
    return (
      <p role="status" className="text-sm text-muted">
        {t("working", { account: name })}
      </p>
    );
  if (status.state === "code_required") return null; // kod formu kendisi anlatır
  return <p className="text-sm text-muted">{t("pending", { account: name })}</p>;
}

function AccountPanel({
  account,
  setup,
  onChange,
  loginUrl,
  onLoginUrl,
  mobile,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  loginUrl: string;
  onLoginUrl: (url: string) => void;
  mobile: MobileBackend | null;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const name = t(`account.${account}`);
  // Hangi yöntemle olursa olsun son denemenin sonucu üstteki satırda görünür
  const [failed, setFailed] = useState("");
  const changed = (s: SessionSetup) => {
    setFailed("");
    onChange(s);
  };
  const status = setup.accounts[account];
  const waiting = status.state === "working" || status.state === "code_required";

  // Giriş arka planda (başlıksız tarayıcı) sürüyor: sonuç ya da kod isteği gelene kadar yoklanır
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      phase3
        .sessionGet(setup.setup_id, lang)
        .then(onChange)
        .catch(() => undefined);
    }, PASSWORD_POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, setup.setup_id, lang, onChange]);

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-line p-4">
      <h3 className="font-semibold">{name}</h3>
      <StatusLine status={status} name={name} failed={failed} />
      {mobile && (
        <AdvancedMethods
          account={account}
          setup={setup}
          onChange={changed}
          onError={setFailed}
          mobile={mobile}
        />
      )}
      {status.state === "code_required" ? (
        <CodeForm account={account} setup={setup} onChange={onChange} />
      ) : mobile ? (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted">{t("webLoginTitle")}</summary>
          <div className="mt-3">
            <PasswordForm
              account={account}
              setup={setup}
              onChange={changed}
              onError={setFailed}
              loginUrl={loginUrl}
              onLoginUrl={onLoginUrl}
              working={waiting}
            />
          </div>
        </details>
      ) : (
        <PasswordForm
          account={account}
          setup={setup}
          onChange={changed}
          onError={setFailed}
          loginUrl={loginUrl}
          onLoginUrl={onLoginUrl}
          working={waiting}
        />
      )}
      {!mobile && (
        <AdvancedMethods
          account={account}
          setup={setup}
          onChange={changed}
          onError={setFailed}
          mobile={null}
        />
      )}
    </div>
  );
}

function PasswordForm({
  account,
  setup,
  onChange,
  onError,
  loginUrl,
  onLoginUrl,
  working,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  /** İstek hatası hesabın üstteki durum satırında gösterilir (eski sonuç ekranda kalmasın). */
  onError: (message: string) => void;
  loginUrl: string;
  onLoginUrl: (url: string) => void;
  working: boolean;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const id = `p3-pw-${account}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    onError("");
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
      onError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2" autoComplete="off">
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
        onChange={(e) => onLoginUrl(e.target.value)}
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
      <p className="text-xs text-muted">{t("passwordWarning")}</p>
      <button
        type="submit"
        disabled={busy || working || !loginUrl || !email || !password}
        className={BUTTON}
      >
        {working ? t("loggingIn") : t("passwordSubmit")}
      </button>
    </form>
  );
}

function CodeForm({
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
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = `p3-code-${account}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onChange(await phase3.sessionCode(setup.setup_id, account, code.trim(), lang));
      setCode("");
      setSent(true);
    } catch (err) {
      setError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-2 rounded-xl border border-brand bg-surface p-3"
      autoComplete="off"
    >
      <p className="text-sm font-medium">{t("codeTitle")}</p>
      <p className="text-xs text-muted">{t("codeHelp")}</p>
      <label htmlFor={id} className="text-sm">
        {t("codeLabel")}
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          id={id}
          inputMode="numeric"
          autoComplete="one-time-code"
          required
          maxLength={12}
          value={code}
          onChange={(e) => setCode(e.target.value)}
          className={`${INPUT} font-mono tracking-widest`}
        />
        <button type="submit" disabled={busy || sent || code.trim().length < 3} className={BUTTON}>
          {sent ? t("codeSent") : t("codeSubmit")}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-sm text-sev-high">
          {error}
        </p>
      )}
    </form>
  );
}

/** Gelişmiş: kullanıcının kendi verdiği doğrulama adresi (token / yardımcı kod için gerekir). */
function AdvancedCheckUrl({
  setup,
  onChange,
  defaultOpen = false,
}: {
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  defaultOpen?: boolean;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onChange(await phase3.sessionCheckUrl(setup.setup_id, value.trim(), lang));
      setValue("");
    } catch (err) {
      setError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details open={defaultOpen} className="rounded-xl border border-line p-4 text-sm">
      <summary className="cursor-pointer font-medium">{t("checkUrlLabel")}</summary>
      <div className="mt-3 flex flex-col gap-2">
        <p className="text-xs text-muted">{t("checkUrlHelp")}</p>
        {setup.check_url && (
          <p className="text-xs">
            {t("checkUrlCurrent")} <code className="font-mono break-all">{setup.check_url}</code>
          </p>
        )}
        <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="url"
            inputMode="url"
            required
            aria-label={t("checkUrlLabel")}
            placeholder={t("checkUrlPlaceholder")}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className={INPUT}
          />
          <button type="submit" disabled={busy || !value} className={SECONDARY}>
            {setup.check_url ? t("checkUrlChange") : t("checkUrlSave")}
          </button>
        </form>
        {error && (
          <p role="alert" className="text-sm text-sev-high">
            {error}
          </p>
        )}
      </div>
    </details>
  );
}

function AdvancedMethods({
  account,
  setup,
  onChange,
  onError,
  mobile,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  onError: (message: string) => void;
  /** Mobil uygulama sunucusu: bölüm açık gelir, mobil yöntem seçili. */
  mobile: MobileBackend | null;
}) {
  const t = useTranslations("Phase3.sessions");
  const [method, setMethod] = useState<Advanced>("provider");
  const [open, setOpen] = useState(mobile !== null);
  return (
    <details
      open={open}
      className="text-sm"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary className="cursor-pointer text-muted">{t("advancedTitle")}</summary>
      {open && (
        <div className="mt-3 flex flex-col gap-3">
          <p className="text-xs text-muted">{t("advancedHelp")}</p>
          {!setup.check_url ? (
            <p className="text-xs text-sev-high">{t("advancedNeedsCheckUrl")}</p>
          ) : (
            <>
              <div role="tablist" aria-label={t("methodTitle")} className="flex flex-wrap gap-2">
                {(["provider", "token", "helper"] as Advanced[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    role="tab"
                    aria-selected={method === m}
                    onClick={() => setMethod(m)}
                    className={`rounded-full border px-3 py-1 text-sm ${method === m ? "border-brand text-brand" : "border-line text-muted"}`}
                  >
                    {t(`method.${m}`)}
                  </button>
                ))}
              </div>
              {method === "provider" && (
                <ProviderForm
                  account={account}
                  setup={setup}
                  onChange={onChange}
                  onError={onError}
                  initial={mobile}
                />
              )}
              {method === "token" && (
                <TokenForm account={account} setup={setup} onChange={onChange} onError={onError} />
              )}
              {method === "helper" && (
                <HelperBox account={account} setup={setup} onChange={onChange} />
              )}
            </>
          )}
        </div>
      )}
    </details>
  );
}

/** Mobil uygulama: Firebase Auth / Supabase Auth test hesabı. Token'ı sunucu sağlayıcının giriş
 *  API'siyle alır; parola yalnızca o istekte kullanılır. */
function ProviderForm({
  account,
  setup,
  onChange,
  onError,
  initial,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  /** İstek hatası hesabın üstteki durum satırında gösterilir (eski sonuç ekranda kalmasın). */
  onError: (message: string) => void;
  /** Bağlı APK'da görülen giriş servisi: seçili gelir. */
  initial: MobileBackend | null;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [provider, setProvider] = useState<MobileBackend>(initial ?? "firebase");
  const [apiKey, setApiKey] = useState("");
  const [projectUrl, setProjectUrl] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const id = `p3-provider-${account}`;
  const ready = apiKey && email && password && (provider === "firebase" || projectUrl);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    onError("");
    try {
      const sent = password;
      setPassword("");
      onChange(
        await phase3.sessionProvider(
          setup.setup_id,
          {
            account,
            provider,
            api_key: apiKey.trim(),
            project_url: provider === "supabase" ? projectUrl.trim() : undefined,
            email: email.trim(),
            password: sent,
          },
          lang,
        ),
      );
    } catch (err) {
      onError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <p className="text-xs text-muted">{t("providerHelp")}</p>
      <div role="radiogroup" aria-label={t("providerTitle")} className="flex flex-wrap gap-2">
        {(["firebase", "supabase"] as const).map((p) => (
          <button
            key={p}
            type="button"
            role="radio"
            aria-checked={provider === p}
            onClick={() => setProvider(p)}
            className={`rounded-full border px-3 py-1 text-sm ${provider === p ? "border-brand text-brand" : "border-line text-muted"}`}
          >
            {t(`provider.${p}`)}
          </button>
        ))}
      </div>
      {provider === "supabase" && (
        <>
          <label htmlFor={`${id}-url`} className="text-sm">
            {t("providerUrlLabel")}
          </label>
          <input
            id={`${id}-url`}
            type="url"
            autoComplete="off"
            spellCheck={false}
            placeholder="https://xxxx.supabase.co"
            value={projectUrl}
            onChange={(e) => setProjectUrl(e.target.value)}
            className={INPUT}
          />
        </>
      )}
      <label htmlFor={`${id}-key`} className="text-sm">
        {t(provider === "firebase" ? "providerKeyFirebase" : "providerKeySupabase")}
      </label>
      <input
        id={`${id}-key`}
        autoComplete="off"
        spellCheck={false}
        value={apiKey}
        onChange={(e) => setApiKey(e.target.value)}
        className={`${INPUT} font-mono text-xs`}
      />
      <label htmlFor={`${id}-email`} className="text-sm">
        {t("emailLabel")}
      </label>
      <input
        id={`${id}-email`}
        type="email"
        autoComplete="off"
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
        autoComplete="new-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        className={INPUT}
      />
      <p className="text-xs text-muted">{t("providerTrust")}</p>
      <button type="submit" disabled={busy || !ready} className={BUTTON}>
        {busy ? t("verifying") : t("providerSubmit")}
      </button>
    </form>
  );
}

// Mobil uygulamada (web giriş sayfası yok) token'ı almak için sağlayıcıya göre debug kodu.
// Kod değil kullanıcının kendi uygulamasında çalışır; değer hiçbir yere gönderilmez.
const TOKEN_SNIPPETS: { id: string; code: string }[] = [
  {
    id: "firebaseFlutter",
    code: "final token = await FirebaseAuth.instance.currentUser?.getIdToken(true);\ndebugPrint('TOKEN: $token');",
  },
  {
    id: "firebaseJs",
    code: "const token = await auth().currentUser?.getIdToken(true);\nconsole.log('TOKEN', token);",
  },
  {
    id: "supabaseFlutter",
    code: "debugPrint('TOKEN: ${Supabase.instance.client.auth.currentSession?.accessToken}');",
  },
  {
    id: "supabaseJs",
    code: "const { data } = await supabase.auth.getSession();\nconsole.log('TOKEN', data.session?.access_token);",
  },
  {
    id: "clerk",
    code: "const { getToken } = useAuth();\nconsole.log('TOKEN', await getToken());",
  },
  {
    id: "auth0",
    code: "const { getCredentials } = useAuth0();\nconsole.log('TOKEN', (await getCredentials())?.accessToken);",
  },
];

/** Token yapıştırma rehberi: web'de geliştirici araçları, mobilde sağlayıcıya göre tek satır. */
function TokenGuide() {
  const t = useTranslations("Phase3.sessions");
  return (
    <details className="rounded-xl border border-line p-3 text-xs">
      <summary className="cursor-pointer font-semibold">{t("tokenGuideTitle")}</summary>
      <div className="mt-2 flex flex-col gap-2">
        <p>{t("tokenGuideWeb")}</p>
        <p>{t("tokenGuideMobile")}</p>
        {TOKEN_SNIPPETS.map((snippet) => (
          <div key={snippet.id} className="flex flex-col gap-1">
            <span className="font-medium">{t(`tokenGuide.${snippet.id}`)}</span>
            <pre className="overflow-x-auto rounded-lg bg-surface p-2 font-mono">
              <code>{snippet.code}</code>
            </pre>
          </div>
        ))}
        <p>{t("tokenGuideOwnApi")}</p>
        <p className="text-muted">{t("tokenGuideSafety")}</p>
      </div>
    </details>
  );
}

function TokenForm({
  account,
  setup,
  onChange,
  onError,
}: {
  account: Account;
  setup: SessionSetup;
  onChange: (s: SessionSetup) => void;
  /** İstek hatası hesabın üstteki durum satırında gösterilir (eski sonuç ekranda kalmasın). */
  onError: (message: string) => void;
}) {
  const t = useTranslations("Phase3.sessions");
  const lang = useLocale();
  const [authorization, setAuthorization] = useState("");
  const [cookie, setCookie] = useState("");
  const [busy, setBusy] = useState(false);
  const id = `p3-token-${account}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    onError("");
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
      onError(errorOf(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <p className="text-xs text-muted">{t("tokenHelp")}</p>
      <TokenGuide />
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
